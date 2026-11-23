"""Telegram as an extra channel for systems that already exist (plugin). Nothing here re-implements their rules.

(a) Owed items (customer_pilot_tasks), flag `owed_bridge`: each open owed item created after the owed-alert floor is
    posted once into the topic that fits its kind, @mentioning the person customer_pilot_owed_alerts.route() picks,
    with [Done ✅]. The tap closes it through customer_pilot_owed_alerts.mark_done() (the same close the WhatsApp
    Done tap uses). Dual-run: the WhatsApp alerts keep running; a task closed anywhere collapses its Telegram card.
(b) Payment approvals (payment_approvals rows planned by payment_approval.py), flag `payment_bridge`: one card in
    💰 Payments with the customer's screenshot, the expected amount and [✅ Received][❌ Not received][⏰ Later].
    A tap by a Payments-role person (Kaka = Father = Jitendra, or Founder) calls payment_approval._apply(), the same
    function the WhatsApp interactive handler calls (verify_payment as the configured approver agent, audit rows,
    dispute task). A row decided on WhatsApp collapses its Telegram card.
(c) Shipments, flag `shipment_sync`: shipment_service calls on_awb_assigned() when an AWB is assigned. Hub-live
    orders move to label_ready through engine.apply('book', system); their orders.status / tracking stay untouched
    until the 'shipped' tap (handover). Other orders keep the legacy _mirror_shipped behaviour.
(d) Sentinels → 🚨: ops/sentinels/sentinels.py reads SENTINELS_TELEGRAM_THREAD_ID (docs/ops-hub/flows.md).
"""
from __future__ import annotations

import base64
from datetime import datetime, timezone
from types import SimpleNamespace
from typing import Any, Mapping, Optional, Sequence
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ops import OpsOutbox, OpsStaff, OpsTgMessage
from app.services.ops import config, engine, flows, queries
from app.services.ops import staff as staff_mod
from app.services.ops.cards import Button, money
from app.services.ops.telegram import callbacks, render
from app.services.ops.telegram.render import esc, fmt_phone

logger = structlog.get_logger(__name__)

PRIO_BRIDGE = 3
MAX_OWED_PER_TICK = 5
MAX_PAY_PER_TICK = 3
MAX_IMAGE_BYTES = 2_000_000
OWED_TOPIC_BY_KIND = {"payment_review": "payments", "order_ready": "production", "design_review": "design",
                      "compatibility_review": "production", "pickup": "pickups", "urgent_delivery": "dispatch",
                      "damage_loss": "escalations", "callback": "team"}
PAY_CHOICES = {"r": "Received", "n": "Not received", "l": "Later"}


def _tag(kind: str, ident: Any) -> str:
    """ops_tg_messages.render_hash doubles as the bridge tag ('owed:<task id>', 'pay:<approval id>')."""
    return f"{kind}:{ident}"


async def _tagged(db: AsyncSession, tag: str) -> Optional[OpsTgMessage]:
    return await db.scalar(select(OpsTgMessage).where(OpsTgMessage.render_hash == tag).order_by(OpsTgMessage.id.desc()).limit(1))


async def _queued(db: AsyncSession, key: str) -> bool:
    return bool(await db.scalar(select(OpsOutbox.id).where(OpsOutbox.dedupe_key == key)))


def _people(staff: Sequence[OpsStaff]) -> dict[str, OpsStaff]:
    """Staff reachable on Telegram, keyed like the owed-task owner strings."""
    return {s.key: s for s in staff if s.active and (s.telegram_user_id or s.telegram_username)}


# ================================================================ (a) owed items
def owed_text(values: Sequence[str], who: Optional[str]) -> str:
    """values = customer_pilot_owed_alerts.compose(): [what to do, customer phone, order number, due]."""
    what, phone, number, due = (list(values) + ["", "", "", ""])[:4]
    out = [f"📌 <b>{esc(what)}</b>", f"📞 {esc(fmt_phone(phone) or phone)} · {esc(number)}", f"⏰ due {esc(due)}"]
    if who:
        out.append(f"👉 {who}")
    return "\n".join(out)


