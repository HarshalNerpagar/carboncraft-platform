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
from app.services.customer_pilot_policy import PaymentDecision, QuoteSpec, compute_quote, product_name, spec_cards
from app.utils.phone import to_wa_send_number


def reject(message):
    raise HTTPException(409, message)


class PaymentEvidenceError(HTTPException):
    def __init__(self, reason):
        self.reason = reason
        messages = {
            'affirmative_not_bound_to_payment_question': 'Mira could not connect the customer’s acceptance to the payment question in the chat. Retry preparation to review that question; another customer confirmation is not required.',
            'incomplete_customer_burst': 'The customer’s messages changed or were not all included. Retry preparation so Mira reviews the complete latest request.',
            'quote_superseded_or_wrong': 'The saved proposal refers to an older price. Retry preparation using the latest quoted total and advance.',
            'quote_terms_changed': 'The proposed card or service differs from the quoted terms. Review which terms the customer accepted.',
            'unsupported_or_delayed_customer_message': 'The payment decision includes a media or delayed message that needs review. Ask Mira to review the latest chat before preparing payment.',
            'unresolved_reply_target': 'The message the customer replied to could not be loaded. Its payment context needs to be recovered.',
            'customer_quoted_other_offer': 'The customer replied to a different price or service. Establish which offer they want before sending payment.',
        }
        super().__init__(409, messages.get(reason, 'The current quoted total and advance could not be verified. Ask Mira to review the latest terms.'))


async def context(db, conv, session):
    """The latest customer burst, even when Mira already replied unnecessarily.

    This context is assembled exclusively from persisted chat/quote evidence.
    The private model interprets the whole burst; execution revalidates it.
    """
    from app.services.customer_pilot_payment_intent import latest_sent_quote, evidence_context, unavailable
    trigger = await db.scalar(select(Message).where(Message.conversation_id == conv.id,
        Message.sender_type == SenderType.CUSTOMER).order_by(Message.created_at.desc(), Message.id.desc()).limit(1))
    if not trigger:
        return unavailable('customer_evidence_missing', 'No customer payment request is recorded in this conversation yet.')
    seller = await db.scalar(select(Message).where(Message.conversation_id == conv.id,
        Message.sender_type != SenderType.CUSTOMER, Message.created_at < trigger.created_at)
        .order_by(Message.created_at.desc(), Message.id.desc()).limit(1))
    cutoff = seller.created_at if seller else session.created_at
    burst = list(await db.scalars(select(Message).where(Message.conversation_id == conv.id,
        Message.sender_type == SenderType.CUSTOMER, Message.created_at > cutoff,
        Message.created_at <= trigger.created_at).order_by(Message.created_at, Message.id).limit(31)))
    quote = await latest_sent_quote(db, session, before=burst[0].created_at if burst else trigger.created_at)
    evidence = await evidence_context(db, conv, session, quote, burst, seller)
    if not quote:
        from app.services.customer_pilot_order_advance import context as order_context
        stored = await order_context(db, conv)
        if stored:
            evidence = {**evidence, 'decision_allowed': True, 'reason': None,
                'blocker_message': None, 'existing_order_advance': stored}
    return evidence


async def binding(db, conv, session, decision):
    from app.services.customer_pilot_payment_intent import validate_payment_decision
    evidence = await context(db, conv, session)
    if not evidence['decision_allowed']:
        reject(evidence['blocker_message'])
    if not decision:
        reject('Review the customer’s current request to pay against the sent price and advance first.')
    decision = PaymentDecision.model_validate(decision)
    validated, reason = await validate_payment_decision(db, conv, session, None, decision, None, context=evidence)
    if not validated:
        raise PaymentEvidenceError(reason)
    return evidence['quote'], validated['evidence']


