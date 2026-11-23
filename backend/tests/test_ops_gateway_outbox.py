"""ops_outbox drain against a disposable PostgreSQL DB (scripts/test.sh) with FakeBot: priority, rate limits
(global / per chat / group per minute, DB-backed), RetryAfter, MessageNotModified, edit-target-missing hook,
4xx → dead, quiet hours, ops_tg_messages registration, send_now, stuck rows."""
from datetime import datetime, timedelta, timezone

import pytest
from sqlalchemy import select

from app.models.ops import OpsOutbox, OpsTgMessage
from app.services.ops import engine as ops_engine
from app.services.ops.telegram import outbox
from app.services.ops.telegram.client import BadRequest, Forbidden, RetryAfter, ServerError
from tests.ops_gateway_support import (_ISOLATED, Clock, GwBot, db, enable_hub, rnd_chat, rnd_tg)  # noqa: F401

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason="Disposable PostgreSQL required")]
IST_2300 = datetime(2026, 11, 24, 17, 30, tzinfo=timezone.utc)
IST_1100 = datetime(2026, 11, 24, 5, 30, tzinfo=timezone.utc)


async def q(db, method, chat, payload, **kw):
    rid = await ops_engine.enqueue_outbox(db, method, chat, payload, **kw)
    await db.commit()
    return rid


async def get(db, rid):
    return await db.scalar(select(OpsOutbox).where(OpsOutbox.id == rid).execution_options(populate_existing=True))


def lim():
    return outbox.Limiter(clock=Clock())


async def test_priority_and_per_chat_limit(db):
    bot = GwBot()
    await enable_hub(db, rnd_chat())
    c = rnd_tg()
    low = await q(db, "sendMessage", c, {"text": "low"}, priority=9)
    high = await q(db, "sendMessage", c, {"text": "high"}, priority=1)
    st = await outbox.drain(db, bot=bot, limiter=lim())
    assert st.sent == 1 and st.deferred == 1
    assert bot.sent("sendMessage")[0]["text"] == "high"
    assert (await get(db, high)).status == "sent" and (await get(db, low)).status == "queued"


async def test_global_limit_25_per_second(db):
    bot = GwBot()
    await enable_hub(db, rnd_chat())
    for _ in range(30):
        await q(db, "sendMessage", rnd_tg(), {"text": "hi"})
    st = await outbox.drain(db, bot=bot, limiter=lim(), budget_s=30)
    assert st.sent == 25 and len(bot.sent("sendMessage")) == 25


async def test_group_minute_cap_is_db_backed(db):
    bot = GwBot()
    hub = rnd_chat()
    await enable_hub(db, hub)
    now = datetime.now(timezone.utc)
    for i in range(18):          # sent by "another process" within the last minute
        db.add(OpsOutbox(method="editMessageText", chat_id=hub, payload={}, status="sent",
                         next_attempt_at=now - timedelta(seconds=50 - i)))
    await db.commit()
    rid = await q(db, "sendMessage", hub, {"text": "card"})
    st = await outbox.drain(db, bot=bot, limiter=lim())
    assert st.sent == 0 and (await get(db, rid)).status == "queued" and hub in st.chats_blocked
    st = await outbox.drain(db, bot=bot, limiter=lim(), now=now + timedelta(seconds=61))
    assert st.sent == 1
    # answerCallbackQuery-like invisible methods are not capped per group
    rid2 = await q(db, "setChatMemberTag", hub, {"user_id": 1, "tag": "Sales"})
    st = await outbox.drain(db, bot=bot, limiter=lim(), now=now + timedelta(seconds=62))
    assert (await get(db, rid2)).status == "sent"