def owed_done_text(title: str, person: str, at: str) -> str:
    return f"✅ <s>{esc(title[:80])}</s> · <i>done by {esc(person)} {esc(at)}</i>"


async def owed_run(db: AsyncSession, now: Optional[datetime] = None) -> list[str]:
    """Post new owed items (flag owed_bridge). Returns dedupe keys enqueued."""
    from app.services import customer_pilot as pilot
    from app.services import customer_pilot_owed as owed
    from app.services import customer_pilot_owed_alerts as alerts
    hub = await config.hub(db)
    if not (hub.enabled and hub.chat_id and hub.flag("owed_bridge")):
        return []
    t = now or engine.utcnow()
    _, c = owed.conf(await pilot.config(db))
    if not owed.in_hours(c, t):
        return []
    people = _people(await flows.active_staff(db))
    floor = alerts.floor_of(c, t)
    sent: list[str] = []
    for task, conversation_id in await owed.owed_items(db):
        if len(sent) >= MAX_OWED_PER_TICK:
            break
        if task.created_at < floor:
            continue
        key = f"owed:{task.id}:tg"
        if await _queued(db, key):
            continue
        routed = alerts.route(people, task.owner)
        values = await alerts.compose(db, task, conversation_id, "new")
        if values is None:
            continue
        person = routed[1] if routed else None
        text = owed_text(values, flows.mention_of(person) if person else None)
        markup = render.keyboard(((Button("Done ✅", "nav", f"owd:{task.id}", "success"),),))
        thread = hub.topic(OWED_TOPIC_BY_KIND.get(task.kind, "team"))
        got = await engine.enqueue_outbox(db, "sendMessage", hub.chat_id,
                                          {"chat_id": hub.chat_id, "text": text, "parse_mode": "HTML",
                                           "reply_markup": markup, "link_preview_options": {"is_disabled": True}},
                                          thread_id=thread, dedupe_key=key, priority=PRIO_BRIDGE,
                                          meta={"register": {"kind": "alert", "render_hash": _tag("owed", task.id)}})
        if got:
            sent.append(key)
    await db.commit()
    return sent


async def owed_sync(db: AsyncSession, now: Optional[datetime] = None) -> int:
    """Collapse Telegram owed cards whose task was closed elsewhere (WhatsApp Done, evidence, desk)."""
    from app.models.customer_pilot import PilotTask
    from app.services.customer_pilot_tasks import OPEN
    rows = list((await db.scalars(select(OpsTgMessage).where(
        OpsTgMessage.kind == "alert", OpsTgMessage.superseded.is_(False),
        OpsTgMessage.render_hash.like("owed:%")).limit(50))).all())
    n = 0
    for row in rows:
        try:
            task = await db.get(PilotTask, UUID(row.render_hash.split(":", 1)[1]))
        except ValueError:
            continue
        if task is None or task.status in OPEN:
            continue
        who = (task.closed_by or "").split(":", 1)[-1].title() or "the team"
        text = owed_done_text(task.title or "", who, flows.hhmm(task.closed_at))
        await engine.enqueue_outbox(db, "editMessageText", row.chat_id,
                                    {"chat_id": row.chat_id, "message_id": row.message_id, "text": text,
                                     "parse_mode": "HTML", "reply_markup": {"inline_keyboard": []}},
                                    thread_id=row.thread_id, dedupe_key=f"owed:{task.id}:tg:closed",
                                    priority=PRIO_BRIDGE, meta={"kind": "alert"})
        row.superseded, row.edited_at = True, now or engine.utcnow()
        n += 1
    await db.commit()
    return n


