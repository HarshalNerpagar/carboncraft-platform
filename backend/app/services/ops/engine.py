"""The only writer of ops state (ARCHITECTURE.md §1.2).

apply() validates (stage machine + role + version), writes ops_order_events, updates ops_order_state (version + 1)
and orders (status/timestamps with the same semantics as OrderService.update_status), writes the order_audit_logs
status_changed row when orders.status changes, then runs the registered effect hooks, which enqueue ops_outbox rows,
all in ONE transaction. Telegram is never called from here; the gateway drains the outbox.

Stage-2 code attaches renders and side effects without editing this file:

    from app.services.ops import engine
    @engine.effect("made")              # or engine.register_effect("made", fn); "*" = every transition, "undo" = undo
    async def _render(ctx: engine.EffectContext) -> None:
        await engine.enqueue_outbox(ctx.db, "sendMessage", chat_id, {...}, order_id=ctx.order.id)

An effect that raises rolls the whole apply back (the tap fails, nothing is half-done). Keep effects to DB writes.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone
from typing import Any, Awaitable, Callable, Mapping, Optional
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.customer import Customer
from app.models.ops import OpsOrderEvent, OpsOrderState, OpsOutbox, OpsStaff
from app.models.order import Order, OrderStatus
from app.models.order_audit_log import OrderAuditAction, OrderAuditLog
from app.services.ops import stages
from app.services.ops import staff as staff_mod
from app.services.ops.queries import order_facts
from app.services.ops.stages import FOUNDER, OrderFacts, StageState, Transition

logger = structlog.get_logger(__name__)

ACTOR_KINDS = ("staff", "mira", "system", "customer", "webhook", "agent")
SOURCES = ("telegram", "board", "dashboard", "whatsapp", "system")


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- actor and result
@dataclass(frozen=True)
class Actor:
    """Who is acting. staff for humans (role-checked), system/webhook for auto transitions, mira never acts directly."""
    kind: str = "system"
    staff: Optional[OpsStaff] = None
    agent_id: Optional[UUID] = None

    @classmethod
    def of(cls, staff: OpsStaff) -> "Actor":
        return cls(kind="staff", staff=staff, agent_id=staff.agent_id)

    @classmethod
    def system(cls) -> "Actor":
        return cls(kind="system")

    @classmethod
    def webhook(cls) -> "Actor":
        return cls(kind="webhook")

    @property
    def staff_id(self) -> Optional[UUID]:
        return self.staff.id if self.staff is not None else None

    @property
    def name(self) -> str:
        return self.staff.display_name if self.staff is not None else {"mira": "Mira", "agent": "Dashboard user"}.get(self.kind, "System")


@dataclass(frozen=True)
class ApplyResult:
    ok: bool
    code: str                      # ok, stale, not_found, not_live, unknown_transition, wrong_stage, missing_param,
                                   # guard_failed, forbidden, undo_expired, undo_invalid
    message: str                   # short toast text for the tapper (≤ 200 chars for answerCallbackQuery)
    order_id: Optional[UUID] = None
    order_number: Optional[str] = None
    transition: Optional[str] = None
    from_stage: Optional[str] = None
    to_stage: Optional[str] = None
    version: Optional[int] = None  # ops_order_state.version after (or current, on failure)
    event_id: Optional[int] = None
    undo_until: Optional[datetime] = None


@dataclass
class EffectContext:
    db: AsyncSession
    order: Order
    state: OpsOrderState
    event: OpsOrderEvent
    transition: str                # transition name, or "undo"
    actor: Actor
    params: dict[str, Any]
    source: str
    from_stage: Optional[str]
    to_stage: Optional[str]
    facts: OrderFacts
    extra: dict[str, Any] = field(default_factory=dict)


Effect = Callable[[EffectContext], Awaitable[None]]
_EFFECTS: dict[str, list[Effect]] = {}


def register_effect(transition: str, fn: Effect) -> Effect:
    """Run `fn` inside apply()'s transaction after `transition` ('*' = all transitions, 'undo' = after an undo,
    'adopt' = after adopt()). Idempotent per (transition, fn). Returns fn."""
    hooks = _EFFECTS.setdefault(transition, [])
    if fn not in hooks:
        hooks.append(fn)
    return fn


def effect(transition: str) -> Callable[[Effect], Effect]:
    """Decorator form of register_effect."""
    return lambda fn: register_effect(transition, fn)


def clear_effects(transition: Optional[str] = None) -> None:
    """Tests only. Clearing everything also lets load_plugins() run again on the next apply."""
    global _plugins_loaded
    if transition is None:
        _EFFECTS.clear()
        _plugins_loaded = False
    else:
        _EFFECTS.pop(transition, None)


# Stage-2 modules that attach effects/executors. Each, if it exists, may define `register() -> None` (idempotent),
# called once per process before the first effect runs. Missing modules are skipped, so no shared file needs editing.
PLUGIN_MODULES: tuple[str, ...] = (
    "app.services.ops.flows", "app.services.ops.intake", "app.services.ops.bridges", "app.services.ops.reminders",
    "app.services.ops.memory", "app.services.ops.telegram.outbox", "app.services.ops.brain.agent",
    "app.services.ops.board", "app.services.ops.digest", "app.services.ops.telegram.dispatcher",
)
_plugins_loaded = False


def load_plugins(force: bool = False) -> list[str]:
    """Import PLUGIN_MODULES and call their register(). Returns the modules loaded. A plugin that fails to import
    (other than being absent) raises: a broken renderer must not silently drop effects."""
    global _plugins_loaded
    if _plugins_loaded and not force:
        return []
    import importlib
    loaded = []
    for name in PLUGIN_MODULES:
        try:
            mod = importlib.import_module(name)
        except ModuleNotFoundError as e:
            if e.name and (name == e.name or name.startswith(e.name + ".")):
                continue
            raise
        reg = getattr(mod, "register", None)
        if callable(reg):
            reg()
        loaded.append(name)
    _plugins_loaded = True
    return loaded


async def _run_effects(names: tuple[str, ...], ctx: EffectContext) -> None:
    load_plugins()
    for name in names:
        for fn in list(_EFFECTS.get(name, ())):
            await fn(ctx)


async def enqueue_outbox(db: AsyncSession, method: str, chat_id: Optional[int], payload: Mapping[str, Any], *,
                         thread_id: Optional[int] = None, order_id: Optional[UUID] = None,
                         dedupe_key: Optional[str] = None, priority: int = 5, meta: Optional[Mapping[str, Any]] = None,
                         not_before: Optional[datetime] = None, channel: str = "telegram") -> Optional[int]:
    """Queue one Bot API call in the current transaction. Returns the row id, or None when dedupe_key already exists."""
    values = dict(channel=channel, method=method, chat_id=chat_id, thread_id=thread_id, payload=dict(payload),
                  meta=dict(meta or {}), order_id=order_id, dedupe_key=dedupe_key, priority=priority,
                  status="queued", attempts=0, next_attempt_at=not_before or utcnow(), created_at=utcnow())
    stmt = pg_insert(OpsOutbox).values(**values).returning(OpsOutbox.id)
    if dedupe_key:
        stmt = stmt.on_conflict_do_nothing(index_elements=[OpsOutbox.dedupe_key])
    return await db.scalar(stmt)


# ---------------------------------------------------------------- helpers
_TS_FIELDS = ("confirmed_at", "production_started_at", "shipped_at", "delivered_at")
_ORDER_FIELDS = ("status",) + _TS_FIELDS + ("tracking_number", "courier")


def _snapshot_order(order: Order) -> dict[str, Any]:
    out: dict[str, Any] = {}
    for f in _ORDER_FIELDS:
        v = getattr(order, f)
        out[f] = v.isoformat() if isinstance(v, datetime) else getattr(v, "value", v)
    return out


def _snapshot_state(state: OpsOrderState) -> dict[str, Any]:
    return {"stage": state.stage, "stage_since": state.stage_since.isoformat() if state.stage_since else None,
            "hold_reason": state.hold_reason, "held_from_stage": state.held_from_stage, "flags": dict(state.flags or {})}


def _parse_ts(v: Optional[str]) -> Optional[datetime]:
    return datetime.fromisoformat(v) if v else None


def set_order_status(order: Order, new_status: str, now: Optional[datetime] = None) -> bool:
    """Same timestamp semantics as OrderService.update_status. Returns True if orders.status changed.

    (update_status uses naive utcnow(); the columns are timestamptz, so an aware UTC value is equivalent.)
    """
    now = now or utcnow()
    old = getattr(order.status, "value", order.status)
    if old == new_status:
        return False
    status = OrderStatus(new_status)
    order.status = status
    order.updated_at = now
    if status == OrderStatus.CONFIRMED:
        order.confirmed_at = order.confirmed_at or now
    elif status == OrderStatus.IN_PRODUCTION:
        order.production_started_at = now
    elif status == OrderStatus.SHIPPED:
        order.shipped_at = now
    elif status == OrderStatus.DELIVERED:
        order.delivered_at = now
    return True


def _audit_status(db: AsyncSession, order: Order, old: str, new: str, actor: Actor, source: str) -> None:
    db.add(OrderAuditLog(order_id=order.id, action=OrderAuditAction.STATUS_CHANGED, agent_id=actor.agent_id,
                         description=f"Status changed: {old} → {new} (ops hub, {source}, {actor.name})"[:500],
                         old_value={"status": old}, new_value={"status": new}))


async def _load(db: AsyncSession, order_id: UUID) -> tuple[Optional[Order], Optional[Customer], Optional[OpsOrderState]]:
    """Lock the order row and its state row (in that order, everywhere, to avoid deadlocks)."""
    order = await db.scalar(select(Order).where(Order.id == order_id).with_for_update(of=Order)
                            .execution_options(populate_existing=True))
    if order is None:
        return None, None, None
    customer = await db.get(Customer, order.customer_id) if order.customer_id else None
    state = await db.scalar(select(OpsOrderState).where(OpsOrderState.order_id == order_id).with_for_update()
                            .execution_options(populate_existing=True))
    return order, customer, state


def _toast(t: Transition, to_stage: str, undo_s: int) -> str:
    """e.g. "Marked made ✓ → 💰 Balance Due · undo on card for 60 s"."""
    base = f"{t.toast or t.label} ✓"
    if t.to_stage.startswith("@"):  # destination was computed: say where it went
        emoji, word = stages.STAGE_LABELS.get(to_stage, ("", to_stage))
        base += f" → {emoji} {word.title()}"
    return base + (f" · undo on card for {undo_s} s" if undo_s else "")


async def _refuse(db: AsyncSession, commit: bool, result: ApplyResult) -> ApplyResult:
    """Nothing was written: end the transaction so the row locks taken by _load are released at once.
    (commit, not rollback: a rollback would expire every ORM object the caller still holds, e.g. the actor's staff.)"""
    if commit:
        await db.commit()
    return result


async def _finish(db: AsyncSession, commit: bool) -> None:
    if commit:
        await db.commit()
    else:
        await db.flush()


# ---------------------------------------------------------------- apply
async def apply(db: AsyncSession, order_id: UUID, transition: str, actor: Actor, *,
                params: Optional[Mapping[str, Any]] = None, source: str = "telegram",
                expected_version: Optional[int] = None, note: Optional[str] = None,
                overrides: Optional[Mapping[str, Any]] = None, commit: bool = True,
                now: Optional[datetime] = None) -> ApplyResult:
    """Perform one stage transition. Never raises for business refusals (see ApplyResult.code); raises (after a
    rollback when commit=True) only on unexpected errors, including an effect hook failure.

    expected_version: the version the tapper saw (callback_data). A mismatch returns code 'stale', no change.
    overrides: role overrides ({permission: roles}); pass `await config.role_overrides(db)` from handlers.
    commit=False: caller owns the transaction (flush only); used by the dashboard status path.
    """
    now = now or utcnow()
    p = dict(params or {})
    try:
        order, customer, state = await _load(db, order_id)
        if order is None:
            return await _refuse(db, commit, ApplyResult(False, "not_found", "Order not found", order_id=order_id, transition=transition))
        base = dict(order_id=order.id, order_number=order.order_number, transition=transition)
        if state is None or not state.live:
            return await _refuse(db, commit, ApplyResult(False, "not_live", "This order is not on the hub", **base))
        cur = dict(base, from_stage=state.stage, version=state.version)
        if expected_version is not None and expected_version != state.version:
            return await _refuse(db, commit, ApplyResult(False, "stale", "Card was updated, check again", **cur))
        facts = order_facts(order, customer)
        snap = StageState.of(state)
        t = stages.get(transition)
        verdict = stages.check(snap, facts, transition, p)
        if t is None or verdict.code == "unknown_transition":
            return await _refuse(db, commit, ApplyResult(False, "unknown_transition", verdict.message, **cur))
        allowed = (staff_mod.can(actor.staff, t.name, overrides) if actor.kind == "staff"
                   else actor.kind in ("system", "webhook") and t.auto)
        if not allowed:
            db.add(OpsOrderEvent(order_id=order.id, kind="denied", transition=t.name, from_stage=state.stage,
                                 to_stage=None, version=state.version, actor_staff_id=actor.staff_id,
                                 actor_kind=actor.kind, source=source, payload={"params": _jsonable(p)}, created_at=now))
            await _finish(db, commit)
            msg = staff_mod.denied_message(t.name, overrides) if actor.kind == "staff" else "Needs a person to confirm"
            return ApplyResult(False, "forbidden", msg, **cur)
        if not verdict.ok:
            return await _refuse(db, commit, ApplyResult(False, verdict.code, verdict.message, **cur))
        to_stage = verdict.to_stage or state.stage

        before = {"order": _snapshot_order(order), "state": _snapshot_state(state)}
        from_stage = state.stage
        # -- state
        state.flags = stages.apply_flags(t, state.flags or {}, p)
        if t.name in stages.REMEMBERS_ORIGIN:
            state.held_from_stage = from_stage if from_stage not in ("on_hold", "refund_requested") else state.held_from_stage
            state.hold_reason = str(p.get("reason") or note or "")[:500] or None
        elif from_stage in ("on_hold", "refund_requested") and to_stage not in ("on_hold", "refund_requested"):
            state.held_from_stage, state.hold_reason = None, None
        state.stage = to_stage
        if to_stage != from_stage:
            state.stage_since = now
        state.last_activity_at = now
        state.version = (state.version or 0) + 1
        if to_stage in stages.TERMINAL:
            state.live = to_stage != "cancelled" and state.live  # delivered stays visible until reconciliation retires it
        # -- order
        old_status = getattr(order.status, "value", order.status)
        new_status = stages.status_after(old_status, stages.STAGE_ORDER_STATUS.get(to_stage))
        status_changed = set_order_status(order, new_status, now)
        if t.name == "shipped":
            awb = p.get("awb") or (state.flags or {}).get("awb") or order.tracking_number
            courier = p.get("courier") or (state.flags or {}).get("awb_courier") or order.courier
            order.tracking_number, order.courier = awb, courier
            order.updated_at = now
        if status_changed:
            _audit_status(db, order, old_status, new_status, actor, source)
        undo_s = t.undo_window_s if actor.kind == "staff" else 0
        undo_until = now + timedelta(seconds=undo_s) if undo_s else None
        event = OpsOrderEvent(order_id=order.id, kind="transition", transition=t.name, from_stage=from_stage,
                              to_stage=to_stage, version=state.version, actor_staff_id=actor.staff_id,
                              actor_kind=actor.kind, source=source, note=note, created_at=now,
                              payload={"params": _jsonable(p), "before": before,
                                       "after": {"order": _snapshot_order(order), "state": _snapshot_state(state)},
                                       "undo_until": undo_until.isoformat() if undo_until else None})
        db.add(event)
        await db.flush()
        ctx = EffectContext(db=db, order=order, state=state, event=event, transition=t.name, actor=actor, params=p,
                            source=source, from_stage=from_stage, to_stage=to_stage, facts=order_facts(order, customer))
        await _run_effects((t.name, "*"), ctx)
        await _finish(db, commit)
        logger.info("ops transition", order=order.order_number, transition=t.name, from_stage=from_stage,
                    to_stage=to_stage, version=state.version, actor=actor.kind, source=source)
        return ApplyResult(True, "ok", _toast(t, to_stage, undo_s), order_id=order.id, order_number=order.order_number,
                           transition=t.name, from_stage=from_stage, to_stage=to_stage, version=state.version,
                           event_id=event.id, undo_until=undo_until)
    except Exception:
        if commit:
            await db.rollback()
        raise


# ---------------------------------------------------------------- undo
async def undo(db: AsyncSession, event_id: int, actor: Actor, *, source: str = "telegram",
               overrides: Optional[Mapping[str, Any]] = None, commit: bool = True,
               now: Optional[datetime] = None) -> ApplyResult:
    """Reverse one transition event within its undo window, only if nothing happened to the order since.

    Allowed for the same staff member who tapped, or anyone with 'undo_any' (founder). Restores the exact previous
    ops state and order fields (status, timestamps, tracking), bumps the version and appends an 'undo' event.
    """
    now = now or utcnow()
    try:
        ev = await db.get(OpsOrderEvent, event_id)
        if ev is None or ev.kind != "transition":
            return await _refuse(db, commit, ApplyResult(False, "undo_invalid", "Nothing to undo"))
        order, customer, state = await _load(db, ev.order_id)
        if order is None or state is None:
            return await _refuse(db, commit, ApplyResult(False, "undo_invalid", "Nothing to undo", order_id=ev.order_id))
        cur = dict(order_id=order.id, order_number=order.order_number, transition=ev.transition,
                   from_stage=state.stage, version=state.version)
        until = _parse_ts((ev.payload or {}).get("undo_until"))
        if until is None or now > until:
            return await _refuse(db, commit, ApplyResult(False, "undo_expired", "Too late to undo; use the board", **cur))
        if state.version != ev.version:
            return await _refuse(db, commit, ApplyResult(False, "undo_invalid", "Order changed since; undo not possible", **cur))
        same_person = actor.kind == "staff" and actor.staff_id is not None and actor.staff_id == ev.actor_staff_id
        if not same_person and not staff_mod.can(actor.staff, "undo_any", overrides):
            return await _refuse(db, commit, ApplyResult(False, "forbidden", "Only the person who tapped (or Founder) can undo", **cur))
        before = (ev.payload or {}).get("before") or {}
        bs, bo = before.get("state") or {}, before.get("order") or {}
        from_stage = state.stage
        state.stage = bs.get("stage", ev.from_stage)
        state.stage_since = _parse_ts(bs.get("stage_since")) or now
        state.hold_reason, state.held_from_stage = bs.get("hold_reason"), bs.get("held_from_stage")
        state.flags = dict(bs.get("flags") or {})
        state.live = True
        state.last_activity_at = now
        state.version += 1
        old_status = getattr(order.status, "value", order.status)
        if bo:
            order.status = OrderStatus(bo["status"])
            for f in _TS_FIELDS:
                setattr(order, f, _parse_ts(bo.get(f)))
            order.tracking_number, order.courier = bo.get("tracking_number"), bo.get("courier")
            order.updated_at = now
            if old_status != bo["status"]:
                _audit_status(db, order, old_status, bo["status"], actor, source + " undo")
        event = OpsOrderEvent(order_id=order.id, kind="undo", transition=ev.transition, from_stage=from_stage,
                              to_stage=state.stage, version=state.version, actor_staff_id=actor.staff_id,
                              actor_kind=actor.kind, source=source, payload={"undoes": ev.id}, created_at=now)
        db.add(event)
        await db.flush()
        ctx = EffectContext(db=db, order=order, state=state, event=event, transition="undo", actor=actor, params={},
                            source=source, from_stage=from_stage, to_stage=state.stage,
                            facts=order_facts(order, customer), extra={"undone_event_id": ev.id})
        await _run_effects(("undo",), ctx)
        await _finish(db, commit)
        return ApplyResult(True, "ok", "Undone ↩️", order_id=order.id, order_number=order.order_number,
                           transition=ev.transition, from_stage=from_stage, to_stage=state.stage,
                           version=state.version, event_id=event.id)
    except Exception:
        if commit:
            await db.rollback()
        raise


# ---------------------------------------------------------------- adopt and record
async def adopt(db: AsyncSession, order_id: UUID, actor: Actor, *, stage: Optional[str] = None,
                flags: Optional[Mapping[str, Any]] = None, source: str = "system", commit: bool = True,
                now: Optional[datetime] = None) -> ApplyResult:
    """Make an order hub-live (intake / triage). Stage defaults to stages.infer_stage(facts). Idempotent: an order
    already in the hub is returned unchanged (code 'ok', message 'Already on the hub'). Never changes orders.*"""
    now = now or utcnow()
    try:
        order, customer, state = await _load(db, order_id)
        if order is None:
            return await _refuse(db, commit, ApplyResult(False, "not_found", "Order not found", order_id=order_id))
        if state is not None and state.live:
            return await _refuse(db, commit, ApplyResult(True, "ok", "Already on the hub", order_id=order.id,
                                                         order_number=order.order_number, to_stage=state.stage,
                                                         version=state.version))
        facts = order_facts(order, customer)
        target = stage or stages.infer_stage(facts, flags)
        if target not in stages.ALL_STAGES:
            return await _refuse(db, commit, ApplyResult(False, "wrong_stage", f"Unknown stage {target!r}", order_id=order.id))
        if state is None:
            state = OpsOrderState(order_id=order.id, stage=target, stage_since=now, live=True, last_activity_at=now,
                                  version=1, flags=dict(flags or {}), created_at=now)
            db.add(state)
        else:  # re-adopting a retired order
            state.stage, state.stage_since, state.live, state.last_activity_at = target, now, True, now
            state.flags = {**dict(state.flags or {}), **dict(flags or {})}
            state.version += 1
        event = OpsOrderEvent(order_id=order.id, kind="transition", transition="adopt", from_stage=None, to_stage=target,
                              version=state.version, actor_staff_id=actor.staff_id, actor_kind=actor.kind,
                              source=source, payload={"adopted": True, "inferred": stage is None}, created_at=now)
        db.add(event)
        await db.flush()
        ctx = EffectContext(db=db, order=order, state=state, event=event, transition="adopt", actor=actor, params={},
                            source=source, from_stage=None, to_stage=target, facts=facts)
        await _run_effects(("adopt",), ctx)
        await _finish(db, commit)
        return ApplyResult(True, "ok", "Added to the hub", order_id=order.id, order_number=order.order_number,
                           transition="adopt", to_stage=target, version=state.version, event_id=event.id)
    except Exception:
        if commit:
            await db.rollback()
        raise


async def record(db: AsyncSession, order_id: UUID, kind: str, actor: Actor, *, source: str = "telegram",
                 note: Optional[str] = None, payload: Optional[Mapping[str, Any]] = None, commit: bool = True,
                 now: Optional[datetime] = None) -> int:
    """Append a non-transition event (note, photo, file, payment, shipment, message_link, assignment) and touch
    last_activity_at if the order is hub-live. Permission checks are the caller's (staff.can(staff, 'note'))."""
    now = now or utcnow()
    try:
        state = await db.scalar(select(OpsOrderState).where(OpsOrderState.order_id == order_id).with_for_update())
        if state is not None:
            state.last_activity_at = now
        event = OpsOrderEvent(order_id=order_id, kind=kind, actor_staff_id=actor.staff_id, actor_kind=actor.kind,
                              source=source, note=note, payload=_jsonable(dict(payload or {})),
                              version=state.version if state is not None else None, created_at=now)
        db.add(event)
        await db.flush()
        await _finish(db, commit)
        return event.id
    except Exception:
        if commit:
            await db.rollback()
        raise


# ---------------------------------------------------------------- dashboard status path
async def record_dashboard_status_change(db: AsyncSession, order: Order, old_status: str, new_status: str, *,
                                         agent_id: Optional[UUID], note: Optional[str] = None,
                                         now: Optional[datetime] = None) -> None:
    """Called by OrderService.update_status / add_tracking BEFORE their commit (same transaction, flush only).

    Always writes the order_audit_logs status_changed row (it was missing). Writes an ops_order_events row
    (source=dashboard) and, if the order is hub-live and hub.flags.dashboard_sync, moves its stage per
    stages.stage_for_dashboard_status. The ops part runs in a SAVEPOINT: if the ops tables are absent (code shipped
    before the migration) or anything fails there, the status change itself still succeeds.
    """
    now = now or utcnow()
    if old_status == new_status:
        return
    staff = None
    try:
        async with db.begin_nested():
            if agent_id is not None:
                staff = await staff_mod.get_by_agent_id(db, agent_id)
    except Exception as e:  # ops tables missing: audit only
        logger.warning("ops dashboard hook: staff lookup skipped", error=type(e).__name__)
    actor = Actor(kind="staff" if staff else "agent", staff=staff, agent_id=agent_id)
    _audit_status(db, order, old_status, new_status, actor, "dashboard")
    try:
        async with db.begin_nested():
            from app.services.ops import config as ops_config
            state = await db.scalar(select(OpsOrderState).where(OpsOrderState.order_id == order.id).with_for_update())
            from_stage = state.stage if state is not None else None
            to_stage = None
            if state is not None and state.live and (await ops_config.hub(db)).flag("dashboard_sync"):
                to_stage = stages.stage_for_dashboard_status(new_status, state.stage)
                if to_stage:
                    state.stage, state.stage_since = to_stage, now
                    if to_stage == "cancelled":
                        state.live = False
                state.version += 1
                state.last_activity_at = now
            db.add(OpsOrderEvent(order_id=order.id, kind="status_change", transition=None, from_stage=from_stage,
                                 to_stage=to_stage or from_stage, version=state.version if state is not None else None,
                                 actor_staff_id=staff.id if staff else None, actor_kind=actor.kind, source="dashboard",
                                 note=note, created_at=now,
                                 payload={"order_status": {"from": old_status, "to": new_status},
                                          "agent_id": str(agent_id) if agent_id else None}))
            await db.flush()
    except Exception as e:
        logger.warning("ops dashboard hook: ops event skipped", order_id=str(order.id), error=type(e).__name__)


def _jsonable(value: Any) -> Any:
    from decimal import Decimal
    if isinstance(value, Mapping):
        return {str(k): _jsonable(v) for k, v in value.items()}
    if isinstance(value, (list, tuple, set)):
        return [_jsonable(v) for v in value]
    if isinstance(value, (Decimal, UUID)):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    return value
