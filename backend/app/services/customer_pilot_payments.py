"""Scoped conversational payment offers. Caller holds Conversation -> Session -> Run locks.

Model output can prepare a review card; customer consent must bind to a sent quote
or the current review offer before creating a payment. No provider call is made here: the existing durable
pilot outbox owns the single send attempt.
"""
from dataclasses import asdict
from datetime import datetime, timedelta, timezone
from decimal import Decimal
import re
from uuid import UUID, uuid4

from sqlalchemy import or_, select
from app.models import Brand, Channel, Customer
from app.utils.phone import to_wa_send_number
from app.models.order import Order, OrderStatus, PaymentStatus, CardType, ServiceType, OrderSource, OrderCreatedByType
from app.models.payment import Payment, PaymentType, TransactionStatus
from app.models.customer_pilot import PilotRun as Run, PilotOutbound as Outbound
from app.services.customer_pilot_policy import (QuoteSpec, compute_quote, _inr, same_quote_spec, product_name, order_card_design,
    quote_card_lines, spec_cards, has_tapnpay, tap_tier)
from app.services.customer_pilot_payment_payload import ShippingAddress


def order_card_type(spec):
    """The order's card type. One card: its own type. Several: the most special one, so TapNpay or a customised
    design is never hidden behind a plain card; the exact cards are named in the order's design and notes."""
    types = {CardType.AMERICAN_EXPRESS if mx else CardType.NFC if tier == 'tapnpay' else CardType.CUSTOM if custom
        else CardType.WEBSITE_DESIGN for tier, _, custom, mx in spec_cards(spec)}
    return next(t for t in (CardType.NFC, CardType.CUSTOM, CardType.AMERICAN_EXPRESS, CardType.WEBSITE_DESIGN) if t in types)


def order_service_type(spec):
    """Full service if any card needs the transfer done for the customer, else self-transfer."""
    return ServiceType.FULL_SERVICE if any(card[1] == 'full' for card in spec_cards(spec)) else ServiceType.DIY


def order_card_quantity(spec):
    """Orders.card_quantity feeds the workshop receipt check (shiprocket_pickup_quantities): for a full-service order
    it is the number of ORIGINAL cards coming in, i.e. the full-service cards. A self-transfer order has no inbound
    card, so it records the cards made. One card: 1, as ever. The total is on the quote ledger and in card_design."""
    cards = spec_cards(spec)
    full = sum(1 for card in cards if card[1] == 'full')
    return full or len(cards)


def cards_note(spec):
    """Staff wording for an order of several cards; '' for one card."""
    if not spec.extra_cards:
        return ''
    return (f"{len(spec.extra_cards) + 1} CARDS in this order: " + '; '.join(quote_card_lines(spec))
        + ". The secure details form holds ONE card: collect each further card's engraving details separately, "
        "never by chat.")


def payment_card_count(payment):
    """Cards in the quote behind a payment (1 for every quote made before multi-card orders)."""
    return int(((payment.gateway_response or {}).get('quote') or {}).get('quantity') or 1)