async def on_owed_done(ctx: Any, cb: callbacks.NavCb) -> None:
    """n1:owd:<task id>: the routed owner (or Founder) closes the item with the existing close rule."""
    from app.models.customer_pilot import PilotTask
    from app.services import customer_pilot_owed_alerts as alerts
    staff = ctx.staff
    if staff is None:
        await ctx.toast("Ask Founder to add you first", alert=True)
        return
    try:
        task_id = UUID(cb.arg)
    except ValueError:
        await ctx.toast("Old button")
        return
    db = ctx.db
    task = await db.scalar(select(PilotTask).where(PilotTask.id == task_id).with_for_update()
                           .execution_options(populate_existing=True))
    if task is None:
        await db.commit()  # nothing written: release the lock, keep objects loaded
        await ctx.toast("Task not found")
        return
    routed = alerts.route(_people(await flows.active_staff(db)), task.owner)
    owner_key = routed[0] if routed else None
    if staff.key != owner_key and not staff_mod.can(staff, "undo_any"):
        name = routed[1].display_name if routed else "the owner"  # read before the rollback expires it
        await db.commit()  # nothing written: release the lock, keep objects loaded
        await ctx.toast(f"This one is for {name}", alert=True)
        return
    t = engine.utcnow()
    if not alerts.mark_done(task, staff.key, t, channel="Telegram"):
        await db.commit()  # nothing written: release the lock, keep objects loaded
        await ctx.toast("Already closed ✓")
        return
    row = await _tagged(db, _tag("owed", task.id))
    if row is not None:
        row.superseded, row.edited_at = True, t
    if ctx.chat_id and ctx.message_id:
        await engine.enqueue_outbox(db, "editMessageText", ctx.chat_id,
                                    {"chat_id": ctx.chat_id, "message_id": ctx.message_id, "parse_mode": "HTML",
                                     "text": owed_done_text(task.title or "", staff.display_name, flows.hhmm(t)),
                                     "reply_markup": {"inline_keyboard": []}},
                                    thread_id=ctx.thread_id, dedupe_key=f"owed:{task.id}:tg:closed",
                                    priority=PRIO_BRIDGE, meta={"kind": "alert"})
    await db.commit()
    logger.info("owed_done", task_id=str(task.id), person=staff.key, channel="telegram")
    await ctx.toast("Done ✅")


# ================================================================ (b) payment approvals
def pay_caption(code: str, amount: str, customer: str, phone: Optional[str], when: str, *,
                cards: int = 1, decided: Optional[str] = None) -> str:
    head = f"💳 <b>Payment check</b> · <b>{esc(code)}</b>" + (f" ({cards} cards)" if cards > 1 else "")
    out = [head, f"💰 Expected <b>{esc(amount)}</b>", f"📞 {esc(customer)}" + (f" · {esc(fmt_phone(phone))}" if phone else ""),
           f"🕒 Screenshot {esc(when)}"]
    out.append(decided if decided else "⚠️ Check the bank, not only the screenshot")
    return render.clip("\n".join(out), render.CAPTION_LIMIT)


def pay_buttons(row_id: Any) -> dict[str, Any]:
    return render.keyboard((
        (Button("✅ Received", "nav", f"pay:{row_id}:r", "success"), Button("❌ Not received", "nav", f"pay:{row_id}:n", "danger")),
        (Button("⏰ Later", "nav", f"pay:{row_id}:l"),),
    )) or {}


async def _pay_facts(db: AsyncSession, row: Any) -> Optional[dict[str, Any]]:
    from app.models import Customer, Message
    from app.models.order import Order
    from app.models.order_attachment import OrderAttachment
    from app.models.payment import Payment
    from app.services import payment_approval as pa
    order, payment, att = (await db.get(Order, row.order_id), await db.get(Payment, row.payment_id),
                           await db.get(OrderAttachment, row.attachment_id))
    if not (order and payment and att):
        return None
    customer = await db.get(Customer, order.customer_id) if order.customer_id else None
    return {"order": order, "payment": payment, "att": att,
            "message": await db.get(Message, att.source_message_id) if att.source_message_id else None,
            "code": pa.order_label(order, payment).split(" (")[0], "cards": int(((payment.gateway_response or {}).get("quote") or {}).get("quantity") or 1),
            "amount": money(payment.amount, payment.currency), "customer": pa.clean(customer.name if customer else None),
            "phone": (customer.phone if customer else None) or order.shipping_phone, "when": pa.stamp(att.uploaded_at)}


