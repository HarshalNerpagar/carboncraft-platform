"""Ops Hub Telegram client: request shape, typed error mapping, token redaction (httpx MockTransport), FakeBot.
No network: every request is answered by an in-process transport."""
import json
import logging

import httpx
import pytest

from app.services.ops.telegram import client as tg
from app.services.ops.telegram.fake import FakeBot

pytestmark = pytest.mark.asyncio
TOKEN = "123456789:AAFakeTokenForTestsOnly_abcdefghijklmnop"


def make(handler):
    seen = []

    def wrapped(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return handler(request)

    return tg.TelegramClient(TOKEN, transport=httpx.MockTransport(wrapped)), seen


def ok(result):
    return lambda request: httpx.Response(200, json={"ok": True, "result": result})


def fail(status, description, **parameters):
    body = {"ok": False, "error_code": status, "description": description}
    if parameters:
        body["parameters"] = parameters
    return lambda request: httpx.Response(status, json=body)


async def test_send_message_shape_drops_none():
    c, seen = make(ok({"message_id": 5, "chat": {"id": -100}}))
    msg = await c.send_message(-100, "<b>x</b>", message_thread_id=7,
                               reply_markup={"inline_keyboard": [[{"text": "A", "callback_data": "t1:CC-1:made:1"}]]},
                               ephemeral_message_parameters={"receiver_user_id": 42})
    assert msg["message_id"] == 5
    req = seen[0]
    assert req.url.path == f"/bot{TOKEN}/sendMessage"
    body = json.loads(req.content)
    assert body == {"chat_id": -100, "text": "<b>x</b>", "message_thread_id": 7, "parse_mode": "HTML",
                    "reply_markup": {"inline_keyboard": [[{"text": "A", "callback_data": "t1:CC-1:made:1"}]]},
                    "ephemeral_message_parameters": {"receiver_user_id": 42}}
    await c.aclose()


@pytest.mark.parametrize("status,desc,params,cls", [
    (429, "Too Many Requests: retry after 7", {"retry_after": 7}, tg.RetryAfter),
    (400, "Bad Request: message is not modified: specified new message content is the same", {}, tg.MessageNotModified),
    (400, "Bad Request: message thread not found", {}, tg.BadRequest),
    (400, "Bad Request: group chat was upgraded", {"migrate_to_chat_id": -1009}, tg.ChatMigrated),
    (401, "Unauthorized", {}, tg.Unauthorized),
    (403, "Forbidden: bot was blocked by the user", {}, tg.Forbidden),
    (404, "Not Found", {}, tg.NotFound),
    (409, "Conflict: terminated by other getUpdates request", {}, tg.Conflict),
    (502, "Bad Gateway", {}, tg.ServerError),
    (418, "I'm a teapot", {}, tg.TelegramError),
])
async def test_error_mapping(status, desc, params, cls):
    c, _ = make(fail(status, desc, **params))
    with pytest.raises(cls) as info:
        await c.edit_message_text(-100, 1, "x")
    e = info.value
    assert type(e) is cls and e.method == "editMessageText" and e.error_code == status
    if cls is tg.RetryAfter:
        assert e.retry_after == 7
    if cls is tg.ChatMigrated:
        assert e.migrate_to_chat_id == -1009
    assert isinstance(e, tg.TelegramError)


async def test_non_json_and_network_errors_are_typed_and_redacted():
    c, _ = make(lambda r: httpx.Response(502, text="<html>bad gateway</html>"))
    with pytest.raises(tg.ServerError):
        await c.get_me()

    def boom(request):
        raise httpx.ConnectError(f"cannot reach {request.url}")

    c2, _ = make(boom)
    with pytest.raises(tg.NetworkError) as info:
        await c2.send_message(1, "x")
    text = str(info.value) + info.value.description + repr(info.value)
    assert TOKEN not in text and "AAFakeToken" not in text and "bot<redacted>" in text


async def test_token_never_in_error_description_or_repr():
    c, _ = make(fail(400, f"Bad Request: weird echo of bot{TOKEN}/sendMessage"))
    with pytest.raises(tg.BadRequest) as info:
        await c.send_message(1, "x")
    assert TOKEN not in str(info.value) and TOKEN not in info.value.description
    assert TOKEN not in repr(c)


async def test_redact_and_log_filter(caplog):
    assert tg.redact(f"https://api.telegram.org/bot{TOKEN}/getMe") == "https://api.telegram.org/bot<redacted>/getMe"
    assert TOKEN not in tg.redact(f"token={TOKEN}")
    assert tg.redact("t1:CC-2611-0042:made:3") == "t1:CC-2611-0042:made:3"
    tg.install_log_redaction()
    tg.install_log_redaction()  # idempotent
    log = logging.getLogger("httpx")
    assert sum(isinstance(f, tg._TokenLogFilter) for f in log.filters) == 1
    with caplog.at_level(logging.INFO, logger="httpx"):
        log.info('HTTP Request: POST https://api.telegram.org/bot%s/sendMessage "HTTP/1.1 200 OK"', TOKEN)
    assert TOKEN not in caplog.text and "bot<redacted>/sendMessage" in caplog.text


async def test_multipart_upload_and_download():
    c, seen = make(ok({"message_id": 9}))
    await c.send_document(-100, ("label.pdf", b"%PDF-1.4 fake", "application/pdf"), caption="AWB", message_thread_id=3,
                          reply_markup={"inline_keyboard": []})
    req = seen[0]
    assert req.url.path.endswith("/sendDocument")
    assert b"multipart/form-data" in req.headers["content-type"].encode()
    assert b"%PDF-1.4 fake" in req.content and b'name="message_thread_id"' in req.content
    assert b'{"inline_keyboard": []}' in req.content

    c2, seen2 = make(lambda r: httpx.Response(200, content=b"bytes!"))
    assert await c2.download_file("documents/file_1.pdf") == b"bytes!"
    assert seen2[0].url.path == f"/file/bot{TOKEN}/documents/file_1.pdf"


async def test_from_env_requires_token(monkeypatch):
    monkeypatch.delenv(tg.TOKEN_ENV, raising=False)
    with pytest.raises(ValueError):
        tg.TelegramClient.from_env()


async def test_answer_callback_trims_to_200():
    c, seen = make(ok(True))
    assert await c.answer_callback_query("cbq", "x" * 300) is True
    assert len(json.loads(seen[0].content)["text"]) == 200


# ---------------------------------------------------------------- FakeBot
async def test_fakebot_records_and_behaves():
    bot = FakeBot()
    m1 = await bot.send_message(-100, "<b>card</b>", message_thread_id=7, reply_markup={"inline_keyboard": []})
    m2 = await bot.send_message(-100, "second")
    assert (m1["message_id"], m2["message_id"]) == (1, 2)
    assert m1["chat"]["id"] == -100 and m1["message_thread_id"] == 7 and m1["is_topic_message"]
    assert bot.sent("sendMessage")[0]["text"] == "<b>card</b>"
    edited = await bot.edit_message_text(-100, 1, "→ moved to 📦 Dispatch")
    assert edited["text"].startswith("→") and "edit_date" in edited
    with pytest.raises(tg.MessageNotModified):
        await bot.edit_message_text(-100, 1, "→ moved to 📦 Dispatch")
    with pytest.raises(tg.BadRequest):
        await bot.edit_message_text(-100, 999, "x")
    assert await bot.answer_callback_query("q1", "Marked made ✓") is True
    topic = await bot.create_forum_topic(-100, "📋 Today")
    assert topic["message_thread_id"] >= 100 and topic["name"] == "📋 Today"
    bot.fail_next("sendMessage", tg.RetryAfter("sendMessage", "Too Many Requests", 429, {"retry_after": 3}))
    with pytest.raises(tg.RetryAfter):
        await bot.send_message(-100, "x")
    assert (await bot.send_message(-100, "y"))["message_id"] == 3
    bot.add_file("F1", b"pdf")
    f = await bot.get_file("F1")
    assert await bot.download_file(f["file_path"]) == b"pdf"
    assert await bot.set_webhook("https://example.invalid/webhooks/telegram", secret_token="s",
                                 allowed_updates=["message"]) is True
    assert (await bot.get_webhook_info())["url"].endswith("/webhooks/telegram")
    assert await bot.delete_message(-100, 2) is True
    assert await bot.pin_chat_message(-100, 1) is True
    assert await bot.set_message_reaction(-100, 1, "👍") is True
    assert await bot.set_my_commands([{"command": "where", "description": "Find an order"}]) is True
    photo = await bot.send_photo(-100, "PHOTO_ID", caption="proof")
    assert photo["photo"][0]["file_id"] == "PHOTO_ID"
    assert [m for m, _ in bot.calls].count("sendMessage") == 4