async def requested_quote_evidence(db, conv, run, quote):
    """Bind a send request to the latest actually sent price explanation.

    Supports a teammate's quote as well as Mira's. No model-declared consent,
    customer-supplied price, failed message, changed terms or old quoted reply
    can authorise this path. The native card still displays the payable terms.
    """
    from app.models import Message, MessageType, SenderType
    from app.services.customer_pilot_turns import payment_acceptance, offer_response_acceptance
    trigger = await db.get(Message, run.message_id)
    if not trigger or trigger.conversation_id != conv.id or trigger.sender_type != SenderType.CUSTOMER:
        return None
    seller = await db.scalar(select(Message).where(Message.conversation_id == conv.id,
        Message.sender_type != SenderType.CUSTOMER, Message.created_at < trigger.created_at)
        .order_by(Message.created_at.desc(), Message.id.desc()).limit(1))
    if (not seller or not seller.whatsapp_message_id
        or (seller.failed_at and not (seller.delivered_at or seller.read_at))
        or not conv.last_customer_message_at
        or conv.last_customer_message_at < datetime.now(timezone.utc) - timedelta(hours=23)):
        return None
    burst = list(await db.scalars(select(Message).where(Message.conversation_id == conv.id,
        Message.sender_type == SenderType.CUSTOMER, Message.created_at > seller.created_at,
        Message.created_at <= trigger.created_at).order_by(Message.created_at).limit(11)))
    # Our own formal offer is identified by its stored outbound marker, never by
    # the wording of its question. "payment QR", "payment request" and a staff
    # rephrasing are the same act, so prose must not be the authority; the
    # widened text form only still covers a teammate's hand-typed question.
    offered_to_send = bool(await db.scalar(select(Outbound.id).where(
        Outbound.provider_id == seller.whatsapp_message_id, Outbound.status == 'sent',
        Outbound.payload['_payment_offer'].astext.is_not(None)).limit(1))) or bool(re.search(
        r'\b(?:shall|should|may|can) i send(?: you)? (?:the |a )?(?:whatsapp )?payment '
        r'(?:request|link|interface|qr(?: code)?|scanner)\b[^?]*\?',
        seller.content.lower()))
    # Against a bound offer the customer is answering a specific question, so the
    # affirmative vocabulary is read in that context rather than in isolation.
    accepts = offer_response_acceptance if offered_to_send else payment_acceptance
    if not burst or len(burst) > 10 or not (offered_to_send or any(payment_acceptance(m.content, explicit=True) for m in burst)):
        return None
    for m in burst:
        if (m.message_type != MessageType.TEXT or not accepts(m.content)
            or (m.provider_sent_at and m.provider_sent_at < seller.created_at.replace(microsecond=0))
            or (m.reply_to_message_id and m.reply_to_message_id != seller.id)
            or (m.reply_to_whatsapp_id and m.reply_to_whatsapp_id != seller.whatsapp_message_id)):
            return None
    # A model price proposal must equal the last structured quote, when present.
    previous = await db.scalar(select(Run).join(Outbound, Outbound.run_id == Run.id).where(
        Outbound.provider_id == seller.whatsapp_message_id, Outbound.status == 'sent',
        Run.session_id == run.session_id).limit(1))
    if seller.sender_type == SenderType.AI and not previous:
        return None
    if not previous and not seller.agent_id:
        return None
    if previous and previous.quote and not same_quote_spec(previous.quote.get('spec'), quote.spec):
        return None
    text = seller.content.lower().replace('*', '')
    amounts = {int(Decimal(v.replace(',', '')) * 100) for v in re.findall(
        r'(?:₹|\binr|\brs\.?)\s*(\d[\d,]*(?:\.\d{1,2})?)(?!\d|\.\d)', text)}
    allowed = {quote.total_paise, quote.pay_now_paise, quote.balance_paise, quote.pickup_fee_paise}
    if quote.quantity > 1:  # the per-card prices of an itemised quote are part of its terms
        from app.services.customer_pilot_policy import card_money
        allowed |= {sum(card_money(*card)[:2]) for card in spec_cards(quote.spec)}
    if not {quote.total_paise, quote.pay_now_paise} <= amounts or not amounts <= allowed:
        return None
    plain = text.replace(',', '')
    def price(paise):
        return r'(?:₹|\binr|\brs\.?)\s*' + str(paise // 100) + r'(?:\.00)?(?!\d|\.\d)'
    if not re.search(r'(?:costs?|total|price)(?:\s+is|\s+of)?[\s:]*' + price(quote.total_paise), plain):
        return None
    if not (re.search(price(quote.pay_now_paise) + r'\s+(?:advance|deposit)', plain)
        or re.search(r'(?:advance|deposit|pay now)(?:\s+to confirm your order)?[\s:]*' + price(quote.pay_now_paise), plain)):
        return None
    if not all(re.search(r'full[ -]service' if service == 'full' else r'self[ -]transfer', text)
        for service in {card[1] for card in spec_cards(quote.spec)}):
        return None
    if quote.spec.payment_plan != 'advance' or not re.search(r'\badvance|\bdeposit', text):
        return None  # Other plans keep their explicit review card.
    if quote.pickup_fee_paise and not re.search(r'\bpickup\b', text):
        return None
    return {'customer_message_id': str(trigger.id), 'quote_message_id': str(seller.id)}


def button_id(raw):
    """Only a provider-validated interactive id, never plain customer text."""
    if not isinstance(raw, str) or not raw.startswith('pilot:pay:'):
        return None
    try:
        return str(UUID(raw.removeprefix('pilot:pay:')))
    except ValueError:
        return None


async def prior_payment(db, conv):
    payment = (await db.execute(select(Payment).join(Order, Payment.order_id == Order.id).where(
        Order.conversation_id == conv.id, Order.customer_id == conv.customer_id,
        Order.brand_id == conv.brand_id,
        Payment.gateway_response['pilot']['conversation_id'].astext == str(conv.id),
        Payment.gateway_response['pilot']['receipt_probe'].astext.is_distinct_from('true')
    ).order_by(Payment.created_at.desc()).limit(1))).scalar_one_or_none()
    replacement = (payment.gateway_response or {}).get('manual_receipt_recorded') if payment else None
    if replacement:
        try:
            receipt_id = UUID(replacement)
        except (TypeError, ValueError):
            return payment
        receipt = await db.scalar(select(Payment).where(Payment.id == receipt_id,
            Payment.order_id == payment.order_id, Payment.brand_id == payment.brand_id,
            Payment.status == TransactionStatus.SUCCESS, Payment.verified_at.is_not(None),
            Payment.gateway_response['mechanism'].astext == 'manual_upi_qr'))
        if receipt:
            return receipt
    return payment


# A pending payment the approver reported as not received: never re-present its QR or point the customer back to it.
PAYMENT_DISPUTE_NOTICE = 'Our team is checking this payment with the bank. We will confirm here shortly.'


async def dispute_of(db, payment):
    """{'payment_id', 'reported_at'} when the approver's latest live decision on this still-pending payment is
    'not received', else None."""
    if payment is None or payment.status != TransactionStatus.PENDING:
        return None
    from app.services.payment_approval import disputes
    found = (await disputes(db, [payment.order_id])).get(payment.order_id)
    return found if found and found['payment_id'] == payment.id else None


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
    from app.services.customer_pilot_direct_qr import active_presentation
    meta = payment.gateway_response or {}
    direct = active_presentation(meta) == 'direct_upi_qr'
    dispute = await dispute_of(db, payment)
    return {**({'payment_not_received': True, 'payment_not_received_at': dispute['reported_at']} if dispute else {}),
            'address_required': bool(payment.verified_at and order and not order.shipping_address),
            'status': payment.status.value, 'verified': payment.verified_at is not None,
            'purpose': payment.payment_type.value, 'amount_inr': str(payment.amount),
            'dispatch_state': meta.get('direct_qr', {}).get('image_state') if direct else meta.get('dispatch_state'),
            'mechanism': active_presentation(meta),
            'verification': 'team_confirms_receipt' if direct or meta.get('mechanism') == 'manual_upi_qr' else 'provider',
            'fulfilment': 'held_for_staff_review' if (payment.gateway_response or {}).get('pilot', {}).get('fulfilment_hold') else 'awaiting_details_and_design_approval',
            'order_number': order.order_number, 'order_status': order.status.value,
            'details_submitted': order.card_details_submitted_at is not None,
            'total_inr': str(order.amount), 'received_inr': str(order.total_paid),
            'balance_inr': str(order.balance_due), 'service': order.service_type.value,
            **({'cards_in_order': payment_card_count(payment), 'details_form_covers': 'first card only'}
               if payment_card_count(payment) > 1 else {}),
            'new_request_allowed': False}


async def request_delivery_context(db, conv):
    """Actual payment-card dispatch, separate from a quote or an instruction.

    Missing evidence is an explicit fact so a model cannot mistake a repeated
    price summary, task draft or unpaid order for a payment request sent.
    """
    from app.models import Message, SenderType
    payment = await prior_payment(db, conv)
    if not payment:
        return {'state': 'not_created', 'request_sent': False, 'delivery_confirmed': False}
    meta = payment.gateway_response or {}
    from app.services.customer_pilot_direct_qr import active_presentation
    if active_presentation(meta) == 'direct_upi_qr':
        meta = {**meta, 'dispatch_state': meta['direct_qr']['image_state'], 'whatsapp_message_id': meta['direct_qr'].get('image_provider_id')}
    message = await db.scalar(select(Message).where(Message.conversation_id == conv.id,
        Message.sender_type != SenderType.CUSTOMER,
        Message.whatsapp_message_id == meta['whatsapp_message_id']).limit(1)) if meta.get('whatsapp_message_id') else None
    sent = bool(message and meta.get('dispatch_state') == 'sent')
    delivered = bool(sent and (message.delivered_at or message.read_at))
    failed = bool(message and message.failed_at and not delivered)
    state = ('verified' if payment.verified_at else 'failed' if failed else
        'read' if sent and message.read_at else 'delivered' if delivered else
        'sent' if sent else meta.get('dispatch_state') or 'prepared')
    return {'state': state, 'request_sent': sent and not failed, 'delivery_confirmed': delivered,
        'message_id': str(message.id) if message else None,
        'verified': payment.verified_at is not None}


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
            more = ('\n\nThis form is for your first card. Our team will take the details of your other card(s) separately.'
                if payment_card_count(payment) > 1 else '')
            return ('Your payment is verified. Please add your engraving details and delivery address here:\n\n'
                + details_link(order) + more)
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


async def apply_verified_order_workflow(db, payment, order, conversation):
    """Called once under the receipt's Order -> Payment lock, before commit."""
    from app.models.order import PaymentStatus
    from app.models.customer_pilot import PilotTask
    metadata = payment.gateway_response or {}
    binding = metadata.get('pilot') or {}
    if binding.get('fulfilment_hold', True):
        order.flagged_for_review = True
    elif metadata.get('quote', {}).get('spec', {}).get('payment_plan') == 'cod' and order.total_paid < order.amount:
        order.payment_status = PaymentStatus.COD
    if binding.get('production_order'):
        from app.services.order_pickup_workflow import sync_order
        await sync_order(db, order)
        pickup = metadata.get('quote', {}).get('pickup_fee_paise', 0)
        cards = payment_card_count(payment)
        # Staff-path advances carry no quote run; attach the task to the newest run.
        run_id = binding.get('quote_run_id') or await db.scalar(select(Run.id)
            .where(Run.session_id == UUID(binding['session_id'])).order_by(Run.created_at.desc()).limit(1))
        if run_id:
            from app.models.customer_pilot import PilotSession
            from app.services.customer_pilot_tasks import record_task
            await record_task(db, await db.get(PilotSession, UUID(binding['session_id'])), await db.get(Run, UUID(str(run_id))),
                kind='order_ready', title='Paid order: ' + order.order_number + (f' ({cards} CARDS)' if cards > 1 else ''),
                summary=('Advance verified. Collect secure details, confirm the selected design and obtain design approval before production.'
                    if cards == 1 else f'Advance verified for {cards} CARDS. Cards: '
                    + '; '.join(quote_card_lines(QuoteSpec.model_validate(metadata['quote']['spec'])))
                    + '. The secure form takes ONE card; collect the other card(s) details separately, then confirm each design and obtain approval before production.')
                    + (' ₹400 pickup entitlement paid; arrange original-card collection after address and customer readiness are confirmed.' if pickup else ''))
        conversation.needs_attention = True


def existing_request_notice(payment):
    from app.services.customer_pilot_direct_qr import active_presentation
    if active_presentation(payment.gateway_response or {}) == 'direct_upi_qr':
        return 'Please use the payment QR shared above. After paying, share the screenshot so our team can confirm receipt.'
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
    setup = 'direct_qr' if payload.get('_direct_qr') or payload.get('_qr_text') else 'hosted_payment' if payload.get('_hosted_payment') else 'native_payment'
    return bool(cfg.get('real_payments') and cfg.get(setup, {}).get('ready'))


def method_config(cfg, requested=None):
    """QR is the configured default; alternatives are explicit model decisions."""
    if requested and cfg.get('payment_mechanism') == 'direct_upi_qr':
        return {**cfg, 'payment_mechanism': requested}
    return cfg


async def switch_qr_alternative(db, cfg, conv, session, run, payment, quote, prepared):
    """Keep one order/advance when a QR customer explicitly asks for card/native.

    A direct QR has no provider payable to cancel. Its immutable recipient stays
    in the audit; a later QR receipt still uses the manual reconciliation path.
    Never replace an attempted provider operation or reuse paid money.
    """
    order = await db.scalar(select(Order).where(Order.id == payment.order_id).with_for_update().execution_options(populate_existing=True))
    payment = await db.scalar(select(Payment).where(Payment.id == payment.id).with_for_update().execution_options(populate_existing=True))
    meta = payment.gateway_response or {}
    if (payment.status != TransactionStatus.PENDING or payment.verified_at or meta.get('manual_receipt_recorded')
        or order.total_paid or order.awaiting_payment_verification or order.flagged_for_review
        or order.conversation_id != conv.id or order.customer_id != conv.customer_id or order.brand_id != conv.brand_id
        or order.status != OrderStatus.PENDING or not same_quote_spec(meta.get('quote', {}).get('spec'), quote.spec)
        or payment.amount != Decimal(quote.pay_now_paise) / 100 or order.amount != Decimal(quote.total_paise) / 100
        or meta.get('direct_qr', {}).get('image_state') != 'sent'
        or meta.get('direct_qr', {}).get('text_state') in {'attempting', 'unknown'}
        or payment.payment_link_id or payment.razorpay_payment_id):
        return None, 'The current order or payment needs review before changing payment methods.'
    mechanism = prepared.get('mechanism')
    if mechanism not in {'hosted_link', 'native'} or not payment_dispatch_enabled(cfg, {'_hosted_payment': mechanism == 'hosted_link'}):
        return None, 'The requested payment option needs a setup check.'
    hosted = mechanism == 'hosted_link'
    if hosted:
        payload = {'type': 'text', 'text': {'body': 'Preparing your payment link.', 'preview_url': False}, '_hosted_payment': True}
    else:
        from app.services.customer_pilot_payment_payload import build_payment_payload
        native = cfg.get('native_payment') or {}
        channel = await db.get(Channel, conv.channel_id)
        customer = await db.get(Customer, conv.customer_id)
        if not native.get('deferred_address_ready') or native.get('phone_number_id') != channel.phone_number_id or quote.spec.payment_plan == 'full':
            return None, 'This WhatsApp payment option needs a setup check; our team can help with the payment link.'
        payload = build_payment_payload(quote=quote, customer_phone=to_wa_send_number(customer.phone), address=None,
            payment_configuration=native['configuration_name'], reference_id=payment.bank_reference,
            order_number=order.order_number, expires_at=datetime.now(timezone.utc)+timedelta(hours=24),
            now=datetime.now(timezone.utc), fulfilment_hold=False, allow_deferred_address=True, **native.get('product', {}))
        for key in ['to', 'messaging_product', 'recipient_type']:
            payload.pop(key, None)
    payment.gateway_response = {**meta, 'mechanism': mechanism, 'active_presentation': mechanism, 'dispatch_state': 'prepared',
        'method_changed_from': 'direct_upi_qr', 'whatsapp_message_id': None,
        **({'hosted': {'creation_state': 'prepared', 'expires_at': int((datetime.now(timezone.utc)+timedelta(hours=24)).timestamp())}} if hosted else {})}
    return {**payload, '_payment_id': str(payment.id)}, None


ASK_MAX_CHARS = 500
# Said in code, in the customer's script, to every Classic buyer before a QR: whatever the model wrote, nobody
# pays for a card without tap and learns it afterwards. Founder wording: change it here, all three variants.
TAP_LIMIT = {
    'english': 'Works at ATMs and by chip insert. Tap-to-pay not included.',
    'hinglish': 'Yeh ATM aur chip se chalega, tap se nahi.',
    'hindi': 'यह ATM और चिप से चलेगा, टैप से नहीं।'}


def tap_limit_line(tier, language):
    """The tap limit for a Classic card (any AMEX look included), else None. TapNpay taps."""
    return TAP_LIMIT.get(language, TAP_LIMIT['english']) if tier == 'classic' else None


def language_of(texts):
    """'hindi' for Devanagari, 'english' or 'hinglish' for Roman script by the recovery-notice word test, else 'english'.

    texts are the customer's text messages, newest first.
    """
    from app.services.customer_pilot_flow import latest_customer_script
    from app.services.customer_pilot_recovery import roman_language
    script = latest_customer_script([{'speaker': 'customer', 'text': t} for t in reversed(texts)])
    return 'hindi' if script == 'devanagari' else roman_language(texts[:3]) if script == 'latin' else 'english'


async def customer_language(db, conv):
    from app.models import Message, MessageType, SenderType
    return language_of([t or '' for t in await db.scalars(select(Message.content).where(Message.conversation_id == conv.id,
        Message.sender_type == SenderType.CUSTOMER, Message.message_type == MessageType.TEXT)
        .order_by(Message.created_at.desc()).limit(6))])


async def tap_line_for(db, conv, tier):
    """The tap limit in the customer's language for a Classic card; no query for any other tier."""
    return tap_limit_line(tier, await customer_language(db, conv)) if tier == 'classic' else None


def reply_carries_terms(reply, quote):
    """True when the owner brain's own reply states the money terms through server-filled slots."""
    slots = set(re.findall(r'\{\{([a-z_]+)\}\}', reply or ''))
    need = {'quote_total', 'quote_upfront'}
    if quote.balance_paise:
        need.add('quote_balance')
    if quote.cod_surcharge_paise:  # a surcharge or a pickup fee is never left out of the terms the customer reads
        need.add('quote_cod_fee')
    if quote.pickup_fee_paise:
        need.add('pickup_fee')
    return need <= slots


def review_payload(run, quote, address, *, native=False, direct=False, ask=None, tap=None, terms_in_ask=False, language=None):
    """Terms block from code. For a direct QR the closing ask may be the owner brain's own words.

    terms_in_ask: the owner brain's reply already carries the terms in the customer's language, so the English
    block is skipped and that reply is the terms message and stays the last line. The offer marking stays either
    way. The tap line is not added to it: the QR text that follows always carries the limit, and her closing line
    stays last. (If a hosted link is asked for instead, that path still carries the line.)
    """
    tap_text = f"\n\n{tap}" if tap else ''
    if terms_in_ask and direct and not address and isinstance(ask, str) and ask.strip():
        # The QR text that follows always carries the limit. Her closing line stays last.
        return {'type': 'text', '_payment_offer': str(run.id), 'text': {'body': ask.strip(), 'preview_url': False}}
    if language and direct and not address:
        # qr_moment_v2: the same terms in the customer's language, booking-advance framing, one closing question.
        from app.services.customer_pilot_qr_moment import offer_body
        closing = ask.strip() if isinstance(ask, str) and 0 < len(ask.strip()) <= ASK_MAX_CHARS else None
        return {'type': 'text', '_payment_offer': str(run.id), 'text': {
            'body': offer_body(quote, language, tap=tap, ask=closing), 'preview_url': False}}
    spec = quote.spec
    service = 'Self-transfer' if spec.service == 'self' else 'Full service'
    design = (product_name(spec) if spec.mx_variant else 'Your customised TapNpay design' if spec.custom and spec.tier == 'tapnpay'
        else 'Your customised design' if spec.custom else 'Our design with your details')
    body = (f"*{'Pay in full' if spec.payment_plan == 'full' else 'Advance to confirm your order'}: {_inr(quote.pay_now_paise)}*"
            + (f" (includes {_inr(quote.pickup_fee_paise)} pickup)" if quote.pickup_fee_paise else "")
            + f"\nBalance: *{_inr(quote.balance_paise)}*"
            + (f" on delivery (includes {_inr(quote.cod_surcharge_paise)} COD charge)." if spec.payment_plan == 'cod' else " once your card is ready, before dispatch." if quote.balance_paise else ".")
            + (f"\nTotal: {_inr(quote.total_paise)} · {service} · {design}" if not spec.extra_cards else
               f"\nTotal: {_inr(quote.total_paise)} · {quote.quantity} cards in one order\n" + '\n'.join(quote_card_lines(spec)))
            + tap_text)
    if address:
        body += (f"\n\nDeliver to: {address.name}, {address.address_line1}, "
                 + (f"{address.address_line2}, " if address.address_line2 else "")
                 + f"{address.city}, {address.state} {address.postal_code}.")
    closing = ask.strip() if direct and not address and isinstance(ask, str) else ''
    body += (f"\n\n{closing}" if 0 < len(closing) <= ASK_MAX_CHARS else "\n\nShall I send the payment QR?" if direct else "\n\nShall I send the WhatsApp payment request?" if native else "\n\nShall I send the payment link?") if not address else "\n\nReply *Confirm payment* to receive a real payment request."
    return {'type': 'text', '_payment_offer': str(run.id), 'text': {'body': body, 'preview_url': False}}


async def prepare_offer(db, cfg, conv, run, proposal, quote, *, ask=None):
    if not cfg.get('real_payments'):
        return None, 'Payments are simulated in this pilot; no payable request has been created.'
    previous = await prior_payment(db, conv)
    if previous:
        if previous.status == TransactionStatus.SUCCESS and previous.verified_at:
            return None, verified_payment_notice(previous, await db.get(Order, previous.order_id))
        if await dispute_of(db, previous):
            return None, PAYMENT_DISPUTE_NOTICE
        prior_spec = (previous.gateway_response or {}).get('quote', {}).get('spec')
        if quote and prior_spec and not same_quote_spec(prior_spec, quote.spec):
            return None, 'There is an earlier payment request for different order details. Our team will check it before changing the amount.'
        if cfg.get('payment_mechanism') == 'direct_upi_qr':
            from app.services.customer_pilot_direct_qr import prepare
            from app.models.customer_pilot import PilotSession
            return await prepare(db, cfg, conv, await db.get(PilotSession, run.session_id), run, previous, quote)
        return None, existing_request_notice(previous)
    if cfg.get('production_orders') and await active_existing_order(db, conv):
        return None, 'You already have an order with us. Our team will check it before creating another payment request.'
    if not cfg.get('direct_qr' if cfg.get('payment_mechanism') == 'direct_upi_qr' else 'hosted_payment' if hosted_enabled(cfg) else 'native_payment', {}).get('ready'):
        return None, 'The payment request is not available yet; our team needs to complete its setup.'
    if not quote:
        return None, 'Please confirm the card and service you would like so I can show the correct advance.'
    if cfg.get('payment_mechanism', 'native') == 'native' and not proposal.shipping_address and quote.spec.payment_plan == 'full':
        from app.models.customer_pilot import PilotTask
        if not await db.scalar(select(PilotTask.id).where(PilotTask.session_id == run.session_id,
            PilotTask.kind == 'payment_review', PilotTask.status == 'open').limit(1)):
            from app.models.customer_pilot import PilotSession
            from app.services.customer_pilot_tasks import record_task
            await record_task(db, await db.get(PilotSession, run.session_id), run, kind='payment_review',
                title='Customer requested full payment', summary='Native advance-first checkout supports the deposit. Help the customer with their full-payment request without collecting banking details in chat.')
            conv.needs_attention = True
        return None, (f"We can confirm your order with {_inr(quote.deposit_paise + quote.pickup_fee_paise)} advance first,"
            " with the remaining amount once your card is ready. Our team can help if you prefer full payment.")
    if cfg.get('payment_mechanism', 'native') == 'native' and not proposal.shipping_address and not cfg.get('native_payment', {}).get('deferred_address_ready'):
        return None, 'The WhatsApp payment setup is being checked. No payment request has been sent.'
    address = None if cfg.get('payment_mechanism') in {'hosted_link', 'direct_upi_qr'} else proposal.shipping_address
    from app.services import customer_pilot_qr_moment as qr_moment
    language = await customer_language(db, conv) if qr_moment.enabled(cfg) else None
    payload = review_payload(run, quote, address, native=not hosted_enabled(cfg), direct=cfg.get('payment_mechanism') == 'direct_upi_qr', ask=ask,
        tap=await tap_line_for(db, conv, tap_tier(quote.spec)), terms_in_ask=isinstance(ask, str) and reply_carries_terms(proposal.reply, quote),
        language=language)
    run.proposal = {**run.proposal, '_payment_offer': {'address': address.model_dump() if address else None, 'quote': quote.spec.model_dump(), 'mechanism': cfg.get('payment_mechanism', 'native')}}
    return payload, None


async def confirm_payment(db, cfg, conv, session, run, offer_id, *, direct_request=False):
    """Returns a bound native/hosted outbox payload or explanation; never sends itself."""
    if not cfg.get('real_payments'):
        return None, 'The WhatsApp payment connection needs a setup check. No payable request was created.'
    if cfg.get('production_orders'):
        # Two conversations for the same customer cannot create two deposits.
        await db.scalar(select(Customer).where(Customer.id == conv.customer_id).with_for_update())
    previous = await prior_payment(db, conv)
    if previous:
        if await dispute_of(db, previous):
            return None, PAYMENT_DISPUTE_NOTICE
        return None, (verified_payment_notice(previous, await db.get(Order, previous.order_id)) if previous.status == TransactionStatus.SUCCESS and previous.verified_at
                      else existing_request_notice(previous))
    if cfg.get('production_orders') and await active_existing_order(db, conv):
        return None, 'You already have an order with us. Our team will check it before creating another payment request.'
    offer = await db.get(Run, UUID(offer_id))
    if direct_request:
        prepared = (run.proposal or {}).get('_payment_offer')
        if offer is not run or run.status != 'running' or not prepared:
            return None, None
        quote = compute_quote(QuoteSpec.model_validate(prepared['quote']))
        evidence = await requested_quote_evidence(db, conv, run, quote)
        if not evidence:
            return None, None
        run.proposal = {**run.proposal, '_payment_consent': evidence}
    elif not offer or offer.session_id != session.id or offer.status != 'sent' or offer.revision != run.revision - 1:
        return None, 'That payment confirmation is no longer current. Please ask for an updated payment summary.'
    prepared = (offer.proposal or {}).get('_payment_offer')
    from app.models import Message
    sent_at = await db.scalar(select(Message.created_at).join(Outbound,
        Outbound.provider_id == Message.whatsapp_message_id).where(Outbound.run_id == offer.id,
        Outbound.status == 'sent', Outbound.payload['_payment_offer'].astext == str(offer.id),
        (Message.failed_at.is_(None) | Message.delivered_at.is_not(None) | Message.read_at.is_not(None)))
        .order_by(Message.created_at.desc()).limit(1))
    from app.services import customer_pilot as pilot
    if not prepared or (not direct_request and (not sent_at or sent_at < pilot.context_start(cfg, session)
        or not conv.last_customer_message_at or conv.last_customer_message_at <= pilot.now() - timedelta(hours=23))):
        return None, 'Please request a fresh payment summary before proceeding.'
    payload, notice = await create_payment_request(db, cfg, conv, session, run, offer, prepared)
    if payload:
        quote = compute_quote(QuoteSpec.model_validate(prepared['quote']))
        run.quote = {**asdict(quote), 'spec': quote.spec.model_dump()}
    return payload, notice


async def payment_order_disposition(db, conv, quote):
    """Read-only preview and reservation check share the same exact unpaid-order rules."""
    order = await active_existing_order(db, conv)
    if not order:
        return None, None
    expected_type = order_card_type(quote.spec)
    expected_service = order_service_type(quote.spec)
    money = lambda value: Decimal(value) / 100
    has_payment = await db.scalar(select(Payment.id).where(Payment.order_id == order.id).limit(1))
    if (order.conversation_id != conv.id or order.customer_id != conv.customer_id or order.brand_id != conv.brand_id
        or order.status != OrderStatus.PENDING or order.payment_status != PaymentStatus.PENDING or order.total_paid != 0 or has_payment
        or order.flagged_for_review or order.awaiting_payment_verification
        or order.amount != money(quote.total_paise) or order.advance_amount != money(quote.pay_now_paise)
        or order.discount != money(quote.discount_paise) or order.service_type != expected_service
        or order.card_type != expected_type or bool(order.pickup_requested) != bool(quote.pickup_fee_paise)
        or order.currency != 'INR' or order.market != 'IN' or order.shipping_country != 'IN'
        or (order.card_quantity or 1) != (1 if not quote.spec.extra_cards else order_card_quantity(quote.spec))):
        return None, 'You already have an order with us. Our team will check it before creating another payment request.'
    # AMEX variants share card type/price; the exact product identity must agree.
    if (quote.spec.mx_variant or quote.spec.extra_cards) and order.card_design != order_card_design(quote.spec):
        return None, 'The existing order has different design details. Our team will check it before another payment request.'
    # QuoteSpec has no CarbonCraft design identity. Matching price/card type
    # cannot authorize reusing a different named design or selected line item.
    if not quote.spec.mx_variant and not quote.spec.extra_cards and (order.card_design not in {None, '', 'Metal card', 'Your customised metal card'}
        or order.product_id or order.design_description or order.customization_notes or order.items):
        return None, 'The existing order has selected design details. Our team will check it before another payment request.'
    return order, None


TAPNPAY_CHIP_NOTICE = ('TapNpay works only on some chips, so I need to check yours first. Please send a clear photo '
    'of the chip on your current card here. Once it is cleared I will send the payment QR.')


def chip_check_for_base(cfg):
    """cfg chip_check.base_brain: the TapNpay chip gate also guards the base brain. Default on (a safety check);
    an explicit false restores the owner-brain-only gate."""
    setting = cfg.get('chip_check')
    return not (isinstance(setting, dict) and setting.get('base_brain') is False)


async def tapnpay_chip_checked(db, conv, session, run, *, model_statement=True):
    """TapNpay only. The customer must have sent a picture after we first quoted them TapNpay in this chat. Owner
    brain (model_statement): the model must also say in `chip_cleared` that this turn's chip is cleared. The base
    brain's policy has no such field, so for it only an explicit chip_cleared=false blocks. Code cannot see the
    chip, so this stops a TapNpay QR with no photo at all."""
    cleared = (run.proposal or {}).get('chip_cleared')
    if (model_statement and cleared is not True) or cleared is False:
        return False
    from app.models import Message, MessageType, SenderType
    from app.services import customer_pilot as pilot
    quoted_at = await db.scalar(select(Message.created_at).join(Outbound, Outbound.provider_id == Message.whatsapp_message_id)
        .join(Run, Run.id == Outbound.run_id).where(Run.session_id == session.id, Run.status == 'sent',
            or_(Run.quote['spec']['tier'].astext == 'tapnpay', Run.quote['spec']['extra_cards'].contains([{'tier': 'tapnpay'}])),
            Outbound.status == 'sent', Outbound.payload['type'].astext == 'text',
            Message.conversation_id == conv.id, Message.sender_type == SenderType.AI,
            Message.created_at >= pilot.context_start(await pilot.config(db), session))
        .order_by(Message.created_at).limit(1))
    return bool(quoted_at and await db.scalar(select(Message.id).where(Message.conversation_id == conv.id,
        Message.sender_type == SenderType.CUSTOMER, Message.message_type == MessageType.IMAGE,
        Message.created_at > quoted_at).limit(1)))


async def create_payment_request(db, cfg, conv, session, run, offer, prepared, *, staff_approved=False):
    """Reserve one native/hosted request after caller-validated customer or staff consent.

    Caller holds Conversation -> Session locks. No provider call or source-Run
    mutation; both autonomous and reviewed staff paths use these same guards.
    A teammate's reviewed request (staff_approved) is a person's decision and skips the owner brain's chip gate.
    """
    if not cfg.get('real_payments'):
        return None, 'The WhatsApp payment connection needs a setup check. No payable request was created.'
    if offer.session_id != session.id or session.conversation_id != conv.id:
        return None, 'The payment request does not belong to this conversation.'
    quote = compute_quote(QuoteSpec.model_validate(prepared['quote']))
    if not offer.quote or not same_quote_spec(offer.quote.get('spec'), quote.spec):
        return None, 'The agreed payment details have changed. Please review the current terms.'
    await db.scalar(select(Customer).where(Customer.id == conv.customer_id).with_for_update())
    previous = await prior_payment(db, conv)
    if previous:
        if await dispute_of(db, previous):
            return None, PAYMENT_DISPUTE_NOTICE
        if prepared.get('mechanism') == 'direct_upi_qr':
            from app.services.customer_pilot_direct_qr import prepare
            return await prepare(db, cfg, conv, session, run, previous, quote)
        if (previous.gateway_response or {}).get('mechanism') == 'direct_upi_qr':
            return await switch_qr_alternative(db, cfg, conv, session, run, previous, quote, prepared)
        meta = previous.gateway_response or {}
        if (meta.get('direct_qr') and meta.get('mechanism') == prepared.get('mechanism')
            and previous.status == TransactionStatus.PENDING and not previous.verified_at):
            # Switching back to an existing provider option reuses its original
            # link/request; a QR presentation must not hide that option.
            previous.gateway_response = {**meta, 'active_presentation': meta['mechanism']}
        return None, (verified_payment_notice(previous, await db.get(Order, previous.order_id))
            if previous.status == TransactionStatus.SUCCESS and previous.verified_at else existing_request_notice(previous))
    if has_tapnpay(quote.spec) and not staff_approved:
        from app.services.customer_pilot_brain import brain_for
        # About 1 in 10 chips cannot carry TapNpay and there is no refund rule: no TapNpay money before the chip check.
        # Both brains (cfg chip_check.base_brain, default on); the owner brain must also state chip_cleared.
        owner = brain_for(cfg, conv.id, session) == 'owner'
        if (owner or chip_check_for_base(cfg)) and not await tapnpay_chip_checked(db, conv, session, run, model_statement=owner):
            return None, TAPNPAY_CHIP_NOTICE
    existing_order, conflict = await payment_order_disposition(db, conv, quote)
    if conflict:
        return None, conflict
    if existing_order:
        existing_id = existing_order.id
        await db.scalar(select(Order).where(Order.id == existing_id).with_for_update().execution_options(populate_existing=True))
        existing_order, conflict = await payment_order_disposition(db, conv, quote)
        if conflict or not existing_order or existing_order.id != existing_id:
            return None, conflict or 'The existing order changed while preparing payment. Our team will review it.'
    quote = compute_quote(QuoteSpec.model_validate(prepared['quote']))
    direct = prepared.get('mechanism') == 'direct_upi_qr'
    hosted = prepared.get('mechanism') == 'hosted_link'
    if direct:
        from app.services.customer_pilot_direct_qr import profile_for
        try:
            await profile_for(db, conv)
        except ValueError:
            return None, 'The receiving QR needs a setup check.'
    if not payment_dispatch_enabled(cfg, {'_hosted_payment': hosted, '_direct_qr': direct}):
        return None, 'The payment connection needs a setup check.'
    deferred_native = not hosted and prepared.get('address') is None and cfg.get('native_payment', {}).get('deferred_address_ready') is True
    if not hosted and not direct and prepared.get('address') is None and (not deferred_native or quote.spec.payment_plan == 'full'):
        return None, 'Our team needs to check this payment setup. No new payment request has been sent.'
    address = None if hosted or direct or deferred_native else ShippingAddress.model_validate(prepared['address'])
    channel = await db.get(Channel, conv.channel_id)
    native = cfg.get('native_payment', {})
    if not hosted and not direct and native.get('phone_number_id') != channel.phone_number_id:
        return None, 'The payment sender needs a setup check. No payable request was created.'
    customer = await db.get(Customer, conv.customer_id)
    order_id, payment_id = existing_order.id if existing_order else uuid4(), uuid4()
    production = cfg.get('production_orders') is True
    if existing_order:
        order_number = existing_order.order_number
    elif production:
        from app.services.order_service import OrderService
        brand = await db.get(Brand, conv.brand_id)
        order_number = await OrderService(db).generate_order_number(brand.order_prefix)
    else:
        order_number = 'CCP-' + order_id.hex[:15].upper()
    reference = ('CCA' if production else 'CCP') + payment_id.hex
    from app.services.customer_pilot_payment_payload import build_payment_payload
    current = datetime.now(timezone.utc)
    if direct:
        payload = {}
    elif hosted:
        payload = {'type': 'text', 'text': {'body': 'Preparing your payment link.', 'preview_url': False}, '_hosted_payment': True}
    else:
        payload = build_payment_payload(quote=quote, customer_phone=to_wa_send_number(customer.phone), address=address,
            payment_configuration=native['configuration_name'], reference_id=reference, order_number=order_number,
            expires_at=current + timedelta(hours=24), now=current, fulfilment_hold=not production,
            allow_deferred_address=deferred_native, **native.get('product', {}))
    # Payload is ready and validated before writing commercial records. No shared
    # create_order hooks, SMS, reminders, production or courier calls run here.
    money = lambda p: Decimal(p) / 100
    order = existing_order or Order(id=order_id, order_number=order_number, customer_id=conv.customer_id,
        card_quantity=order_card_quantity(quote.spec),
        brand_id=conv.brand_id, conversation_id=conv.id, source=OrderSource.WHATSAPP,
        created_by_type=OrderCreatedByType.SYSTEM,
        pickup_requested=bool(quote.pickup_fee_paise),
        card_type=order_card_type(quote.spec),
        service_type=order_service_type(quote.spec),
        card_design=order_card_design(quote.spec) if production else 'Founder pilot - design requires review',
        customization_notes=((cards_note(quote.spec) + '\n' + (session.summary or '') if quote.spec.extra_cards else session.summary) if production else None),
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
            + '. Secure details and exact design approval required before production. Quote stored on payment ledger.'
            + (' ' + cards_note(quote.spec) if quote.spec.extra_cards else '')) if production else
            'Founder pilot. No automatic engraving, pickup, shipment or refund. Accepted quote and pickup entitlement stored on payment metadata.'
            + (' ' + cards_note(quote.spec) if quote.spec.extra_cards else ''))
    payment = Payment(id=payment_id, order_id=order_id, brand_id=conv.brand_id,
        amount=money(quote.pay_now_paise), currency='INR',
        payment_type=PaymentType.FULL if quote.spec.payment_plan == 'full' else PaymentType.ADVANCE,
        bank_reference=reference, status=TransactionStatus.PENDING,
        gateway_response={'pilot': {'session_id':str(session.id), 'conversation_id':str(conv.id),
            'channel_id':str(conv.channel_id), 'customer_id':str(conv.customer_id),
            'quote_run_id':str(offer.id), 'fulfilment_hold':not production, 'production_order':production,
            **({'direct_close': True} if prepared.get('direct_close') else {})},
            'quote': {**asdict(quote), 'spec':quote.spec.model_dump()}, 'dispatch_state':'prepared',
            'mechanism': 'direct_upi_qr' if direct else 'hosted_link' if hosted else 'native',
            **({'hosted': {'creation_state': 'prepared', 'expires_at': int((current + timedelta(hours=24)).timestamp())}} if hosted else {})},
        notes='WhatsApp order advance; collect secure details after verified payment' if production else 'Founder pilot payment; hold fulfilment for review')
    if not existing_order:
        db.add(order)
        await db.flush()
    db.add(payment)
    await db.flush()
    if direct:
        from app.services.customer_pilot_direct_qr import prepare
        return await prepare(db, cfg, conv, session, run, payment, quote)
    # Destination is always re-bound by pilot.dispatch, never taken from a model.
    for key in ['to', 'messaging_product', 'recipient_type']:
        payload.pop(key, None)
    payload['_payment_id'] = str(payment.id)
    return payload, None


