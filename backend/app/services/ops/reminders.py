"""SLA reminders (plugin): one nudge to the owner, then one escalation to 🚨. Never repeats. Quiet hours respected.

- SLA per stage: flows.DEFAULT_SLA_H, overridden by ops_config hub.sla_hours {stage: hours}.
- Past the SLA: one "⏰" nudge in the stage's topic, replying to the order card, @mentioning only the person whose
  move it is (flows.next_actor).
- Past escalate_factor × SLA (hub.escalate_factor, default 2) and after the nudge: one "🚨" line in 🚨 Escalations.
- Each is keyed sla:<order>:<stage>:<stage_since epoch>:<nudge|esc> in ops_outbox.dedupe_key, so an order that
  re-enters a stage gets a fresh SLA, and a restart never repeats one.
- Quiet hours (hub.quiet_hours, IST, default 21:30–09:30): nothing is sent; due reminders go out after.
- Snoozed orders (an ops event kind 'snooze' with payload.until in the future, from the 😴 button) are skipped.
- The same minute job runs flows.reconcile(): strips expired ↩ Undo buttons and follows stage moves made outside
  the effects (dashboard sync).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time, timedelta
from typing import Any, Mapping, Optional, Sequence
from uuid import UUID

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ops import OpsOrderEvent, OpsOrderState, OpsOutbox, OpsStaff, OpsTgMessage
from app.models.order import Order
from app.services.ops import config, engine, flows, stages
from app.services.ops.telegram.render import esc

logger = structlog.get_logger(__name__)

MAX_PER_TICK = 10
PRIO_REMINDER = 6
DEFAULT_ESCALATE_FACTOR = 2.0


@dataclass(frozen=True)
class Due:
    order_id: UUID
    code: str
    stage: str
    stage_since: datetime
    age_h: float
    sla_h: float
    kind: str  # nudge | esc


def _hm(value: str, default: time) -> time:
    try:
        hh, mm = (int(x) for x in str(value).split(":", 1))
        return time(hh, mm)
    except (ValueError, TypeError):
        return default


def in_quiet_hours(now: datetime, quiet: Mapping[str, str]) -> bool:
    """IST window that may wrap midnight (21:30–09:30)."""
    start, end = _hm(quiet.get("start", "21:30"), time(21, 30)), _hm(quiet.get("end", "09:30"), time(9, 30))
    t = flows.ist(now).time()
    if start == end:
        return False
    return (start <= t or t < end) if start > end else (start <= t < end)


def due_kind(age_h: float, sla_h: Optional[float], factor: float, nudged: bool, escalated: bool) -> Optional[str]:
    """Which reminder is due now (pure)."""
    if not sla_h or age_h <= sla_h:
        return None
    if not nudged:
        return "nudge"
    if not escalated and age_h > sla_h * factor:
        return "esc"
    return None


def key_of(order_id: UUID, stage: str, stage_since: datetime, kind: str) -> str:
    return f"sla:{order_id}:{stage}:{int(stage_since.timestamp())}:{kind}"


def nudge_text(code: str, stage: str, age_h: float, who: Optional[str]) -> str:
    emoji, word = stages.STAGE_LABELS.get(stage, ("", stage.upper()))
    tail = f" · {who}" if who else ""
    return f"⏰ <b>{esc(code)}</b> waiting {flows.age_text(timedelta(hours=age_h))} in {emoji} {esc(word)}{tail}"


def escalation_text(code: str, stage: str, age_h: float, owner: Optional[str]) -> str:
    emoji, word = stages.STAGE_LABELS.get(stage, ("", stage.upper()))
    who = f" · owner {esc(owner)}" if owner else " · no owner"
    return (f"🚨 <b>{esc(code)}</b> stuck {flows.age_text(timedelta(hours=age_h))} in {emoji} {esc(word)}{who}"
            " · already reminded once")


async def _snoozed(db: AsyncSession, order_ids: Sequence[UUID], now: datetime) -> set[UUID]:
    if not order_ids:
        return set()
    rows = (await db.execute(select(OpsOrderEvent.order_id, OpsOrderEvent.payload).where(
        OpsOrderEvent.kind == "snooze", OpsOrderEvent.order_id.in_(list(order_ids)),
        OpsOrderEvent.created_at >= now - timedelta(days=3)))).all()
    out: set[UUID] = set()
    for oid, payload in rows:
        try:
            if datetime.fromisoformat((payload or {}).get("until", "")) > now:
                out.add(oid)
        except ValueError:
            continue
    return out


async def _existing(db: AsyncSession, keys: Sequence[str]) -> set[str]:
    if not keys:
        return set()
    return set((await db.scalars(select(OpsOutbox.dedupe_key).where(OpsOutbox.dedupe_key.in_(list(keys))))).all())


async def run(db: AsyncSession, now: Optional[datetime] = None) -> list[str]:
    """Send due reminders. Returns the dedupe keys enqueued."""
    now = now or engine.utcnow()
    hub = await config.hub(db)
    if not hub.enabled or not hub.chat_id:
        return []
    if in_quiet_hours(now, hub.quiet_hours):
        return []
    hub_raw = await config.get(db, "hub")
    factor = float(hub_raw.get("escalate_factor") or DEFAULT_ESCALATE_FACTOR)
    rows = (await db.execute(select(OpsOrderState, Order.order_number).join(Order, Order.id == OpsOrderState.order_id)
                             .where(OpsOrderState.live.is_(True),
                                    OpsOrderState.stage.notin_(list(stages.TERMINAL)))
                             .order_by(OpsOrderState.stage_since).limit(500))).all()
    cands: list[tuple[OpsOrderState, str, float, float]] = []
    for state, code in rows:
        sla = flows.sla_hours(hub_raw, state.stage)
        if not sla or state.stage_since is None:
            continue
        age_h = (now - state.stage_since).total_seconds() / 3600
        if age_h > sla:
            cands.append((state, code or "", age_h, sla))
    if not cands:
        return []
    keys = [key_of(s.order_id, s.stage, s.stage_since, k) for s, _, _, _ in cands for k in ("nudge", "esc")]
    have = await _existing(db, keys)
    snoozed = await _snoozed(db, [s.order_id for s, _, _, _ in cands], now)
    staff = await flows.active_staff(db)
    sent: list[str] = []
    for state, code, age_h, sla in cands:
        if len(sent) >= MAX_PER_TICK:
            break
        if state.order_id in snoozed:
            continue
        nk, ek = (key_of(state.order_id, state.stage, state.stage_since, k) for k in ("nudge", "esc"))
        kind = due_kind(age_h, sla, factor, nk in have, ek in have)
        if kind is None:
            continue
        who = flows.next_actor(state.stage, staff, state.assignee_staff_id)
        if kind == "nudge":
            thread = hub.topic(flows.topic_key(state.stage, hub_raw))
            card = await db.scalar(select(OpsTgMessage.message_id).where(
                OpsTgMessage.order_id == state.order_id, OpsTgMessage.kind == flows.CARD,
                OpsTgMessage.superseded.is_(False), OpsTgMessage.chat_id == hub.chat_id)
                .order_by(OpsTgMessage.id.desc()).limit(1))
            payload: dict[str, Any] = {"chat_id": hub.chat_id, "parse_mode": "HTML",
                                       "text": nudge_text(code, state.stage, age_h, flows.mention_of(who) if who else None)}
            if card:
                payload["reply_parameters"] = {"message_id": card, "allow_sending_without_reply": True}
            got = await engine.enqueue_outbox(db, "sendMessage", hub.chat_id, payload, thread_id=thread,
                                              order_id=state.order_id, dedupe_key=nk, priority=PRIO_REMINDER,
                                              meta={"register": {"kind": "alert", "order_id": str(state.order_id)}})
            key = nk
        else:
            payload = {"chat_id": hub.chat_id, "parse_mode": "HTML",
                       "text": escalation_text(code, state.stage, age_h, who.display_name if who else None)}
            got = await engine.enqueue_outbox(db, "sendMessage", hub.chat_id, payload, thread_id=hub.topic("escalations"),
                                              order_id=state.order_id, dedupe_key=ek, priority=PRIO_REMINDER,
                                              meta={"register": {"kind": "alert", "order_id": str(state.order_id)}})
            key = ek
        if got:
            sent.append(key)
    await db.commit()
    return sent


async def _minute(db: AsyncSession, now: datetime) -> None:
    if not await config.is_enabled(db):
        return
    await flows.reconcile(db, now)
    await run(db, now)


def register() -> None:
    flows.every_minute("reminders", _minute)


async def run_flows_minute(db: AsyncSession, now: Optional[datetime] = None) -> None:
    """Every flows-owned minute job, in order. Used only when app.services.ops.scheduler is absent."""
    from app.services.ops import actions, bridges, digest, intake
    now = now or engine.utcnow()
    if not await config.is_enabled(db):
        return
    for job in (intake.run_minute, bridges.run_minute, flows.reconcile, run, digest.run):
        try:
            await job(db, now)
        except Exception as e:  # one job failing must not starve the others
            await db.rollback()
            logger.error("ops minute job failed", job=getattr(job, "__module__", "?") + "." + job.__name__,
                         error=type(e).__name__)
    await actions.expire_due(db, now=now)


async def ops_minute_tick_task(ctx: Any) -> None:
    """arq entry named in INTERFACES §11. Delegates to scheduler.run_minute when the scheduler registry exists,
    else runs the flows jobs directly. A no-op unless ops_config.hub.enabled."""
    from app.core.database import async_session_maker
    async with async_session_maker() as db:
        if not await config.is_enabled(db):
            return
        engine.load_plugins()
        sch = flows._scheduler()
        if sch is not None and hasattr(sch, "run_minute"):
            await sch.run_minute(db, engine.utcnow())
        else:
            await run_flows_minute(db)


__all__ = ["in_quiet_hours", "due_kind", "key_of", "nudge_text", "escalation_text", "run", "register"]