async def test_retry_after_reschedules_the_whole_chat(db):
    bot = GwBot()
    hub = rnd_chat()
    await enable_hub(db, hub)
    a = await q(db, "sendMessage", hub, {"text": "a"})
    b = await q(db, "sendMessage", hub, {"text": "b"})
    other = await q(db, "sendMessage", rnd_tg(), {"text": "other chat"})
    bot.fail_next("sendMessage", RetryAfter("sendMessage", "Too Many Requests: retry after 7", 429, {"retry_after": 7}))
    st = await outbox.drain(db, bot=bot, limiter=lim())
    ra, rb, ro = await get(db, a), await get(db, b), await get(db, other)
    assert ra.status == "queued" and ra.last_error == "retry_after 7s"
    assert rb.next_attempt_at >= ra.next_attempt_at - timedelta(seconds=1) and rb.status == "queued"
    assert ro.status == "sent" and st.retried == 1
    assert ra.next_attempt_at > datetime.now(timezone.utc) + timedelta(seconds=5)


async def test_not_modified_is_sent_and_edit_missing_calls_hook(db):
    bot = GwBot()
    hub = rnd_chat()
    await enable_hub(db, hub)
    m = await bot.send_message(hub, "card v1")
    db.add(OpsTgMessage(chat_id=hub, message_id=m["message_id"], kind="order_card", render_hash="h1"))
    await db.commit()
    same = await q(db, "editMessageText", hub, {"message_id": m["message_id"], "text": "card v1"})
    await outbox.drain(db, bot=bot, limiter=lim())
    r = await get(db, same)
    assert r.status == "sent" and r.result == {"not_modified": True}
    seen = []

    async def hook(db_, row):
        seen.append(row.id)
        await ops_engine.enqueue_outbox(db_, "sendMessage", row.chat_id, {"text": "card v2 (re-posted)"},
                                        meta={"kind": "order_card"})
    outbox.on_edit_target_missing(hook)
    outbox.on_edit_target_missing(hook)                       # idempotent
    gone = await q(db, "editMessageText", hub, {"message_id": 99999, "text": "card v2"})
    db.add(OpsTgMessage(chat_id=hub, message_id=99999, kind="order_card"))
    await db.commit()
    await outbox.drain(db, bot=bot, limiter=lim(), now=datetime.now(timezone.utc) + timedelta(seconds=5))
    r = await get(db, gone)
    assert r.status == "failed" and r.last_error.startswith("edit_target_missing") and seen == [gone]
    reg = await db.scalar(select(OpsTgMessage).where(OpsTgMessage.chat_id == hub, OpsTgMessage.message_id == 99999)
                          .execution_options(populate_existing=True))
    assert reg.superseded is False                         # flows owns the bookkeeping of its rows
    assert await db.scalar(select(OpsOutbox.id).where(OpsOutbox.chat_id == hub, OpsOutbox.status == "queued"))
    # editMessageReplyMarkup and "message can't be edited" trigger the hook too
    gone2 = await q(db, "editMessageReplyMarkup", hub, {"message_id": m["message_id"], "reply_markup": {}})
    bot.fail_next("editMessageReplyMarkup", BadRequest("editMessageReplyMarkup",
                                                       "Bad Request: message can't be edited", 400))
    for k in (10, 12):                                         # the re-posted card goes first (lower id)
        await outbox.drain(db, bot=bot, limiter=lim(), now=datetime.now(timezone.utc) + timedelta(seconds=k))
    assert seen == [gone, gone2] and (await get(db, gone2)).status == "failed"


async def test_permanent_errors_go_dead(db):
    bot = GwBot()
    await enable_hub(db, rnd_chat())
    c = rnd_tg()
    rid = await q(db, "sendMessage", c, {"text": "x"})
    for i in range(outbox.PERMANENT_ATTEMPTS):
        bot.fail_next("sendMessage", Forbidden("sendMessage", "Forbidden: bot was blocked by the user", 403))
        await outbox.drain(db, bot=bot, limiter=lim(), now=datetime.now(timezone.utc) + timedelta(hours=i + 1))
    r = await get(db, rid)
    assert r.status == "dead" and r.attempts == outbox.PERMANENT_ATTEMPTS and "blocked" in r.last_error
    be = await q(db, "setChatMemberTag", rnd_chat(), {"user_id": 1, "tag": "X"}, meta={"best_effort": True})
    bot.fail_next("setChatMemberTag", BadRequest("setChatMemberTag", "Bad Request: method not found", 400))
    await outbox.drain(db, bot=bot, limiter=lim())
    assert (await get(db, be)).status == "dead"
    tr = await q(db, "sendMessage", rnd_tg(), {"text": "y"})
    bot.fail_next("sendMessage", ServerError("sendMessage", "Internal Server Error", 500))
    await outbox.drain(db, bot=bot, limiter=lim())
    r = await get(db, tr)
    assert r.status == "queued" and r.attempts == 1 and r.next_attempt_at > datetime.now(timezone.utc)


