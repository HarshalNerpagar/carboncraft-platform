"""Which orders are on the hub (plugin): intake of new paid orders, cutover triage, deterministic auto-advance.

- Flag `intake`: each minute, adopt orders paid (or COD) since hub.cutover_date that are not on the hub yet, at the
  stage stages.infer_stage() gives. engine.adopt runs the 'adopt' effect, so flows posts their first card.
- Flag `auto_advance`: each minute, move hub-live orders whose DB facts already prove the next step (money verified
  by a human or Razorpay, details submitted): awaiting_payment → paid, awaiting_details → details,
  awaiting_balance → bal_paid, made → settle. Only `auto` transitions, as Actor.system(), with expected_version.
- Cutover triage (founder): cutover_candidates(db, days=21) lists live candidates with an inferred stage; the board
  renders them; adopt_many() adopts the ones the founder confirms (optionally at a corrected stage).
"""
from __future__ import annotations

from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Iterable, Optional, Sequence
from uuid import UUID

import structlog
from sqlalchemy import exists, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.customer import Customer
from app.models.ops import OpsOrderState
from app.models.order import Order, OrderStatus, PaymentStatus
from app.models.payment import Payment, PaymentType, TransactionStatus
from app.services.ops import config, engine, flows, queries, stages

logger = structlog.get_logger(__name__)

MAX_ADOPT_PER_TICK = 10
MAX_ADVANCE_PER_TICK = 20
NOT_LIVE_STATUSES = (OrderStatus.CANCELLED, OrderStatus.REFUNDED, OrderStatus.SHIPPED, OrderStatus.DELIVERED)
PAID_STATUSES = (PaymentStatus.ADVANCE_PAID, PaymentStatus.FULLY_PAID, PaymentStatus.COD)


@dataclass(frozen=True)
class Candidate:
    order_id: UUID
    order_number: Optional[str]
    customer_name: Optional[str]
    phone: Optional[str]
    status: str
    payment_status: str
    inferred_stage: str
    created_at: Optional[datetime]
    age_days: int


def _cutover_start(value: Optional[str]) -> Optional[datetime]:
    """hub.cutover_date (ISO date or datetime) → aware UTC datetime at 00:00 IST of that date."""
    if not value:
        return None
    try:
        if len(value) <= 10:
            d = date.fromisoformat(value)
            return datetime.combine(d, time(0, 0), tzinfo=flows.IST).astimezone(timezone.utc)
        dt = datetime.fromisoformat(value)
        return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)
    except ValueError:
        return None


def _paid_clause():
    return or_(Order.advance_paid > 0, Order.balance_paid > 0, Order.payment_status.in_(PAID_STATUSES))


def _not_on_hub():
    return ~exists().where(OpsOrderState.order_id == Order.id)


async def new_since_cutover(db: AsyncSession, since: datetime, *, limit: int = MAX_ADOPT_PER_TICK) -> list[UUID]:
    """Paid orders not on the hub whose order, confirmation or a verified payment is on/after `since`."""
    recent_payment = exists().where(Payment.order_id == Order.id, Payment.status == TransactionStatus.SUCCESS,
                                    Payment.payment_type != PaymentType.REFUND, Payment.verified_at >= since)
    q = (select(Order.id).where(_paid_clause(), _not_on_hub(), Order.status.notin_(NOT_LIVE_STATUSES),
                                Order.order_number.is_not(None),
                                or_(Order.created_at >= since, Order.confirmed_at >= since, recent_payment))
         .order_by(Order.created_at).limit(limit))
    return list((await db.scalars(q)).all())


async def adopt_new(db: AsyncSession, now: Optional[datetime] = None) -> list[engine.ApplyResult]:
    hub = await config.hub(db)
    if not (hub.enabled and hub.flag("intake")):
        return []
    since = _cutover_start(hub.cutover_date)
    if since is None:
        return []
    out = []
    for oid in await new_since_cutover(db, since):
        out.append(await engine.adopt(db, oid, engine.Actor.system(), source="system", now=now))
    return out


