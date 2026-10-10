"""Read-only, brand-scoped order context shared by the inbox and order navigation.

Customer identity is the persisted foreign key. Names, message text and phone
suffixes must never be used to infer ownership of an order.
"""
from decimal import Decimal
from uuid import UUID

from sqlalchemy import and_, case, func, select, tuple_
from sqlalchemy.orm import selectinload

from app.models import Brand, Channel, Conversation, ConversationChannel
from app.models.order import Order, OrderStatus, PaymentStatus

CLOSED = {OrderStatus.CANCELLED.value, OrderStatus.REFUNDED.value}
FULFILLMENT = {
    OrderStatus.DESIGN_APPROVED.value, OrderStatus.IN_PRODUCTION.value,
    OrderStatus.QUALITY_CHECK.value, OrderStatus.READY_TO_SHIP.value,
    OrderStatus.SHIPPED.value, OrderStatus.DELIVERED.value,
}


def empty_order_context():
    return dict(total_orders=0, purchased_orders=0, active_orders=0,
                pending_orders=0, latest_order=None, primary_order=None)


def _value(value):
    return getattr(value, "value", value)


def compact_order(row):
    paid = Decimal(row.advance_paid or 0) + Decimal(row.balance_paid or 0)
    amount = Decimal(row.amount or 0)
    status = _value(row.status)
    return {
        "id": str(row.id), "order_number": row.order_number,
        "status": status, "payment_status": _value(row.payment_status),
        "amount": str(amount), "paid_amount": str(paid),
        "balance_due": str(Decimal(0) if status in CLOSED or _value(row.payment_status) == PaymentStatus.REFUNDED.value else max(Decimal(0), amount - paid)),
        "needs_payment_verification": bool(row.awaiting_payment_verification) and status not in CLOSED,
        "has_payment_proof": bool(getattr(row,'has_payment_proof',False)),
        "payment_screenshot_verification_needed": bool(getattr(row,'payment_screenshot_verification_needed',False)) and status not in CLOSED,
        "created_at": row.created_at.isoformat() if row.created_at else None,
    }


def is_purchased(order):
    """A pending payment screenshot alone never makes someone a buyer."""
    if order["status"] in CLOSED or order["payment_status"] == PaymentStatus.REFUNDED.value:
        return False
    if order["needs_payment_verification"]:
        return False
    return (
        order["payment_status"] in {PaymentStatus.ADVANCE_PAID.value, PaymentStatus.FULLY_PAID.value}
        and Decimal(order["paid_amount"]) > 0
    ) or order["payment_status"] == PaymentStatus.COD.value or order["status"] in FULFILLMENT


async def batch_order_context(db, pairs: list[tuple[UUID, UUID]]):
    """One narrow query for a displayed page, without ORM relationship loads."""
    pairs = list(dict.fromkeys((c, b) for c, b in pairs if c and b))
    contexts = {pair: empty_order_context() for pair in pairs}
    if not pairs:
        return contexts
    result = await db.execute(
        select(Order.id, Order.customer_id, Order.brand_id, Order.order_number,
               Order.status, Order.payment_status, Order.amount, Order.advance_paid,
               Order.balance_paid, Order.awaiting_payment_verification, Order.created_at,
               Order.has_payment_proof, Order.payment_screenshot_verification_needed)
        .where(tuple_(Order.customer_id, Order.brand_id).in_(pairs))
        .order_by(Order.created_at.desc(), Order.id.desc())
    )
    ranks = {}
    for row in result.all():
        key = (row.customer_id, row.brand_id)
        context = contexts[key]
        item = compact_order(row)
        purchased = is_purchased(item)
        active = purchased and item["status"] != OrderStatus.DELIVERED.value
        pending = not purchased and item["status"] not in CLOSED and item["payment_status"] != PaymentStatus.REFUNDED.value
        context["total_orders"] += 1
        context["purchased_orders"] += int(purchased)
        context["active_orders"] += int(active)
        context["pending_orders"] += int(pending)
        if context["latest_order"] is None:
            context["latest_order"] = item
        # The most recent unfinished purchase is more useful than an abandoned
        # checkout created afterwards. Prefer history only after active work.
        rank = 4 if item['payment_screenshot_verification_needed'] else 3 if active else 2 if purchased else 1 if pending else 0
        if key not in ranks or rank > ranks[key]:
            context["primary_order"] = item
            ranks[key] = rank
    return contexts


