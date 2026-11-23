"""Thin async Telegram Bot API client (httpx, no framework). Bot API 10.5 method names (see T1 §2–§3).

- Every method returns the decoded `result` (a Message dict, True, a ForumTopic dict, ...).
- Errors are typed: RetryAfter (429, .retry_after seconds), MessageNotModified, BadRequest (400), Unauthorized (401),
  Forbidden (403), NotFound (404), Conflict (409), ChatMigrated (.migrate_to_chat_id), ServerError (5xx),
  NetworkError (transport). All subclass TelegramError.
- The token never appears in exceptions, reprs or logs: `redact()` strips `bot<token>` and the raw token, and an
  httpx/httpcore log filter is installed on first use.
- Extra / newer parameters pass straight through **kwargs (e.g. ephemeral_message_parameters, style on buttons).
"""
from __future__ import annotations

import json
import logging
import os
import re
from typing import Any, Mapping, Optional, Union

import httpx

API_BASE = "https://api.telegram.org"
TOKEN_ENV = "TELEGRAM_OPS_BOT_TOKEN"
_BOT_TOKEN_RE = re.compile(r"bot\d{5,}:[A-Za-z0-9_-]{20,}")
_BARE_TOKEN_RE = re.compile(r"\b\d{5,}:[A-Za-z0-9_-]{30,}\b")


def redact(text: object, token: Optional[str] = None) -> str:
    s = str(text)
    if token:
        s = s.replace(token, "<redacted>")
    s = _BOT_TOKEN_RE.sub("bot<redacted>", s)
    return _BARE_TOKEN_RE.sub("<redacted>", s)


class _TokenLogFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        try:
            msg = record.getMessage()
        except Exception:
            return True
        if "bot" in msg and _BOT_TOKEN_RE.search(msg):
            record.msg, record.args = redact(msg), ()
        return True


def install_log_redaction() -> None:
    for name in ("httpx", "httpcore"):
        lg = logging.getLogger(name)
        if not any(isinstance(f, _TokenLogFilter) for f in lg.filters):
            lg.addFilter(_TokenLogFilter())


# ---------------------------------------------------------------- errors
class TelegramError(Exception):
    def __init__(self, method: str, description: str, error_code: Optional[int] = None,
                 parameters: Optional[Mapping[str, Any]] = None):
        self.method, self.description, self.error_code = method, description, error_code
        self.parameters = dict(parameters or {})
        super().__init__(f"{method}: {error_code or ''} {description}".strip())


class RetryAfter(TelegramError):
    @property
    def retry_after(self) -> int:
        return int(self.parameters.get("retry_after") or 1)


class ChatMigrated(TelegramError):
    @property
    def migrate_to_chat_id(self) -> Optional[int]:
        return self.parameters.get("migrate_to_chat_id")


class BadRequest(TelegramError):
    pass


class MessageNotModified(BadRequest):
    """editMessage* with identical content: treat as success."""


class Unauthorized(TelegramError):
    pass


class Forbidden(TelegramError):
    pass


class NotFound(TelegramError):
    pass


class Conflict(TelegramError):
    pass


class ServerError(TelegramError):
    pass


class NetworkError(TelegramError):
    pass


def error_for(method: str, body: Mapping[str, Any], http_status: int) -> TelegramError:
    code = body.get("error_code") or http_status
    desc = str(body.get("description") or f"HTTP {http_status}")
    params = body.get("parameters") or {}
    if code == 429 or "retry_after" in params:
        return RetryAfter(method, desc, code, params)
    if "migrate_to_chat_id" in params:
        return ChatMigrated(method, desc, code, params)
    if code == 400:
        if "message is not modified" in desc.lower():
            return MessageNotModified(method, desc, code, params)
        return BadRequest(method, desc, code, params)
    cls = {401: Unauthorized, 403: Forbidden, 404: NotFound, 409: Conflict}.get(int(code), None)
    if cls:
        return cls(method, desc, code, params)
    if int(code) >= 500:
        return ServerError(method, desc, code, params)
    return TelegramError(method, desc, code, params)


InputFile = Union[str, bytes, tuple]  # file_id / URL, raw bytes, or (filename, bytes[, mime])


