"""Ops Hub flows: minute jobs (reminders, digests, intake, auto-advance) and bridges (owed items, payment approvals,
shipment AWB sync) against a disposable PostgreSQL. Existing systems' functions are mocked or spied: the bridges must
call them, not re-implement them. No Telegram, WhatsApp or payment calls. Fake data only."""
import random
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import select, update

from app.core.database import Base, async_session_maker, engine
from app.models import Customer
from app.models.ops import OpsOrderEvent, OpsOrderState, OpsOutbox, OpsStaff, OpsTgMessage
from app.models.order import CardType, Order, OrderStatus, PaymentStatus, ServiceType
from app.models.order_attachment import AttachmentType, OrderAttachment
from app.models.payment import Payment, PaymentMethod, PaymentType, TransactionStatus
from app.models.payment_approval import PaymentApproval as PA
from app.services import customer_pilot as pilot
from app.services import customer_pilot_owed as owed
from app.services import customer_pilot_owed_alerts as alerts
from app.services import payment_approval as pa
from app.services.ops import bridges, config as ops_config, digest, engine as ops, intake, reminders, scheduler
from app.services.ops.telegram import callbacks, registry

_ISOLATED = bool(engine.url.database and engine.url.database.endswith("_customer_pilot_test"))
pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason="Disposable PostgreSQL required")]
D = Decimal
CHAT = -1008880001
TOPICS = {"today": 10, "payments": 11, "design": 12, "production": 13, "dispatch": 14, "pickups": 15, "refunds": 16,
          "escalations": 17, "team": 18}
MON_1006_IST = datetime(2026, 11, 23, 4, 36, tzinfo=timezone.utc)   # Monday 23 Nov, 10:06 IST
TEAM = (("founder", "Founder", ["founder"], 9200001, "founder_cc"), ("sayali", "Sayali", ["sales", "dispatch"], 9200002, "sayali_cc"),
        ("hitesh", "Hitesh", ["sales"], 9200003, "hitesh_cc"), ("piyush", "Piyush", ["production"], 9200004, "piyush_cc"),
        ("father", "Kaka", ["payments"], 9200005, "kaka_cc"))


async def hub(db, **flags):
    await ops_config.set(db, "hub", {"enabled": True, "chat_id": CHAT, "topics": TOPICS, "flags": flags,
                                     "cutover_date": "2026-11-20"})


@pytest_asyncio.fixture
async def db():
    assert _ISOLATED
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.execute(update(OpsOutbox).where(OpsOutbox.status == "queued").values(status="dead"))
    ops_config.invalidate()
    ops.clear_effects()
    registry.clear()
    scheduler.clear()
    async with async_session_maker() as session:
        await hub(session)
        ops.load_plugins(force=True)
        for key, name, roles, uid, user in TEAM:
            if await session.scalar(select(OpsStaff).where(OpsStaff.key == key)) is None:
                session.add(OpsStaff(key=key, display_name=name, roles=roles, telegram_user_id=uid,
                                     telegram_username=user, active=True, created_at=datetime(2026, 1, 1, tzinfo=timezone.utc)))
        await session.commit()
        yield session
    ops.clear_effects()
    registry.clear()
    scheduler.clear()
    ops_config.invalidate()


def rnd(n):
    return "".join(random.choice("0123456789") for _ in range(n))


async def mk_order(db, *, paid=True, details=True, status=OrderStatus.CONFIRMED, created=None, balance=D("0")):
    cust = Customer(id=uuid4(), phone="+9190" + rnd(8), name="Test Buyer " + rnd(3))
    db.add(cust)
    await db.flush()
    o = Order(id=uuid4(), customer_id=cust.id, order_number=f"CC-{rnd(4)}-{rnd(4)}", status=status,
              amount=D("3599"), advance_paid=D("2000") if paid else D("0"), balance_paid=balance,
              payment_status=PaymentStatus.ADVANCE_PAID if paid else PaymentStatus.PENDING,
              card_type=CardType.GOLD, service_type=ServiceType.DIY,
              card_details_submitted_at=datetime(2026, 11, 21, tzinfo=timezone.utc) if details else None)
    if created is not None:
        o.created_at = created
    db.add(o)
    await db.commit()
    return o


async def queued(prefix):
    async with async_session_maker() as s:
        return list((await s.scalars(select(OpsOutbox).where(OpsOutbox.dedupe_key.like(prefix + "%"))
                                     .order_by(OpsOutbox.id))).all())


async def get(model, key):
    async with async_session_maker() as s:
        return await s.get(model, key)


