"""Ops Hub gateway, pure parts: command parsing, update summaries, quiet hours, rate limiter, button fallback,
ephemeral fallback chain (FakeBot), webhook secret gate (no DB), copy, the ops_telegram CLI parser. No DB."""
import importlib.util
import re
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest
from fastapi import FastAPI

from app.services.ops.telegram import dispatcher, ephemeral, onboarding, outbox, setup, webhook
from app.services.ops.telegram.client import BadRequest, Forbidden
from app.services.ops.telegram.fake import FakeBot
from tests.ops_gateway_support import Clock, chat, msg_update, user

IST_2300 = datetime(2026, 11, 24, 17, 30, tzinfo=timezone.utc)    # 23:00 IST
IST_1000 = datetime(2026, 11, 24, 4, 30, tzinfo=timezone.utc)     # 10:00 IST
QH = {"start": "21:30", "end": "09:30"}


# ---------------------------------------------------------------- parsing
@pytest.mark.parametrize("text,expected", [
    ("/where 98765", ("where", "98765")),
    ("/where@mira_carboncraft_bot 98 76", ("where", "98 76")),
    ("/WHERE@Mira_CarbonCraft_Bot", ("where", "")),
    ("/where@other_bot 98", (None, "")),
    ("/start join_abcd2345", ("start", "join_abcd2345")),
    ("/mytasks\nextra line", ("mytasks", "extra line")),
    ("hello /where", (None, "")),
    ("", (None, "")),
    ("/", (None, "")),
    ("/bad-cmd x", (None, "")),
])
def test_parse_command(text, expected):
    assert dispatcher.parse_command(text, "mira_carboncraft_bot") == expected


def test_summarize_kinds():
    u = msg_update(chat(-100123), user(5), "hi")
    assert dispatcher.summarize(u) == ("message", 5, -100123)
    cq = {"update_id": 1, "callback_query": {"id": "1", "from": {"id": 9}, "message": {"chat": {"id": -1}}}}
    assert dispatcher.summarize(cq) == ("callback_query", 9, -1)
    r = {"update_id": 2, "message_reaction": {"chat": {"id": -5}, "user": {"id": 3}, "message_id": 4}}
    assert dispatcher.summarize(r) == ("message_reaction", 3, -5)
    assert dispatcher.summarize({"update_id": 3, "poll": {}})[0] == "poll"


def test_trim_update_keeps_what_dispatch_needs():
    reply = {"message_id": 5, "text": "x" * 3000, "reply_to_message": {"message_id": 1}, "photo": [{}] * 4}
    u = msg_update(chat(-1), user(2), "hi", extra={"reply_to_message": reply, "photo": [{"file_id": "a"},
                                                                                        {"file_id": "b"}]})
    t = dispatcher.trim_update(u)
    m = t["message"]
    assert m["text"] == "hi" and m["photo"] == [{"file_id": "b"}]
    assert m["reply_to_message"]["message_id"] == 5 and len(m["reply_to_message"]["text"]) == 500
    assert "reply_to_message" not in m["reply_to_message"] and "photo" not in m["reply_to_message"]


def test_should_defer_media_only():
    assert dispatcher.should_defer(msg_update(chat(-1), user(2), extra={"photo": [{"file_id": "a"}]}))
    assert dispatcher.should_defer(msg_update(chat(-1), user(2), extra={"document": {"file_id": "a"}}))
    assert not dispatcher.should_defer(msg_update(chat(-1), user(2), "text only"))
    assert not dispatcher.should_defer(msg_update(chat(-1), user(2), extra={"photo": [{}], "caption": "/where 9"}))
    assert not dispatcher.should_defer({"update_id": 1, "callback_query": {}})


def test_reply_to_ignores_forum_topic_root():
    root = {"message_id": 12, "forum_topic_created": {"name": "x"}}
    assert dispatcher._reply_to_id({"reply_to_message": root, "message_thread_id": 12, "is_topic_message": True}) is None
    assert dispatcher._reply_to_id({"reply_to_message": {"message_id": 12}, "message_thread_id": 12,
                                    "is_topic_message": True}) is None
    assert dispatcher._reply_to_id({"reply_to_message": {"message_id": 30}, "message_thread_id": 12,
                                    "is_topic_message": True}) == 30
    assert dispatcher._reply_to_id({}) is None


