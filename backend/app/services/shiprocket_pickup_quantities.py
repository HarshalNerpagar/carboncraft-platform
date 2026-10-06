"""Persisted full-service card quantities, never an assumed parcel/item count."""
from sqlalchemy import func, or_, select
from app.models.order import Order, ServiceType
from app.models.order_item import OrderItem


def card_lines():
    # Explicit card lines only: a doorstep fee is not another incoming card.
    return select(OrderItem.order_id.label('order_id'), func.sum(OrderItem.quantity).label('cards')).where(
        OrderItem.quantity > 0, func.lower(OrderItem.product_name).like('%card%'),
        or_(OrderItem.product_sku.is_(None), OrderItem.product_sku != 'CC-PICKUP'),
        ~func.lower(OrderItem.product_name).like('%pickup%')).group_by(OrderItem.order_id).subquery()


def card_quantities():
    lines = card_lines()
    return select(Order.id.label('order_id'), func.coalesce(Order.card_quantity, lines.c.cards).label('cards'))\
        .outerjoin(lines, lines.c.order_id == Order.id).where(Order.service_type == ServiceType.FULL_SERVICE).subquery()


async def expected_card_counts(db, order_ids):
    if not order_ids:
        return {}
    quantities = card_quantities()
    return dict((await db.execute(select(quantities.c.order_id, quantities.c.cards)
        .where(quantities.c.order_id.in_(order_ids)))).all())