class TelegramClient:
    """client = TelegramClient.from_env(); await client.send_message(chat_id, "<b>hi</b>", message_thread_id=12)"""

    def __init__(self, token: str, *, base_url: str = API_BASE, timeout: float = 15.0,
                 transport: Optional[httpx.AsyncBaseTransport] = None, http: Optional[httpx.AsyncClient] = None):
        if not token:
            raise ValueError(f"Telegram bot token missing (env {TOKEN_ENV})")
        self._token = token
        self.base_url = base_url.rstrip("/")
        self._http = http or httpx.AsyncClient(timeout=timeout, transport=transport)
        self._own_http = http is None
        install_log_redaction()

    @classmethod
    def from_env(cls, **kw: Any) -> "TelegramClient":
        return cls(os.environ.get(TOKEN_ENV, ""), **kw)

    def __repr__(self) -> str:
        return f"<TelegramClient {self.base_url} bot<redacted>>"

    async def aclose(self) -> None:
        if self._own_http:
            await self._http.aclose()

    async def __aenter__(self) -> "TelegramClient":
        return self

    async def __aexit__(self, *exc: Any) -> None:
        await self.aclose()

    # ------------------------------------------------------------ core
    def _url(self, method: str) -> str:
        return f"{self.base_url}/bot{self._token}/{method}"

    async def call(self, method: str, **params: Any) -> Any:
        """POST one Bot API method. None-valued params are dropped. Files (bytes/tuples) go multipart."""
        params = {k: v for k, v in params.items() if v is not None}
        files = {k: v for k, v in params.items() if isinstance(v, (bytes, tuple))}
        try:
            if files:
                data = {k: (json.dumps(v) if isinstance(v, (dict, list, bool)) else str(v))
                        for k, v in params.items() if k not in files}
                mp = {k: (v if isinstance(v, tuple) else (k, v)) for k, v in files.items()}
                resp = await self._http.post(self._url(method), data=data, files=mp)
            else:
                resp = await self._http.post(self._url(method), json=params)
        except httpx.HTTPError as e:
            raise NetworkError(method, redact(f"{type(e).__name__}: {e}", self._token)) from None
        try:
            body = resp.json()
        except ValueError:
            body = {"ok": False, "description": f"non-JSON response (HTTP {resp.status_code})"}
        if resp.status_code == 200 and body.get("ok"):
            return body.get("result")
        body = dict(body, description=redact(body.get("description") or f"HTTP {resp.status_code}", self._token))
        raise error_for(method, body, resp.status_code)

    async def download_file(self, file_path: str) -> bytes:
        """Bytes of a file from get_file()['file_path'] (cloud Bot API limit 20 MB)."""
        try:
            resp = await self._http.get(f"{self.base_url}/file/bot{self._token}/{file_path}")
        except httpx.HTTPError as e:
            raise NetworkError("download_file", redact(f"{type(e).__name__}: {e}", self._token)) from None
        if resp.status_code != 200:
            raise error_for("download_file", {"description": f"HTTP {resp.status_code}"}, resp.status_code)
        return resp.content

    # ------------------------------------------------------------ messages
    async def send_message(self, chat_id: Union[int, str], text: str, *, message_thread_id: Optional[int] = None,
                           parse_mode: Optional[str] = "HTML", reply_markup: Optional[Mapping[str, Any]] = None,
                           disable_notification: Optional[bool] = None,
                           reply_parameters: Optional[Mapping[str, Any]] = None,
                           link_preview_options: Optional[Mapping[str, Any]] = None, **extra: Any) -> dict:
        return await self.call("sendMessage", chat_id=chat_id, text=text, message_thread_id=message_thread_id,
                               parse_mode=parse_mode, reply_markup=reply_markup,
                               disable_notification=disable_notification, reply_parameters=reply_parameters,
                               link_preview_options=link_preview_options, **extra)

    async def edit_message_text(self, chat_id: Union[int, str], message_id: int, text: str, *,
                                parse_mode: Optional[str] = "HTML", reply_markup: Optional[Mapping[str, Any]] = None,
                                link_preview_options: Optional[Mapping[str, Any]] = None, **extra: Any) -> Any:
        return await self.call("editMessageText", chat_id=chat_id, message_id=message_id, text=text,
                               parse_mode=parse_mode, reply_markup=reply_markup,
                               link_preview_options=link_preview_options, **extra)

    async def edit_message_reply_markup(self, chat_id: Union[int, str], message_id: int, *,
                                        reply_markup: Optional[Mapping[str, Any]] = None, **extra: Any) -> Any:
        return await self.call("editMessageReplyMarkup", chat_id=chat_id, message_id=message_id,
                               reply_markup=reply_markup or {"inline_keyboard": []}, **extra)

    async def answer_callback_query(self, callback_query_id: str, text: Optional[str] = None, *,
                                    show_alert: Optional[bool] = None, url: Optional[str] = None,
                                    cache_time: Optional[int] = None) -> bool:
        return await self.call("answerCallbackQuery", callback_query_id=callback_query_id,
                               text=(text or None) and text[:200], show_alert=show_alert, url=url, cache_time=cache_time)

    async def delete_message(self, chat_id: Union[int, str], message_id: int) -> bool:
        return await self.call("deleteMessage", chat_id=chat_id, message_id=message_id)

    async def pin_chat_message(self, chat_id: Union[int, str], message_id: int, *,
                               disable_notification: Optional[bool] = True) -> bool:
        return await self.call("pinChatMessage", chat_id=chat_id, message_id=message_id,
                               disable_notification=disable_notification)

    async def set_message_reaction(self, chat_id: Union[int, str], message_id: int, emoji: Optional[str] = "👍", *,
                                   is_big: Optional[bool] = None) -> bool:
        reaction = [{"type": "emoji", "emoji": emoji}] if emoji else []
        return await self.call("setMessageReaction", chat_id=chat_id, message_id=message_id, reaction=reaction,
                               is_big=is_big)

    # ------------------------------------------------------------ media
    async def send_document(self, chat_id: Union[int, str], document: InputFile, *, caption: Optional[str] = None,
                            message_thread_id: Optional[int] = None, parse_mode: Optional[str] = "HTML",
                            reply_markup: Optional[Mapping[str, Any]] = None, **extra: Any) -> dict:
        return await self.call("sendDocument", chat_id=chat_id, document=document, caption=caption,
                               message_thread_id=message_thread_id, parse_mode=parse_mode if caption else None,
                               reply_markup=reply_markup, **extra)

    async def send_photo(self, chat_id: Union[int, str], photo: InputFile, *, caption: Optional[str] = None,
                         message_thread_id: Optional[int] = None, parse_mode: Optional[str] = "HTML",
                         reply_markup: Optional[Mapping[str, Any]] = None, **extra: Any) -> dict:
        return await self.call("sendPhoto", chat_id=chat_id, photo=photo, caption=caption,
                               message_thread_id=message_thread_id, parse_mode=parse_mode if caption else None,
                               reply_markup=reply_markup, **extra)

    async def get_file(self, file_id: str) -> dict:
        return await self.call("getFile", file_id=file_id)

    # ------------------------------------------------------------ forum topics
    async def create_forum_topic(self, chat_id: Union[int, str], name: str, *, icon_color: Optional[int] = None,
                                 icon_custom_emoji_id: Optional[str] = None) -> dict:
        return await self.call("createForumTopic", chat_id=chat_id, name=name[:128], icon_color=icon_color,
                               icon_custom_emoji_id=icon_custom_emoji_id)

    async def edit_forum_topic(self, chat_id: Union[int, str], message_thread_id: int, *, name: Optional[str] = None,
                               icon_custom_emoji_id: Optional[str] = None) -> bool:
        return await self.call("editForumTopic", chat_id=chat_id, message_thread_id=message_thread_id,
                               name=name, icon_custom_emoji_id=icon_custom_emoji_id)

    # ------------------------------------------------------------ bot setup
    async def set_my_commands(self, commands: list[Mapping[str, Any]], *, scope: Optional[Mapping[str, Any]] = None,
                              language_code: Optional[str] = None) -> bool:
        return await self.call("setMyCommands", commands=list(commands), scope=scope, language_code=language_code)

    async def set_webhook(self, url: str, *, secret_token: Optional[str] = None,
                          allowed_updates: Optional[list[str]] = None, max_connections: Optional[int] = None,
                          drop_pending_updates: Optional[bool] = None) -> bool:
        return await self.call("setWebhook", url=url, secret_token=secret_token, allowed_updates=allowed_updates,
                               max_connections=max_connections, drop_pending_updates=drop_pending_updates)

    async def get_webhook_info(self) -> dict:
        return await self.call("getWebhookInfo")

    async def get_me(self) -> dict:
        return await self.call("getMe")
