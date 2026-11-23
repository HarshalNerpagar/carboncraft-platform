"""Ops Hub flows: one order's whole journey through Telegram, against a disposable PostgreSQL and FakeBot.

adopt → paid (forbidden first, then undo, then again) → details → start → made → (stale tap) → balance paid
(auto-advance) → book (force-reply AWB) → packed → shipped → Undo stripped by the minute reconcile.
Each step asserts exactly the Telegram calls the outbox would make: cards moved between topics, the old card collapsed,
the one person @mentioned, toasts. A tiny in-test drainer plays the gateway's outbox (contract in
docs/ops-hub/flows.md: meta.register → ops_tg_messages). Fake data only.
"""
import random
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import select, update

from app.core.database import Base, async_session_maker, engine
from app.models import Customer
from app.models.ops import OpsOrderState, OpsOutbox, OpsStaff, OpsTgMessage
from app.models.order import CardType, Order, OrderStatus, PaymentStatus, ServiceType
from app.services.ops import config as ops_config, engine as ops, flows, intake
from app.services.ops.telegram import callbacks, registry
from app.services.ops.telegram.client import BadRequest
from app.services.ops.telegram.fake import FakeBot

_ISOLATED = bool(engine.url.database and engine.url.database.endswith("_customer_pilot_test"))
pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason="Disposable PostgreSQL required")]
D = Decimal
CHAT = -1009990001
TOPICS = {"today": 10, "payments": 11, "design": 12, "production": 13, "dispatch": 14, "pickups": 15, "refunds": 16,
          "escalations": 17, "team": 18}
TEAM = (("founder", "Founder", ["founder"], 9100001, "founder_cc"), ("sayali", "Sayali", ["sales", "dispatch"], 9100002, "sayali_cc"),
        ("hitesh", "Hitesh", ["sales"], 9100003, "hitesh_cc"), ("piyush", "Piyush", ["production"], 9100004, "piyush_cc"),
        ("father", "Kaka", ["payments"], 9100005, "kaka_cc"))


@pytest_asyncio.fixture
async def db():
    global CHAT
    assert _ISOLATED
    CHAT = -1009000000000 - random.randint(1, 10**8)  # a fresh group per test: message ids restart with each FakeBot
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.execute(update(OpsOutbox).where(OpsOutbox.status == "queued").values(status="dead"))
    ops_config.invalidate()
    ops.clear_effects()
    registry.clear()
    async with async_session_maker() as session:
        await ops_config.set(session, "hub", {"enabled": True, "chat_id": CHAT, "topics": TOPICS,
                                              "flags": {"auto_advance": True}})
        ops.load_plugins(force=True)
        yield session
    ops.clear_effects()
    registry.clear()
    ops_config.invalidate()


async def team(db):
    out = {}
    for key, name, roles, uid, user in TEAM:
        s = await db.scalar(select(OpsStaff).where(OpsStaff.key == key))
        if s is None:
            s = OpsStaff(key=key, display_name=name, roles=roles, telegram_user_id=uid, telegram_username=user, active=True)
            db.add(s)
            await db.commit()
        out[key] = s
    return out


def rnd(n):
    return "".join(random.choice("0123456789") for _ in range(n))


async def mk_order(db):
    cust = Customer(id=uuid4(), phone="+9190" + rnd(8), name="Test Buyer")
    db.add(cust)
    await db.flush()
    o = Order(id=uuid4(), customer_id=cust.id, order_number=f"CC-{rnd(4)}-{rnd(4)}", status=OrderStatus.PENDING,
              amount=D("3599"), advance_paid=D("0"), balance_paid=D("0"), payment_status=PaymentStatus.PENDING,
              card_type=CardType.MATTE_BLACK, service_type=ServiceType.DIY, card_design="Lion King",
              shipping_city="Nashik", shipping_pincode="422001")
    db.add(o)
    await db.commit()
    return o


async def set_order(order_id, **fields):
    async with async_session_maker() as s:
        o = await s.get(Order, order_id)
        for k, v in fields.items():
            setattr(o, k, v)
        await s.commit()


