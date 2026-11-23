"""Order-bound direct UPI presentation. A QR send never credits the ledger.

Image and explanation have independent durable dispatch states. Re-presenting
an existing pending advance reuses its order/payment, never creates a charge.
Receiving data comes exclusively from the enabled brand profile, not the model.
"""
from datetime import datetime, timezone
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4
import asyncio
import hashlib
import os
import tempfile

from sqlalchemy import select
from app.models import Brand, Message
from app.models.upi_request import UpiProfile
from app.models.order import Order, OrderStatus, PaymentStatus
from app.models.payment import Payment, TransactionStatus, PaymentType
from app.services.customer_pilot_qr import direct_upi_uri, render_direct_upi_test
from app.services.customer_pilot_policy import _inr, compute_quote, QuoteSpec, same_quote_spec, product_name, quote_card_lines, tap_tier


async def profile_for(db, conv):
    # This release uses the founder-tested CarbonCraft receiving profile.
    brand = await db.get(Brand, conv.brand_id)
    profile = await db.get(UpiProfile, conv.brand_id, populate_existing=True)
    if not brand or brand.slug != 'carboncraft' or not profile or not profile.enabled:
        raise ValueError('Receiving QR profile is unavailable')
    direct_upi_uri(upi_id=profile.upi_id, recipient=profile.recipient_name,
        amount_paise=100, reference='CC-PROFILE-CHECK')
    return {'upi_id': profile.upi_id, 'recipient': profile.recipient_name}


def is_qr(payload):
    return bool(payload.get('_direct_qr') or payload.get('_qr_text'))


def active_presentation(meta):
    """The last selected presentation may differ from a retained provider link."""
    return meta.get('active_presentation') or ('direct_upi_qr' if meta.get('direct_qr') else meta.get('mechanism'))


def body(payload):
    return payload.get('_qr_explanation') or payload.get('text', {}).get('body') or payload.get('interactive', {}).get('body', {}).get('text', '')


def expand(payload):
    if not payload.get('_direct_qr'):
        return [payload]
    return [payload, {'type': 'text', 'text': {'body': payload['_qr_explanation'], 'preview_url': False},
        '_payment_id': payload['_payment_id'], '_qr_text': True, '_qr_attempt': payload['_qr_attempt']}]


def explanation(payment, order, recipient, tap=None):
    amount = int(payment.amount * 100)
    remaining = int((order.amount - order.total_paid - payment.amount) * 100)
    label = 'Payment' if payment.payment_type == PaymentType.FULL else 'Advance'
    quote = payment.gateway_response.get('quote', {})
    text = f'*{label}: {_inr(amount)}*'
    if quote.get('pickup_fee_paise'):
        text += f" (includes {_inr(quote['pickup_fee_paise'])} pickup)"
    if (quote.get('spec') or {}).get('extra_cards'):
        # Several cards, one advance: every card is itemised by the server so the QR amount can be checked against it.
        cards = quote_card_lines(QuoteSpec.model_validate(quote['spec']))
        text += f"\n{len(cards)} cards in one order:\n" + '\n'.join(cards)
    elif (payment.gateway_response.get('pilot') or {}).get('direct_close'):
        # No quote preceded this QR, so the customer meets the product and service here.
        spec = QuoteSpec.model_validate(quote['spec'])
        text += (f"\n{product_name(spec)}{' · custom design' if spec.custom and spec.tier != 'tapnpay' else ''}"
                 f" · {'Self-transfer' if spec.service == 'self' else 'Full service'}")
    text += f'\nOrder: {order.order_number} · Total: {_inr(int(order.amount * 100))}'
    if remaining:
        timing = 'on delivery' if quote.get('spec', {}).get('payment_plan') == 'cod' else 'once your card is ready, before dispatch'
        text += f'\nRemaining {_inr(remaining)} {timing}.'
    if tap:
        text += f'\n\n{tap}'
    text += f'\n\nThe UPI app should show *{recipient}*. Please check the name and amount before paying.'
    text += '\nAfter paying, share the payment screenshot here. Once our team confirms receipt, we’ll send your card and delivery details form.'
    return text