async def set_state(order_id, **fields):
    async with async_session_maker() as s:
        st = await s.get(OpsOrderState, order_id)
        for k, v in fields.items():
            setattr(st, k, v)
        await s.commit()


# ---------------------------------------------------------------- scheduler wiring
async def test_jobs_registered_and_dark_when_disabled(db):
    assert {"reminders", "digest", "intake", "bridges"} <= set(scheduler.JOBS)
    await ops_config.set(db, "hub", {"enabled": False, "chat_id": CHAT, "topics": TOPICS})
    before = await db.scalar(select(OpsOutbox.id).order_by(OpsOutbox.id.desc()).limit(1))
    out = await scheduler.run_minute(db, MON_1006_IST)
    assert all(v == "ok" for v in out.values())
    assert await db.scalar(select(OpsOutbox.id).order_by(OpsOutbox.id.desc()).limit(1)) == before
    await hub(db)


# ---------------------------------------------------------------- reminders
async def test_reminders_nudge_once_then_escalate_once(db):
    o = await mk_order(db)
    await ops.adopt(db, o.id, ops.Actor.system())                    # ready_for_production (SLA 24 h)
    t0 = datetime(2026, 11, 24, 8, 30, tzinfo=timezone.utc)          # 14:00 IST
    await set_state(o.id, stage_since=t0 - timedelta(hours=30))
    async with async_session_maker() as s:
        got = await reminders.run(s, t0)
    mine = [k for k in got if str(o.id) in k]
    assert len(mine) == 1 and mine[0].endswith(":nudge")
    row = (await queued(mine[0]))[0]
    assert row.thread_id == TOPICS["production"] and "⏰ <b>" in row.payload["text"] and "@piyush_cc" in row.payload["text"]
    assert "reply_parameters" not in row.payload or row.payload["reply_parameters"]["allow_sending_without_reply"]
    async with async_session_maker() as s:                           # no repeat
        assert not [k for k in await reminders.run(s, t0 + timedelta(minutes=5)) if str(o.id) in k]
    async with async_session_maker() as s:                           # quiet hours: nothing
        assert not [k for k in await reminders.run(s, t0 + timedelta(hours=9)) if str(o.id) in k]
    async with async_session_maker() as s:                           # past 2× SLA → one escalation in 🚨
        got = [k for k in await reminders.run(s, t0 + timedelta(hours=20)) if str(o.id) in k]
    assert len(got) == 1 and got[0].endswith(":esc")
    esc = (await queued(got[0]))[0]
    assert esc.thread_id == TOPICS["escalations"] and esc.payload["text"].startswith("🚨 <b>")
    async with async_session_maker() as s:
        assert not [k for k in await reminders.run(s, t0 + timedelta(hours=21)) if str(o.id) in k]


async def test_snoozed_order_is_not_nudged(db):
    o = await mk_order(db)
    await ops.adopt(db, o.id, ops.Actor.system())
    t0 = datetime(2026, 11, 24, 8, 30, tzinfo=timezone.utc)
    await set_state(o.id, stage_since=t0 - timedelta(hours=30))
    await ops.record(db, o.id, "snooze", ops.Actor.system(), payload={"until": (t0 + timedelta(hours=4)).isoformat()})
    async with async_session_maker() as s:
        assert not [k for k in await reminders.run(s, t0) if str(o.id) in k]
    async with async_session_maker() as s:
        assert [k for k in await reminders.run(s, t0 + timedelta(hours=5)) if str(o.id) in k]


# ---------------------------------------------------------------- digests
async def test_digests_send_once_with_founder_dm(db):
    o = await mk_order(db)
    await ops.adopt(db, o.id, ops.Actor.system())
    async with async_session_maker() as s:
        sent = await digest.run(s, MON_1006_IST)
    assert sent == ["digest:morning:2026-11-23", "digest:weekly:2026-11-23"]
    morning = (await queued("digest:morning:2026-11-23"))[0]
    assert morning.thread_id == TOPICS["today"] and morning.chat_id == CHAT
    assert morning.payload["text"].startswith("☀️ <b>Today, Mon 23 Nov</b>") and o.order_number in morning.payload["text"]
    weekly = await queued("digest:weekly:2026-11-23")
    assert [r.chat_id for r in weekly] == [CHAT, 9200001]             # group + founder DM
    async with async_session_maker() as s:
        assert await digest.run(s, MON_1006_IST + timedelta(minutes=1)) == []
    async with async_session_maker() as s:
        assert await digest.run(s, MON_1006_IST + timedelta(hours=11)) == ["digest:evening:2026-11-23"]
    ev = await queued("digest:evening:2026-11-23")
    assert [r.chat_id for r in ev] == [CHAT, 9200001] and "🌙 <b>Day summary" in ev[0].payload["text"]


