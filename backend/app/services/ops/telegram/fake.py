"""FakeBot: a drop-in TelegramClient for tests. No network, ever.

    bot = FakeBot()
    msg = await bot.send_message(-100123, "<b>hi</b>", message_thread_id=7)   # realistic Message dict
    assert bot.calls[-1] == ("sendMessage", {...params...})
    assert bot.sent("sendMessage")[0]["text"] == "<b>hi</b>"
    bot.fail_next("editMessageText", RetryAfter("editMessageText", "Too Many Requests", 429, {"retry_after": 3}))

Behaviour mirrors the real API where tests care: message ids increment per chat, editing a message to identical
text/markup raises MessageNotModified, editing/deleting an unknown message raises BadRequest, answerCallbackQuery
returns True, createForumTopic returns {message_thread_id, name, icon_color}, getFile returns a file_path and
download_file returns the bytes registered with add_file().
"""
from __future__ import annotations

import itertools
import time
from typing import Any, Optional

from app.services.ops.telegram.client import BadRequest, MessageNotModified, TelegramClient, TelegramError

BOT_USER = {"id": 7000000001, "is_bot": True, "first_name": "Mira", "username": "mira_carboncraft_bot"}


class FakeBot(TelegramClient):
    def __init__(self, *, chat_type: str = "supergroup") -> None:  # no token, no HTTP client
        self.base_url = "fake://telegram"
        self._token = "0:fake"
        self._own_http = False
        self.chat_type = chat_type
        self.calls: list[tuple[str, dict[str, Any]]] = []
        self.messages: dict[tuple[Any, int], dict[str, Any]] = {}
        self.files: dict[str, bytes] = {}
        self.webhook: dict[str, Any] = {"url": "", "pending_update_count": 0}
        self.commands: list[dict[str, Any]] = []
        self._failures: dict[str, list[BaseException]] = {}
        self._msg_ids: dict[Any, itertools.count] = {}
        self._topic_ids = itertools.count(100)

    async def aclose(self) -> None:
        return None

    # ------------------------------------------------------------ test helpers
    def fail_next(self, method: str, exc: BaseException) -> None:
        """The next call of `method` raises `exc` (queue several by calling repeatedly)."""
        self._failures.setdefault(method, []).append(exc)

    def sent(self, method: Optional[str] = None) -> list[dict[str, Any]]:
        return [p for m, p in self.calls if method is None or m == method]

    def reset(self) -> None:
        self.calls.clear()

    def add_file(self, file_id: str, content: bytes) -> None:
        self.files[file_id] = content

    def _next_id(self, chat_id: Any) -> int:
        return next(self._msg_ids.setdefault(chat_id, itertools.count(1)))

    def _message(self, chat_id: Any, params: dict[str, Any], **fields: Any) -> dict[str, Any]:
        mid = self._next_id(chat_id)
        msg: dict[str, Any] = {"message_id": mid, "date": int(time.time()), "from": BOT_USER,
                               "chat": {"id": chat_id, "type": self.chat_type}}
        if params.get("message_thread_id") is not None:
            msg["message_thread_id"] = params["message_thread_id"]
            msg["is_topic_message"] = True
        if params.get("reply_markup") is not None:
            msg["reply_markup"] = params["reply_markup"]
        msg.update(fields)
        self.messages[(chat_id, mid)] = msg
        return msg

    # ------------------------------------------------------------ transport
    async def call(self, method: str, **params: Any) -> Any:
        params = {k: v for k, v in params.items() if v is not None}
        self.calls.append((method, params))
        queued = self._failures.get(method)
        if queued:
            raise queued.pop(0)
        handler = getattr(self, "_m_" + method, None)
        if handler is None:
            return True
        return handler(params)

    async def download_file(self, file_path: str) -> bytes:
        self.calls.append(("download_file", {"file_path": file_path}))
        file_id = file_path.split("/", 1)[-1]
        if file_id not in self.files:
            raise TelegramError("download_file", "Not Found: file not found", 404)
        return self.files[file_id]

    # ------------------------------------------------------------ method fakes
    def _m_sendMessage(self, p: dict[str, Any]) -> dict[str, Any]:
        return self._message(p["chat_id"], p, text=p.get("text", ""))

    def _m_sendPhoto(self, p: dict[str, Any]) -> dict[str, Any]:
        fid = p["photo"] if isinstance(p["photo"], str) else f"photo{len(self.calls)}"
        return self._message(p["chat_id"], p, caption=p.get("caption"),
                             photo=[{"file_id": fid, "file_unique_id": "u" + fid, "width": 1280, "height": 960}])

    def _m_sendDocument(self, p: dict[str, Any]) -> dict[str, Any]:
        doc = p["document"]
        fid = doc if isinstance(doc, str) else f"doc{len(self.calls)}"
        name = doc[0] if isinstance(doc, tuple) else "file"
        return self._message(p["chat_id"], p, caption=p.get("caption"),
                             document={"file_id": fid, "file_unique_id": "u" + fid, "file_name": name})

    def _existing(self, method: str, p: dict[str, Any]) -> dict[str, Any]:
        msg = self.messages.get((p["chat_id"], p["message_id"]))
        if msg is None:
            raise BadRequest(method, "Bad Request: message to edit not found", 400)
        return msg

    def _m_editMessageText(self, p: dict[str, Any]) -> dict[str, Any]:
        msg = self._existing("editMessageText", p)
        if msg.get("text") == p.get("text") and msg.get("reply_markup") == p.get("reply_markup"):
            raise MessageNotModified("editMessageText", "Bad Request: message is not modified", 400)
        msg["text"] = p.get("text")
        if "reply_markup" in p:
            msg["reply_markup"] = p["reply_markup"]
        else:
            msg.pop("reply_markup", None)
        msg["edit_date"] = int(time.time())
        return msg

    def _m_editMessageReplyMarkup(self, p: dict[str, Any]) -> dict[str, Any]:
        msg = self._existing("editMessageReplyMarkup", p)
        if msg.get("reply_markup") == p.get("reply_markup"):
            raise MessageNotModified("editMessageReplyMarkup", "Bad Request: message is not modified", 400)
        msg["reply_markup"] = p.get("reply_markup")
        msg["edit_date"] = int(time.time())
        return msg

    def _m_deleteMessage(self, p: dict[str, Any]) -> bool:
        if self.messages.pop((p["chat_id"], p["message_id"]), None) is None:
            raise BadRequest("deleteMessage", "Bad Request: message to delete not found", 400)
        return True

    def _m_createForumTopic(self, p: dict[str, Any]) -> dict[str, Any]:
        return {"message_thread_id": next(self._topic_ids), "name": p["name"], "icon_color": p.get("icon_color", 0x6FB9F0)}

    def _m_getFile(self, p: dict[str, Any]) -> dict[str, Any]:
        fid = p["file_id"]
        if fid not in self.files:
            raise BadRequest("getFile", "Bad Request: invalid file_id", 400)
        return {"file_id": fid, "file_unique_id": "u" + fid, "file_size": len(self.files[fid]),
                "file_path": f"documents/{fid}"}

    def _m_setWebhook(self, p: dict[str, Any]) -> bool:
        self.webhook = {"url": p["url"], "pending_update_count": 0, "allowed_updates": p.get("allowed_updates", []),
                        "has_custom_certificate": False}
        return True

    def _m_getWebhookInfo(self, p: dict[str, Any]) -> dict[str, Any]:
        return dict(self.webhook)

    def _m_setMyCommands(self, p: dict[str, Any]) -> bool:
        self.commands = list(p.get("commands", []))
        return True

    def _m_getMe(self, p: dict[str, Any]) -> dict[str, Any]:
        return dict(BOT_USER, can_join_groups=True, can_read_all_group_messages=False)
