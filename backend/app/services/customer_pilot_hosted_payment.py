"""Scoped hosted advance links, delivered exclusively by the agent outbox.

The outbox persists `attempting` before calling materialize. Unknown creates are
never retried. Signed receipts are reconciled independently from delivery and
before the legacy balance reconciler; address collection follows payment.
"""
from datetime import datetime, timezone
from decimal import Decimal
from urllib.parse import urlparse
from uuid import UUID

from sqlalchemy import or_, select, text

from app.core.config import settings
from app.integrations.http_pool import pooled_client
from app.models import Conversation
from app.models.order import Order, OrderStatus, PaymentStatus
from app.models.payment import Payment, PaymentType, TransactionStatus
from app.services.customer_pilot_policy import _inr


async def provider(method, path, data=None):
    if not settings.razorpay_key_id or not settings.razorpay_key_secret:
        raise ValueError('Payment connection is not configured')
    async with pooled_client(timeout=15) as http:
        response = await http.request(method, 'https://api.razorpay.com/v1/' + path,
            auth=(settings.razorpay_key_id, settings.razorpay_key_secret), json=data)
    response.raise_for_status()
    return response.json()


def link_request(payment, order):
    return {'amount': int(payment.amount * 100), 'currency': payment.currency,
        'accept_partial': False, 'reference_id': payment.bank_reference,
        'description': ('CarbonCraft ₹1 payment test' if payment.gateway_response.get('pilot', {}).get('receipt_probe') else
            'CarbonCraft ' + ('payment' if payment.payment_type == PaymentType.FULL else 'advance') + ' · ' + order.order_number),
        'notify': {'sms': False, 'email': False}, 'reminder_enable': False,
        'expire_by': payment.gateway_response['hosted']['expires_at'],
        'notes': {'kind': 'carboncraft_pilot', 'pilot_payment_id': str(payment.id),
                  'order_id': str(order.id), 'order_number': order.order_number,
                  'purpose': payment.payment_type.value}}


def validate_link(link, payment):
    url = urlparse(link.get('short_url', ''))
    if (not isinstance(link.get('id'), str) or not link['id'].startswith('plink_')
        or link.get('reference_id') != payment.bank_reference
        or type(link.get('amount')) is not int or link['amount'] != int(payment.amount * 100)
        or link.get('currency') != payment.currency or link.get('accept_partial') is not False
        or url.scheme != 'https' or url.hostname not in {'rzp.io', 'rzp.to', 'razorpay.com'}
        or url.username or url.password):
        raise ValueError('Payment link response does not match the prepared request')


async def materialize_hosted_payload(db, payload):
    """Caller holds the scoped conversation lock after durable outbox claim.

    No commit here: on provider/WhatsApp uncertainty the caller commits evidence
    and pauses. A crash cannot retry the already claimed outbox.
    """
    payment = await db.scalar(select(Payment).where(Payment.id == UUID(payload['_payment_id']))
        .with_for_update().execution_options(populate_existing=True))
    if not payment or (payment.gateway_response or {}).get('mechanism') != 'hosted_link':
        raise ValueError('Not a prepared pilot link')
    order = await db.get(Order, payment.order_id)
    metadata = dict(payment.gateway_response)
    if payment.status != TransactionStatus.PENDING or payment.verified_at:
        raise ValueError('Payment is already settled or requires review')
    if not payment.payment_link_id:
        if metadata.get('hosted', {}).get('creation_state') != 'attempting':
            raise ValueError('Missing durable payment creation attempt')
        link = await provider('POST', 'payment_links', link_request(payment, order))
        validate_link(link, payment)
        payment.payment_link_id, payment.payment_link = link['id'], link['short_url']
        metadata['hosted'] = {**metadata['hosted'], 'creation_state': 'created', 'provider_link_id': link['id']}
        payment.gateway_response = metadata
        await db.flush()
    if metadata.get('pilot', {}).get('receipt_probe'):
        body = ('🧪 *₹1 payment test*\n\nPlease pay ₹1 using this link:\n' + payment.payment_link
                + '\n\nThis only tests payment confirmation. It does not book a card or change your existing advance.')
        return {**payload, 'text': {'body': body, 'preview_url': False}}
    balance = int((order.amount - payment.amount) * 100)
    label = 'Payment' if payment.payment_type == PaymentType.FULL else 'Advance'
    body = f"💳 *{label}: {_inr(int(payment.amount * 100))}*\n\n{payment.payment_link}"
    if balance:
        timing = 'on delivery' if metadata['quote']['spec']['payment_plan'] == 'cod' else 'once your card is ready, before dispatch'
        body += f"\n\nRemaining {_inr(balance)} {timing}."
        if metadata['quote']['spec']['payment_plan'] == 'cod':
            body += f" This includes {_inr(metadata['quote']['cod_surcharge_paise'])} COD charge."
    body += '\nAfter payment, we’ll send a link for your engraving details and delivery address.'
    return {**payload, 'text': {'body': body, 'preview_url': False}}