async def payments_run(db: AsyncSession, now: Optional[datetime] = None) -> list[str]:
    """Post a card (with the screenshot) for each open approval row (flag payment_bridge)."""
    from app.models.payment_approval import PaymentApproval as PA
    from app.services import customer_pilot as pilot
    from app.services import payment_approval as pa
    hub = await config.hub(db)
    if not (hub.enabled and hub.chat_id and hub.flag("payment_bridge")):
        return []
    mode, _ = pa.conf(await pilot.config(db))
    if mode == "off":
        return []
    rows = list((await db.scalars(select(PA).where(PA.mode == mode, PA.status.in_(pa.OPEN)).order_by(PA.created_at)
                                  .limit(20))).all())
    sent: list[str] = []
    for row in rows:
        if len(sent) >= MAX_PAY_PER_TICK:
            break
        key = f"pay:{row.id}:tg"
        if await _queued(db, key):
            continue
        f = await _pay_facts(db, row)
        if f is None:
            continue
        caption = pay_caption(f["code"], f["amount"], f["customer"], f["phone"], f["when"], cards=f["cards"])
        photo: Optional[dict[str, Any]] = None
        try:
            raw = await pa.read_message_image(f["message"]) if f["message"] is not None else None
            if raw and len(raw) <= MAX_IMAGE_BYTES:
                import hashlib
                if not row.image_sha256 or hashlib.sha256(raw).hexdigest() == row.image_sha256:
                    photo = {"_b64": base64.b64encode(raw).decode("ascii"), "filename": "payment.jpg", "mime": "image/jpeg"}
        except Exception as e:  # unreadable image: still ask, say the screenshot is on the dashboard
            logger.warning("payment bridge: screenshot unreadable", approval_id=str(row.id), error=type(e).__name__)
        meta = {"register": {"kind": "action", "order_id": str(row.order_id), "render_hash": _tag("pay", row.id)}}
        if photo is not None:
            got = await engine.enqueue_outbox(db, "sendPhoto", hub.chat_id,
                                              {"chat_id": hub.chat_id, "photo": photo, "caption": caption,
                                               "parse_mode": "HTML", "reply_markup": pay_buttons(row.id)},
                                              thread_id=hub.topic("payments"), order_id=row.order_id, dedupe_key=key,
                                              priority=PRIO_BRIDGE, meta=meta)
        else:
            got = await engine.enqueue_outbox(db, "sendMessage", hub.chat_id,
                                              {"chat_id": hub.chat_id, "parse_mode": "HTML",
                                               "text": caption + "\n🖼 Screenshot: see the dashboard",
                                               "reply_markup": pay_buttons(row.id)},
                                              thread_id=hub.topic("payments"), order_id=row.order_id, dedupe_key=key,
                                              priority=PRIO_BRIDGE, meta=meta)
        if got:
            sent.append(key)
    await db.commit()
    return sent


def _decided_line(status: str, who: str, at: str, channel: str = "") -> str:
    label = {"received": "✅ Received", "not_received": "❌ Not received", "later": "⏰ Ask later",
             "unanswered": "⏸ Parked", "closed": "✔️ Closed", "duplicate": "⚠️ Screenshot already used"}.get(status, status)
    tail = " ".join(x for x in (f"by {who}" if who else "", at, f"({channel})" if channel else "") if x)
    return f"<b>{esc(label)}</b>" + (f" · <i>{esc(tail)}</i>" if tail else "")


async def payments_sync(db: AsyncSession, now: Optional[datetime] = None) -> int:
    """Collapse payment cards decided elsewhere (WhatsApp tap, dashboard, tick close)."""
    from app.models.payment_approval import PaymentApproval as PA
    from app.services import payment_approval as pa
    rows = list((await db.scalars(select(OpsTgMessage).where(
        OpsTgMessage.kind == "action", OpsTgMessage.superseded.is_(False),
        OpsTgMessage.render_hash.like("pay:%")).limit(50))).all())
    n = 0
    for msg in rows:
        try:
            row = await db.get(PA, UUID(msg.render_hash.split(":", 1)[1]))
        except ValueError:
            continue
        if row is None or row.status in pa.OPEN:
            continue
        f = await _pay_facts(db, row)
        dm = row.decision_message_id or ""
        line = _decided_line(row.status, "", flows.hhmm(row.decided_at),
                             "" if not dm else "Telegram" if dm.startswith("tg:") else "WhatsApp")
        caption = pay_caption(f["code"], f["amount"], f["customer"], f["phone"], f["when"], cards=f["cards"],
                              decided=line) if f else line
        await _edit_pay(db, msg.chat_id, msg.message_id, msg.thread_id, caption, key=f"pay:{row.id}:tg:closed")
        msg.superseded, msg.edited_at = True, now or engine.utcnow()
        n += 1
    await db.commit()
    return n