async def test_quiet_hours(db):
    bot = GwBot()
    hub = rnd_chat()
    await enable_hub(db, hub, topics={"escalations": 66, "production": 44})
    await q(db, "sendMessage", hub, {"text": "night card"}, thread_id=44)
    await outbox.drain(db, bot=bot, limiter=lim(), now=IST_2300 + timedelta(days=3650))
    assert bot.sent("sendMessage")[-1].get("disable_notification") is True
    for kw in ({"thread_id": 66}, {"thread_id": 44, "meta": {"urgent": True}}):
        await q(db, "sendMessage", rnd_chat(), {"text": "rings"}, **kw)
    st = await outbox.drain(db, bot=bot, limiter=lim(), now=IST_2300 + timedelta(days=3650))
    assert st.sent == 2 and all("disable_notification" not in p for p in bot.sent("sendMessage")[-2:])
    await q(db, "sendMessage", rnd_chat(), {"text": "day"})
    await outbox.drain(db, bot=bot, limiter=lim(), now=IST_1100 + timedelta(days=3650))
    assert "disable_notification" not in bot.sent("sendMessage")[-1]
    await q(db, "sendMessage", rnd_tg(), {"text": "dm at night"})
    await outbox.drain(db, bot=bot, limiter=lim(), now=IST_2300 + timedelta(days=3651))
    assert "disable_notification" not in bot.sent("sendMessage")[-1]          # DMs: user's own mute settings


async def test_registers_messages_supersedes_and_pins(db):
    bot = GwBot()
    hub = rnd_chat()
    await enable_hub(db, hub)
    old = await bot.send_message(hub, "old card")
    db.add(OpsTgMessage(chat_id=hub, message_id=old["message_id"], kind="order_card"))
    await db.commit()
    await q(db, "sendMessage", hub, {"text": "new card"}, thread_id=12,
            meta={"kind": "order_card", "stage": "made", "render_hash": "abc", "supersedes": old["message_id"],
                  "pin": True})
    await outbox.drain(db, bot=bot, limiter=lim())
    new_mid = bot.sent("sendMessage")[-1] and max(mid for (c, mid) in bot.messages if c == hub)
    rows = {r.message_id: r for r in (await db.scalars(select(OpsTgMessage).where(OpsTgMessage.chat_id == hub)
                                                       .execution_options(populate_existing=True))).all()}
    assert rows[old["message_id"]].superseded is True
    n = rows[new_mid]
    assert (n.kind, n.stage, n.render_hash, n.thread_id, n.superseded) == ("order_card", "made", "abc", 12, False)
    assert bot.sent("pinChatMessage")[-1] == {"chat_id": hub, "message_id": new_mid, "disable_notification": True}
    await q(db, "editMessageText", hub, {"message_id": new_mid, "text": "new card v2"},
            meta={"kind": "order_card", "render_hash": "def", "stage": "awaiting_balance"})
    await outbox.drain(db, bot=bot, limiter=lim(), now=datetime.now(timezone.utc) + timedelta(seconds=5))
    n = await db.scalar(select(OpsTgMessage).where(OpsTgMessage.chat_id == hub, OpsTgMessage.message_id == new_mid)
                        .execution_options(populate_existing=True))
    assert (n.render_hash, n.stage) == ("def", "awaiting_balance") and n.edited_at is not None


