"""Read-only customer-owned inbound facts for Mira, separate from outbound shipping.

Caller-supplied order objects are references, never ownership proof. No form
secrets, document URLs, personal address/contact fields or staff notes are returned.
"""
from uuid import UUID
from sqlalchemy import select
from app.models.order import Order
from app.models.conversation import Conversation
from app.models.customer import Customer
from app.models.message import Message
from app.models.shiprocket_pickup import ShiprocketPickupIntent as Intent, ShiprocketPickupStep as Step
from app.models.shiprocket_pickup_receipt import ShiprocketPickupReceipt as Receipt
from app.services.shiprocket_pickup_quantities import expected_card_counts
from app.services.shiprocket_pickup_tracking import recent_tracking_events


def _uuid(value):
    try:
        return UUID(str(value)) if value else None
    except (TypeError, ValueError, AttributeError):
        return None


def _iso(value):
    return value.isoformat() if value else None


async def _label_notification(db, step, intent, customer_id, brand_id):
    if not step or not isinstance(step.result, dict):
        return None
    result = step.result
    if _uuid(result.get('buyer_id')) != customer_id:
        return None
    from app.services.shiprocket_pickup_notifications import recipient_fingerprint
    phone = await db.scalar(select(Customer.phone).where(Customer.id == customer_id))
    try:
        fingerprint = recipient_fingerprint(phone) if phone else None
    except ValueError:
        fingerprint = None
    if not fingerprint or result.get('recipient_hash') != fingerprint:
        return None
    conversation_id = _uuid(result.get('conversation_id'))
    if not conversation_id:
        return None
    # A historic send to a previous order contact is not proof of delivery to
    # today's purchaser. Fresh SQL ownership checks also cover reassigned chats.
    conversation = await db.scalar(select(Conversation).where(Conversation.id == conversation_id,
        Conversation.customer_id == customer_id, Conversation.brand_id == brand_id).execution_options(populate_existing=True))
    if not conversation:
        return None
    channel_id = _uuid(result.get('channel_id'))
    if channel_id and channel_id != conversation.channel_id:
        return None
    delivery = result.get('delivery_status')
    message_id = _uuid(result.get('message_id'))
    if result.get('message_id') and not message_id:
        return None
    if message_id:
        message = await db.scalar(select(Message).where(Message.id == message_id,
            Message.conversation_id == conversation.id, Message.media_url == 'pickup-label:' + str(intent.id)).execution_options(populate_existing=True))
        if not message:
            return None
        delivery = 'failed' if message.failed_at or delivery == 'failed' else 'read' if message.read_at else 'delivered' if message.delivered_at else delivery
    return {'state': step.state, 'delivery_status': delivery if delivery in {'accepted', 'sent', 'delivered', 'read', 'failed'} else None}


async def context(db, orders: list[Order], customer_id, brand_id):
    # Never flush caller-supplied dirty ORM objects while checking ownership.
    with db.no_autoflush:
        return await _context(db, orders, customer_id, brand_id)


async def _context(db, orders, customer_id, brand_id):
    customer_id, brand_id = _uuid(customer_id), _uuid(brand_id)
    ids = {_uuid(getattr(order, 'id', None)) for order in orders}
    ids.discard(None)
    if not ids or not customer_id or not brand_id:
        return {}
    owned_ids = set(await db.scalars(select(Order.id).where(Order.id.in_(ids),
        Order.customer_id == customer_id, Order.brand_id == brand_id)))
    if not owned_ids:
        return {}
    intents = list(await db.scalars(select(Intent).where(Intent.order_id.in_(owned_ids),
        Intent.brand_id == brand_id, Intent.purpose != 'founder_trial').execution_options(populate_existing=True)))
    if not intents:
        return {}
    quantities = await expected_card_counts(db, owned_ids)
    receipts = {receipt.intent_id: receipt for receipt in await db.scalars(select(Receipt)
        .where(Receipt.intent_id.in_([intent.id for intent in intents]), Receipt.order_id.in_(owned_ids)).execution_options(populate_existing=True))}
    notices = {step.intent_id: step for step in await db.scalars(select(Step).where(
        Step.intent_id.in_([intent.id for intent in intents]), Step.step == 'whatsapp:scheduled:v1').execution_options(populate_existing=True))}
    history = await recent_tracking_events(db, [intent.id for intent in intents], limit=8)
    output = {}
    for intent in intents:
        expected = quantities.get(intent.order_id)
        receipt = receipts.get(intent.id)
        if receipt and receipt.order_id != intent.order_id:
            receipt = None
        mismatch = bool(receipt and expected is not None and receipt.card_count != expected)
        output[intent.order_id] = {'direction': 'customer_to_workshop', 'state': intent.state,
            'courier': intent.courier, 'tracking_number': intent.awb, 'pickup_date': intent.pickup_date,
            'carrier_status': intent.tracking_status, 'tracking_checked_at': _iso(intent.tracking_at),
            'carrier_delivered': intent.state in {'completed', 'workshop_delivered'},
            'tracking_history': [{'status': event['status'], 'carrier_at': event['provider_at'],
                'recorded_at': event['recorded_at']} for event in history.get(intent.id, [])],
            'expected_card_count': expected, 'label_ready': bool(intent.label_url),
            'workshop_receipt': {'received_at': _iso(receipt.received_at),
                'cards_received': receipt.card_count, 'quantity_mismatch': mismatch} if receipt else None,
            'label_notification': await _label_notification(db, notices.get(intent.id), intent, customer_id, brand_id)}
    return output