async def drain(bot):
    """The gateway's outbox, minimally: send queued rows in priority order, register meta.register messages."""
    before = len(bot.calls)
    async with async_session_maker() as s:
        rows = (await s.scalars(select(OpsOutbox).where(OpsOutbox.status == "queued")
                                .order_by(OpsOutbox.priority, OpsOutbox.id))).all()
        for r in rows:
            p = dict(r.payload)
            if r.thread_id is not None and r.method in ("sendMessage", "sendPhoto"):
                p["message_thread_id"] = r.thread_id
            try:
                res = await bot.call(r.method, **p)
            except BadRequest as e:
                r.status, r.last_error = "failed", str(e)
                continue
            r.status = "sent"
            reg = (r.meta or {}).get("register")
            if reg and isinstance(res, dict):
                s.add(OpsTgMessage(chat_id=r.chat_id, message_id=res["message_id"], thread_id=r.thread_id,
                                   kind=reg["kind"], order_id=reg.get("order_id"), stage=reg.get("stage"),
                                   render_hash=reg.get("render_hash"), created_at=ops.utcnow()))
        await s.commit()
    return bot.calls[before:]


def shape(calls):
    return [(m, p.get("message_thread_id"), p.get("message_id")) for m, p in calls]


async def tap(bot, staff, data, *, message_id=None, thread=None):
    toasts, replies = [], []
    async with async_session_maker() as s:
        st = await s.get(OpsStaff, staff.id)

        async def toast(text, *, alert=False):
            toasts.append(text)

        async def reply(text, **kw):
            replies.append((text, kw))
            return 4242

        ctx = registry.UpdateContext(db=s, bot=bot, update={}, kind="callback_query", chat_id=CHAT,
                                     chat_type="supergroup", thread_id=thread, message_id=message_id,
                                     user=registry.TgUser(id=st.telegram_user_id, username=st.telegram_username),
                                     staff=st, callback_id="cb" + rnd(6), callback_data=data, is_hub_group=True)
        ctx.toast, ctx.reply = toast, reply
        await registry.callback_handler(data)(ctx, callbacks.decode(data))
    return toasts, replies


async def say(bot, staff, text, *, reply_to, thread):
    async with async_session_maker() as s:
        st = await s.get(OpsStaff, staff.id)
        msg = await bot.send_message(CHAT, text, message_thread_id=thread)  # the person's message (fake)
        ctx = registry.UpdateContext(db=s, bot=bot, update={}, kind="message", chat_id=CHAT, chat_type="supergroup",
                                     thread_id=thread, message_id=msg["message_id"],
                                     user=registry.TgUser(id=st.telegram_user_id, username=st.telegram_username),
                                     staff=st, text=text, reply_to_message_id=reply_to, is_hub_group=True)
        replies = []

        async def reply(t, **kw):
            replies.append(t)

        ctx.reply = reply
        for spec in registry.message_handlers("group"):
            if await spec.fn(ctx):
                return True, replies
    return False, replies


async def state_of(order_id):
    async with async_session_maker() as s:
        return await s.get(OpsOrderState, order_id)


async def live_card(order_id):
    async with async_session_maker() as s:
        return await s.scalar(select(OpsTgMessage).where(OpsTgMessage.order_id == order_id, OpsTgMessage.kind == "order_card",
                                                         OpsTgMessage.superseded.is_(False)))


def buttons(params):
    return [b["callback_data"] for row in (params.get("reply_markup") or {}).get("inline_keyboard", []) for b in row]


def words(t):
    return len(t.replace("✓", "").split())