async def payment_dispatch_blocker(db, conv, session, run, payload, *, expected_state):
    """Recheck the committed checkout immediately before I/O; retain ledger locks.

    The caller already holds Conversation -> Session. Receipt reconciliation uses
    Order -> Payment too, so neither can change the ledger during this send.
    """
    if not payload.get('_payment_id'):
        return None
    try:
        payment_id = UUID(payload['_payment_id'])
    except (ValueError, TypeError):
        return 'invalid_payment_binding'
    order_id = await db.scalar(select(Payment.order_id).where(Payment.id == payment_id))
    if not order_id:
        return 'payment_missing'
    order = await db.scalar(select(Order).where(Order.id == order_id).with_for_update().execution_options(populate_existing=True))
    payment = await db.scalar(select(Payment).where(Payment.id == payment_id).with_for_update().execution_options(populate_existing=True))
    if not order or not payment or payment.order_id != order.id:
        return 'payment_order_changed'
    metadata = payment.gateway_response or {}
    binding = metadata.get('pilot') or {}
    if (order.conversation_id != conv.id or order.customer_id != conv.customer_id or order.brand_id != conv.brand_id
        or payment.brand_id != conv.brand_id
        or any(binding.get(key) != str(value) for key, value in {
            'conversation_id':conv.id, 'customer_id':conv.customer_id, 'channel_id':conv.channel_id,
            'session_id':session.id}.items())):
        return 'payment_binding_changed'
    if (payment.status != TransactionStatus.PENDING or payment.verified_at or order.total_paid != 0
        or order.status != OrderStatus.PENDING or order.payment_status != PaymentStatus.PENDING
        or order.awaiting_payment_verification):
        return 'payment_or_order_no_longer_unpaid'
    from app.services.customer_pilot_direct_qr import is_qr, blocker
    qr = is_qr(payload)
    if qr:
        reason = await blocker(db, conv, session, payload, payment, order, expected_state)
        if reason:
            return reason
    elif metadata.get('dispatch_state') != expected_state:
        return 'payment_dispatch_already_attempted'
    if (payment.currency != 'INR' or order.currency != 'INR' or order.market != 'IN'
        or order.shipping_country != 'IN'
        or (not qr and bool(payload.get('_hosted_payment')) != (metadata.get('mechanism') == 'hosted_link'))):
        return 'payment_mechanism_changed'
    if metadata.get('order_advance'):
        if order.flagged_for_review: return 'order_requires_review'
        from app.services.customer_pilot_order_advance import dispatch_blocker
        return await dispatch_blocker(db, conv, session, payment, order)
    probe = binding.get('receipt_probe') is True
    if probe:
        if (run.proposal.get('_source') != 'founder_receipt_probe' or binding.get('quote_run_id') != str(run.id)
            or not binding.get('fulfilment_hold') or binding.get('production_order')
            or payment.amount != Decimal('1') or order.amount != Decimal('1') or not order.flagged_for_review):
            return 'receipt_probe_binding_changed'
    else:
        if order.flagged_for_review and not (binding.get('fulfilment_hold') is True and binding.get('production_order') is False):
            return 'order_requires_review'
        try:
            quote = compute_quote(QuoteSpec.model_validate(metadata['quote']['spec']))
            source = await db.get(Run, UUID(binding['quote_run_id']), populate_existing=True)
        except (KeyError, ValueError, TypeError):
            return 'quote_binding_invalid'
        money = lambda value: Decimal(value) / 100
        expected_type = order_card_type(quote.spec)
        if (not source or source.session_id != session.id or not source.quote
            or not same_quote_spec(source.quote.get('spec'), quote.spec)
            or payment.amount != money(quote.pay_now_paise) or order.amount != money(quote.total_paise)
            or order.advance_amount != money(quote.pay_now_paise) or order.discount != money(quote.discount_paise)
            or order.card_type != expected_type
            or order.service_type != order_service_type(quote.spec)
            or bool(order.pickup_requested) != bool(quote.pickup_fee_paise)
            or (quote.spec.mx_variant and binding.get('production_order') and order.card_design != product_name(quote.spec))
            or (quote.spec.extra_cards and binding.get('production_order')
                and (order.card_design != order_card_design(quote.spec) or order.card_quantity != order_card_quantity(quote.spec)))
            or any(metadata['quote'].get(key) != getattr(quote, key) for key in ('total_paise', 'pay_now_paise', 'balance_paise'))):
            return 'payment_terms_changed'
    if not qr and not payload.get('_hosted_payment'):
        parameters = payload.get('interactive', {}).get('action', {}).get('parameters', {})
        if (parameters.get('reference_id') != payment.bank_reference
            or parameters.get('currency') != payment.currency
            or parameters.get('total_amount', {}).get('value') != int(payment.amount * 100)
            or parameters.get('total_amount', {}).get('offset') != 100):
            return 'payment_payload_changed'
    return None


