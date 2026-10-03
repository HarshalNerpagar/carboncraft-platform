"""Reviewed native advance requests, bound to real quote/customer evidence.

Private entries are the durable outbox for staff-approved tasks. The model never
chooses a payable amount, invents a customer message, or gains chat ownership.
"""
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import select

from app.models import Agent, Channel, Customer, Message, MessageType, SenderType
from app.models.conversation import ConversationStatus
from app.models.customer_pilot import PilotRun as Run, PilotSession as Session
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.models.order import Order
from app.models.payment import Payment, TransactionStatus
from app.services import customer_pilot as pilot
from app.services.customer_pilot_policy import PaymentDecision, QuoteSpec, compute_quote, product_name
from app.utils.phone import to_wa_send_number


def reject(message):
    raise HTTPException(409, message)


async def context(db, conv, session):
    """The latest customer burst, even when Mira already replied unnecessarily.

    This context is assembled exclusively from persisted chat/quote evidence.
    The private model interprets the whole burst; execution revalidates it.
    """
    from app.services.customer_pilot_payment_intent import latest_sent_quote
    trigger = await db.scalar(select(Message).where(Message.conversation_id == conv.id,
        Message.sender_type == SenderType.CUSTOMER).order_by(Message.created_at.desc(), Message.id.desc()).limit(1))
    if not trigger or trigger.created_at < pilot.now() - timedelta(hours=1):
        return None
    seller = await db.scalar(select(Message).where(Message.conversation_id == conv.id,
        Message.sender_type != SenderType.CUSTOMER, Message.created_at < trigger.created_at)
        .order_by(Message.created_at.desc(), Message.id.desc()).limit(1))
    cutoff = seller.created_at if seller else session.created_at
    burst = list(await db.scalars(select(Message).where(Message.conversation_id == conv.id,
        Message.sender_type == SenderType.CUSTOMER, Message.created_at > cutoff,
        Message.created_at <= trigger.created_at).order_by(Message.created_at, Message.id).limit(31)))
    quote = await latest_sent_quote(db, session, before=burst[0].created_at if burst else trigger.created_at)
    latest = await latest_sent_quote(db, session)
    if not quote or not latest:
        return None
    return {'quote': quote, 'customer_messages': [{'id': str(m.id),
        'text': pilot.clean_context_text(m.content or '')[:1200], 'type': m.message_type.value,
        'reply_to_message_id': str(m.reply_to_message_id) if m.reply_to_message_id else None,
        'reply_to_whatsapp_id': m.reply_to_whatsapp_id} for m in burst],
        'latest_seller_message_id': str(seller.id) if seller else None,
        'decision_allowed': bool(burst and len(burst) <= 30 and quote['spec'] == latest['spec']
            and quote['disclosed'] and quote['current_prices'] and not quote['failed']
            and not latest['failed'] and latest['current_prices']
            and datetime.fromisoformat(quote['expires_at']) > pilot.now())}


async def binding(db, conv, session, decision):
    from app.services.customer_pilot_payment_intent import validate_payment_decision
    evidence = await context(db, conv, session)
    if not decision:
        reject('Review the customer’s current request to pay against the sent price and advance first.')
    decision = PaymentDecision.model_validate(decision)
    validated, reason = await validate_payment_decision(db, conv, session, None, decision, None, context=evidence)
    if not validated:
        reject('The current payment terms or customer request need a fresh review (' + reason + '). Nothing was sent.')
    return evidence['quote'], validated['evidence']


async def preview(db, conv, action, *, payment_decision=None):
    from app.services import customer_pilot_payments as payments
    session = await db.scalar(select(Session).where(Session.conversation_id == conv.id))
    cfg = await pilot.config(db)
    if action.amount_paise is not None:
        reject('The advance amount comes from the agreed quote, not a manual override.')
    native = cfg.get('native_payment') or {}
    channel = await db.get(Channel, conv.channel_id)
    customer = await db.get(Customer, conv.customer_id)
    if (not cfg.get('real_payments') or cfg.get('payment_mechanism', 'native') != 'native'
            or not native.get('ready') or not native.get('deferred_address_ready')
            or not channel or not channel.is_active or native.get('phone_number_id') != channel.phone_number_id):
        reject('The native WhatsApp advance connection needs a setup check. No request was sent.')
    if not session or not customer or not customer.phone:
        reject('The customer or conversation is unavailable for this request.')
    source, evidence = await binding(db, conv, session, payment_decision)
    quote = compute_quote(QuoteSpec.model_validate(source['spec']))
    if quote.spec.payment_plan not in {'advance', 'cod'}:
        reject('This action sends an advance request. Review the full-payment request separately.')
    order, notice = await payments.payment_order_disposition(db, conv, quote)
    if notice:
        reject(notice)
    if action.order_number and (not order or order.order_number != action.order_number):
        reject('The named order does not match this customer’s current unpaid quote.')
    from app.services.customer_pilot_staff_actions import snapshot
    return {'kind': 'send_advance_request', 'order_number': order.order_number if order else None,
        'order_id': str(order.id) if order else None, 'amount_inr': str(Decimal(quote.pay_now_paise) / 100),
        'total_inr': str(Decimal(quote.total_paise) / 100),
        'paid_before_inr': '0', 'paid_after_inr': '0',
        'balance_after_inr': str(Decimal(quote.balance_paise) / 100),
        'status_before': order.status.value if order else 'not_created', 'status_after': 'pending',
        'method': 'WhatsApp Review and Pay', 'send_details': False,
        'pickup_fee_inr': str(Decimal(quote.pickup_fee_paise) / 100),
        'product': product_name(quote.spec), 'service': quote.spec.service,
        'payment_plan': quote.spec.payment_plan, 'quote_run_id': source['quote_run_id'],
        'quote_spec': quote.spec.model_dump(), 'quote_expires_at': source['expires_at'],
        'recipient': to_wa_send_number(customer.phone), 'channel_id': str(channel.id),
        'configuration_name': native.get('configuration_name'),
        'evidence': evidence, 'snapshot': await snapshot(db, order) if order else None}