async def preview(db, conv, action, *, payment_decision=None):
    from app.services import customer_pilot_payments as payments
    session = await db.scalar(select(Session).where(Session.conversation_id == conv.id))
    cfg = payments.method_config(await pilot.config(db), action.payment_method)
    if action.amount_paise is not None:
        reject('The advance amount comes from the agreed quote, not a manual override.')
    native = cfg.get('native_payment') or {}
    channel = await db.get(Channel, conv.channel_id)
    customer = await db.get(Customer, conv.customer_id)
    method = cfg.get('payment_mechanism', 'native')
    setup = 'direct_qr' if method == 'direct_upi_qr' else 'hosted_payment' if method == 'hosted_link' else 'native_payment'
    if (not cfg.get('real_payments') or not cfg.get(setup, {}).get('ready')
        or not channel or not channel.is_active):
        reject('The requested payment connection needs a setup check. No request was sent.')
    receiving = None
    if method == 'direct_upi_qr':
        from app.services.customer_pilot_direct_qr import profile_for
        try:
            receiving = await profile_for(db, conv)
        except ValueError:
            reject('The receiving QR profile needs a setup check.')
    elif method == 'native' and (not native.get('deferred_address_ready') or native.get('phone_number_id') != channel.phone_number_id):
        reject('The native WhatsApp advance connection needs a setup check.')
    if not session or not customer or not customer.phone:
        reject('The customer or conversation is unavailable for this request.')
    current_context = await context(db, conv, session)
    if current_context.get('existing_order_advance', {}).get('allowed'):
        from app.services.customer_pilot_order_advance import preview as order_preview
        return await order_preview(db, conv, session, cfg, action)
    source, evidence = await binding(db, conv, session, payment_decision)
    quote = compute_quote(QuoteSpec.model_validate(source['spec']))
    if quote.spec.payment_plan not in {'advance', 'cod'}:
        reject('This action sends an advance request. Review the full-payment request separately.')
    previous = await payments.prior_payment(db, conv)
    if previous and (method == 'direct_upi_qr' or (previous.gateway_response or {}).get('mechanism') == 'direct_upi_qr'):
        order = await db.get(Order, previous.order_id)
        from app.services.customer_pilot_policy import same_quote_spec
        if (previous.status != TransactionStatus.PENDING or previous.verified_at or order.total_paid
            or order.awaiting_payment_verification or order.flagged_for_review
            or not same_quote_spec((previous.gateway_response or {}).get('quote', {}).get('spec'), quote.spec)
            or previous.amount != Decimal(quote.pay_now_paise) / 100):
            reject('The existing order or receipt needs review before another payment request.')
    else:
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
        'method': {'direct_upi_qr': 'UPI QR', 'hosted_link': 'Razorpay payment link', 'native': 'WhatsApp Review and Pay'}[method], 'mechanism': method, 'receiving_profile': receiving, 'send_details': False,
        'pickup_fee_inr': str(Decimal(quote.pickup_fee_paise) / 100),
        'product': product_name(quote.spec),
        'service': quote.spec.service if len({card[1] for card in spec_cards(quote.spec)}) == 1 else 'mixed',
        **({'cards': quote.quantity} if quote.quantity > 1 else {}),
        'payment_plan': quote.spec.payment_plan, 'quote_run_id': source['quote_run_id'],
        'quote_spec': quote.spec.model_dump(), 'authorization_expires_at': evidence['authorization_expires_at'],
        'recipient': to_wa_send_number(customer.phone), 'channel_id': str(channel.id),
        'configuration_name': native.get('configuration_name'),
        'evidence': evidence, 'snapshot': await snapshot(db, order) if order else None}


async def execute(db, conv, session, cfg, row, actor, action):
    from app.services import customer_pilot_collaboration as staff, customer_pilot_payments as payments
    fresh = await preview(db, conv, action, payment_decision=row.result.get('payment_decision'))
    if fresh != row.result['action_preview']:
        reject('The quote, customer or payment state changed. Ask Mira for a fresh task review.')
    if fresh.get('source') == 'saved_order_terms':
        from app.services.customer_pilot_order_advance import reserve
        payload, notice = await reserve(db, conv, session, cfg, row), None
    else:
        source = await db.get(Run, UUID(fresh['quote_run_id']))
        prepared = {'quote': fresh['quote_spec'], 'address': None, 'mechanism': fresh.get('mechanism', 'native')}
        payload, notice = await payments.create_payment_request(db, cfg, conv, session, source, source, prepared, staff_approved=True)
    if not payload:
        reject(notice or 'The advance request needs a fresh review. Nothing was sent.')
    from app.services.customer_pilot_staff_control import begin_action
    await begin_action(db, conv, session, row)
    payment = await db.get(Payment, UUID(payload['_payment_id']))
    payment.gateway_response = {**(payment.gateway_response or {}),
        'staff_request': {'entry_id': str(row.id), 'actor_id': str(actor.id), 'revision': session.revision}}
    row.status, row.leased_until = 'executing', pilot.now() + timedelta(seconds=120)
    from app.services.customer_pilot_direct_qr import expand
    outgoing = expand(payload)
    row.result = {**row.result, 'executed_by': str(actor.id), 'executed_at': pilot.now().isoformat(),
        'executed_revision': session.revision, 'payment_id': str(payment.id),
        'order_number': (await db.get(Order, payment.order_id)).order_number,
        'payment_request_saved': True, '_payment_payload': payload, '_payment_payloads': outgoing,
        'notifications': [{'kind': 'payment_request' if i == 0 else 'payment_explanation', 'status': 'pending'} for i in range(len(outgoing))]}
    await db.flush()
    await db.refresh(payment)
    await db.refresh(await db.get(Order, payment.order_id))
    row.context_digest = await staff.digest(db, conv, session, cfg)
    await db.commit()  # One immutable reviewed action + commercial reservation before any send.
    return await dispatch(db, conv.id, actor.id, row.id)