async def mark_dispatch(db, payload, state, provider_id=None):
    if not payload.get('_payment_id'):
        return
    payment = (await db.execute(select(Payment).where(Payment.id == UUID(payload['_payment_id'])).with_for_update().execution_options(populate_existing=True))).scalar_one_or_none()
    if payment:
        from app.services.customer_pilot_direct_qr import is_qr, mark
        if is_qr(payload):
            return await mark(db, payment, payload, state, provider_id)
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


async def prepare_founder_native_probe(db, session_id):
    """Replace only a provider-verified cancelled, unpaid hosted ₹1 test.

    Reuses the held test order and creates a new ledger/reference. Explicitly
    tests a physical-goods advance with deferred address, no invented beneficiary.
    API acceptance alone does not establish a broader Meta policy interpretation.
    """
    from app.models import Message, SenderType
    from app.models.customer_pilot import PilotDesignJob
    from app.services import customer_pilot as pilot
    from app.services.customer_pilot_hosted_payment import provider
    from app.services.customer_pilot_payment_payload import build_receipt_probe_payload
    conv, session = await pilot.lock_session(db, session_id)
    cfg = await pilot.config(db)
    customer = await db.get(Customer, conv.customer_id)
    channel = await db.get(Channel, conv.channel_id)
    native = cfg.get('native_payment', {})
    if (to_wa_send_number(customer.phone or '') != cfg.get('recipient')
        or not await pilot.scoped(db, cfg, conv) or not payment_dispatch_enabled(cfg, {})
        or native.get('phone_number_id') != channel.phone_number_id
        or session.owner != 'pilot' or session.status != 'active'
        or not session.last_inbound_at or session.last_inbound_at < pilot.now()-timedelta(hours=23)):
        raise ValueError('Founder native probe scope is unavailable')
    if await db.scalar(select(PilotDesignJob.id).where(PilotDesignJob.session_id == session.id,
        PilotDesignJob.status.in_(['queued','running','ready','sending'])).limit(1)) or await db.scalar(
        select(Run.id).where(Run.session_id == session.id, Run.status.in_(['queued','running','sending','unknown'])).limit(1)):
        raise ValueError('Founder work must be idle')
    probes = list(await db.scalars(select(Payment).join(Order).where(Order.customer_id == conv.customer_id,
        Order.brand_id == conv.brand_id, Payment.gateway_response['pilot']['receipt_probe'].astext == 'true')))
    if len(probes) != 1:
        raise ValueError('A native probe already exists or hosted replacement is ambiguous')
    old = probes[0]
    order = await db.scalar(select(Order).where(Order.id == old.order_id).with_for_update().execution_options(populate_existing=True))
    old = await db.scalar(select(Payment).where(Payment.id == old.id).with_for_update().execution_options(populate_existing=True))
    oldmeta = old.gateway_response or {}
    if (old.amount != Decimal('1') or old.verified_at or old.status != TransactionStatus.FAILED
        or oldmeta.get('mechanism') != 'hosted_link' or oldmeta.get('hosted', {}).get('cancel_state') != 'cancelled'
        or oldmeta.get('replaced_by_native_payment_id') or order.advance_paid or order.balance_paid
        or order.amount != Decimal('1') or not order.flagged_for_review):
        raise ValueError('Hosted test must be cancelled and unpaid before native replacement')
    link = await provider('GET', 'payment_links/' + old.payment_link_id)
    if (link.get('id') != old.payment_link_id or link.get('reference_id') != old.bank_reference
        or link.get('status') != 'cancelled' or link.get('amount_paid') != 0 or link.get('payments')
        or link.get('amount') != 100 or link.get('currency') != 'INR'):
        raise ValueError('Provider has not confirmed cancellation without payment')
    source = await db.scalar(select(Message).where(Message.conversation_id == conv.id,
        Message.sender_type != SenderType.CUSTOMER, Message.whatsapp_message_id.is_not(None),
        Message.whatsapp_message_id.not_in(select(Outbound.provider_id).where(Outbound.payload['_payment_id'].astext.is_not(None), Outbound.provider_id.is_not(None))),
        Message.id.not_in(select(Run.message_id))).order_by(Message.created_at.desc()).limit(1))
    if not source:
        raise ValueError('Native probe source message unavailable')
    pid, rid = uuid4(), uuid4()
    reference = 'CCP' + pid.hex
    payload = build_receipt_probe_payload(customer_phone=to_wa_send_number(customer.phone), address=None, allow_deferred_address=True,
        payment_configuration=native['configuration_name'], reference_id=reference, order_number=order.order_number,
        expires_at=pilot.now()+timedelta(hours=24), now=pilot.now(), **native.get('product', {}))
    await pilot.cancel_pending(db, session, 'founder_native_receipt_probe')
    payment = Payment(id=pid, order_id=order.id, brand_id=conv.brand_id, amount=Decimal('1'), currency='INR',
        payment_type=PaymentType.ADVANCE, status=TransactionStatus.PENDING, bank_reference=reference,
        notes='Founder-authorized ₹1 native test replacing the verified cancelled hosted test.',
        gateway_response={'pilot': {**oldmeta['pilot'], 'quote_run_id': str(rid)}, 'mechanism': 'native',
            'dispatch_state': 'prepared', 'quote': oldmeta.get('quote', {}),
            'probe_baseline': oldmeta.get('probe_baseline', {}), 'replaces_hosted_payment_id': str(old.id),
            'native_deferred_address_probe': True})
    old.gateway_response = {**oldmeta, 'replaced_by_native_payment_id': str(pid)}
    db.add(payment)
    run = Run(id=rid, session_id=session.id, message_id=source.id, revision=session.revision,
        status='sending', leased_until=pilot.now()+timedelta(seconds=180),
        proposal={'reply': 'Founder-authorized ₹1 native WhatsApp test.', 'request_human': False, '_source': 'founder_receipt_probe'})
    db.add(run)
    await db.flush()
    for key in ['to','messaging_product','recipient_type']:
        payload.pop(key, None)
    payload['_payment_id'] = str(pid)
    db.add(Outbound(id=uuid4(), run_id=rid, ordinal=0, status='pending', payload=payload))
    await db.flush()
    return rid, pid