# ---------------------------------------------------------------- intake and triage
async def test_intake_adopts_new_paid_orders_since_cutover(db):
    await hub(db, intake=True)
    new_paid = await mk_order(db)
    unpaid = await mk_order(db, paid=False, details=False, status=OrderStatus.PENDING)
    old_paid = await mk_order(db, created=datetime(2026, 11, 10, tzinfo=timezone.utc))
    async with async_session_maker() as s:
        res = await intake.adopt_new(s)
    adopted = {r.order_id for r in res if r.ok}
    assert new_paid.id in adopted and unpaid.id not in adopted and old_paid.id not in adopted
    st = await get(OpsOrderState, new_paid.id)
    assert st.stage == "ready_for_production"
    card = await queued(f"card:{new_paid.id}:v1:post")
    assert card and card[0].thread_id == TOPICS["production"]

    async with async_session_maker() as s:
        cands = await intake.cutover_candidates(s, days=21, now=datetime(2026, 11, 24, tzinfo=timezone.utc))
    mine = {c.order_id: c for c in cands}
    assert old_paid.id in mine and new_paid.id not in mine and unpaid.id not in mine
    assert mine[old_paid.id].inferred_stage == "ready_for_production"
    async with async_session_maker() as s:
        out = await intake.adopt_many(s, [(old_paid.id, "in_production"), (uuid4(), "nope")],
                                      ops.Actor.system(), source="board")
    assert out[0].ok and out[0].to_stage == "in_production" and out[1].code == "wrong_stage"
    await hub(db)


async def test_intake_is_dark_without_flag(db):
    o = await mk_order(db)
    async with async_session_maker() as s:
        assert await intake.adopt_new(s) == []
    assert not await get(OpsOrderState, o.id)


# ---------------------------------------------------------------- (c) shipment AWB sync
async def test_awb_moves_hub_live_orders_to_label_ready_and_leaves_others_legacy(db):
    live = await mk_order(db, balance=D("1599"))
    other = await mk_order(db, balance=D("1599"))
    await ops.adopt(db, live.id, ops.Actor.system(), stage="ready_to_ship")
    shipment = NS(id=uuid4(), awb_code="SR1234567", courier_name="Delhivery", shiprocket_order_id=77,
                  shiprocket_shipment_id=88)
    async with async_session_maker() as s:
        orders = [await s.get(Order, live.id), await s.get(Order, other.id)]
        assert await bridges.on_awb_assigned(s, shipment, orders) == set()      # flag off: legacy for all
        await hub(s, shipment_sync=True)
        handled = await bridges.on_awb_assigned(s, shipment, orders)
        await s.commit()
    assert handled == {live.id}
    async with async_session_maker() as s:
        st = await s.get(OpsOrderState, live.id)
        o = await s.get(Order, live.id)
        assert st.stage == "label_ready" and st.flags["awb"] == "SR1234567" and st.flags["awb_courier"] == "Delhivery"
        assert o.status == OrderStatus.IN_PRODUCTION and o.tracking_number is None and o.shiprocket_shipment_id == 88
        assert (await s.get(Order, other.id)).shiprocket_shipment_id is None   # left to the legacy mirror
    await hub(db)


# ---------------------------------------------------------------- (a) owed items
def ctx_for(session, staff, data, *, message_id=55, thread=18):
    toasts = []

    async def toast(text, *, alert=False):
        toasts.append(text)

    c = registry.UpdateContext(db=session, bot=None, update={}, kind="callback_query", chat_id=CHAT, thread_id=thread,
                               message_id=message_id, staff=staff, callback_id="cb" + rnd(5), callback_data=data)
    c.toast = toast
    return c, toasts


