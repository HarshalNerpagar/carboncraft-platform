"""Core read models for the hub: order facts, search, queues, timelines, my tasks. Read-only (no writes, no commits).

Money: balance = amount − advance_paid − balance_paid (Order.balance_due). Verified in payment_service: a FULL
payment sets advance_paid = amount, an ADVANCE sets advance_paid, a BALANCE adds to balance_paid; record_cod sets
advance_paid = amount. A COD order (payment_status 'cod') may ship with a balance (collected on delivery).
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Any, Optional
from uuid import UUID

from sqlalchemy import Select, and_, case, func, literal, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.customer import Customer
from app.models.ops import OpsOrderEvent, OpsOrderState, OpsStaff
from app.models.order import Order
from app.services.ops import stages
from app.services.ops.stages import FOUNDER, OrderFacts, StageState


def _v(x: Any) -> Any:
    return getattr(x, "value", x)


def order_facts(order: Order, customer: Optional[Customer] = None) -> OrderFacts:
    """Snapshot an ORM Order. `customer` is used if given or already loaded on the order (never lazy-loads)."""
    cust = customer if customer is not None else order.__dict__.get("customer")
    phone = (getattr(cust, "phone", None) if cust is not None else None) or order.shipping_phone
    name = (getattr(cust, "name", None) if cust is not None else None) or order.shipping_name
    return OrderFacts(
        order_id=order.id, order_number=order.order_number, status=_v(order.status), payment_status=_v(order.payment_status),
        currency=order.currency or "INR", amount=order.amount or Decimal("0"), advance_paid=order.advance_paid or Decimal("0"),
        balance_paid=order.balance_paid or Decimal("0"), service_type=_v(order.service_type) or "diy",
        card_details_submitted=order.card_details_submitted_at is not None, tracking_number=order.tracking_number,
        courier=order.courier, pickup_requested=bool(order.pickup_requested), shipping_country=order.shipping_country or "IN",
        customer_name=name, phone=phone, card_type=_v(order.card_type), card_design=order.card_design,
        card_quantity=order.card_quantity, created_at=order.created_at, confirmed_at=order.confirmed_at)


# ---------------------------------------------------------------- phones and codes
_CODE_FULL = re.compile(r"^[A-Za-z]{2,3}-?\d{4}-?\d{1,4}$")
_CODE_TAIL = re.compile(r"^\d{4}-\d{1,4}$|^#?\d{3,4}$")


def phone_digits(text: str) -> Optional[str]:
    """Last 10 digits of a phone typed any way (+91 98xxx xxxxx, 098..., 9198...). None if fewer than 10 digits."""
    digits = re.sub(r"\D", "", text or "")
    if len(digits) < 10:
        return None
    return digits[-10:]


def canonical_phone(text: str) -> Optional[str]:
    """'+91XXXXXXXXXX' style storage form (app.utils.phone rules) or None."""
    from app.utils.phone import normalize_phone_for_db
    try:
        return normalize_phone_for_db(text)
    except (ValueError, TypeError):
        return None


def classify_query(text: str) -> tuple[str, str]:
    """('code'|'phone'|'name'|'empty', normalised value)."""
    q = (text or "").strip()
    if not q:
        return "empty", ""
    compact = q.replace(" ", "")
    if _CODE_FULL.match(compact):
        m = re.match(r"^([A-Za-z]{2,3})-?(\d{4})-?(\d{1,4})$", compact)
        assert m
        return "code", f"{m.group(1).upper()}-{m.group(2)}-{m.group(3).zfill(4)}"
    if _CODE_TAIL.match(compact):
        return "code", compact.lstrip("#")
    if phone_digits(q) and not re.search(r"[A-Za-z]", q):
        return "phone", phone_digits(q) or ""
    if re.search(r"[^\W\d_]", q) and len(q) >= 2:
        return "name", q
    return "empty", q


def _like_escape(s: str) -> str:
    return s.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def _last10(col: Any) -> Any:
    return func.right(func.regexp_replace(col, r"\D", "", "g"), 10)


@dataclass(frozen=True)
class OrderHit:
    order_id: UUID
    order_number: Optional[str]
    customer_name: Optional[str]
    phone: Optional[str]
    status: str
    stage: Optional[str]
    live: bool
    created_at: Optional[datetime]


async def find_orders(db: AsyncSession, query: str, *, live_only: bool = False, limit: int = 10) -> list[OrderHit]:
    """Search by order code (CC-2611-0042, 2611-0042, 0042), phone (any format, last 10 digits) or name.

    Hub-live orders first, then newest first.
    """
    kind, value = classify_query(query)
    if kind == "empty":
        return []
    q: Select = (select(Order.id, Order.order_number, func.coalesce(Customer.name, Order.shipping_name),
                        func.coalesce(Customer.phone, Order.shipping_phone), Order.status, OpsOrderState.stage,
                        func.coalesce(OpsOrderState.live, literal(False)), Order.created_at)
                 .join(Customer, Customer.id == Order.customer_id, isouter=True)
                 .join(OpsOrderState, OpsOrderState.order_id == Order.id, isouter=True))
    if kind == "code":
        if "-" in value and re.match(r"^[A-Z]", value):
            q = q.where(func.upper(Order.order_number) == value)
        else:
            tail = value if "-" in value else value.zfill(4)
            q = q.where(Order.order_number.ilike("%-" + _like_escape(tail), escape="\\"))
    elif kind == "phone":
        q = q.where(or_(_last10(Customer.phone) == value, _last10(Order.shipping_phone) == value))
    else:
        pat = "%" + _like_escape(value) + "%"
        q = q.where(or_(Customer.name.ilike(pat, escape="\\"), Order.shipping_name.ilike(pat, escape="\\")))
    if live_only:
        q = q.where(OpsOrderState.live.is_(True))
    q = q.order_by(func.coalesce(OpsOrderState.live, literal(False)).desc(), Order.created_at.desc()).limit(limit)
    rows = (await db.execute(q)).all()
    return [OrderHit(order_id=r[0], order_number=r[1], customer_name=r[2], phone=r[3], status=_v(r[4]), stage=r[5],
                     live=bool(r[6]), created_at=r[7]) for r in rows]


async def order_by_number(db: AsyncSession, order_number: str) -> Optional[Order]:
    return await db.scalar(select(Order).where(func.upper(Order.order_number) == order_number.strip().upper()))


# ---------------------------------------------------------------- state
async def get_state(db: AsyncSession, order_id: UUID, *, for_update: bool = False) -> Optional[OpsOrderState]:
    q = select(OpsOrderState).where(OpsOrderState.order_id == order_id)
    if for_update:
        q = q.with_for_update()
    return await db.scalar(q)


async def is_hub_live(db: AsyncSession, order_id: UUID) -> bool:
    return bool(await db.scalar(select(OpsOrderState.live).where(OpsOrderState.order_id == order_id)))


async def facts_for(db: AsyncSession, order_id: UUID) -> Optional[tuple[Order, OrderFacts, Optional[OpsOrderState]]]:
    """(order, facts, state) for one order, or None."""
    row = (await db.execute(select(Order, Customer).join(Customer, Customer.id == Order.customer_id, isouter=True)
                            .where(Order.id == order_id))).first()
    if row is None:
        return None
    order, customer = row
    return order, order_facts(order, customer), await get_state(db, order_id)


# ---------------------------------------------------------------- queues
@dataclass(frozen=True)
class QueueItem:
    order_id: UUID
    order_number: Optional[str]
    stage: str
    stage_since: datetime
    version: int
    customer_name: Optional[str]
    phone: Optional[str]
    assignee_staff_id: Optional[UUID]
    due_at: Optional[datetime]
    hold_reason: Optional[str]
    flags: dict[str, Any] = field(default_factory=dict)


def _queue_select() -> Select:
    return (select(OpsOrderState, Order.order_number, func.coalesce(Customer.name, Order.shipping_name),
                   func.coalesce(Customer.phone, Order.shipping_phone))
            .join(Order, Order.id == OpsOrderState.order_id)
            .join(Customer, Customer.id == Order.customer_id, isouter=True)
            .where(OpsOrderState.live.is_(True)))


def _item(row: Any) -> QueueItem:
    st, number, name, phone = row
    return QueueItem(order_id=st.order_id, order_number=number, stage=st.stage, stage_since=st.stage_since,
                     version=st.version, customer_name=name, phone=phone, assignee_staff_id=st.assignee_staff_id,
                     due_at=st.due_at, hold_reason=st.hold_reason, flags=dict(st.flags or {}))


async def queue(db: AsyncSession, stage: str, *, limit: int = 100) -> list[QueueItem]:
    """Live orders in one stage, oldest first (the work queue of a topic)."""
    rows = (await db.execute(_queue_select().where(OpsOrderState.stage == stage)
                             .order_by(OpsOrderState.stage_since).limit(limit))).all()
    return [_item(r) for r in rows]


async def counts_by_stage(db: AsyncSession) -> dict[str, int]:
    rows = (await db.execute(select(OpsOrderState.stage, func.count()).where(OpsOrderState.live.is_(True))
                             .group_by(OpsOrderState.stage))).all()
    return {s: n for s, n in rows}


async def my_tasks(db: AsyncSession, staff: OpsStaff, *, limit: int = 50) -> list[QueueItem]:
    """Live orders assigned to this person, or waiting in a stage their role owns (stages.STAGE_OWNER_ROLES).
    Assigned to them first, then due soonest."""
    roles = set(staff.roles or ())
    owned = [s for s, owners in stages.STAGE_OWNER_ROLES.items() if roles & set(owners)]
    if FOUNDER in roles:
        owned = sorted(set(owned) | {"on_hold", "refund_requested"})
    cond = OpsOrderState.assignee_staff_id == staff.id
    if owned:
        cond = or_(cond, and_(OpsOrderState.stage.in_(owned), OpsOrderState.assignee_staff_id.is_(None)))
    mine_first = case((OpsOrderState.assignee_staff_id == staff.id, 0), else_=1)
    rows = (await db.execute(_queue_select().where(cond)
                             .order_by(mine_first, OpsOrderState.due_at.asc().nulls_last(), OpsOrderState.stage_since)
                             .limit(limit))).all()
    return [_item(r) for r in rows]


# ---------------------------------------------------------------- timeline
@dataclass(frozen=True)
class TimelineEntry:
    id: int
    kind: str
    transition: Optional[str]
    from_stage: Optional[str]
    to_stage: Optional[str]
    actor_kind: str
    actor_name: Optional[str]
    source: str
    note: Optional[str]
    payload: dict[str, Any]
    created_at: datetime


async def timeline(db: AsyncSession, order_id: UUID, *, limit: int = 100) -> list[TimelineEntry]:
    """Events of one order, oldest first (the newest `limit`)."""
    rows = (await db.execute(select(OpsOrderEvent, OpsStaff.display_name)
                             .join(OpsStaff, OpsStaff.id == OpsOrderEvent.actor_staff_id, isouter=True)
                             .where(OpsOrderEvent.order_id == order_id)
                             .order_by(OpsOrderEvent.id.desc()).limit(limit))).all()
    out = [TimelineEntry(id=e.id, kind=e.kind, transition=e.transition, from_stage=e.from_stage, to_stage=e.to_stage,
                         actor_kind=e.actor_kind, actor_name=name, source=e.source, note=e.note,
                         payload=dict(e.payload or {}), created_at=e.created_at) for e, name in rows]
    return list(reversed(out))


def stage_state(state: OpsOrderState) -> StageState:
    return StageState.of(state)
