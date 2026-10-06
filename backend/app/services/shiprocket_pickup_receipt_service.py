"""Explicit staff receipt recording; never changes carrier or outbound order status."""
from datetime import datetime, timezone
from uuid import UUID
from fastapi import HTTPException
from sqlalchemy import select
from app.models.order import Order, OrderStatus
from app.models.order_audit_log import OrderAuditAction, OrderAuditLog
from app.models.shiprocket_pickup import ShiprocketPickupIntent as Intent
from app.models.shiprocket_pickup_receipt import ShiprocketPickupReceipt as Receipt


def receipt_view(receipt):
    return {'received_at': receipt.received_at.isoformat(), 'agent_id': str(receipt.agent_id),
        'card_count': receipt.card_count, 'note': receipt.note}


async def record(db, intent_id: UUID, agent_id: UUID, *, physically_received: bool, card_count: int, note: str | None):
    if not physically_received or not 1 <= card_count <= 1000:
        raise HTTPException(422, 'Confirm physical receipt and the number of cards actually received')
    initial = await db.get(Intent, intent_id)
    if not initial or not initial.order_id or initial.purpose == 'founder_trial':
        raise HTTPException(409, 'Workshop receipt requires a customer order collection')
    # All collection modifications acquire the commercial order before the intent.
    order = await db.scalar(select(Order).where(Order.id == initial.order_id).with_for_update())
    intent = await db.scalar(select(Intent).where(Intent.id == intent_id).with_for_update().execution_options(populate_existing=True))
    if not order or not intent or intent.order_id != order.id:
        raise HTTPException(409, 'Collection no longer matches this order')
    existing = await db.scalar(select(Receipt).where(Receipt.intent_id == intent_id))
    if existing:
        return receipt_view(existing)
    if intent.state == 'cancelled' or order.status == OrderStatus.CANCELLED or not intent.awb:
        raise HTTPException(409, 'Review this collection before recording workshop receipt')
    clean_note = (note or '').strip()[:500] or None
    if intent.state not in {'collected', 'in_transit', 'completed'} and not clean_note:
        raise HTTPException(409, 'Carrier collection is not confirmed yet. Add a receipt note explaining the physical handover')
    timestamp = datetime.now(timezone.utc)
    receipt = Receipt(intent_id=intent.id, order_id=order.id, agent_id=agent_id,
        card_count=card_count, note=clean_note, received_at=timestamp)
    db.add(receipt)
    db.add(OrderAuditLog(order_id=order.id, agent_id=agent_id,
        action=OrderAuditAction.VERIFIED_BY_ADMIN, description='Original card physically received at workshop',
        new_value={'event': 'inbound_workshop_receipt', 'intent_id': str(intent.id), 'awb': intent.awb,
            'card_count': card_count, 'received_at': timestamp.isoformat(), 'note': clean_note}))
    await db.commit()
    return receipt_view(receipt)