async def dispatch(db, cid, actor_id, identifier):
    from app.services import customer_pilot_collaboration as staff, customer_pilot_payments as payments
    from app.integrations.whatsapp_client import whatsapp_client_for
    from app.integrations.http_pool import pooled_client
    from app.services.customer_pilot_direct_qr import materialize as materialize_qr, body as payment_body
    original = await db.get(Entry, identifier)
    outgoing = original.result.get('_payment_payloads') or [original.result['_payment_payload']]
    for index in range(len(outgoing)):
        conv, session = await pilot.lock_session(db, original.session_id)
        cfg = await pilot.config(db)
        actor = await db.get(Agent, actor_id, populate_existing=True)
        row = await db.get(Entry, identifier, populate_existing=True)
        steps = [dict(s) for s in row.result['notifications']]
        step = steps[index]
        if step['status'] == 'sent':
            continue
        if row.status != 'executing' or step['status'] != 'pending':
            return {'status': row.status}
        payload = outgoing[index]
        payment = await db.get(Payment, UUID(row.result['payment_id']), populate_existing=True)
        order = await db.get(Order, payment.order_id, populate_existing=True)
        source_id = row.result['action_preview'].get('quote_run_id')
        source = await db.get(Run, UUID(source_id)) if source_id else None
        if (not await allowed(db, conv, session, cfg, row, actor, payment, order)
            or await payments.payment_dispatch_blocker(db, conv, session, source, payload, expected_state='prepared')):
            return await finish(db, conv, row, payload, step, 'blocked', index=index)
        step.update(status='sending', attempted_at=pilot.now().isoformat())
        steps[index] = step
        row.result = {**row.result, 'notifications': steps}
        await payments.mark_dispatch(db, payload, 'attempting')
        await db.flush()
        row.context_digest = await staff.digest(db, conv, session, cfg)
        await db.commit()
        conv, session = await pilot.lock_session(db, session.id)
        row = await db.get(Entry, identifier, populate_existing=True)
        actor = await db.get(Agent, actor_id, populate_existing=True)
        cfg = await pilot.config(db)
        await db.scalar(select(Customer).where(Customer.id == conv.customer_id).with_for_update())
        order = await db.scalar(select(Order).where(Order.id == order.id).with_for_update().execution_options(populate_existing=True))
        payment = await db.scalar(select(Payment).where(Payment.id == payment.id).with_for_update().execution_options(populate_existing=True))
        if (not await allowed(db, conv, session, cfg, row, actor, payment, order)
            or await payments.payment_dispatch_blocker(db, conv, session, source, payload, expected_state='attempting')):
            return await finish(db, conv, row, payload, step, 'blocked', index=index)
        channel = await db.get(Channel, conv.channel_id, populate_existing=True)
        customer = await db.get(Customer, conv.customer_id, populate_existing=True)
        client = whatsapp_client_for(channel)
        url = client.base_url.replace('/v18.0/', '/v21.0/') + '/messages'
        message_attempted = False
        try:
            if payload.get('_direct_qr'):
                payload = await materialize_qr(db, payload, client)
            elif payload.get('_hosted_payment'):
                from app.services.customer_pilot_hosted_payment import materialize_hosted_payload
                payload = await materialize_hosted_payload(db, payload)
            async with pooled_client(timeout=20) as http:
                message_attempted = True
                response = await http.post(url, headers=client._get_headers(), json={
                    'messaging_product': 'whatsapp', 'recipient_type': 'individual', 'to': to_wa_send_number(customer.phone),
                    **{key: value for key, value in payload.items() if not key.startswith('_')}})
            if response.status_code >= 400:
                return await finish(db, conv, row, payload, step, 'unknown' if response.status_code >= 500 else 'rejected', index=index)
            provider_id = response.json()['messages'][0]['id']
            if not isinstance(provider_id, str) or not provider_id:
                raise ValueError('Missing provider message identity')
        except Exception:
            return await finish(db, conv, row, payload, step,
                'rejected' if payload.get('_direct_qr') and not message_attempted else 'unknown', index=index)
        message = Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.AGENT, agent_id=actor.id,
            message_type=MessageType.IMAGE if payload.get('_direct_qr') else MessageType.TEXT,
            content='' if payload.get('_direct_qr') else payment_body(payload),
            media_url=payload.get('_media_log'), whatsapp_message_id=provider_id)
        db.add(message)
        await db.flush()
        step.update(status='sent', provider_id=provider_id, message_id=str(message.id), accepted_at=pilot.now().isoformat())
        await payments.mark_dispatch(db, payload, 'sent', provider_id)
        steps[index] = step
        row.status = 'completed' if index == len(outgoing)-1 else 'executing'
        row.sent_message_id = message.id
        session.last_reply_at = message.created_at
        row.result = {**row.result, 'notifications': steps, 'answer': 'The payment request was accepted by WhatsApp. Payment remains pending until receipt is confirmed.'}
        conv.last_agent_reply_at = pilot.now()
        if conv.first_agent_response_at is None:
            conv.first_agent_response_at = pilot.now()
        await db.flush()
        row.context_digest = await staff.digest(db, conv, session, cfg)
        await db.commit()
        try:
            await pilot.broadcast(message, conv, staff_name=actor.name)
        except Exception:
            pass
    from app.services.customer_pilot_receipt_notification import notify_verified_payment
    try:
        await notify_verified_payment(db, payment.id)
    except Exception:
        import logging
        logging.getLogger(__name__).exception('Staff payment receipt reconciliation deferred')
    return {'status': 'completed'}