async def test_full_journey_through_telegram(db):
    bot = FakeBot()
    t = await team(db)
    order = await mk_order(db)
    code, oid = order.order_number, order.id

    # 1. adopt (intake / triage) → first card in 💰 Payments, @Kaka (payments) pinged
    res = await ops.adopt(db, oid, ops.Actor.system())
    assert res.ok and res.to_stage == "awaiting_payment"
    calls = await drain(bot)
    assert shape(calls) == [("sendMessage", TOPICS["payments"], None)]
    text = calls[0][1]["text"]
    assert text.startswith(f"<b>{code}</b> · 💳 PAYMENT · new") and text.endswith("👉 @kaka_cc")
    assert "Not paid yet" in text and calls[0][1]["parse_mode"] == "HTML"
    pay_card = (await live_card(oid)).message_id

    # 2. wrong role: Piyush cannot confirm money; nothing changes, nothing is sent
    toasts, _ = await tap(bot, t["piyush"], f"t1:{code}:paid:1")
    assert toasts == ["Only Payments can confirm this"]
    assert await drain(bot) == [] and (await state_of(oid)).version == 1

    # 3. the money is in (verified elsewhere); Kaka taps → card moves to 🎨 Design topic (details), old one collapses
    await set_order(oid, advance_paid=D("2000"), payment_status=PaymentStatus.ADVANCE_PAID, status=OrderStatus.ADVANCE_RECEIVED)
    toasts, _ = await tap(bot, t["father"], f"t1:{code}:paid:1")
    assert toasts == ["Payment confirmed ✓"]
    calls = await drain(bot)
    assert shape(calls) == [("sendMessage", TOPICS["design"], None), ("editMessageText", None, pay_card)]
    new = calls[0][1]
    assert "📝 DETAILS" in new["text"].splitlines()[0] and new["text"].endswith("👉 @hitesh_cc")  # the sales specialist
    undo_cb = next(b for b in buttons(new) if b.startswith("n1:undo:"))
    collapsed = calls[1][1]
    assert collapsed["text"].startswith(f"<b>{code}</b> → moved to 📝 Details · <i>by Kaka ")
    assert collapsed["reply_markup"] == {"inline_keyboard": []}

    # 4. Undo within the window: the new card disappears, the payment card comes back with its buttons
    toasts, _ = await tap(bot, t["father"], undo_cb)
    assert toasts == ["Undone ↩️"]
    calls = await drain(bot)
    details_msg = (await state_of(oid))
    assert details_msg.stage == "awaiting_payment" and details_msg.version == 3
    assert [c[0] for c in calls] == ["deleteMessage", "editMessageText"]
    assert calls[1][1]["message_id"] == pay_card and "💳 PAYMENT" in calls[1][1]["text"]
    assert any(b.startswith(f"t1:{code}:") for b in buttons(calls[1][1]))

    # 5. confirm again (current version), then a double tap on the old card is stale: no change, no message
    toasts, _ = await tap(bot, t["father"], f"t1:{code}:paid:3")
    assert toasts == ["Payment confirmed ✓"]
    calls = await drain(bot)
    assert shape(calls) == [("sendMessage", TOPICS["design"], None), ("editMessageText", None, pay_card)]
    toasts, _ = await tap(bot, t["father"], f"t1:{code}:paid:3")
    assert toasts == ["Card was updated, check again"]
    assert await drain(bot) == []

    # 6. details submitted → Sayali (sales) taps → 🏭 Production, @Piyush only
    await set_order(oid, card_details_submitted_at=ops.utcnow())
    details_card = (await live_card(oid)).message_id
    toasts, _ = await tap(bot, t["sayali"], f"t1:{code}:details:4")
    assert toasts == ["Details marked in ✓"]
    calls = await drain(bot)
    assert shape(calls) == [("sendMessage", TOPICS["production"], None), ("editMessageText", None, details_card)]
    assert "🧾 QUEUED" in calls[0][1]["text"] and calls[0][1]["text"].endswith("👉 @piyush_cc")
    prod_card = (await live_card(oid)).message_id

    # 7. start: same topic → the card is edited in place, no new message
    toasts, _ = await tap(bot, t["piyush"], f"t1:{code}:start:5")
    assert toasts == ["Started ✓"]
    calls = await drain(bot)
    assert shape(calls) == [("editMessageText", None, prod_card)]
    assert "🏭 MAKING" in calls[0][1]["text"] and f"t1:{code}:made:6" in buttons(calls[0][1])

    # 8. made → balance due → 💰 Payments, @Kaka; orders.status stays in_production
    toasts, _ = await tap(bot, t["piyush"], f"t1:{code}:made:6")
    assert toasts == ["Marked made ✓"]
    calls = await drain(bot)
    assert shape(calls) == [("sendMessage", TOPICS["payments"], None), ("editMessageText", None, prod_card)]
    assert "💰 BALANCE DUE" in calls[0][1]["text"] and calls[0][1]["text"].endswith("👉 @kaka_cc")
    assert "moved to 💰 Balance Due · <i>by Piyush" in calls[1][1]["text"]
    async with async_session_maker() as s:
        assert (await s.get(Order, oid)).status == OrderStatus.IN_PRODUCTION

    # 9. stale double tap on "Made"
    toasts, _ = await tap(bot, t["piyush"], f"t1:{code}:made:6")
    assert toasts == ["Card was updated, check again"]
    assert await drain(bot) == []

    # 10. balance arrives → the minute auto-advance (system) moves it → 📦 Dispatch, @Sayali (the dispatch person)
    bal_card = (await live_card(oid)).message_id
    await set_order(oid, balance_paid=D("1599"), payment_status=PaymentStatus.FULLY_PAID)
    async with async_session_maker() as s:
        moved = await intake.auto_advance(s)
    assert [r.transition for r in moved] == ["bal_paid"] and moved[0].ok
    calls = await drain(bot)
    assert shape(calls) == [("sendMessage", TOPICS["dispatch"], None), ("editMessageText", None, bal_card)]
    assert "📦 READY TO SHIP" in calls[0][1]["text"] and calls[0][1]["text"].endswith("👉 @sayali_cc")
    assert not any(b.startswith("n1:undo") for b in buttons(calls[0][1]))  # system moves have no undo
    assert "by System" in calls[1][1]["text"]
    ship_card = (await live_card(oid)).message_id

    # 11. Book shipment needs an AWB: one force-reply prompt; the reply books it (card edited in place), prompt removed
    toasts, _ = await tap(bot, t["sayali"], f"t1:{code}:book:8", thread=TOPICS["dispatch"])
    assert toasts == ["Reply with AWB number ✍️"]
    prompt = bot.calls[-1]
    assert prompt[0] == "sendMessage" and prompt[1]["reply_markup"]["force_reply"] is True
    assert "@sayali_cc" in prompt[1]["text"] and prompt[1]["message_thread_id"] == TOPICS["dispatch"]
    prompt_id = bot.messages[(CHAT, max(k[1] for k in bot.messages if k[0] == CHAT))]["message_id"]
    ok, replies = await say(bot, t["hitesh"], "AWB 999", reply_to=prompt_id, thread=TOPICS["dispatch"])
    assert not ok  # someone else's reply is not an answer
    ok, replies = await say(bot, t["sayali"], "abc", reply_to=prompt_id, thread=TOPICS["dispatch"])
    assert ok and replies and "AWB" in replies[0]
    ok, replies = await say(bot, t["sayali"], "awb 7788 9900 11", reply_to=prompt_id, thread=TOPICS["dispatch"])
    assert ok and replies == []
    assert bot.calls[-1][0] == "setMessageReaction"
    calls = await drain(bot)
    assert [c[0] for c in calls] == ["deleteMessage", "editMessageText"]
    assert calls[0][1]["message_id"] == prompt_id and calls[1][1]["message_id"] == ship_card
    assert "🏷️ LABEL READY" in calls[1][1]["text"] and "AWB 7788990011" in calls[1][1]["text"]
    st = await state_of(oid)
    assert st.stage == "label_ready" and st.flags["awb"] == "7788990011"

    # 12. packed and shipped: same topic, edited in place; shipped writes tracking onto the order
    toasts, _ = await tap(bot, t["sayali"], f"t1:{code}:packed:9")
    assert toasts == ["Marked packed ✓"]
    calls = await drain(bot)
    assert shape(calls) == [("editMessageText", None, ship_card)] and "🎁 PACKED" in calls[0][1]["text"]
    toasts, _ = await tap(bot, t["sayali"], f"t1:{code}:shipped:10")
    assert toasts == ["Marked shipped ✓"]
    calls = await drain(bot)
    assert shape(calls) == [("editMessageText", None, ship_card)] and "🚚 SHIPPED" in calls[0][1]["text"]
    assert any(b.startswith("n1:undo") for b in buttons(calls[0][1]))
    async with async_session_maker() as s:
        o = await s.get(Order, oid)
        assert o.status == OrderStatus.SHIPPED and o.tracking_number == "7788990011"

    # 13. a minute later the reconcile strips the expired Undo (one edit), and is idempotent
    async with async_session_maker() as s:
        assert await flows.reconcile(s, now=ops.utcnow() + timedelta(minutes=2)) == 1
    calls = await drain(bot)
    assert shape(calls) == [("editMessageText", None, ship_card)]
    assert not any(b.startswith("n1:undo") for b in buttons(calls[0][1]))
    async with async_session_maker() as s:
        await flows.reconcile(s, now=ops.utcnow() + timedelta(minutes=3))
    assert await drain(bot) == []

    # toasts stay short
    for txt in ("Payment confirmed ✓", "Marked made ✓", "Reply with AWB number ✍️", "Card was updated, check again"):
        assert words(txt) <= 6


