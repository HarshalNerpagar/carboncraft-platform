"""Fresh order support context. Order references identify records, not owners."""
import re
from uuid import uuid4

from sqlalchemy import select

from app.models import Conversation, Message, SenderType
from app.models.order import Order
from app.models.payment import Payment
from app.models.customer_pilot import PilotTask as Task, PilotRun as Run

REFERENCE = re.compile(r'\b(?:CC|ME)-\d{4}-\d{4,8}\b|\bCCP-(?:PROBE-)?[A-F0-9]{10,15}\b', re.I)
SUPPORT = re.compile(
    r'\b(?:my order|our order|already ordered|already paid|placed (?:an? |my )?order|'
    r'order (?:status|update|tracking|number)|track(?:ing)? (?:my |the )?order|'
    r'where is (?:my |the )?(?:order|card|parcel)|mera order|mere order|'
    r'order kiya|order kia|payment kar diya|refund|damaged|lost parcel)\b', re.I)


async def enquiry(db, session, cutoff):
    texts = list((await db.scalars(select(Message.content).where(
        Message.conversation_id == session.conversation_id,
        Message.sender_type == SenderType.CUSTOMER, Message.created_at >= cutoff,
    ).order_by(Message.created_at.desc()).limit(12))).all())
    body = '\n'.join(t or '' for t in texts)
    refs = list(dict.fromkeys(m.group().upper() for m in REFERENCE.finditer(body)))[:3]
    return refs, bool(refs or SUPPORT.search(body))


def owned_orders(conv):
    return select(Order).where(Order.customer_id == conv.customer_id,
        Order.brand_id == conv.brand_id,
        Order.id.not_in(select(Payment.order_id).where(
            Payment.gateway_response['pilot']['receipt_probe'].astext == 'true')))


def details_allowed(order):
    from app.models.order import OrderStatus, PaymentStatus
    return (order.market == 'IN' and not order.awaiting_payment_verification and order.total_paid > 0
        and order.payment_status in {PaymentStatus.ADVANCE_PAID, PaymentStatus.FULLY_PAID, PaymentStatus.COD}
        and order.status not in {OrderStatus.SHIPPED, OrderStatus.DELIVERED, OrderStatus.CANCELLED, OrderStatus.REFUNDED})


async def secure_details_url(db, conv, session, cutoff):
    from app.services.customer_pilot_payments import details_link
    refs, _ = await enquiry(db, session, cutoff)
    query = owned_orders(conv)
    if refs:
        query = query.where(Order.order_number.in_(refs))
    orders = list(await db.scalars(query.limit(2)))
    if len(orders) == 1 and (not refs or refs == [orders[0].order_number]) and details_allowed(orders[0]):
        return details_link(orders[0])
    return None


async def bypass_welcome(db, session, cfg):
    from app.services.customer_pilot import context_start
    _, support = await enquiry(db, session, context_start(cfg, session))
    if support:
        return True
    conv = await db.get(Conversation, session.conversation_id)
    return bool(conv and await db.scalar(owned_orders(conv).with_only_columns(Order.id).limit(1)))


async def context(db, conv, session, cutoff):
    refs, support = await enquiry(db, session, cutoff)
    query = owned_orders(conv)
    if refs:
        query = query.where(Order.order_number.in_(refs))
    orders = list((await db.scalars(query.order_by(Order.created_at.desc()).limit(5)
        .execution_options(populate_existing=True))).all())
    matched = {o.order_number for o in orders}
    from app.models.order_pickup import OrderPickupTask
    pickups = {p.order_id: p for p in (await db.scalars(select(OrderPickupTask).where(
        OrderPickupTask.order_id.in_([o.id for o in orders])))).all()} if orders else {}
    from app.services.customer_pilot_pickup_context import context as pickup_context
    collections = await pickup_context(db, orders, conv.customer_id, conv.brand_id)
    from app.services.payment_approval import disputes
    disputed = await disputes(db, [o.id for o in orders])
    # Identical public result for another customer's, another brand's or absent
    # reference. Never leak phone, address, money, details tokens or existence.
    unresolved = [ref for ref in refs if ref not in matched]
    def value(v):
        return getattr(v, 'value', v)
    return {'support_enquiry': support, 'requested_references': refs,
        'verification_required': unresolved,
        'orders': [{'order_number': o.order_number, 'status': value(o.status),
            'service': value(o.service_type), 'source': value(o.source),
            'payment_status': value(o.payment_status),
            'total_inr': str(o.amount), 'paid_inr': str(o.total_paid), 'balance_inr': str(o.balance_due),
            'payment_needs_review': bool(o.awaiting_payment_verification),
            # The approver checked the bank and this amount has not arrived (see PAYMENT NOT RECEIVED).
            **({'payment_not_received': True, 'payment_not_received_at': disputed[o.id]['reported_at']}
               if o.id in disputed else {}),
            'details_submitted': o.card_details_submitted_at is not None,
            'pickup_requested': o.pickup_requested,
            'pickup_status': pickups[o.id].status if o.id in pickups else None,
            'inbound_collection': collections.get(o.id),
            'details_link_available': len(orders) == 1 and not unresolved and details_allowed(o),
            # Orders have a legacy default courier even before any booking.
            'courier': o.courier if o.tracking_number or o.shipped_at else None,
            'tracking_number': o.tracking_number,
            'shipped_at': o.shipped_at.isoformat() if o.shipped_at else None,
            'estimated_delivery': str(o.estimated_delivery) if o.estimated_delivery else None,
            'recorded_at': o.updated_at.isoformat() if o.updated_at else None,
        } for o in orders]}


async def ensure_verification_task(db, conv, session, cutoff):
    """Internal exact lookup; no reassignment or customer-facing disclosure."""
    info = await context(db, conv, session, cutoff)
    for ref in info['verification_required']:
        title = 'Verify order ownership: ' + ref
        if await db.scalar(select(Task.id).where(Task.session_id == session.id,
                Task.title == title, Task.status.in_(['open', 'in_progress'])).limit(1)):
            continue
        match = await db.scalar(select(Order.id).where(Order.brand_id == conv.brand_id,
            Order.order_number == ref))
        finding = ('Found a same-brand order under a different customer record. '
                   'Verify the alternate WhatsApp number with the purchaser before sharing details. '
                   f'Order ID: {match}.' if match else
                   'No matching order in this brand. Check the reference with the customer.')
        run_id = await db.scalar(select(Run.id).where(Run.session_id == session.id).order_by(Run.created_at.desc()).limit(1))
        if not run_id:
            continue
        from app.services.customer_pilot_tasks import record_task
        await record_task(db, session, await db.get(Run, run_id), kind='other', title=title,
            summary=f'Customer asked about {ref}. {finding}')
        conv.needs_attention = True
    return info
