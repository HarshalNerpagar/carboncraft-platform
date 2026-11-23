"""POST /webhooks/telegram against a disposable PostgreSQL DB (scripts/test.sh), FakeBot only: record + dedupe,
disabled no-op, inline dispatch, time budget, media deferral, claim-once, error capture, sweep, minute tick."""
import asyncio
from datetime import datetime, timedelta, timezone

import httpx
import pytest
from fastapi import FastAPI
from sqlalchemy import select, update

from app.core.database import async_session_maker
from app.models.ops import OpsTgMessage, OpsTgUpdate
from app.services.ops import actions, config as ops_config
from app.services.ops.telegram import dispatcher, outbox, registry, webhook
from tests.ops_gateway_support import (_ISOLATED, GwBot, chat, db, enable_hub, mk_staff, msg_update,  # noqa: F401
                                       rnd_chat, rnd_tg, user)

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason="Disposable PostgreSQL required")]
SECRET = "test-secret-not-real"


@pytest.fixture
def client(monkeypatch):
    monkeypatch.setenv(webhook.SECRET_ENV, SECRET)
    app = FastAPI()
    app.include_router(webhook.router, prefix="/webhooks")
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://t")


async def post(client, update):
    return await client.post("/webhooks/telegram", json=update, headers={webhook.SECRET_HEADER: SECRET})


async def row(update_id):
    async with async_session_maker() as s:
        return await s.get(OpsTgUpdate, update_id)


async def test_records_dispatches_and_dedupes(db, client):
    bot = GwBot()
    outbox.set_bot(bot)
    hub = rnd_chat()
    await enable_hub(db, hub)
    s = await mk_staff(db, "sales", tg=rnd_tg())
    hits = []

    async def ping(ctx):
        hits.append(ctx.extra["update_id"])
        await ctx.reply("pong 🏓")
    registry.on_command("pingx", scopes=("group",), description="p")(ping)
    up = msg_update(chat(hub), user(s.telegram_user_id), "/pingx")
    r = await post(client, up)
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert hits == [up["update_id"]]
    rec = await row(up["update_id"])
    assert rec.kind == "message" and rec.from_user_id == s.telegram_user_id and rec.chat_id == hub
    assert rec.processed_at is not None and rec.error is None and rec.payload["message"]["text"] == "/pingx"
    r = await post(client, up)                                  # Telegram redelivery
    assert r.json() == {"ok": True, "duplicate": True} and hits == [up["update_id"]]
    assert [p["text"] for p in bot.sent("sendMessage")] == ["pong 🏓"]


async def test_disabled_records_only(db, client):
    bot = GwBot()
    outbox.set_bot(bot)
    await ops_config.set(db, "hub", {"enabled": False})
    ops_config.invalidate()
    up = msg_update(chat(5, "private"), user(5), "/help")
    r = await post(client, up)
    assert r.json() == {"ok": True, "disabled": True}
    rec = await row(up["update_id"])
    assert rec.error == "hub_disabled" and rec.processed_at is not None
    assert bot.calls == []
    assert await webhook.sweep_unprocessed(db) == 0              # never replayed later


async def test_handler_error_is_recorded_and_still_200(db, client):
    bot = GwBot()
    outbox.set_bot(bot)
    hub = rnd_chat()
    await enable_hub(db, hub)
    s = await mk_staff(db, "sales", tg=rnd_tg())

    async def boom(ctx, cb):
        raise RuntimeError("kaboom bot123456:ABCDEFGHIJKLMNOPQRSTUVWXYZabcdef12345")
    registry.on_callback("t1")(boom)
    up = {"update_id": 991_000_000 + rnd_tg() % 1_000_000, "callback_query": {
        "id": "c1", "from": user(s.telegram_user_id), "data": "t1:CC-1:made:2",
        "message": {"message_id": 3, "chat": chat(hub), "date": 1}}}
    r = await post(client, up)
    assert r.status_code == 200
    rec = await row(up["update_id"])
    assert rec.error.startswith("RuntimeError: kaboom") and "ABCDEFGHIJ" not in rec.error   # token redacted
    assert bot.sent("answerCallbackQuery")[-1]["text"] == dispatcher.ERROR_TOAST


async def test_slow_handler_returns_within_budget(db, client, monkeypatch):
    bot = GwBot()
    outbox.set_bot(bot)
    hub = rnd_chat()
    await enable_hub(db, hub)
    s = await mk_staff(db, "sales", tg=rnd_tg())
    monkeypatch.setattr(webhook, "INLINE_BUDGET_S", 0.1)
    finished = asyncio.Event()

    async def slow(ctx):
        await asyncio.sleep(0.4)
        finished.set()
        return True
    registry.on_message(priority=1, name="slow")(slow)
    up = msg_update(chat(hub), user(s.telegram_user_id), "long question")
    r = await post(client, up)
    assert r.json() == {"ok": True, "slow": True}
    await asyncio.wait_for(finished.wait(), 3)                  # not cancelled: it finishes in the background
    await asyncio.sleep(0.05)