async def execute(db, conv, session, cfg, row, actor, action):
    from app.services import customer_pilot_collaboration as staff, customer_pilot_payments as payments
    fresh = await preview(db, conv, action, payment_decision=row.result.get('payment_decision'))
    if fresh != row.result['action_preview']:
        reject('The quote, customer or payment state changed. Ask Mira for a fresh task review.')
    source = await db.get(Run, UUID(fresh['quote_run_id']))
    prepared = {'quote': fresh['quote_spec'], 'address': None, 'mechanism': 'native'}
    payload, notice = await payments.create_payment_request(db, cfg, conv, session, source, source, prepared)
    if not payload:
        reject(notice or 'The advance request needs a fresh review. Nothing was sent.')
    await staff.pause(db, conv, session, actor)
    payment = await db.get(Payment, UUID(payload['_payment_id']))
    payment.gateway_response = {**(payment.gateway_response or {}),
        'staff_request': {'entry_id': str(row.id), 'actor_id': str(actor.id), 'revision': session.revision}}
    row.status, row.leased_until = 'executing', pilot.now() + timedelta(seconds=120)
    row.result = {**row.result, 'executed_by': str(actor.id), 'executed_at': pilot.now().isoformat(),
        'executed_revision': session.revision, 'payment_id': str(payment.id),
        'order_number': (await db.get(Order, payment.order_id)).order_number,
        'payment_request_saved': True, '_payment_payload': payload,
        'notifications': [{'kind': 'payment_request', 'status': 'pending'}]}
    await db.flush()
    await db.refresh(payment)
    await db.refresh(await db.get(Order, payment.order_id))
    row.context_digest = await staff.digest(db, conv, session, cfg)
    await db.commit()  # One immutable reviewed action + commercial reservation before any send.
    return await dispatch(db, conv.id, actor.id, row.id)