# ---------------------------------------------------------------- quiet hours
@pytest.mark.parametrize("utc,quiet", [
    (IST_2300, True), (IST_1000, False),
    (datetime(2026, 11, 24, 16, 0, tzinfo=timezone.utc), True),    # 21:30 IST, inclusive start
    (datetime(2026, 11, 24, 15, 59, tzinfo=timezone.utc), False),  # 21:29 IST
    (datetime(2026, 11, 24, 4, 0, tzinfo=timezone.utc), False),    # 09:30 IST, exclusive end
    (datetime(2026, 11, 24, 3, 59, tzinfo=timezone.utc), True),    # 09:29 IST
])
def test_quiet_hours_overnight(utc, quiet):
    assert outbox.in_quiet_hours(utc, QH) is quiet


def test_quiet_hours_same_day_window_and_bad_config():
    assert outbox.in_quiet_hours(IST_1000, {"start": "09:00", "end": "11:00"})
    assert not outbox.in_quiet_hours(IST_2300, {"start": "09:00", "end": "11:00"})
    assert not outbox.in_quiet_hours(IST_2300, {"start": "10:00", "end": "10:00"})
    assert not outbox.in_quiet_hours(IST_2300, {})


# ---------------------------------------------------------------- limiter
def test_limiter_global_per_chat_group_and_block():
    c = Clock()
    lim = outbox.Limiter(clock=c)
    for i in range(25):
        assert lim.wait(1000 + i) == 0
        lim.note(1000 + i)
    assert lim.wait(5000) > 0                         # 26th call in the same second
    c.t += 1.0
    assert lim.wait(5000) == 0
    lim.note(5000)
    assert 0 < lim.wait(5000) <= 1.0                  # per chat 1/s
    assert lim.wait(5000, visible=False) == 0         # answerCallbackQuery etc. only count globally
    c.t += 1.0
    g = -100777
    for _ in range(18):
        c.t += 1.0
        assert lim.wait(g) == 0
        lim.note(g)
    c.t += 1.0
    assert lim.wait(g) > 1.0                          # 18/min reached
    c.t += 60
    assert lim.wait(g) == 0
    lim.block(g, 5)
    assert lim.wait(g, visible=False) > 4             # RetryAfter blocks every method for that chat


def test_limiter_uses_db_usage():
    lim = outbox.Limiter(clock=Clock())
    assert lim.wait(-1001, usage=outbox.Usage(18, 5.0)) > 0
    assert lim.wait(-1001, usage=outbox.Usage(3, 0.2)) > 0
    assert lim.wait(-1001, usage=outbox.Usage(3, 2.0)) == 0
    assert lim.wait(42, usage=outbox.Usage(50, 2.0)) == 0      # private chats have no minute cap


# ---------------------------------------------------------------- buttons
@pytest.mark.asyncio
async def test_colored_buttons_fall_back_to_plain():
    bot = FakeBot()
    markup = {"inline_keyboard": [[{"text": "✅", "callback_data": "a1:x:yes", "style": "success"}]]}
    bot.fail_next("sendMessage", BadRequest("sendMessage", "Bad Request: can't parse inline keyboard button", 400))
    res = await outbox.call_with_fallback(bot, "sendMessage", {"chat_id": 1, "text": "x", "reply_markup": markup})
    assert res["message_id"] == 1
    assert "style" not in bot.sent("sendMessage")[-1]["reply_markup"]["inline_keyboard"][0][0]
    bot.fail_next("sendMessage", BadRequest("sendMessage", "Bad Request: chat not found", 400))
    with pytest.raises(BadRequest):
        await outbox.call_with_fallback(bot, "sendMessage", {"chat_id": 1, "text": "x", "reply_markup": markup})