async def test_owed_bridge_posts_once_and_done_uses_existing_close(db, monkeypatch):
    await hub(db, owed_bridge=True)
    t = datetime(2026, 11, 24, 8, 30, tzinfo=timezone.utc)
    task = NS(id=uuid4(), created_at=t - timedelta(minutes=5), owner="hitesh", kind="callback",
              title="Call the customer back", status="open", closed_at=None, closed_by=None, resolution_note=None)

    async def fake_config(db_):
        return {"owed_alerts": {"mode": "live", "hours_ist": [10, 21]}}

    async def fake_items(db_):
        return [(task, uuid4())]

    composed = []

    async def fake_compose(db_, task_, conversation_id, stage):
        composed.append((task_.id, stage))
        return ["Call the customer back", "+919000012345", "CC-2611-0042", "24 Nov, 3:00 PM"]

    monkeypatch.setattr(pilot, "config", fake_config)
    monkeypatch.setattr(owed, "owed_items", fake_items)
    monkeypatch.setattr(alerts, "compose", fake_compose)
    async with async_session_maker() as s:
        assert await bridges.owed_run(s, t) == [f"owed:{task.id}:tg"]
    async with async_session_maker() as s:
        assert await bridges.owed_run(s, t) == []                       # once only
    row = (await queued(f"owed:{task.id}:tg"))[0]
    assert row.thread_id == TOPICS["team"] and "@hitesh_cc" in row.payload["text"]
    assert row.payload["reply_markup"]["inline_keyboard"][0][0]["callback_data"] == f"n1:owd:{task.id}"
    assert composed == [(task.id, "new")]

    # Done: only the routed owner (or Founder); the close goes through alerts.mark_done
    calls = []
    real = alerts.mark_done

    def spy(task_, person, t_, channel="WhatsApp"):
        calls.append((person, channel))
        return real(task_, person, t_, channel=channel)

    monkeypatch.setattr(alerts, "mark_done", spy)

    class TaskDB:  # the PilotTask lookup returns our fake task; everything else is the real session
        def __init__(self, real_s):
            self._s = real_s
            self.first = True

        def __getattr__(self, name):
            return getattr(self._s, name)

        async def scalar(self, stmt, *a, **k):
            if self.first and "customer_pilot_tasks" in str(stmt):
                self.first = False
                return task
            return await self._s.scalar(stmt, *a, **k)

    async with async_session_maker() as s:
        piyush = await s.scalar(select(OpsStaff).where(OpsStaff.key == "piyush"))
        c, toasts = ctx_for(TaskDB(s), piyush, f"n1:owd:{task.id}")
        await registry.callback_handler(c.callback_data)(c, callbacks.decode(c.callback_data))
    assert toasts == ["This one is for Hitesh"] and calls == []
    async with async_session_maker() as s:
        hitesh = await s.scalar(select(OpsStaff).where(OpsStaff.key == "hitesh"))
        c, toasts = ctx_for(TaskDB(s), hitesh, f"n1:owd:{task.id}")
        await registry.callback_handler(c.callback_data)(c, callbacks.decode(c.callback_data))
    assert toasts == ["Done ✅"] and calls == [("hitesh", "Telegram")]
    assert task.status == "resolved" and task.closed_by == "done:hitesh" and "on Telegram by Hitesh" in task.resolution_note
    edit = (await queued(f"owed:{task.id}:tg:closed"))[0]
    assert edit.method == "editMessageText" and edit.payload["message_id"] == 55 and "done by Hitesh" in edit.payload["text"]
    await hub(db)


# ---------------------------------------------------------------- (b) payment approvals
async def mk_approval(db):
    o = await mk_order(db, paid=False, details=False, status=OrderStatus.PENDING)
    payment = Payment(id=uuid4(), order_id=o.id, amount=D("2000"), payment_type=PaymentType.ADVANCE,
                      method=PaymentMethod.UPI, status=TransactionStatus.PENDING, currency="INR")
    db.add(payment)
    await db.flush()
    att = OrderAttachment(id=uuid4(), order_id=o.id, file_type=AttachmentType.IMAGE, file_path="/nonexistent/x.jpg",
                          file_name="payment-screenshot.jpg", file_size=1, mime_type="image/jpeg", storage_provider="local",
                          is_payment_proof=True, source_message_id=None, uploaded_at=datetime(2026, 11, 24, 8, 35, tzinfo=timezone.utc))
    db.add(att)
    await db.flush()
    row = PA(id=uuid4(), order_id=o.id, payment_id=payment.id, attachment_id=att.id, mode="live",
             approver_phone="+919000000000", amount=D("2000"), button_token="tok", status="asked", attempts=1, later_count=0,
             image_sha256=None)
    db.add(row)
    await db.commit()
    return o, row