async def test_media_is_deferred_to_worker(db, client):
    bot = GwBot()
    outbox.set_bot(bot)
    hub = rnd_chat()
    await enable_hub(db, hub)
    s = await mk_staff(db, "production", tg=rnd_tg())
    queued = []

    async def fake_enqueue(*a, **k):
        queued.append((a, k))
    dispatcher.ENQUEUE = fake_enqueue
    seen = []

    async def photo(ctx):
        seen.append(ctx.extra["deferred"])
        return True
    registry.on_message(priority=1, name="photo")(photo)
    up = msg_update(chat(hub), user(s.telegram_user_id), extra={"photo": [{"file_id": "p1"}], "caption": "98 made"})
    assert (await post(client, up)).json() == {"ok": True, "deferred": True}
    assert queued == [(("ops_process_update_task", up["update_id"]), {})] and seen == []
    await webhook.ops_process_update_task({}, up["update_id"])     # what the worker runs
    assert seen == [True]
    await webhook.ops_process_update_task({}, up["update_id"])     # claimed once: second run is a no-op
    assert seen == [True]
    await webhook.ops_process_update_task({}, up["update_id"], redispatch=True)
    assert seen == [True, True]


async def test_sweep_picks_up_unclaimed_rows(db):
    bot = GwBot()
    outbox.set_bot(bot)
    hub = rnd_chat()
    await enable_hub(db, hub)
    s = await mk_staff(db, "sales", tg=rnd_tg())
    seen = []

    async def h(ctx):
        seen.append(ctx.text)
        return True
    registry.on_message(priority=1, name="h")(h)
    now = datetime.now(timezone.utc)
    old = msg_update(chat(hub), user(s.telegram_user_id), "lost one")
    stale = msg_update(chat(hub), user(s.telegram_user_id), "too old")
    fresh = msg_update(chat(hub), user(s.telegram_user_id), "in flight")
    for u, age in ((old, 60), (stale, 7200), (fresh, 2)):
        db.add(OpsTgUpdate(update_id=u["update_id"], kind="message", received_at=now - timedelta(seconds=age),
                           payload=dispatcher.trim_update(u)))
    await db.commit()
    assert await webhook.sweep_unprocessed(db, now=now) == 1
    assert seen == ["lost one"]


async def test_minute_tick_expires_proposals_and_noops_when_disabled(db):
    bot = GwBot()
    outbox.set_bot(bot)
    hub = rnd_chat()
    await enable_hub(db, hub)
    act = await actions.create(db, "gw_tick", allowed_roles=("founder",), ttl=timedelta(seconds=-1))
    msg = await bot.send_message(hub, "Approve?", reply_markup={"inline_keyboard": [[{"text": "✅",
                                                                                       "callback_data": "x"}]]})
    db.add(OpsTgMessage(chat_id=hub, message_id=msg["message_id"], kind="action", action_id=act.id))
    await db.commit()
    await webhook.ops_minute_tick_task({})
    async with async_session_maker() as s2:
        assert (await s2.get(type(act), act.id)).status == "expired"
    from tests.ops_gateway_support import drain_all
    await drain_all(db, bot)
    kb = bot.messages[(hub, msg["message_id"])]["reply_markup"]["inline_keyboard"]
    assert kb == [[{"text": "⌛ Expired", "callback_data": "n1:expired:"}]]
    reg = await db.scalar(select(OpsTgMessage).where(OpsTgMessage.chat_id == hub)
                          .execution_options(populate_existing=True))
    assert reg.superseded is True
    # disabled → nothing at all
    await ops_config.set(db, "hub", {"enabled": False})
    ops_config.invalidate()
    act2 = await actions.create(db, "gw_tick", allowed_roles=("founder",), ttl=timedelta(seconds=-1))
    await webhook.ops_minute_tick_task({})
    async with async_session_maker() as s2:
        assert (await s2.get(type(act2), act2.id)).status == "pending"
    await db.execute(update(type(act2)).where(type(act2).id == act2.id).values(status="expired"))
    await db.commit()


async def test_minute_tick_runs_scheduler_jobs(db):
    from app.services.ops import scheduler
    outbox.set_bot(GwBot())
    await enable_hub(db, rnd_chat())
    ran = []

    @scheduler.every_minute("gw_probe")
    async def _probe(db_, now):
        ran.append(now)
    try:
        await webhook.ops_minute_tick_task({})
    finally:
        scheduler.JOBS.pop("gw_probe", None)
    assert len(ran) == 1