async def reconcile_hosted_receipt(db, payment_id, link_id=None, reference=None, notes=None):
    """True means pilot-owned, including invalid receipts; never fall into balance.

    Must only be called after ingress signature verification. Fetch both provider
    objects to bind transaction identity to our exact link/reference/amount.
    """
    notes = notes or {}
    predicates = []
    if link_id:
        predicates.append(Payment.payment_link_id == link_id)
    if reference:
        predicates.append(Payment.bank_reference == reference)
    hint = notes.get('pilot_payment_id')
    if hint:
        try:
            predicates.append(Payment.id == UUID(hint))
        except (ValueError, TypeError):
            return True  # Malformed pilot event cannot reach legacy accounting.
    pilot_hint = notes.get('kind') == 'carboncraft_pilot' or bool(hint) or str(reference or '').startswith(('CCP', 'CCA'))
    if not predicates:
        return pilot_hint
    matches = (await db.execute(select(Payment.id, Payment.order_id).where(or_(*predicates),
        Payment.gateway_response['mechanism'].astext == 'hosted_link'))).all()
    if len(matches) != 1:
        return pilot_hint or bool(matches)
    pid, oid = matches[0]
    # Global transaction identity lock, then Order -> Payment, like native receipts.
    await db.execute(text('SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))'),
                     {'key': 'pilot-hosted-receipt:' + payment_id})
    order = await db.scalar(select(Order).where(Order.id == oid).with_for_update().execution_options(populate_existing=True))
    payment = await db.scalar(select(Payment).where(Payment.id == pid).with_for_update().execution_options(populate_existing=True))
    metadata = dict(payment.gateway_response or {})
    binding = metadata.get('pilot') or {}

    async def review(reason):
        order.flagged_for_review = True
        order.flag_reason = ('WhatsApp payment review: ' + reason)[:500]
        payment.error_code, payment.error_description = 'receipt_reconciliation', reason
        payment.gateway_response = {**metadata, 'reconciliation': {'reason': reason, 'payment_id': payment_id}}
        await db.commit()
        return True

    conversation = await db.get(Conversation, order.conversation_id)
    if (not conversation or str(conversation.id) != binding.get('conversation_id')
        or str(conversation.channel_id) != binding.get('channel_id')
        or str(order.customer_id) != binding.get('customer_id')
        or conversation.customer_id != order.customer_id or conversation.brand_id != order.brand_id
        or payment.brand_id != order.brand_id):
        return await review('Payment ownership differs from prepared order')
    if payment.status in (TransactionStatus.SUCCESS, TransactionStatus.REFUNDED):
        if payment.razorpay_payment_id != payment_id:
            return await review('Additional transaction for settled request')
        await db.commit()
        if payment.status == TransactionStatus.SUCCESS:
            from app.services.customer_pilot_receipt_notification import notify_verified_payment
            await notify_verified_payment(db, payment.id)
        return True
    if not payment.payment_link_id:
        return await review('Provider link identity was not saved; reconcile the uncertain create')
    # API/network errors propagate, producing 503 so the signed event retries.
    captured = await provider('GET', 'payments/' + payment_id)
    link = await provider('GET', 'payment_links/' + payment.payment_link_id)
    linked_ids = {p.get('payment_id') for p in link.get('payments', []) if isinstance(p, dict)}
    expected = int(payment.amount * 100)
    if (captured.get('id') != payment_id or captured.get('status') != 'captured'
        or captured.get('amount_refunded', 0) != 0
        or captured.get('currency') != 'INR' or payment.currency != order.currency or payment.currency != 'INR'
        or type(captured.get('amount')) is not int or captured['amount'] != expected
        or link.get('id') != payment.payment_link_id or link.get('reference_id') != payment.bank_reference
        or link.get('currency') != payment.currency or link.get('amount') != expected
        or link.get('amount_paid') != expected or link.get('status') != 'paid' or payment_id not in linked_ids
        or (link_id and link_id != payment.payment_link_id) or (reference and reference != payment.bank_reference)
        or (hint and hint != str(payment.id))
        or (link.get('notes') or {}).get('pilot_payment_id') != str(payment.id)
        or (link.get('notes') or {}).get('purpose') != payment.payment_type.value
        or (link.get('notes') or {}).get('kind') != 'carboncraft_pilot'
        or (link.get('notes') or {}).get('order_id') != str(order.id)
        or (link.get('notes') or {}).get('order_number') != order.order_number):
        return await review('Provider receipt does not match expected payment')
    if payment.payment_type not in (PaymentType.ADVANCE, PaymentType.FULL) or order.status in (OrderStatus.CANCELLED, OrderStatus.REFUNDED):
        return await review('Order or payment purpose requires review')
    duplicate = await db.scalar(select(Payment.id).where(Payment.id != payment.id,
        or_(Payment.razorpay_payment_id == payment_id, Payment.upi_id == payment_id)).limit(1))
    total_before = (order.advance_paid or Decimal(0)) + (order.balance_paid or Decimal(0))
    if duplicate or total_before + payment.amount > order.amount:
        return await review('Transaction already credited or exceeds order total')
    payment.status, payment.razorpay_payment_id = TransactionStatus.SUCCESS, payment_id
    payment.verified_amount, payment.verified_at = payment.amount, datetime.now(timezone.utc)
    payment.error_code = payment.error_description = None
    payment.gateway_response = {**metadata, 'receipt': {'payment_id': payment_id, 'link_id': payment.payment_link_id,
        'amount_paise': expected, 'currency': payment.currency}, 'address_collection': 'pending'}
    order.advance_paid = (order.advance_paid or Decimal(0)) + payment.amount
    order.payment_status = PaymentStatus.FULLY_PAID if total_before + payment.amount == order.amount else PaymentStatus.ADVANCE_PAID
    if binding.get('fulfilment_hold', True):
        order.flagged_for_review = True  # Historical founder request stays held.
    elif metadata.get('quote', {}).get('spec', {}).get('payment_plan') == 'cod' and total_before + payment.amount < order.amount:
        order.payment_status = PaymentStatus.COD
    if binding.get('production_order'):
        from app.models.customer_pilot import PilotTask
        # This branch runs once under the payment lock. A replay never creates
        # another operations task and never moves the physical workflow forward.
        pickup = metadata.get('quote', {}).get('pickup_fee_paise', 0)
        db.add(PilotTask(session_id=UUID(binding['session_id']), run_id=UUID(binding['quote_run_id']),
            kind='order_ready', title='Paid order: ' + order.order_number,
            summary='Advance verified. Collect secure details, confirm the selected design and obtain design approval before production.'
                + (' ₹400 pickup entitlement paid; arrange original-card collection after address and customer readiness are confirmed.' if pickup else ''), status='open'))
        conversation.needs_attention = True
    await db.commit()
    from app.services.customer_pilot_receipt_notification import notify_verified_payment
    await notify_verified_payment(db, payment.id)
    return True