async def _edit_pay(db: AsyncSession, chat_id: int, message_id: int, thread_id: Optional[int], caption: str, *,
                    key: str, photo: bool = True) -> None:
    method, field = ("editMessageCaption", "caption") if photo else ("editMessageText", "text")
    await engine.enqueue_outbox(db, method, chat_id, {"chat_id": chat_id, "message_id": message_id, field: caption,
                                                      "parse_mode": "HTML", "reply_markup": {"inline_keyboard": []}},
                                thread_id=thread_id, dedupe_key=key, priority=PRIO_BRIDGE, meta={"kind": "action"})


async def on_payment_tap(ctx: Any, cb: callbacks.NavCb) -> None:
    """n1:pay:<approval id>:<r|n|l> → payment_approval._apply (same path as the WhatsApp buttons)."""
    from app.models.payment_approval import PaymentApproval as PA
    from app.services import customer_pilot as pilot
    from app.services import payment_approval as pa
    staff = ctx.staff
    if staff is None:
        await ctx.toast("Ask Founder to add you first", alert=True)
        return
    try:
        rid, act = cb.arg.split(":", 1)
        row_id = UUID(rid)
        if act not in PAY_CHOICES:
            raise ValueError
    except ValueError:
        await ctx.toast("Old button")
        return
    db = ctx.db
    overrides = await config.role_overrides(db)
    perm = "payment_reject" if act == "n" else "payment_confirm"
    if not staff_mod.can(staff, perm, overrides):
        await ctx.toast(staff_mod.denied_message(perm, overrides), alert=True)
        return
    mode, c = pa.conf(await pilot.config(db))
    row = await db.scalar(select(PA).where(PA.id == row_id).with_for_update().execution_options(populate_existing=True))
    decision_id = f"tg:{ctx.chat_id}:{ctx.message_id}:{ctx.callback_id or ''}"[:120]
    if row is None:
        await db.commit()  # nothing written: release the lock, keep objects loaded
        await ctx.toast("Not found")
        return
    if row.decision_message_id == decision_id:
        await db.commit()  # nothing written: release the lock, keep objects loaded
        await ctx.toast("Already done ✓")
        return
    if row.status not in pa.OPEN or row.mode != mode:
        await db.commit()  # nothing written: release the lock, keep objects loaded
        await ctx.toast("Already decided ✓")
        return
    order_id = row.order_id
    message = SimpleNamespace(id=decision_id, from_=None)
    reply, _ = await pa._apply(db, row, act, message, c, mode)  # commits (or rolls back) itself
    status = await db.scalar(select(PA.status).where(PA.id == row_id).execution_options(populate_existing=True))
    if status not in pa.OPEN and ctx.chat_id and ctx.message_id:
        f = None
        try:
            row2 = await db.get(PA, row_id)
            f = await _pay_facts(db, row2) if row2 is not None else None
        except Exception:
            f = None
        line = _decided_line(status or "", staff.display_name, flows.hhmm(engine.utcnow()))
        caption = pay_caption(f["code"], f["amount"], f["customer"], f["phone"], f["when"], cards=f["cards"],
                              decided=line) if f else line
        tagged = await _tagged(db, _tag("pay", row_id))
        is_photo = await _was_photo(db, row_id)
        await _edit_pay(db, ctx.chat_id, ctx.message_id, ctx.thread_id, caption, key=f"pay:{row_id}:tg:closed",
                        photo=is_photo)
        if tagged is not None:
            tagged.superseded, tagged.edited_at = True, engine.utcnow()
        await db.commit()
    if status == "received":
        await _advance_after_payment(db, order_id)
    await ctx.toast(_short(reply), alert=status in ("closed", "duplicate"))


