"""Scoped conversational payment offers. Caller holds Conversation -> Session -> Run locks.

Model output can prepare a review card; only the customer's confirmation of the bound offer
can create a real payment. No provider call is made here: the existing durable
pilot outbox owns the single send attempt.
"""
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import select
from app.models import Brand, Channel, Customer
from app.utils.phone import to_wa_send_number
from app.models.order import Order, OrderStatus, CardType, ServiceType, OrderSource, OrderCreatedByType
from app.models.payment import Payment, PaymentType, TransactionStatus
from app.models.customer_pilot import PilotRun as Run, PilotOutbound as Outbound
from app.services.customer_pilot_policy import QuoteSpec, compute_quote, _inr
from app.services.customer_pilot_payment_payload import ShippingAddress


def button_id(raw):
    """Only a provider-validated interactive id, never plain customer text."""
    if not isinstance(raw, str) or not raw.startswith('pilot:pay:'):
        return None
    try:
        return str(UUID(raw.removeprefix('pilot:pay:')))
    except ValueError:
        return None


async def prior_payment(db, conv):
    return (await db.execute(select(Payment).join(Order, Payment.order_id == Order.id).where(
        Order.conversation_id == conv.id, Order.customer_id == conv.customer_id,
        Order.brand_id == conv.brand_id,
        Payment.gateway_response['pilot']['conversation_id'].astext == str(conv.id),
        Payment.gateway_response['pilot']['receipt_probe'].astext.is_distinct_from('true')
    ).order_by(Payment.created_at.desc()).limit(1))).scalar_one_or_none()


async def payment_context(db, conv):
    payment = await prior_payment(db, conv)
    if not payment:
        order = await active_existing_order(db, conv)
        if not order:
            return None
        return {'order_number': order.order_number, 'order_status': order.status.value,
                'status': order.payment_status.value, 'new_request_allowed': False,
                'existing_order': True, 'details_submitted': order.card_details_submitted_at is not None,
                'total_inr': str(order.amount), 'received_inr': str(order.total_paid),
                'balance_inr': str(order.balance_due), 'service': order.service_type.value}
    order = await db.get(Order, payment.order_id)
    return {'address_required': bool(payment.verified_at and order and not order.shipping_address),
            'status': payment.status.value, 'verified': payment.verified_at is not None,
            'purpose': payment.payment_type.value, 'amount_inr': str(payment.amount),
            'dispatch_state': (payment.gateway_response or {}).get('dispatch_state'),
            'fulfilment': 'held_for_staff_review' if (payment.gateway_response or {}).get('pilot', {}).get('fulfilment_hold') else 'awaiting_details_and_design_approval',
            'order_number': order.order_number, 'order_status': order.status.value,
            'details_submitted': order.card_details_submitted_at is not None,
            'total_inr': str(order.amount), 'received_inr': str(order.total_paid),
            'balance_inr': str(order.balance_due), 'service': order.service_type.value,
            'new_request_allowed': False}


async def active_existing_order(db, conv):
    """Never charge a second deposit while an existing order needs attention."""
    return await db.scalar(select(Order).where(Order.customer_id == conv.customer_id,
        Order.brand_id == conv.brand_id,
        Order.id.not_in(select(Payment.order_id).where(Payment.gateway_response['pilot']['receipt_probe'].astext == 'true')),
        Order.status.not_in([OrderStatus.CANCELLED, OrderStatus.REFUNDED, OrderStatus.DELIVERED])
    ).order_by(Order.created_at.desc()).limit(1))


def details_link(order):
    # Trusted storefront token generator; no card fields are read here.
    from app.api.website.orders import _make_card_link_token
    return 'https://carboncraft.in/card-details/' + _make_card_link_token(order.id)


def verified_payment_notice(payment, order):
    if not (payment.gateway_response or {}).get('pilot', {}).get('fulfilment_hold'):
        if not order.card_details_submitted_at:
            return 'Your payment is verified. Please add your engraving details and delivery address here:\n\n' + details_link(order)
        return 'Your payment and details are received. Our team will prepare your design for approval.'
    return 'Your payment is verified. Please share your delivery address if you have not already.'