# ---------------------------------------------------------------- ephemeral
@pytest.mark.asyncio
async def test_ephemeral_direct():
    bot = FakeBot()
    r = await ephemeral.send_ephemeral(bot, -100, 55, "secret", thread_id=7)
    assert r.mode == "ephemeral" and r.message_id
    p = bot.sent("sendMessage")[0]
    assert p["chat_id"] == -100 and p["message_thread_id"] == 7
    assert p["ephemeral_message_parameters"] == {"receiver_user_id": 55}


@pytest.mark.asyncio
async def test_ephemeral_falls_back_to_dm_with_pointer():
    bot = FakeBot()
    bot.fail_next("sendMessage", BadRequest("sendMessage", "Bad Request: unknown parameter", 400))
    r = await ephemeral.send_ephemeral(bot, -100, 55, "secret", reply_to_message_id=9)
    assert r.mode == "dm"
    sends = bot.sent("sendMessage")
    assert sends[1]["chat_id"] == 55 and sends[1]["text"] == "secret"
    assert sends[2]["chat_id"] == -100 and sends[2]["text"] == ephemeral.POINTER
    assert sends[2]["reply_parameters"]["message_id"] == 9


@pytest.mark.asyncio
async def test_ephemeral_callback_no_pointer_and_dm_blocked():
    bot = FakeBot()
    r = await ephemeral.send_ephemeral(bot, -100, 55, "x", callback_query_id="cq1", allow_ephemeral=False)
    assert r.mode == "dm" and r.pointer_id is None and len(bot.sent("sendMessage")) == 1
    bot = FakeBot()
    bot.fail_next("sendMessage", BadRequest("sendMessage", "nope", 400))
    bot.fail_next("sendMessage", Forbidden("sendMessage", "Forbidden: bot can't initiate conversation", 403))
    r = await ephemeral.send_ephemeral(bot, -100, 55, "x")
    assert r.mode == "failed" and "Start" in bot.sent("sendMessage")[-1]["text"]


# ---------------------------------------------------------------- webhook gate (no DB reached)
def _app() -> FastAPI:
    app = FastAPI()
    app.include_router(webhook.router, prefix="/webhooks")
    return app


@pytest.mark.asyncio
async def test_webhook_fails_closed_without_secret(monkeypatch):
    monkeypatch.delenv(webhook.SECRET_ENV, raising=False)
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=_app()), base_url="http://t") as c:
        r = await c.post("/webhooks/telegram", json={"update_id": 1}, headers={webhook.SECRET_HEADER: "x"})
    assert r.status_code == 404


@pytest.mark.asyncio
async def test_webhook_rejects_wrong_secret(monkeypatch):
    monkeypatch.setenv(webhook.SECRET_ENV, "s3cret-value")
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=_app()), base_url="http://t") as c:
        assert (await c.post("/webhooks/telegram", json={"update_id": 1})).status_code == 403
        r = await c.post("/webhooks/telegram", json={"update_id": 1}, headers={webhook.SECRET_HEADER: "s3cret-valuX"})
        assert r.status_code == 403
        r = await c.post("/webhooks/telegram", content=b"{not json",
                         headers={webhook.SECRET_HEADER: "s3cret-value", "content-type": "application/json"})
        assert r.status_code == 200 and r.json()["ignored"] == "bad_json"
        r = await c.post("/webhooks/telegram", json={"x": 1}, headers={webhook.SECRET_HEADER: "s3cret-value"})
        assert r.json()["ignored"] == "no_update_id"


def test_secret_ok():
    assert webhook.secret_ok("abc", "abc")
    assert not webhook.secret_ok("abd", "abc")
    assert not webhook.secret_ok(None, "abc")
    assert not webhook.secret_ok("", "")


def test_allowed_updates_contract():
    assert webhook.ALLOWED_UPDATES == ["message", "edited_message", "callback_query", "message_reaction",
                                       "chat_member", "my_chat_member"]