async def cutover_candidates(db: AsyncSession, days: int = 21, *, limit: int = 300,
                             now: Optional[datetime] = None) -> list[Candidate]:
    """Live orders (paid or COD, not shipped/closed, not on the hub) touched in the last `days`, oldest first,
    with the stage the hub would start them at. Read-only."""
    now = now or engine.utcnow()
    since = now - timedelta(days=days)
    rows = (await db.execute(select(Order, Customer).join(Customer, Customer.id == Order.customer_id, isouter=True)
                             .where(_paid_clause(), _not_on_hub(), Order.status.notin_(NOT_LIVE_STATUSES),
                                    Order.order_number.is_not(None),
                                    or_(Order.created_at >= since, Order.updated_at >= since,
                                        Order.confirmed_at >= since))
                             .order_by(Order.created_at).limit(limit))).all()
    out = []
    for order, customer in rows:
        facts = queries.order_facts(order, customer)
        out.append(Candidate(order_id=order.id, order_number=order.order_number, customer_name=facts.customer_name,
                             phone=facts.phone, status=facts.status, payment_status=facts.payment_status,
                             inferred_stage=stages.infer_stage(facts),
                             created_at=order.created_at,
                             age_days=(now - order.created_at).days if order.created_at else 0))
    return out


async def adopt_many(db: AsyncSession, items: Iterable[tuple[UUID, Optional[str]]], actor: engine.Actor, *,
                     source: str = "board") -> list[engine.ApplyResult]:
    """Adopt (order_id, stage or None = inferred) pairs, one transaction each. Founder-triggered (cutover triage)."""
    out = []
    for order_id, stage in items:
        if stage is not None and stage not in stages.ALL_STAGES:
            out.append(engine.ApplyResult(False, "wrong_stage", f"Unknown stage {stage!r}", order_id=order_id))
            continue
        out.append(await engine.adopt(db, order_id, actor, stage=stage, source=source))
    return out


# ---------------------------------------------------------------- auto-advance
AUTO_STEPS: dict[str, str] = {"awaiting_payment": "paid", "awaiting_details": "details", "awaiting_balance": "bal_paid",
                              "made": "settle"}


def next_auto(stage: str, facts: stages.OrderFacts, state: stages.StageState) -> Optional[str]:
    """The auto transition the facts already justify (pure)."""
    name = AUTO_STEPS.get(stage)
    if name is None:
        return None
    return name if stages.check(state, facts, name, {}).ok else None


async def auto_advance(db: AsyncSession, now: Optional[datetime] = None) -> list[engine.ApplyResult]:
    hub = await config.hub(db)
    if not (hub.enabled and hub.flag("auto_advance")):
        return []
    rows = (await db.execute(select(OpsOrderState.order_id).where(
        OpsOrderState.live.is_(True), OpsOrderState.stage.in_(list(AUTO_STEPS))).order_by(OpsOrderState.stage_since)
        .limit(200))).all()
    out = []
    for (oid,) in rows:
        if len(out) >= MAX_ADVANCE_PER_TICK:
            break
        got = await queries.facts_for(db, oid)
        if got is None or got[2] is None:
            continue
        _, facts, state = got
        name = next_auto(state.stage, facts, stages.StageState.of(state))
        if name is None:
            continue
        out.append(await engine.apply(db, oid, name, engine.Actor.system(), source="system",
                                      expected_version=state.version, now=now))
    await db.commit()
    return out


async def run_minute(db: AsyncSession, now: Optional[datetime] = None) -> None:
    await adopt_new(db, now)
    await auto_advance(db, now)
    await db.commit()


def register() -> None:
    flows.every_minute("intake", run_minute)


__all__ = ["Candidate", "cutover_candidates", "adopt_many", "adopt_new", "new_since_cutover", "auto_advance",
           "next_auto", "run_minute", "register"]