async def record_verified_address(db, conv, address):
    """Save delivery details only after trusted receipt, never bypass fulfilment hold."""
    if not address:
        return False
    payment = await prior_payment(db, conv)
    if not payment or payment.status != TransactionStatus.SUCCESS or not payment.verified_at:
        return False
    order = await db.scalar(select(Order).where(Order.id == payment.order_id).with_for_update())
    if not order or order.customer_id != conv.customer_id or order.brand_id != conv.brand_id or order.conversation_id != conv.id:
        return False
    # Receipt lock order remains Order -> Payment. Recheck after waiting for
    # those locks so a concurrent refund cannot enable address collection.
    payment = await db.scalar(select(Payment).where(Payment.id == payment.id).with_for_update().execution_options(populate_existing=True))
    if payment.status != TransactionStatus.SUCCESS or not payment.verified_at:
        return False
    order.shipping_name, order.shipping_address = address.name, address.address_line1 + ('\n' + address.address_line2 if address.address_line2 else '')
    order.shipping_city, order.shipping_state, order.shipping_pincode = address.city, address.state, address.postal_code
    order.shipping_country = 'IN'
    payment.gateway_response = {**(payment.gateway_response or {}), 'address_collection': 'received'}
    return True


def existing_request_notice(payment):
    expiry = (payment.gateway_response or {}).get('hosted', {}).get('expires_at')
    if expiry and expiry <= datetime.now(timezone.utc).timestamp():
        return 'Your earlier payment link has expired. Our team will check its payment status before replacing it.'
    if (payment.gateway_response or {}).get('dispatch_state') != 'sent':
        return 'The previous payment request needs a check. Our team will review it before I create another.'
    if payment.payment_link:
        return 'Your payment link already exists. Please use this same link:\n\n' + payment.payment_link
    return 'A payment request already exists. Please use the earlier request; our team can check it if needed.'


def hosted_enabled(cfg):
    return cfg.get('payment_mechanism', 'native') == 'hosted_link'


def payment_dispatch_enabled(cfg, payload):
    if cfg.get('production_orders') and not payload.get('_hosted_payment'):
        # Existing founder-native receipts still reconcile, but new production
        # requests use the fully scoped hosted receipt and details workflow.
        return False
    setup = 'hosted_payment' if payload.get('_hosted_payment') else 'native_payment'
    return bool(cfg.get('real_payments') and cfg.get(setup, {}).get('ready'))


def review_payload(run, quote, address):
    spec = quote.spec
    service = 'Self-transfer' if spec.service == 'self' else 'Full service'
    design = 'Your customised design' if spec.custom else 'Our design with your details'
    body = (f"*{'Pay in full' if spec.payment_plan == 'full' else 'Advance to confirm your order'}: {_inr(quote.pay_now_paise)}*"
            + (f" (includes {_inr(quote.pickup_fee_paise)} pickup)" if quote.pickup_fee_paise else "")
            + f"\nBalance: *{_inr(quote.balance_paise)}*"
            + (f" on delivery (includes {_inr(quote.cod_surcharge_paise)} COD charge)." if spec.payment_plan == 'cod' else " once your card is ready, before dispatch." if quote.balance_paise else ".")
            + f"\nTotal: {_inr(quote.total_paise)} · {service} · {design}")
    if address:
        body += (f"\n\nDeliver to: {address.name}, {address.address_line1}, "
                 + (f"{address.address_line2}, " if address.address_line2 else "")
                 + f"{address.city}, {address.state} {address.postal_code}.")
    body += "\n\nShall I send the payment link?" if not address else "\n\nReply *Confirm payment* to receive a real payment request."
    return {'type': 'text', '_payment_offer': str(run.id), 'text': {'body': body, 'preview_url': False}}


async def prepare_offer(db, cfg, conv, run, proposal, quote):
    if not cfg.get('real_payments'):
        return None, 'Payments are simulated in this pilot; no payable request has been created.'
    previous = await prior_payment(db, conv)
    if previous:
        if previous.status == TransactionStatus.SUCCESS and previous.verified_at:
            return None, verified_payment_notice(previous, await db.get(Order, previous.order_id))
        prior_spec = (previous.gateway_response or {}).get('quote', {}).get('spec')
        if quote and prior_spec and quote.spec.model_dump() != prior_spec:
            return None, 'There is an earlier payment request for different order details. Our team will check it before changing the amount.'
        return None, existing_request_notice(previous)
    if cfg.get('production_orders') and await active_existing_order(db, conv):
        return None, 'You already have an order with us. Our team will check it before creating another payment request.'
    if not cfg.get('hosted_payment' if hosted_enabled(cfg) else 'native_payment', {}).get('ready'):
        return None, 'The payment request is not available yet; our team needs to complete its setup.'
    if not quote:
        return None, 'Please confirm the card and service you would like so I can show the correct advance.'
    if not hosted_enabled(cfg) and not proposal.shipping_address:
        return None, 'To prepare the WhatsApp payment request, please share the recipient name and delivery address, including city, state and PIN code.'
    address = None if hosted_enabled(cfg) else proposal.shipping_address
    payload = review_payload(run, quote, address)
    run.proposal = {**run.proposal, '_payment_offer': {'address': address.model_dump() if address else None, 'quote': quote.spec.model_dump(), 'mechanism': 'hosted_link' if hosted_enabled(cfg) else 'native'}}
    return payload, None