async def allowed(db, conv, session, cfg, row, actor, payment, order):
    from app.services import customer_pilot_collaboration as staff, customer_pilot_payments as payments
    channel = await db.get(Channel, conv.channel_id, populate_existing=True)
    customer = await db.get(Customer, conv.customer_id, populate_existing=True)
    reviewed = row.result['action_preview']
    try:
        deadline = datetime.fromisoformat(reviewed['authorization_expires_at'])
        if deadline <= pilot.now():
            return False
    except (KeyError, TypeError, ValueError):
        # A previously persisted action has no new authorization grant. Do not
        # extend it on restart, and do not crash an outbox recovery attempt.
        return False
    from app.services.conversation_lock_service import conversation_lock_service
    can_send, _ = await conversation_lock_service.can_agent_send_message(db, conv.id, actor.id) if actor else (False, None)
    from app.services.customer_pilot_staff_control import control_current
    return bool(can_send and actor and staff.can_edit(conv, actor) and control_current(row, conv, session)
        and session.revision == row.result['executed_revision'] and conv.status != ConversationStatus.CLOSED
        and staff.window_open(conv) and await staff.current(db, row, conv, session, cfg)
        and await pilot.scoped(db, cfg, conv) and payments.payment_dispatch_enabled(cfg, row.result['_payment_payload'])
        and channel and channel.is_active and str(channel.id) == reviewed.get('channel_id')
        and (reviewed.get('mechanism', 'native') != 'native' or (
            (cfg.get('native_payment') or {}).get('phone_number_id') == channel.phone_number_id
            and (cfg.get('native_payment') or {}).get('configuration_name') == reviewed['configuration_name']))
        and customer and customer.phone and to_wa_send_number(customer.phone) == reviewed.get('recipient')
        and payment.status == TransactionStatus.PENDING and not payment.verified_at and order.total_paid == 0
        and payment.amount == Decimal(reviewed['amount_inr']) and payment.currency == 'INR'
        and payment.order_id == order.id and str(payment.id) == row.result['_payment_payload']['_payment_id']
        and order.amount == Decimal(reviewed['total_inr'])
        and (payment.gateway_response or {}).get('staff_request', {}).get('entry_id') == str(row.id)
        and order.customer_id == conv.customer_id and order.brand_id == conv.brand_id and order.conversation_id == conv.id)


async def finish(db, conv, row, payload, step, status, *, index=0):
    from app.services.customer_pilot_payments import mark_dispatch
    step['status'] = status
    row.status, conv.needs_attention = 'action_review_needed', True
    steps = [dict(s) for s in row.result['notifications']]
    steps[index] = step
    row.result = {**row.result, 'notifications': steps,
        'answer': 'The request was not confirmed as sent. Review its recorded result before creating another request.'}
    await mark_dispatch(db, payload, status)
    await db.commit()
    return {'status': row.status}