async def dispatch(db, cid, actor_id, identifier):
    from app.services import customer_pilot_collaboration as staff, customer_pilot_payments as payments
    from app.services.customer_pilot_staff_actions import snapshot
    from app.integrations.whatsapp_client import whatsapp_client_for
    from app.integrations.http_pool import pooled_client
    original = await db.get(Entry, identifier)
    conv, session = await pilot.lock_session(db, original.session_id)
    cfg = await pilot.config(db)
    actor = await db.get(Agent, actor_id, populate_existing=True)
    row = await db.get(Entry, identifier, populate_existing=True)
    step = dict(row.result['notifications'][0])
    if row.status != 'executing' or step['status'] != 'pending':
        return {'status': row.status}
    payload = row.result['_payment_payload']
    payment = await db.get(Payment, UUID(row.result['payment_id']), populate_existing=True)
    order = await db.get(Order, payment.order_id, populate_existing=True)
    order_stamp = await snapshot(db, order)
    if not await allowed(db, conv, session, cfg, row, actor, payment, order):
        return await finish(db, conv, row, payload, step, 'blocked')
    step.update(status='sending', attempted_at=pilot.now().isoformat())
    row.result = {**row.result, 'notifications': [step]}
    await payments.mark_dispatch(db, payload, 'attempting')
    await db.flush()
    row.context_digest = await staff.digest(db, conv, session, cfg)
    await db.commit()  # Durable intent; an interrupted attempt is never automatically replayed.
    conv, session = await pilot.lock_session(db, session.id)
    row = await db.get(Entry, identifier, populate_existing=True)
    actor = await db.get(Agent, actor_id, populate_existing=True)
    cfg = await pilot.config(db)
    await db.scalar(select(Customer).where(Customer.id == conv.customer_id).with_for_update())
    order = await db.scalar(select(Order).where(Order.id == order.id).with_for_update().execution_options(populate_existing=True))
    payment = await db.scalar(select(Payment).where(Payment.id == payment.id).with_for_update().execution_options(populate_existing=True))
    if not await allowed(db, conv, session, cfg, row, actor, payment, order) or await snapshot(db, order) != order_stamp:
        return await finish(db, conv, row, payload, step, 'blocked')
    channel = await db.get(Channel, conv.channel_id, populate_existing=True)
    customer = await db.get(Customer, conv.customer_id, populate_existing=True)
    client = whatsapp_client_for(channel)
    url = client.base_url.replace('/v18.0/', '/v21.0/') + '/messages'
    try:
        async with pooled_client(timeout=20) as http:
            response = await http.post(url, headers=client._get_headers(), json={
                'messaging_product': 'whatsapp', 'recipient_type': 'individual', 'to': to_wa_send_number(customer.phone),
                **{key: value for key, value in payload.items() if not key.startswith('_')}})
        if response.status_code >= 400:
            return await finish(db, conv, row, payload, step, 'rejected')
        provider_id = response.json()['messages'][0]['id']
        if not isinstance(provider_id, str) or not provider_id:
            raise ValueError('Missing provider message identity')
    except Exception:
        return await finish(db, conv, row, payload, step, 'unknown')
    message = Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.AGENT,
        agent_id=actor.id, message_type=MessageType.TEXT, content=payload['interactive']['body']['text'],
        whatsapp_message_id=provider_id)
    db.add(message)
    await db.flush()
    step.update(status='sent', provider_id=provider_id, message_id=str(message.id), accepted_at=pilot.now().isoformat())
    await payments.mark_dispatch(db, payload, 'sent', provider_id)
    row.status, row.sent_message_id = 'completed', message.id
    row.result = {**row.result, 'notifications': [step], 'answer': 'The advance request was accepted by WhatsApp. The order shows the latest payment status.'}
    conv.last_agent_reply_at = pilot.now()
    if conv.first_agent_response_at is None:
        conv.first_agent_response_at = pilot.now()
    await db.commit()
    try:
        await pilot.broadcast(message, conv, staff_name=actor.name)
    except Exception:
        pass
    # A receipt can race Meta's message response. The receipt handler safely
    # waits for this durable completed entry before the transactional next step.
    from app.services.customer_pilot_receipt_notification import notify_verified_payment
    try:
        await notify_verified_payment(db, payment.id)
    except Exception:
        # Provider acceptance is already durable. Receipt reconciliation can
        # recover independently; this must never turn into a second send.
        import logging
        logging.getLogger(__name__).exception('Staff payment receipt reconciliation deferred')
    return {'status': 'completed'}


async def allowed(db, conv, session, cfg, row, actor, payment, order):
    from app.services import customer_pilot_collaboration as staff, customer_pilot_payments as payments
    channel = await db.get(Channel, conv.channel_id, populate_existing=True)
    customer = await db.get(Customer, conv.customer_id, populate_existing=True)
    reviewed = row.result['action_preview']
    from app.services.conversation_lock_service import conversation_lock_service
    can_send, _ = await conversation_lock_service.can_agent_send_message(db, conv.id, actor.id) if actor else (False, None)
    return bool(can_send and actor and staff.can_edit(conv, actor) and session.owner == 'human' and session.status == 'paused'
        and session.revision == row.result['executed_revision'] and conv.status != ConversationStatus.CLOSED
        and staff.window_open(conv) and await staff.current(db, row, conv, session, cfg)
        and await pilot.scoped(db, cfg, conv) and payments.payment_dispatch_enabled(cfg, row.result['_payment_payload'])
        and cfg.get('payment_mechanism', 'native') == 'native'
        and channel and channel.is_active and str(channel.id) == reviewed['channel_id']
        and (cfg.get('native_payment') or {}).get('phone_number_id') == channel.phone_number_id
        and (cfg.get('native_payment') or {}).get('configuration_name') == reviewed['configuration_name']
        and customer and customer.phone and to_wa_send_number(customer.phone) == reviewed['recipient']
        and payment.status == TransactionStatus.PENDING and not payment.verified_at and order.total_paid == 0
        and payment.amount == Decimal(reviewed['amount_inr']) and payment.currency == 'INR'
        and payment.order_id == order.id and str(payment.id) == row.result['_payment_payload']['_payment_id']
        and order.amount == Decimal(reviewed['total_inr'])
        and (payment.gateway_response or {}).get('staff_request', {}).get('entry_id') == str(row.id)
        and order.customer_id == conv.customer_id and order.brand_id == conv.brand_id and order.conversation_id == conv.id
        and datetime.fromisoformat(reviewed['quote_expires_at']) > pilot.now())


async def finish(db, conv, row, payload, step, status):
    from app.services.customer_pilot_payments import mark_dispatch
    step['status'] = status
    row.status, conv.needs_attention = 'action_review_needed', True
    row.result = {**row.result, 'notifications': [step],
        'answer': 'The request was not confirmed as sent. Review its recorded result before creating another request.'}
    await mark_dispatch(db, payload, status)
    await db.commit()
    return {'status': row.status}