async def confirm_payment(db, cfg, conv, session, run, offer_id):
    """Returns a bound native/hosted outbox payload or explanation; never sends itself."""
    if not cfg.get('real_payments'):
        return None, 'The WhatsApp payment connection needs a setup check. No payable request was created.'
    if cfg.get('production_orders'):
        # Two conversations for the same customer cannot create two deposits.
        await db.scalar(select(Customer).where(Customer.id == conv.customer_id).with_for_update())
    previous = await prior_payment(db, conv)
    if previous:
        return None, (verified_payment_notice(previous, await db.get(Order, previous.order_id)) if previous.status == TransactionStatus.SUCCESS and previous.verified_at
                      else existing_request_notice(previous))
    if cfg.get('production_orders') and await active_existing_order(db, conv):
        return None, 'You already have an order with us. Our team will check it before creating another payment request.'
    offer = await db.get(Run, UUID(offer_id))
    if not offer or offer.session_id != session.id or offer.status != 'sent' or offer.revision != run.revision - 1:
        return None, 'That payment confirmation is no longer current. Please ask for an updated payment summary.'
    prepared = (offer.proposal or {}).get('_payment_offer')
    sent = (await db.execute(select(Outbound.id).where(Outbound.run_id == offer.id,
        Outbound.status == 'sent', Outbound.payload['_payment_offer'].astext == str(offer.id)))).scalar_one_or_none()
    if not prepared or not sent or offer.created_at < datetime.now(timezone.utc) - timedelta(hours=1):
        return None, 'Please request a fresh payment summary before proceeding.'
    quote = compute_quote(QuoteSpec.model_validate(prepared['quote']))
    hosted = prepared.get('mechanism') == 'hosted_link'
    if not payment_dispatch_enabled(cfg, {'_hosted_payment': hosted}):
        return None, 'The payment connection needs a setup check.'
    address = None if hosted else ShippingAddress.model_validate(prepared['address'])
    channel = await db.get(Channel, conv.channel_id)
    native = cfg.get('native_payment', {})
    if not hosted and native.get('phone_number_id') != channel.phone_number_id:
        return None, 'The payment sender needs a setup check. No payable request was created.'
    customer = await db.get(Customer, conv.customer_id)
    order_id, payment_id = uuid4(), uuid4()
    production = cfg.get('production_orders') is True
    if production:
        from app.services.order_service import OrderService
        brand = await db.get(Brand, conv.brand_id)
        order_number = await OrderService(db).generate_order_number(brand.order_prefix)
    else:
        order_number = 'CCP-' + order_id.hex[:15].upper()
    reference = ('CCA' if production else 'CCP') + payment_id.hex
    from app.services.customer_pilot_payment_payload import build_payment_payload
    current = datetime.now(timezone.utc)
    if hosted:
        payload = {'type': 'text', 'text': {'body': 'Preparing your payment link.', 'preview_url': False}, '_hosted_payment': True}
    else:
        payload = build_payment_payload(quote=quote, customer_phone=to_wa_send_number(customer.phone), address=address,
            payment_configuration=native['configuration_name'], reference_id=reference, order_number=order_number,
            expires_at=current + timedelta(hours=24), now=current, **native.get('product', {}))
    # Payload is ready and validated before writing commercial records. No shared
    # create_order hooks, SMS, reminders, production or courier calls run here.
    money = lambda p: Decimal(p) / 100
    order = Order(id=order_id, order_number=order_number, customer_id=conv.customer_id,
        brand_id=conv.brand_id, conversation_id=conv.id, source=OrderSource.WHATSAPP,
        created_by_type=OrderCreatedByType.SYSTEM,
        card_type=CardType.NFC if quote.spec.tier == 'tapnpay' else CardType.CUSTOM if quote.spec.custom else CardType.WEBSITE_DESIGN,
        service_type=ServiceType.DIY if quote.spec.service == 'self' else ServiceType.FULL_SERVICE,
        card_design=('Your customised metal card' if quote.spec.custom else 'Metal card') if production else 'Founder pilot - design requires review',
        customization_notes=session.summary if production else None,
        amount=money(quote.total_paise), subtotal=money(quote.total_paise+quote.discount_paise),
        discount=money(quote.discount_paise), advance_amount=money(quote.pay_now_paise),
        advance_paid=0, balance_paid=0, currency='INR', market='IN', shipping_country='IN',
        shipping_name=address.name if address else None, shipping_phone=customer.phone,
        shipping_address=address.address_line1+'\n'+(address.address_line2 or '') if address else None,
        shipping_city=address.city if address else None, shipping_state=address.state if address else None, shipping_pincode=address.postal_code if address else None,
        original_price=money(quote.total_paise+quote.discount_paise),
        discount_reason='Conversation-authorized concession' if quote.discount_paise else None,
        flagged_for_review=not production, flag_reason=None if production else 'Founder pilot: real payment; fulfilment requires manual review',
        internal_notes=(f"WhatsApp checkout. Payment plan: {quote.spec.payment_plan}. Optional inbound pickup: "
            + ('paid with advance, ₹400' if quote.pickup_fee_paise else 'not selected')
            + '. Secure details and exact design approval required before production. Quote stored on payment ledger.') if production else
            'Founder pilot. No automatic engraving, pickup, shipment or refund. Accepted quote and pickup entitlement stored on payment metadata.')
    payment = Payment(id=payment_id, order_id=order_id, brand_id=conv.brand_id,
        amount=money(quote.pay_now_paise), currency='INR',
        payment_type=PaymentType.FULL if quote.spec.payment_plan == 'full' else PaymentType.ADVANCE,
        bank_reference=reference, status=TransactionStatus.PENDING,
        gateway_response={'pilot': {'session_id':str(session.id), 'conversation_id':str(conv.id),
            'channel_id':str(conv.channel_id), 'customer_id':str(conv.customer_id),
            'quote_run_id':str(offer.id), 'fulfilment_hold':not production, 'production_order':production},
            'quote': {**asdict(quote), 'spec':quote.spec.model_dump()}, 'dispatch_state':'prepared',
            'mechanism': 'hosted_link' if hosted else 'native',
            **({'hosted': {'creation_state': 'prepared', 'expires_at': int((current + timedelta(hours=24)).timestamp())}} if hosted else {})},
        notes='WhatsApp order advance; collect secure details after verified payment' if production else 'Founder pilot payment; hold fulfilment for review')
    db.add(order)
    await db.flush()
    db.add(payment)
    await db.flush()
    # Destination is always re-bound by pilot.dispatch, never taken from a model.
    for key in ['to', 'messaging_product', 'recipient_type']:
        payload.pop(key, None)
    payload['_payment_id'] = str(payment.id)
    run.quote = {**asdict(quote), 'spec':quote.spec.model_dump()}
    return payload, None


