"""Digests (plugin): morning plan, evening summary, weekly scorecard. Builders are pure; gather_* read the DB.

- Morning plan, 10:00 IST → 📋 Today: "Today: 6 to make · 4 to ship · 3 balances to collect · 2 payments to check",
  then a short list per group (order code · customer · age · who).
- Evening summary, 21:00 IST → founder DM + 📋 Today: made / shipped today, stuck > 48 h, money collected today,
  overdue by person.
- Weekly scorecard, Monday 10:05 IST → founder DM + 📋 Today: paid→shipped hours (median), tracking-sent %, overdue.

Format: Telegram HTML (not Bot API 10.1 rich messages): T1 §3.7 warns older clients show an "update the app"
placeholder for rich messages, and the workshop phones may be old. Times come from ops_config hub.digest
({morning, evening, weekly, weekly_day}); the job runs every minute and fires once per day per digest (outbox
dedupe key digest:<kind>:<date>), so a missed minute (worker restart) still sends within the catch-up window.
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
from decimal import Decimal
from typing import Any, Mapping, Optional, Sequence
from uuid import UUID

import structlog
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.customer import Customer
from app.models.ops import OpsOrderEvent, OpsOrderState, OpsOutbox, OpsStaff
from app.models.order import Order
from app.models.payment import Payment, PaymentType, TransactionStatus
from app.services.ops import config, engine, flows, stages
from app.services.ops.cards import money
from app.services.ops.telegram.render import clip, esc

logger = structlog.get_logger(__name__)

IST = flows.IST
DEFAULT_TIMES = {"morning": "10:00", "evening": "21:00", "weekly": "10:05", "weekly_day": 0}  # weekday 0 = Monday
CATCH_UP = timedelta(hours=3)
LIST_MAX = 6
PRIO_DIGEST = 7

GROUPS: tuple[tuple[str, str, str, tuple[str, ...]], ...] = (
    # key, emoji, headline noun, stages
    ("make", "🏭", "to make", ("ready_for_production", "in_production")),
    ("ship", "📦", "to ship", ("ready_to_ship", "label_ready", "packed")),
    ("balance", "💰", "balances to collect", ("awaiting_balance",)),
    ("payment", "💳", "payments to check", ("awaiting_payment",)),
    ("details", "📝", "waiting for details", ("awaiting_details", "awaiting_card", "design")),
    ("hold", "⚠️", "on hold", ("on_hold", "refund_requested")),
)


@dataclass(frozen=True)
class Item:
    code: str
    customer: str = ""
    age_h: float = 0.0
    who: str = ""
    late: bool = False
    stage: str = ""


@dataclass(frozen=True)
class Evening:
    day: date
    made: Sequence[str] = ()
    shipped: Sequence[str] = ()
    stuck: Sequence[Item] = ()
    collected: Mapping[str, Decimal] = field(default_factory=dict)  # currency → amount
    overdue_by_person: Mapping[str, int] = field(default_factory=dict)


@dataclass(frozen=True)
class Weekly:
    week_start: date
    shipped: int = 0
    made: int = 0
    paid_to_shipped_h: Sequence[float] = ()
    tracking_sent: int = 0
    overdue_now: int = 0


# ================================================================ pure builders
def _age(h: float) -> str:
    return flows.age_text(timedelta(hours=h))


def _item_line(it: Item) -> str:
    parts = [f"<b>{esc(it.code)}</b>"]
    if it.customer:
        parts.append(esc(it.customer))
    parts.append(("⚠️ " if it.late else "") + _age(it.age_h))
    if it.who:
        parts.append(esc(it.who))
    return "• " + " · ".join(parts)


def morning_text(groups: Mapping[str, Sequence[Item]], day: date) -> str:
    """'☀️ Today, Tue 24 Nov' + headline counts + a short list per non-empty group."""
    counts = [(k, e, noun, len(groups.get(k, ()))) for k, e, noun, _ in GROUPS]
    head = [f"{n} {noun}" for k, e, noun, n in counts if n and k in ("make", "ship", "balance", "payment")]
    out = [f"☀️ <b>Today, {day:%a %-d %b}</b>",
           ("Today: " + " · ".join(head)) if head else "Nothing waiting. Great start 🎉"]
    for k, emoji, noun, n in counts:
        items = list(groups.get(k, ()))
        if not items:
            continue
        out.append("")
        out.append(f"{emoji} <b>{n} {esc(noun)}</b>")
        out += [_item_line(it) for it in items[:LIST_MAX]]
        if n > LIST_MAX:
            out.append(f"  +{n - LIST_MAX} more on the board")
    return clip("\n".join(out))


def _money_lines(collected: Mapping[str, Decimal]) -> str:
    if not collected:
        return "₹0"
    return " + ".join(money(v, c) for c, v in sorted(collected.items()))


def evening_text(ev: Evening) -> str:
    out = [f"🌙 <b>Day summary, {ev.day:%a %-d %b}</b>",
           f"✨ Made today: <b>{len(ev.made)}</b>" + (f" ({esc(', '.join(ev.made[:8]))})" if ev.made else ""),
           f"🚚 Shipped today: <b>{len(ev.shipped)}</b>" + (f" ({esc(', '.join(ev.shipped[:8]))})" if ev.shipped else ""),
           f"💰 Money in today: <b>{esc(_money_lines(ev.collected))}</b>"]
    if ev.stuck:
        out.append("")
        out.append(f"⚠️ <b>Stuck over 48h: {len(ev.stuck)}</b>")
        out += [_item_line(it) for it in list(ev.stuck)[:LIST_MAX]]
        if len(ev.stuck) > LIST_MAX:
            out.append(f"  +{len(ev.stuck) - LIST_MAX} more on the board")
    else:
        out.append("✅ Nothing stuck over 48h")
    if ev.overdue_by_person:
        out.append("")
        out.append("⏰ <b>Overdue by person</b>")
        for who, n in sorted(ev.overdue_by_person.items(), key=lambda x: (-x[1], x[0])):
            out.append(f"• {esc(who)}: {n}")
    return clip("\n".join(out))


def weekly_text(w: Weekly) -> str:
    hours = list(w.paid_to_shipped_h)
    med = f"{statistics.median(hours):.0f}h" if hours else "n/a"
    pct = f"{round(100 * w.tracking_sent / w.shipped)}%" if w.shipped else "n/a"
    out = [f"📊 <b>Week from {w.week_start:%-d %b}</b>",
           f"✨ Made: <b>{w.made}</b> · 🚚 Shipped: <b>{w.shipped}</b>",
           f"⏱ Paid → shipped (median): <b>{med}</b>" + (f" over {len(hours)} orders" if hours else ""),
           f"🏷️ Tracking sent: <b>{pct}</b>" + (f" ({w.tracking_sent}/{w.shipped})" if w.shipped else ""),
           f"⏰ Overdue right now: <b>{w.overdue_now}</b>"]
    return "\n".join(out)


# ================================================================ gather (read-only)
def ist_day_bounds(day: date) -> tuple[datetime, datetime]:
    start = datetime.combine(day, time(0, 0), tzinfo=IST).astimezone(timezone.utc)
    return start, start + timedelta(days=1)


async def _live_rows(db: AsyncSession, stage_list: Sequence[str]) -> list[tuple[OpsOrderState, str, Optional[str]]]:
    rows = (await db.execute(
        select(OpsOrderState, Order.order_number, func.coalesce(Customer.name, Order.shipping_name))
        .join(Order, Order.id == OpsOrderState.order_id)
        .join(Customer, Customer.id == Order.customer_id, isouter=True)
        .where(OpsOrderState.live.is_(True), OpsOrderState.stage.in_(list(stage_list)))
        .order_by(OpsOrderState.stage_since))).all()
    return [(r[0], r[1] or "", r[2]) for r in rows]


def _item(state: OpsOrderState, code: str, name: Optional[str], now: datetime, staff: Sequence[OpsStaff],
          hub_raw: Mapping[str, Any]) -> Item:
    age_h = (now - state.stage_since).total_seconds() / 3600 if state.stage_since else 0.0
    sla = flows.sla_hours(hub_raw, state.stage)
    who = flows.next_actor(state.stage, staff, state.assignee_staff_id)
    return Item(code=code, customer=flows.short_name(name), age_h=age_h, who=who.display_name if who else "",
                late=bool(sla and age_h > sla), stage=state.stage)


async def gather_morning(db: AsyncSession, now: datetime) -> dict[str, list[Item]]:
    staff = await flows.active_staff(db)
    hub_raw = await config.get(db, "hub")
    out: dict[str, list[Item]] = {}
    for key, _, _, stage_list in GROUPS:
        out[key] = [_item(s, c, n, now, staff, hub_raw) for s, c, n in await _live_rows(db, stage_list)]
    return out


async def _transition_codes(db: AsyncSession, name: str, start: datetime, end: datetime) -> list[str]:
    rows = (await db.execute(select(Order.order_number).join(OpsOrderEvent, OpsOrderEvent.order_id == Order.id).where(
        OpsOrderEvent.kind == "transition", OpsOrderEvent.transition == name,
        OpsOrderEvent.created_at >= start, OpsOrderEvent.created_at < end).order_by(OpsOrderEvent.id))).all()
    seen: list[str] = []
    for (code,) in rows:
        if code and code not in seen:
            seen.append(code)
    return seen


async def overdue_items(db: AsyncSession, now: datetime) -> list[Item]:
    staff = await flows.active_staff(db)
    hub_raw = await config.get(db, "hub")
    active = [s for s in stages.ALL_STAGES if s not in stages.TERMINAL and s != "shipped"]
    return [it for it in (_item(s, c, n, now, staff, hub_raw) for s, c, n in await _live_rows(db, active)) if it.late]


async def gather_evening(db: AsyncSession, now: datetime) -> Evening:
    day = flows.ist(now).date()
    start, end = ist_day_bounds(day)
    staff = await flows.active_staff(db)
    hub_raw = await config.get(db, "hub")
    active = [s for s in stages.ALL_STAGES if s not in stages.TERMINAL and s != "shipped"]
    stuck = [_item(s, c, n, now, staff, hub_raw) for s, c, n in await _live_rows(db, active)
             if s.stage_since and now - s.stage_since > timedelta(hours=48)]
    paid = (await db.execute(select(Payment.currency, func.sum(Payment.amount)).where(
        Payment.status == TransactionStatus.SUCCESS, Payment.payment_type != PaymentType.REFUND,
        Payment.verified_at >= start, Payment.verified_at < end).group_by(Payment.currency))).all()
    by_person: dict[str, int] = {}
    for it in await overdue_items(db, now):
        by_person[it.who or "Unassigned"] = by_person.get(it.who or "Unassigned", 0) + 1
    return Evening(day=day, made=await _transition_codes(db, "made", start, end),
                   shipped=await _transition_codes(db, "shipped", start, end), stuck=stuck,
                   collected={c or "INR": Decimal(v or 0) for c, v in paid if v}, overdue_by_person=by_person)


async def gather_weekly(db: AsyncSession, now: datetime) -> Weekly:
    end = now
    start = now - timedelta(days=7)
    shipped_rows = (await db.execute(select(OpsOrderEvent.order_id, OpsOrderEvent.created_at, Order.confirmed_at,
                                            Order.created_at, Order.tracking_number)
                                     .join(Order, Order.id == OpsOrderEvent.order_id).where(
        OpsOrderEvent.kind == "transition", OpsOrderEvent.transition == "shipped",
        OpsOrderEvent.created_at >= start, OpsOrderEvent.created_at < end))).all()
    ids = list({r[0] for r in shipped_rows})
    first_paid: dict[UUID, datetime] = dict((await db.execute(
        select(OpsOrderEvent.order_id, func.min(OpsOrderEvent.created_at)).where(
            OpsOrderEvent.kind == "transition", OpsOrderEvent.transition == "paid", OpsOrderEvent.order_id.in_(ids))
        .group_by(OpsOrderEvent.order_id))).all()) if ids else {}
    hours: list[float] = []
    tracked = 0
    seen: set[UUID] = set()
    for oid, shipped_at, confirmed_at, created_at, tracking in shipped_rows:
        if oid in seen:
            continue
        seen.add(oid)
        paid_at = first_paid.get(oid) or confirmed_at or created_at
        if paid_at is not None and shipped_at >= paid_at:
            hours.append((shipped_at - paid_at).total_seconds() / 3600)
        tracked += 1 if tracking else 0
    made = len(set(await _transition_codes(db, "made", start, end)))
    return Weekly(week_start=flows.ist(start).date(), shipped=len(seen), made=made, paid_to_shipped_h=hours,
                  tracking_sent=tracked, overdue_now=len(await overdue_items(db, now)))


# ================================================================ sending
def due(now: datetime, at: str, *, window: timedelta = CATCH_UP) -> bool:
    """True when IST `now` is at or after HH:MM today and within the catch-up window."""
    local = flows.ist(now)
    try:
        hh, mm = (int(x) for x in str(at).split(":", 1))
    except ValueError:
        return False
    target = local.replace(hour=hh, minute=mm, second=0, microsecond=0)
    return target <= local < target + window


async def _sent(db: AsyncSession, key: str) -> bool:
    return bool(await db.scalar(select(OpsOutbox.id).where(OpsOutbox.dedupe_key == key)))


async def _founder_chat(db: AsyncSession) -> Optional[int]:
    return await db.scalar(select(OpsStaff.telegram_user_id).where(
        OpsStaff.active.is_(True), OpsStaff.roles.any("founder"), OpsStaff.telegram_user_id.is_not(None))
        .order_by(OpsStaff.created_at).limit(1))


async def _send(db: AsyncSession, chat_id: Optional[int], thread: Optional[int], text: str, key: str) -> Optional[int]:
    if not chat_id:
        return None
    return await engine.enqueue_outbox(db, "sendMessage", chat_id,
                                       {"chat_id": chat_id, "text": text, "parse_mode": "HTML",
                                        "link_preview_options": {"is_disabled": True}},
                                       thread_id=thread, dedupe_key=key, priority=PRIO_DIGEST,
                                       meta={"register": {"kind": "digest"}})


def times(hub_raw: Mapping[str, Any]) -> dict[str, Any]:
    return {**DEFAULT_TIMES, **dict(hub_raw.get("digest") or {})}


async def run(db: AsyncSession, now: Optional[datetime] = None) -> list[str]:
    """The minute job: send whichever digest is due and not yet sent today. Returns the dedupe keys sent."""
    now = now or engine.utcnow()
    hub = await config.hub(db)
    if not hub.enabled or not hub.chat_id:
        return []
    t = times(await config.get(db, "hub"))
    today = flows.ist(now).date()
    today_topic = hub.topic("today")
    sent: list[str] = []
    if due(now, t["morning"]) and not await _sent(db, f"digest:morning:{today}"):
        text = morning_text(await gather_morning(db, now), today)
        if await _send(db, hub.chat_id, today_topic, text, f"digest:morning:{today}"):
            sent.append(f"digest:morning:{today}")
    if due(now, t["evening"]) and not await _sent(db, f"digest:evening:{today}"):
        text = evening_text(await gather_evening(db, now))
        if await _send(db, hub.chat_id, today_topic, text, f"digest:evening:{today}"):
            sent.append(f"digest:evening:{today}")
            await _send(db, await _founder_chat(db), None, text, f"digest:evening:{today}:dm")
    if today.weekday() == int(t.get("weekly_day", 0)) and due(now, t["weekly"]) \
            and not await _sent(db, f"digest:weekly:{today}"):
        text = weekly_text(await gather_weekly(db, now))
        if await _send(db, hub.chat_id, today_topic, text, f"digest:weekly:{today}"):
            sent.append(f"digest:weekly:{today}")
            await _send(db, await _founder_chat(db), None, text, f"digest:weekly:{today}:dm")
    await db.commit()
    return sent


async def _minute(db: AsyncSession, now: datetime) -> None:
    await run(db, now)


def register() -> None:
    flows.every_minute("digest", _minute)


__all__ = ["Item", "Evening", "Weekly", "morning_text", "evening_text", "weekly_text", "gather_morning",
           "gather_evening", "gather_weekly", "run", "due", "register"]