async def test_payment_bridge_card_and_tap_call_the_whatsapp_functions(db, monkeypatch):
    await hub(db, payment_bridge=True)

    async def fake_config(db_):
        return {"payment_approval": {"mode": "live"}}

    monkeypatch.setattr(pilot, "config", fake_config)
    o, row = await mk_approval(db)
    await ops.adopt(db, o.id, ops.Actor.system())                     # hub-live, awaiting_payment
    async with async_session_maker() as s:
        sent = await bridges.payments_run(s)
    assert f"pay:{row.id}:tg" in sent
    card = (await queued(f"pay:{row.id}:tg"))[0]
    assert card.method == "sendMessage" and card.thread_id == TOPICS["payments"]   # no readable screenshot → text card
    assert "Expected <b>₹2,000</b>" in card.payload["text"] and "see the dashboard" in card.payload["text"]
    assert card.meta["register"]["render_hash"] == f"pay:{row.id}"

    applied = []

    async def fake_apply(db_, row_, act, message, c, mode):     # stands in for the real verify path
        applied.append((row_.id, act, message.id, mode))
        row_.status, row_.decided_at, row_.decision_message_id = "received", ops.utcnow(), message.id
        o_ = await db_.get(Order, row_.order_id)
        o_.advance_paid, o_.payment_status = D("2000"), PaymentStatus.ADVANCE_PAID
        await db_.commit()
        return f"Done. Order {o.order_number}, amount ₹2,000 marked received.", True

    monkeypatch.setattr(pa, "_apply", fake_apply)
    async with async_session_maker() as s:
        hitesh = await s.scalar(select(OpsStaff).where(OpsStaff.key == "hitesh"))
        c, toasts = ctx_for(s, hitesh, f"n1:pay:{row.id}:r", thread=TOPICS["payments"])
        await registry.callback_handler(c.callback_data)(c, callbacks.decode(c.callback_data))
    assert toasts == ["Only Payments can confirm payments"] and applied == []
    async with async_session_maker() as s:
        kaka = await s.scalar(select(OpsStaff).where(OpsStaff.key == "father"))
        c, toasts = ctx_for(s, kaka, f"n1:pay:{row.id}:r", thread=TOPICS["payments"])
        await registry.callback_handler(c.callback_data)(c, callbacks.decode(c.callback_data))
    assert toasts == ["Marked received ✓"]
    assert applied and applied[0][1] == "r" and applied[0][2].startswith(f"tg:{CHAT}:55:") and applied[0][3] == "live"
    edit = (await queued(f"pay:{row.id}:tg:closed"))[0]
    assert edit.method == "editMessageText" and "✅ Received" in edit.payload["text"] and "by Kaka" in edit.payload["text"]
    async with async_session_maker() as s:                          # money confirmed → the hub order moves on
        assert (await s.get(OpsOrderState, o.id)).stage == "awaiting_details"
    async with async_session_maker() as s:                          # second tap: already decided, no second call
        c, toasts = ctx_for(s, kaka, f"n1:pay:{row.id}:r")
        await registry.callback_handler(c.callback_data)(c, callbacks.decode(c.callback_data))
    assert toasts == ["Already decided ✓"] and len(applied) == 1
    await hub(db)


async def test_payment_card_decided_on_whatsapp_collapses(db, monkeypatch):
    await hub(db, payment_bridge=True)
    o, row = await mk_approval(db)
    async with async_session_maker() as s:
        s.add(OpsTgMessage(chat_id=CHAT, message_id=901, thread_id=TOPICS["payments"], kind="action",
                           order_id=o.id, render_hash=f"pay:{row.id}"))
        r = await s.get(PA, row.id)
        r.status, r.decided_at, r.decision_message_id = "not_received", ops.utcnow(), "wamid.fake"
        await s.commit()
    async with async_session_maker() as s:
        assert await bridges.payments_sync(s) >= 1
    edit = (await queued(f"pay:{row.id}:tg:closed"))[0]
    assert edit.payload["message_id"] == 901 and "❌ Not received" in edit.payload["caption"] and "(WhatsApp)" in edit.payload["caption"]
    await hub(db)


async def test_auto_advance_moves_only_proven_steps(db):
    await hub(db, auto_advance=True)
    o = await mk_order(db, details=False, status=OrderStatus.ADVANCE_RECEIVED)
    await ops.adopt(db, o.id, ops.Actor.system(), stage="awaiting_payment")
    async with async_session_maker() as s:
        res = [r for r in await intake.auto_advance(s) if r.order_id == o.id]
    assert [r.transition for r in res] == ["paid"] and res[0].to_stage == "awaiting_details"
    async with async_session_maker() as s:
        assert not [r for r in await intake.auto_advance(s) if r.order_id == o.id]   # details missing: stays
    await hub(db)