async def mark_dispatch(db, payload, state, provider_id=None):
    if not payload.get('_payment_id'):
        return
    payment = (await db.execute(select(Payment).where(Payment.id == UUID(payload['_payment_id'])).with_for_update().execution_options(populate_existing=True))).scalar_one_or_none()
    if payment:
        metadata = dict(payment.gateway_response or {})
        if payload.get('_hosted_payment') and state == 'attempting' and not payment.payment_link_id:
            metadata['hosted'] = {**metadata.get('hosted', {}), 'creation_state': 'attempting'}
        payment.gateway_response = {**metadata, 'dispatch_state':state,
                                    **({'whatsapp_message_id':provider_id} if provider_id else {})}


async def prepare_founder_receipt_probe(db, session_id):
    """Manual operator-only ₹1 live receipt test. Never exposed as a model action.

    Caller commits the returned outbox, then calls the normal scoped dispatcher.
    A dedicated held test ledger cannot alter the existing commercial advance.
    """
    from app.models import Message, SenderType
    from app.models.conversation import ConversationStatus
    from app.services import customer_pilot as pilot
    conv, session = await pilot.lock_session(db, session_id)
    cfg = await pilot.config(db)
    customer = await db.get(Customer, conv.customer_id)
    if (not cfg.get('recipient') or to_wa_send_number(customer.phone or '') != cfg['recipient']
        or not await pilot.scoped(db, cfg, conv) or not hosted_enabled(cfg)
        or not payment_dispatch_enabled(cfg, {'_hosted_payment': True})
        or session.owner != 'pilot' or session.status != 'active'
        or conv.status == ConversationStatus.CLOSED or not session.last_inbound_at
        or session.last_inbound_at < pilot.now() - timedelta(hours=23)):
        raise ValueError('Founder receipt probe scope is unavailable')
    prior = await db.scalar(select(Payment.id).join(Order).where(Order.conversation_id == conv.id,
        Payment.gateway_response['pilot']['receipt_probe'].astext == 'true').limit(1))
    if prior:
        raise ValueError('A receipt probe already exists; inspect it instead of charging again')
    if await db.scalar(select(Run.id).where(Run.session_id == session.id,
        Run.status.in_(['queued', 'running', 'sending', 'unknown'])).limit(1)):
        raise ValueError('Finish or review current conversation work before the receipt probe')
    # Source is a real, previously sent agent message. Never fabricate a customer
    # inbound or extend the WhatsApp service window for the operator request.
    source = await db.scalar(select(Message).where(Message.conversation_id == conv.id,
        Message.sender_type != SenderType.CUSTOMER, Message.whatsapp_message_id.is_not(None),
        Message.whatsapp_message_id.not_in(select(Outbound.provider_id).where(
            Outbound.payload['_payment_id'].astext.is_not(None), Outbound.provider_id.is_not(None))),
        Message.id.not_in(select(Run.message_id)))
        .order_by(Message.created_at.desc()).limit(1))
    if not source:
        raise ValueError('No existing sent message can anchor the receipt probe')
    await pilot.cancel_pending(db, session, 'founder_receipt_probe')
    order_id, payment_id, run_id = uuid4(), uuid4(), uuid4()
    order = Order(id=order_id, order_number='CCP-PROBE-' + order_id.hex[:10].upper(),
        customer_id=conv.customer_id, brand_id=conv.brand_id, conversation_id=conv.id,
        source=OrderSource.WHATSAPP, created_by_type=OrderCreatedByType.SYSTEM,
        card_type=CardType.WEBSITE_DESIGN, service_type=ServiceType.DIY,
        card_design='TEST ONLY: no card fulfilment', amount=Decimal('1'), subtotal=Decimal('1'),
        advance_amount=Decimal('1'), advance_paid=0, balance_paid=0,
        currency='INR', market='IN', shipping_country='IN', shipping_phone=customer.phone,
        flagged_for_review=True, flag_reason='₹1 founder receipt test. NEVER manufacture or ship.',
        internal_notes='Explicit founder-authorized ₹1 payment callback test only. Separate from every real card order and advance.')
    db.add(order)
    await db.flush()
    payment = Payment(id=payment_id, order_id=order_id, brand_id=conv.brand_id,
        amount=Decimal('1'), currency='INR', payment_type=PaymentType.ADVANCE,
        status=TransactionStatus.PENDING, bank_reference='CCP' + payment_id.hex,
        notes='₹1 founder-authorized receipt probe. No commercial advance credit.',
        gateway_response={'pilot': {'session_id': str(session.id), 'conversation_id': str(conv.id),
            'channel_id': str(conv.channel_id), 'customer_id': str(conv.customer_id),
            'quote_run_id': str(run_id), 'receipt_probe': True, 'fulfilment_hold': True,
            'production_order': False}, 'mechanism': 'hosted_link', 'dispatch_state': 'prepared',
            'hosted': {'creation_state': 'prepared', 'expires_at': int((pilot.now() + timedelta(hours=24)).timestamp())},
            'quote': {'spec': {'payment_plan': 'advance'}, 'pickup_fee_paise': 0}})
    db.add(payment)
    run = Run(id=run_id, session_id=session.id, message_id=source.id, revision=session.revision,
        status='sending', leased_until=pilot.now() + timedelta(seconds=180),
        proposal={'reply': 'Founder-authorized ₹1 payment test.', 'request_human': False,
            '_source': 'founder_receipt_probe'})
    db.add(run)
    await db.flush()
    db.add(Outbound(id=uuid4(), run_id=run.id, ordinal=0, status='pending',
        payload={'type': 'text', 'text': {'body': 'Preparing your ₹1 test payment link.', 'preview_url': False},
            '_hosted_payment': True, '_payment_id': str(payment.id)}))
    await db.flush()
    return run.id, payment.id