async def test_details_timeline_card_details_assign_snooze(db, monkeypatch):
    bot = FakeBot()
    t = await team(db)
    order = await mk_order(db)
    await set_order(order.id, advance_paid=D("2000"), payment_status=PaymentStatus.ADVANCE_PAID,
                    card_details_submitted_at=ops.utcnow(), status=OrderStatus.CONFIRMED)
    async with async_session_maker() as s:
        await ops.adopt(s, order.id, ops.Actor.system())
    await drain(bot)
    code = order.order_number

    toasts, replies = await tap(bot, t["hitesh"], f"n1:det:{code}")
    text, kw = replies[0]
    assert kw["ephemeral"] is True and "🧾 QUEUED" in text
    flat = [b["callback_data"] for row in kw["buttons"] for b in row]
    assert f"n1:tl:{code}" in flat and f"n1:card:{code}" in flat

    toasts, replies = await tap(bot, t["hitesh"], f"n1:tl:{code}")
    assert "timeline" in replies[0][0] and "added at 🧾 Queued" in replies[0][0]

    # card details: production (Piyush) only; ephemeral; decrypt path reused; a view event is logged
    toasts, replies = await tap(bot, t["hitesh"], f"n1:card:{code}")
    assert toasts == ["Only Production can see card details"] and replies == []
    monkeypatch.setattr("app.core.crypto.decrypt_field", lambda v: "4111111111111111" if v else None)
    await set_order(order.id, card_number_enc="enc-fake", name_on_card="TEST BUYER")
    toasts, replies = await tap(bot, t["piyush"], f"n1:card:{code}")
    assert toasts == ["Sent only to you 🔒"] and replies[0][1]["ephemeral"] is True
    assert "4111111111111111" in replies[0][0] and "TEST BUYER" in replies[0][0]
    async with async_session_maker() as s:
        from app.models.ops import OpsOrderEvent
        ev = await s.scalar(select(OpsOrderEvent).where(OpsOrderEvent.order_id == order.id,
                                                        OpsOrderEvent.kind == "card_details_viewed"))
        assert ev is not None and "4111" not in str(ev.payload)

    # assign (founder only) → card shows the assignee and pings them
    toasts, _ = await tap(bot, t["sayali"], f"n1:asg:{code}")
    assert toasts and toasts[0].startswith("Only Founder")
    toasts, replies = await tap(bot, t["founder"], f"n1:asg:{code}")
    assert "Who does" in replies[0][0]
    toasts, _ = await tap(bot, t["founder"], f"n1:asg:{code}:piyush")
    assert toasts == ["Assigned to Piyush ✓"]
    calls = await drain(bot)
    assert [c[0] for c in calls] == ["editMessageText"] and "👷 Assigned: Piyush" in calls[0][1]["text"]

    toasts, _ = await tap(bot, t["sayali"], f"n1:snz:{code}")
    assert toasts[0].startswith("Reminders paused till")

    # the 📷 button explains, the ⚠️ Problem button asks for a reason (production role)
    toasts, _ = await tap(bot, t["piyush"], f"n1:photo:{code}")
    assert "photo" in toasts[0]


async def test_cards_off_when_hub_disabled(db):
    bot = FakeBot()
    await ops_config.set(db, "hub", {"enabled": False, "chat_id": CHAT, "topics": TOPICS})
    order = await mk_order(db)
    async with async_session_maker() as s:
        res = await ops.adopt(s, order.id, ops.Actor.system())
    assert res.ok
    assert await drain(bot) == []


async def test_edit_target_missing_reposts(db):
    bot = FakeBot()
    await team(db)
    order = await mk_order(db)
    async with async_session_maker() as s:
        await ops.adopt(s, order.id, ops.Actor.system())
    await drain(bot)
    card = await live_card(order.id)
    async with async_session_maker() as s:
        row = OpsOutbox(method="editMessageText", chat_id=CHAT, payload={}, order_id=order.id,
                        meta={"kind": "order_card", "tg_message_row": card.id})
        await flows.on_edit_target_missing(s, row)
    calls = await drain(bot)
    assert shape(calls) == [("sendMessage", TOPICS["payments"], None)]
    assert (await live_card(order.id)).message_id != card.message_id