async def list_customer_orders(db, customer_id: UUID, brand_id: UUID | None = None):
    query = select(Order).where(Order.customer_id == customer_id).options(
        selectinload(Order.customer), selectinload(Order.created_by_agent),
        selectinload(Order.brand), selectinload(Order.shipment),
    )
    if brand_id is not None:
        query = query.where(Order.brand_id == brand_id)
    result = await db.execute(query.order_by(Order.created_at.desc(), Order.id.desc()))
    return list(result.scalars().all())


async def order_conversation_context(db, order):
    """Resolve existing chats without creating a chat or changing order routing."""
    response = {
        "order_id": str(order.id), "customer_id": str(order.customer_id),
        "brand_slug": None, "conversation_id": None, "candidates": [], "ambiguous": False,
    }
    if not order.brand_id:
        return response
    response["brand_slug"] = (await db.execute(select(Brand.slug).where(Brand.id == order.brand_id))).scalar_one_or_none()
    result = await db.execute(
        select(Conversation.id, Conversation.channel, Conversation.channel_id,
               Channel.display_phone_number,
               func.coalesce(Conversation.last_customer_message_at, Conversation.started_at).label("last_message_at"))
        .join(Channel, Conversation.channel_id == Channel.id)
        .where(Conversation.customer_id == order.customer_id,
               Conversation.brand_id == order.brand_id, Channel.brand_id == order.brand_id,
               Channel.is_active.is_(True), Conversation.channel == Channel.channel_type)
        .order_by(func.coalesce(Conversation.last_customer_message_at, Conversation.started_at).desc(),
                  Conversation.started_at.desc(), Conversation.id.desc())
    )
    rows = result.all()
    explicit = next((r for r in rows if r.id == order.conversation_id), None)
    preferred = [explicit] if explicit else [r for r in rows if r.channel == ConversationChannel.WHATSAPP]
    if not preferred:
        preferred = rows
    # Historical sessions on one number collapse to its most recent session.
    channels = {}
    for row in preferred:
        channels.setdefault(row.channel_id, row)
    response["candidates"] = [{
        "conversation_id": str(r.id), "channel": _value(r.channel),
        "channel_name": r.display_phone_number or _value(r.channel),
        "last_message_at": r.last_message_at.isoformat() if r.last_message_at else None,
    } for r in channels.values()]
    response["ambiguous"] = len(channels) > 1
    if len(channels) == 1:
        response["conversation_id"] = response["candidates"][0]["conversation_id"]
    return response


async def batch_customer_totals(db, customer_ids):
    """Global customer-profile totals, in one query for the displayed customers.

    Spend represents recorded, verified receipts, not unpaid order values.
    Brand-specific inbox context intentionally uses batch_order_context instead.
    """
    customer_ids = list(dict.fromkeys(customer_ids))
    totals = {customer_id: {"total_orders": 0, "total_spent": "0"} for customer_id in customer_ids}
    if not customer_ids:
        return totals
    paid = func.coalesce(Order.advance_paid, 0) + func.coalesce(Order.balance_paid, 0)
    verified = and_(
        Order.payment_status.in_([PaymentStatus.ADVANCE_PAID, PaymentStatus.FULLY_PAID, PaymentStatus.COD]),
        Order.awaiting_payment_verification.is_(False),
        Order.status.notin_([OrderStatus.CANCELLED, OrderStatus.REFUNDED]), paid > 0,
    )
    rows = (await db.execute(
        select(Order.customer_id, func.count(Order.id).label("total_orders"),
               func.coalesce(func.sum(case((verified, paid), else_=0)), 0).label("total_spent"))
        .where(Order.customer_id.in_(customer_ids)).group_by(Order.customer_id)
    )).all()
    for row in rows:
        totals[row.customer_id] = {"total_orders": row.total_orders, "total_spent": str(row.total_spent)}
    return totals
