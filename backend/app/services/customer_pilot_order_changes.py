"""Small, audited order commands. No arbitrary fields or model-supplied prices."""
from datetime import datetime, timezone
from decimal import Decimal
import re
from uuid import uuid4
from sqlalchemy import select
from app.models import Message, SenderType
from app.models.order import Order, OrderStatus, ServiceType, PaymentStatus, CardType
from app.models.order_item import OrderItem
from app.models.payment import Payment, TransactionStatus
from app.models.customer_pilot import PilotTask as Task
from app.models.order_audit_log import OrderAuditAction
from app.services.order_audit_service import order_audit_service
from app.services.customer_pilot_orders import owned_orders


def explicit_full_service_request(text):
    text = text.lower().strip()
    if '?' in text or re.search(r"\b(?:don't|do not|not|nahi) (?:want )?full|\b(?:cancel|refund|instead|maybe|if)\b", text):
        return False
    remainder = re.sub(r"i don['’]?t want self[ -]?transfer", '', text)
    if re.search(r"\b(?:not|no|never|nahi|mat|don't|do not)\b", remainder):
        return False
    return bool(re.search(r"\b(?:switch|change|convert)(?: my order| it| this| me)? to full service\b|\bi (?:want|need|would like) full service\b|\bfull service (?:kar do|chahiye)\b|\bi don['’]?t want self[ -]?transfer\b.*\b(?:pay remaining|full service|team to handle)\b", text))


def price_block(order, items):
    if order.market != 'IN' or order.currency != 'INR' or order.shipping_country != 'IN':
        return 'international_order'
    if order.status not in {OrderStatus.PENDING, OrderStatus.CONFIRMED, OrderStatus.ADVANCE_RECEIVED, OrderStatus.DESIGN_PENDING}:
        return 'fulfilment_started'
    if order.awaiting_payment_verification or order.payment_status in {PaymentStatus.COD, PaymentStatus.REFUNDED}:
        return 'payment_review'
    if (order.card_quantity or 1) > 1 or ' CARDS in this order' in (order.internal_notes or ''):
        return 'multi_card_order'
    if order.card_type in {CardType.NFC, CardType.AMERICAN_EXPRESS} or not order.order_number.startswith('CC-'):
        return 'separate_range'
    if order.pickup_requested or order.tracking_number or order.shipped_at:
        return 'existing_logistics'
    # Only the known one-card self-transfer prices; do not infer bulk/COD/custom quotes.
    if (order.subtotal not in {Decimal('2999'), Decimal('3999')}
        or not Decimal('0') <= order.discount <= Decimal('500')
        or order.amount != order.subtotal - order.discount
        or not Decimal('0') <= order.total_paid <= order.amount):
        return 'unverified_price_structure'
    if items and (len(items) != 1 or items[0].quantity != 1
        or items[0].unit_price != order.subtotal or items[0].total != order.amount
        or items[0].discount != order.discount):
        return 'multi_or_inconsistent_items'
    return None


async def apply_full_service(db, conv, session, run, reference):
    """Caller holds conversation/session/run locks; order and payment rows lock next.

    All writes remain in caller's transaction with its reply outbox. Repeated
    requests find full_service and cannot add the fee twice.
    """
    order = await db.scalar(owned_orders(conv).where(Order.order_number == reference).with_for_update())
    if not order:
        return {'status': 'review', 'reason': 'ownership_unverified'}
    source = await db.get(Message, run.message_id)
    if (not source or source.conversation_id != conv.id or source.sender_type != SenderType.CUSTOMER
        or not explicit_full_service_request(source.content or '')):
        return {'status': 'review', 'reason': 'explicit_request_needed'}
    mentioned = re.findall(r'\b(?:CC|ME)-\d{4}-\d{4,8}\b', source.content.upper())
    if mentioned and set(mentioned) != {reference}:
        return {'status': 'review', 'reason': 'reference_mismatch'}
    if not mentioned:
        active = list(await db.scalars(owned_orders(conv).where(Order.status.not_in([OrderStatus.CANCELLED, OrderStatus.REFUNDED, OrderStatus.DELIVERED])).with_only_columns(Order.id).limit(2)))
        if len(active) != 1:
            return {'status': 'review', 'reason': 'multiple_orders'}
    if order.service_type == ServiceType.FULL_SERVICE:
        return {'status': 'already_full', 'order_number': reference,
                'total': str(order.amount), 'paid': str(order.total_paid), 'balance': str(order.balance_due)}
    items = list(await db.scalars(select(OrderItem).where(OrderItem.order_id == order.id).with_for_update()))
    reason = price_block(order, items)
    payments = list(await db.scalars(select(Payment).where(Payment.order_id == order.id).with_for_update()))
    if reason or any(p.status in {TransactionStatus.PENDING, TransactionStatus.REFUNDED} for p in payments):
        return {'status': 'review', 'reason': reason or 'outstanding_payment'}
    old = {'service_type': order.service_type.value, 'subtotal': str(order.subtotal), 'amount': str(order.amount),
           'paid': str(order.total_paid), 'balance': str(order.balance_due)}
    order.service_type = ServiceType.FULL_SERVICE
    order.subtotal += Decimal('500')
    order.amount += Decimal('500')
    if order.original_price is not None:
        order.original_price += Decimal('500')
    if items:
        items[0].unit_price += Decimal('500')
        items[0].total += Decimal('500')
    if order.total_paid > 0:
        order.payment_status = PaymentStatus.ADVANCE_PAID
    result = {'status': 'applied', 'order_number': reference, 'total': str(order.amount),
              'paid': str(order.total_paid), 'balance': str(order.balance_due)}
    new = {**result, 'service_type': order.service_type.value, 'subtotal': str(order.subtotal),
           'source_message_id': str(source.id), 'run_id': str(run.id)}
    await order_audit_service.log_action(db, order.id, OrderAuditAction.DETAILS_UPDATED,
        description='Mira: customer requested self-transfer to full service; INR 500 added, receipts preserved.',
        old_value=old, new_value=new)
    from app.services.customer_pilot_tasks import record_task
    await record_task(db, session, run, kind='order_change_notice', title='Mira updated ' + reference,
        summary=f'Completed service change: self-transfer → full service. Total INR {old["amount"]} → {order.amount}; paid INR {order.total_paid}; balance INR {order.balance_due}. No pickup booked or payment marked received. Source message {source.id}. Please acknowledge and arrange original-card intake.')
    for task in await db.scalars(select(Task).where(Task.session_id == session.id, Task.status.in_(['open', 'in_progress']), Task.title == 'Review full-service switch for ' + reference)):
        task.status, task.closed_at, task.closed_by = 'resolved', datetime.now(timezone.utc), 'system'
        task.resolution_note = 'Service change completed by Mira. See order audit and completed-change notice; receipts preserved.'
    conv.needs_attention = True
    return result


def customer_reply(result):
    if result['status'] == 'review':
        return "I'll have our team check this service change before updating the order. Your existing payment stays recorded."
    def money(key):
        value = Decimal(result[key])
        return '₹' + format(value, ',.2f' if value % 1 else ',.0f')
    opening = ('Your order is already on full service.' if result['status'] == 'already_full'
               else 'Your order is now on full service. Our team will handle the transfer.')
    return (opening + f'\n\nTotal: *{money("total")}* · Paid: *{money("paid")}*\nRemaining: *{money("balance")}*.')