async def prepare(db, cfg, conv, session, run, payment, quote):
    from app.services.customer_pilot_payments import verified_payment_notice, tap_line_for
    if not cfg.get('real_payments') or not cfg.get('direct_qr', {}).get('ready'):
        return None, 'The receiving QR needs a setup check. Our team will help with payment.'
    order = await db.scalar(select(Order).where(Order.id == payment.order_id).with_for_update().execution_options(populate_existing=True))
    payment = await db.scalar(select(Payment).where(Payment.id == payment.id).with_for_update().execution_options(populate_existing=True))
    meta = payment.gateway_response or {}
    if payment.verified_at and payment.status == TransactionStatus.SUCCESS:
        return None, verified_payment_notice(payment, order)
    if (not order or order.conversation_id != conv.id or order.customer_id != conv.customer_id
        or order.brand_id != conv.brand_id or payment.brand_id != conv.brand_id
        or payment.status != TransactionStatus.PENDING or payment.verified_at or meta.get('manual_receipt_recorded')
        or order.total_paid != 0 or order.awaiting_payment_verification or order.flagged_for_review
        or order.status != OrderStatus.PENDING or order.payment_status != PaymentStatus.PENDING
        or order.currency != 'INR' or order.market != 'IN' or order.shipping_country != 'IN'
        or not quote or not same_quote_spec(meta.get('quote', {}).get('spec'), quote.spec)
        or order.amount != Decimal(quote.total_paise) / 100 or payment.amount != Decimal(quote.pay_now_paise) / 100):
        return None, 'The order or payment details need review before sending this QR.'
    previous = meta.get('direct_qr', {})
    if previous.get('image_state') in {'prepared', 'attempting', 'unknown'} or previous.get('text_state') in {'attempting', 'unknown'}:
        return None, 'The earlier QR send needs a check before it is sent again.'
    if meta.get('dispatch_state') in {'attempting', 'unknown'}:
        return None, 'The earlier payment request needs a check before changing payment methods.'
    try:
        profile = await profile_for(db, conv)
    except ValueError:
        return None, 'The receiving QR needs a setup check. Our team will help with payment.'
    attempt = uuid4().hex
    # One immutable recipient per pending collection. A later profile change
    # blocks the old presentation rather than silently redirecting its funds.
    if previous and any(previous.get(k) != v for k, v in profile.items()):
        return None, 'The receiving account changed. Our team will review the existing request.'
    data = {**profile, 'attempt': attempt, 'reference': 'CC' + payment.id.hex[:28],
        'amount_paise': quote.pay_now_paise, 'order_number': order.order_number,
        'session_id': str(session.id), 'run_id': str(run.id), 'image_state': 'prepared', 'text_state': 'prepared',
        'created_at': datetime.now(timezone.utc).isoformat(), 'theme': 'blue', 'template_version': 1}
    payment.gateway_response = {**meta, 'direct_qr': data, 'active_presentation': 'direct_upi_qr',
        'qr_history': [*meta.get('qr_history', []), previous][-10:] if previous else meta.get('qr_history', [])}
    tap = await tap_line_for(db, conv, tap_tier(quote.spec))
    from app.services import customer_pilot_qr_moment as qr_moment
    if qr_moment.enabled(cfg):
        from app.services.customer_pilot_payments import customer_language
        text = qr_moment.explanation(payment, order, profile['recipient'], tap, await customer_language(db, conv), cfg)
    else:
        text = explanation(payment, order, profile['recipient'], tap)
    return {'type': 'image', 'image': {}, '_direct_qr': True,
        '_payment_id': str(payment.id), '_qr_attempt': attempt, '_qr_explanation': text}, None


async def blocker(db, conv, session, payload, payment, order, expected_state):
    data = (payment.gateway_response or {}).get('direct_qr') or {}
    if (data.get('attempt') != payload.get('_qr_attempt') or data.get('session_id') != str(session.id)
        or data.get('order_number') != order.order_number or data.get('amount_paise') != int(payment.amount * 100)):
        return 'qr_binding_changed'
    try:
        profile = await profile_for(db, conv)
    except ValueError:
        return 'qr_profile_unavailable'
    if any(data.get(k) != v for k, v in profile.items()):
        return 'qr_profile_changed'
    state_key = 'text_state' if payload.get('_qr_text') else 'image_state'
    if data.get(state_key) != expected_state:
        return 'qr_dispatch_already_attempted'
    if payload.get('_qr_text'):
        if data.get('image_state') != 'sent' or not data.get('image_provider_id'):
            return 'qr_image_not_sent'
        message = await db.scalar(select(Message).where(Message.conversation_id == conv.id,
            Message.whatsapp_message_id == data['image_provider_id']))
        if not message or (message.failed_at and not (message.delivered_at or message.read_at)):
            return 'qr_image_failed'
    return None


async def mark(db, payment, payload, state, provider_id=None):
    meta = dict(payment.gateway_response or {})
    data = dict(meta.get('direct_qr') or {})
    if data.get('attempt') != payload.get('_qr_attempt'):
        return
    step = 'text' if payload.get('_qr_text') else 'image'
    data[step + '_state'] = state
    if provider_id:
        data[step + '_provider_id'] = provider_id
    payment.gateway_response = {**meta, 'direct_qr': data,
        **({'dispatch_state': state, **({'whatsapp_message_id': provider_id} if provider_id else {})}
           if meta.get('mechanism') == 'direct_upi_qr' and step == 'image' else {})}


async def materialize(db, payload, client):
    from app.services.customer_pilot_media import UPLOADS, upload_media
    payment = await db.get(Payment, UUID(payload['_payment_id']))
    data = (payment.gateway_response or {})['direct_qr']
    if data['attempt'] != payload['_qr_attempt'] or data['image_state'] != 'attempting':
        raise ValueError('QR send was not durably reserved')
    assets = Path(__file__).with_name('customer_pilot_qr_assets')
    raw = await asyncio.to_thread(render_direct_upi_test, upi_id=data['upi_id'], recipient=data['recipient'],
        amount_paise=data['amount_paise'], reference=data['reference'], logo_path=assets/'carboncraft.png',
        font_dir=assets, theme='blue', order_number=data['order_number'],
        payment_label='PAYMENT' if payment.payment_type == PaymentType.FULL else 'ADVANCE')
    name = 'pilot-qr-' + data['attempt'] + '.png'
    UPLOADS.mkdir(exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=UPLOADS, prefix='.qr-', delete=False) as handle:
        temp = Path(handle.name)
        handle.write(raw)
    try:
        os.replace(temp, UPLOADS/name)
    finally:
        temp.unlink(missing_ok=True)
    media_id = await upload_media(client, name, raw, 'image/png')
    return {**payload, '_media_log': 'local:' + name, '_qr_sha256': hashlib.sha256(raw).hexdigest(),
        'image': {'id': media_id}}  # Deliberately no caption.