async def test_send_now_and_dedupe_and_rate_limited_path(db):
    bot = GwBot()
    await enable_hub(db, rnd_chat())
    c = rnd_tg()
    lm = lim()
    res = await outbox.send_now(db, "sendMessage", c, {"text": "instant"}, bot=bot, limiter=lm)
    assert res["message_id"] == 1
    assert await outbox.send_now(db, "sendMessage", c, {"text": "too fast"}, bot=bot, limiter=lm) is None
    assert await db.scalar(select(OpsOutbox.status).where(OpsOutbox.chat_id == c, OpsOutbox.status == "queued"))
    d1 = await outbox.send_now(db, "sendMessage", rnd_tg(), {"text": "x"}, bot=bot, limiter=lm, dedupe_key="dk:gw1")
    d2 = await outbox.send_now(db, "sendMessage", rnd_tg(), {"text": "x"}, bot=bot, limiter=lm, dedupe_key="dk:gw1")
    assert d1 is not None and d2 is None


async def test_recover_stuck_and_backlog(db):
    bot = GwBot()
    await enable_hub(db, rnd_chat())
    c = rnd_tg()
    db.add(OpsOutbox(method="sendMessage", chat_id=c, payload={"text": "x"}, status="sending",
                     next_attempt_at=datetime.now(timezone.utc) - timedelta(minutes=5)))
    await db.commit()
    assert await outbox.recover_stuck(db) >= 1
    b = await outbox.backlog(db)
    assert b["queued"] >= 1 and "oldest_queued_s" in b
    st = await outbox.drain(db, bot=bot, limiter=lim(), budget_s=30)
    assert st.sent >= 1


async def test_flows_register_contract_and_inline_photo(db):
    import base64
    from uuid import uuid4
    from app.models.customer import Customer
    from app.models.order import Order
    bot = GwBot()
    hub = rnd_chat()
    await enable_hub(db, hub)
    cust = Customer(id=uuid4(), phone="+9190" + str(rnd_tg())[-8:], name="Test Buyer")
    db.add(cust)
    await db.flush()
    from decimal import Decimal
    from app.models.order import CardType, OrderStatus, PaymentStatus, ServiceType
    order = Order(id=uuid4(), customer_id=cust.id, order_number=f"CC-GW-{rnd_tg() % 100000}", amount=Decimal(4999),
                  advance_paid=Decimal(1000), balance_paid=Decimal(0), status=OrderStatus.CONFIRMED,
                  payment_status=PaymentStatus.ADVANCE_PAID, card_type=CardType.MATTE_BLACK,
                  service_type=ServiceType.DIY)
    db.add(order)
    await db.commit()
    jpg = b"\xff\xd8\xff fake jpeg bytes"
    await q(db, "sendPhoto", hub, {"photo": {"_b64": base64.b64encode(jpg).decode(), "filename": "made.jpg",
                                             "mime": "image/jpeg"}, "caption": "<b>CC</b> made"},
            thread_id=44, meta={"register": {"kind": "order_card", "order_id": str(order.id), "action_id": None,
                                             "stage": "made", "render_hash": "r1"}})
    st = await outbox.drain(db, bot=bot, limiter=lim())
    assert st.sent == 1
    p = bot.sent("sendPhoto")[-1]
    assert p["photo"] == ("made.jpg", jpg, "image/jpeg") and p["message_thread_id"] == 44
    reg = (await db.scalars(select(OpsTgMessage).where(OpsTgMessage.chat_id == hub)
                            .execution_options(populate_existing=True))).all()
    assert len(reg) == 1
    r = reg[0]
    assert (r.kind, r.order_id, r.stage, r.render_hash, r.thread_id, r.superseded) == \
        ("order_card", order.id, "made", "r1", 44, False)
    # an edit of a flows-registered message leaves the registry to flows
    await q(db, "editMessageCaption", hub, {"message_id": r.message_id, "caption": "v2"})
    await outbox.drain(db, bot=bot, limiter=lim(), now=datetime.now(timezone.utc) + timedelta(seconds=5))
    r2 = await db.scalar(select(OpsTgMessage).where(OpsTgMessage.id == r.id).execution_options(populate_existing=True))
    assert r2.edited_at is None


def test_decode_inline_files_is_pure():
    import base64
    out = outbox.decode_inline_files({"photo": {"_b64": base64.b64encode(b"ab").decode(), "filename": "a.png"},
                                      "document": "file-id-123", "caption": "x"})
    assert out == {"photo": ("a.png", b"ab"), "document": "file-id-123", "caption": "x"}