# ---------------------------------------------------------------- copy
def test_topic_welcomes_short_and_english():
    assert [t.name for t in setup.TOPICS] == ["📋 Today", "💰 Payments", "🎨 Design", "🏭 Production", "📦 Dispatch",
                                              "🔁 Pickups & returns", "💸 Refunds & disputes", "🚨 Escalations",
                                              "💬 Team chat"]
    assert len({t.key for t in setup.TOPICS}) == 9
    for t in setup.TOPICS:
        text = setup.welcome_text(t)
        assert len(text.splitlines()) == 3 and len(text) < 400 and not re.search("[\u0900-\u097F]", text)
        assert t.color in (0x6FB9F0, 0xFFD67E, 0xCB86DB, 0x8EEE98, 0xFF93B2, 0xFB6F5F)
    assert "9:45 AM" in setup.welcome_text(setup.BY_KEY["today"]) and "9 PM" in setup.welcome_text(setup.BY_KEY["today"])


def test_setup_report_text():
    r = setup.SetupReport(created=["today"], reused=[k for k in setup.BY_KEY if k != "today"], welcomes_queued=1,
                          missing_rights=["Manage tags"])
    t = setup.report_text(r)
    assert "9/9" in t and "1 new" in t and "Manage tags" in t
    assert "Topics" in setup.report_text(setup.SetupReport(ok=False, error="not_forum"))


def test_onboarding_welcome_and_tags():
    for lang in ("en", "mr", "hi", "xx", None):
        t = onboarding.welcome_text("Sayali <3", lang)
        assert len(t.splitlines()) == 4 and "Sayali &lt;3" in t and "/mytasks" in t and "/help" in t
    assert onboarding.welcome_text("S", "mr") == onboarding.welcome_text("S", "en")   # English only

    class S:
        roles = ["dispatch", "sales"]
    assert onboarding.member_tag(S()) == "Dispatch · Sales"
    S.roles = []
    assert onboarding.member_tag(S()) == "Team"
    assert onboarding.who("sayu", "Sayali") == "@sayu" and onboarding.who(None, "A&B") == "A&amp;B"
    code = onboarding.new_code()
    assert len(code) == 8 and code.isalnum() and code == code.lower()


# ---------------------------------------------------------------- CLI
def _cli():
    path = Path(__file__).resolve().parents[1] / "scripts" / "ops_telegram.py"
    spec = importlib.util.spec_from_file_location("ops_telegram_cli", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_cli_parsing_and_validation(monkeypatch):
    cli = _cli()
    p = cli.build_parser()
    monkeypatch.delenv("TELEGRAM_OPS_BOT_TOKEN", raising=False)
    monkeypatch.delenv("TELEGRAM_OPS_WEBHOOK_SECRET", raising=False)
    a = p.parse_args(["set-webhook", "--url", "https://api-dashboard.carboncraft.in/webhooks/telegram",
                      "--drop-pending"])
    assert a.drop_pending and a.max_connections == 10
    assert "SECRET" in cli.validate(a)
    monkeypatch.setenv("TELEGRAM_OPS_WEBHOOK_SECRET", "x")
    assert "TOKEN" in cli.validate(a)
    monkeypatch.setenv("TELEGRAM_OPS_BOT_TOKEN", "1:x")
    assert cli.validate(a) is None
    assert "https" in cli.validate(p.parse_args(["set-webhook", "--url", "http://x"]))
    a = p.parse_args(["link", "--key", "founder", "--tg", "8372390253", "--username", "harshal_nerpagar"])
    assert (a.key, a.tg, a.username) == ("founder", 8372390253, "harshal_nerpagar") and cli.validate(a) is None
    assert cli.validate(p.parse_args(["set-chat", "--chat-id", "-1004398189595"])) is None
    assert "negative" in cli.validate(p.parse_args(["set-chat", "--chat-id", "123"]))
    for cmd in ("info", "delete-webhook", "commands", "enable", "disable", "seed-staff"):
        assert p.parse_args([cmd]).cmd == cmd
    with pytest.raises(SystemExit):
        p.parse_args(["link", "--key", "x"])
    assert cli.main(["set-chat", "--chat-id", "5"]) == 2