async def _was_photo(db: AsyncSession, row_id: UUID) -> bool:
    return bool(await db.scalar(select(OpsOutbox.id).where(OpsOutbox.dedupe_key == f"pay:{row_id}:tg",
                                                           OpsOutbox.method == "sendPhoto")))


def _short(reply: str) -> str:
    """Toasts stay short: the WhatsApp replies are sentences."""
    if reply.startswith("Done."):
        return "Marked received ✓"
    if reply.startswith("Noted."):
        return "Noted: not received ❌"
    if reply.startswith("Okay, I will ask again"):
        return "Will ask again later ⏰"
    return reply[:190]


async def _advance_after_payment(db: AsyncSession, order_id: UUID) -> None:
    """Money a Payments person just confirmed moves a hub-live order on (system actor, guards re-checked)."""
    try:
        got = await queries.facts_for(db, order_id)
        if got is None or got[2] is None or not got[2].live:
            return
        stage = got[2].stage
        name = {"awaiting_payment": "paid", "awaiting_balance": "bal_paid"}.get(stage)
        if name:
            await engine.apply(db, order_id, name, engine.Actor.system(), source="telegram",
                               expected_version=got[2].version)
    except Exception as e:  # the payment is verified either way; the minute auto-advance retries
        logger.warning("payment bridge: stage advance skipped", order_id=str(order_id), error=type(e).__name__)
        await db.rollback()


# ================================================================ (c) shipments
async def on_awb_assigned(db: AsyncSession, shipment: Any, orders: Sequence[Any]) -> set[UUID]:
    """Called by ShipmentService._fulfill when Shiprocket assigns an AWB, before its legacy mirror and commit.

    Flag shipment_sync on: every hub-live member order goes to label_ready via engine 'book' (system actor) with the
    AWB in ops flags; its orders.status/tracking are NOT set (the 'shipped' tap does that at handover). Returns the ids
    handled here; the caller mirrors (legacy: status=shipped) only the others. Any failure → legacy for that order.
    """
    handled: set[UUID] = set()
    try:
        async with db.begin_nested():
            on = await config.flag(db, "shipment_sync")
    except Exception as e:  # ops tables absent (code before migration): legacy path
        logger.warning("shipment_sync: flag unreadable, legacy mirror", error=type(e).__name__)
        return handled
    if not on:
        return handled
    for o in orders:
        try:
            async with db.begin_nested():
                if not await queries.is_hub_live(db, o.id):
                    continue
                res = await engine.apply(db, o.id, "book", engine.Actor.system(), source="system", commit=False,
                                         params={"awb": shipment.awb_code, "courier": shipment.courier_name})
                if not res.ok:
                    await engine.record(db, o.id, "shipment", engine.Actor.system(), source="system", commit=False,
                                        payload={"awb": shipment.awb_code, "courier": shipment.courier_name,
                                                 "shipment_id": str(shipment.id), "not_moved": res.code})
            o.shiprocket_order_id = shipment.shiprocket_order_id
            o.shiprocket_shipment_id = shipment.shiprocket_shipment_id
            handled.add(o.id)
        except Exception as e:
            logger.warning("shipment_sync: legacy mirror for order", order_id=str(o.id), error=type(e).__name__)
    return handled


# ================================================================ plugin
async def run_minute(db: AsyncSession, now: Optional[datetime] = None) -> None:
    hub = await config.hub(db)
    if not hub.enabled:
        return
    if hub.flag("owed_bridge"):
        await owed_run(db, now)
        await owed_sync(db, now)
    if hub.flag("payment_bridge"):
        await payments_run(db, now)
        await payments_sync(db, now)


def register() -> None:
    from app.services.ops.telegram import registry
    registry.on_callback("n1:owd")(on_owed_done)
    registry.on_callback("n1:pay")(on_payment_tap)
    flows.every_minute("bridges", run_minute)


__all__ = ["owed_text", "owed_run", "owed_sync", "on_owed_done", "pay_caption", "pay_buttons", "payments_run",
           "payments_sync", "on_payment_tap", "on_awb_assigned", "run_minute", "register"]
