"""Durable next steps from an actual supervisor-verified payment.

Payment is the source event; no synthetic customer message/inference is created.
Each provider attempt is persisted first. Uncertain effects wait for a correlated
Meta receipt or staff review, never a blind retry.
"""
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from uuid import UUID

from sqlalchemy import select, func, cast, DateTime, or_, text, case
from app.models import Brand, Channel, Conversation, Customer, Message, SenderType
from app.models.conversation import ConversationChannel, ConversationStatus
from app.models.customer_pilot import PilotSession
from app.models.order import Order, OrderStatus, PaymentStatus
from app.models.payment import Payment, PaymentType, TransactionStatus

KEY = 'post_payment_followup'
PREFIX = 'whatsapp:postpay:v1:'
FINAL = {'complete', 'cancelled', 'unknown', 'review_required'}


def now():
    return datetime.now(timezone.utc)


def money(amount, currency):
    value = f'{Decimal(amount):,.0f}' if Decimal(amount) == Decimal(amount).to_integral() else f'{Decimal(amount):,.2f}'
    return ('₹' if currency == 'INR' else currency + ' ') + value


def save(payment, state):
    payment.gateway_response = {**(payment.gateway_response or {}), KEY: deepcopy(state)}


async def schedule(db, order, payment, actor_id, *, proof_attachment_id=None):
    """Caller holds Order -> Payment locks; commit this with the verified funds."""
    prior = (payment.gateway_response or {}).get(KEY)
    if prior:
        return prior
    if payment.status != TransactionStatus.SUCCESS or not payment.verified_at:
        raise ValueError('A verified receipt is required for continuation')
    from app.models import Agent, AgentRole
    actor = await db.get(Agent,actor_id)
    if not actor or not actor.is_active or actor.role != AgentRole.ADMIN:
        raise ValueError('A supervisor must approve verified-payment continuation')
    conv = await db.get(Conversation, order.conversation_id) if order.conversation_id else None
    if not conv:
        candidates = list(await db.scalars(select(Conversation).join(Channel, Channel.id == Conversation.channel_id)
            .where(Conversation.customer_id == order.customer_id, Conversation.brand_id == order.brand_id,
                   Conversation.channel == ConversationChannel.WHATSAPP, Channel.is_active.is_(True)).limit(2)))
        conv = candidates[0] if len(candidates) == 1 else None
    source_message_id = None
    if proof_attachment_id:
        from app.models.order_attachment import OrderAttachment
        proof = await db.get(OrderAttachment,proof_attachment_id)
        message = await db.get(Message,proof.source_message_id) if proof and proof.source_message_id else None
        if (proof and proof.order_id == order.id and proof.is_payment_proof and message
            and conv and message.conversation_id == conv.id and message.sender_type == SenderType.CUSTOMER):
            source_message_id = str(message.id)
    state = {'version': 1, 'status': 'queued', 'actor_id': str(actor_id),
        'conversation_id': str(conv.id) if conv else None, 'customer_id': str(order.customer_id),
        'brand_id': str(order.brand_id), 'approved_by_admin': True, 'channel_id': str(conv.channel_id) if conv else None,
        'queued_at': now().isoformat(), 'retry_at': now().isoformat(), 'source_message_id': source_message_id, 'steps': [
            {'kind': 'confirmation', 'status': 'pending'}, {'kind': 'details', 'status': 'pending'}]}
    save(payment, state)
    # Enrollment is idempotent; does not confirm an address, issue OTP or book.
    from app.services.order_pickup_workflow import sync_order
    await sync_order(db, order)
    return state


def summary(payments):
    states = [(p.verified_at.timestamp() if p.verified_at else 0, (p.gateway_response or {}).get(KEY)) for p in payments
              if (p.gateway_response or {}).get(KEY)]
    if not states:
        return None
    state = max(states, key=lambda pair: pair[0])[1]
    return {'status': state['status'], 'reason': state.get('reason'),
            'confirmation_sent': any(s['kind'] == 'confirmation' and s['status'] == 'sent' for s in state['steps']),
            'details_sent': any(s['kind'] == 'details' and s['status'] == 'sent' for s in state['steps'])}


async def active_send(db, conversation_id):
    return await db.scalar(select(Payment.gateway_response[KEY]['status'].astext)
        .where(Payment.gateway_response[KEY]['conversation_id'].astext == str(conversation_id),
               Payment.gateway_response[KEY]['status'].astext.in_(['sending', 'unknown'])).limit(1))


async def pickup_transaction_authorized(db, order, conv, session):
    if session:
        from app.services.customer_pilot_handback import mode
        if session.status == 'stopped' or mode(session) not in {'auto','temporary'}:
            return False
    payments = await db.scalars(select(Payment).where(Payment.order_id == order.id,
        Payment.brand_id == order.brand_id,Payment.status == TransactionStatus.SUCCESS,
        Payment.verified_at.is_not(None)))
    for payment in payments:
        state = (payment.gateway_response or {}).get(KEY) or {}
        if (state.get('status') != 'complete' or state.get('conversation_id') != str(conv.id)
            or state.get('customer_id') != str(conv.customer_id) or state.get('channel_id') != str(conv.channel_id)
            or state.get('brand_id') != str(conv.brand_id)
            or (payment.gateway_response or {}).get('verification_source') != 'supervisor_bank_receipt'
            or state.get('actor_id') != (payment.gateway_response or {}).get('verified_by')):
            continue
        if state.get('approved_by_admin') is True:
            return True
    return False


async def locked(db, payment_id):
    # Shared send ordering: Conversation -> Session -> Order -> Payment.
    initial = await db.get(Payment, payment_id)
    if not initial or not (initial.gateway_response or {}).get(KEY):
        return None
    state = (initial.gateway_response or {})[KEY]
    cid = state.get('conversation_id')
    conv = await db.scalar(select(Conversation).where(Conversation.id == UUID(cid))
        .with_for_update().execution_options(populate_existing=True)) if cid else None
    session = await db.scalar(select(PilotSession).where(PilotSession.conversation_id == conv.id)
        .with_for_update().execution_options(populate_existing=True)) if conv else None
    order = await db.scalar(select(Order).where(Order.id == initial.order_id)
        .with_for_update().execution_options(populate_existing=True))
    payment = await db.scalar(select(Payment).where(Payment.id == payment_id)
        .with_for_update().execution_options(populate_existing=True))
    return conv, session, order, payment


async def context(db, conv, session, order, payment, state):
    if (payment.status != TransactionStatus.SUCCESS or not payment.verified_at
        or payment.payment_type == PaymentType.REFUND
        or order.status in {OrderStatus.CANCELLED, OrderStatus.REFUNDED}
        or order.awaiting_payment_verification or order.payment_status == PaymentStatus.REFUNDED):
        return None, 'payment_or_order_changed'
    if order.flagged_for_review or (payment.gateway_response or {}).get('pilot', {}).get('fulfilment_hold'):
        return None, 'order_review_required'
    if (payment.currency != order.currency or order.total_paid <= 0
        or order.total_paid < (order.advance_amount or 0) or order.total_paid > order.amount or payment.brand_id != order.brand_id):
        return None, 'required_advance_not_verified'
    if (not conv or conv.channel != ConversationChannel.WHATSAPP or conv.status == ConversationStatus.CLOSED
        or str(conv.customer_id) != state['customer_id'] or order.customer_id != conv.customer_id
        or str(conv.brand_id) != state['brand_id'] or order.brand_id != conv.brand_id
        or str(conv.channel_id) != state['channel_id']):
        return None, 'chat_binding_unavailable'
    channel = await db.get(Channel, conv.channel_id)
    customer = await db.get(Customer, conv.customer_id)
    brand = await db.get(Brand, conv.brand_id)
    if (not channel or not channel.is_active or channel.brand_id != order.brand_id
        or channel.channel_type != ConversationChannel.WHATSAPP or not customer or not customer.phone):
        return None, 'sender_or_recipient_unavailable'
    from app.utils.phone import to_wa_send_number
    try: to_wa_send_number(customer.phone)
    except (TypeError,ValueError): return None, 'sender_or_recipient_unavailable'
    from app.models.qualification import QualificationSession, QualificationOutbox
    legacy = await db.scalar(select(QualificationSession).where(QualificationSession.conversation_id == conv.id))
    if legacy and (legacy.status == 'stopped' or (legacy.state or {}).get('human_requested')):
        return None, 'customer_human_only_or_stop'
    if legacy and await db.scalar(select(QualificationOutbox.id).where(
        QualificationOutbox.session_id == legacy.id, QualificationOutbox.status.in_(['attempting','unknown'])).limit(1)):
        return None, 'another_send_pending'
    if session:
        from app.services.customer_pilot_handback import mode
        if session.status == 'stopped' or mode(session) == 'human_only':
            return None, 'customer_human_only_or_stop'
        manual = (session.handback_state or {}).get('manual_send') or {}
        if manual.get('status') in {'sending', 'unknown'}:
            return None, 'another_send_pending'
        from app.services.customer_pilot_staff_control import dispatch_pending
        from app.services.customer_pilot_handback import _dispatch_state
        if await _dispatch_state(db, session) or await dispatch_pending(db, session):
            return None, 'another_send_pending'
    # Use provider time, never a delayed webhook's receipt time.
    received = await db.scalar(select(func.max(Message.provider_sent_at)).where(
        Message.conversation_id == conv.id, Message.sender_type == SenderType.CUSTOMER,
        Message.provider_sent_at <= now()))
    if session and session.last_inbound_at and session.last_inbound_at <= now():
        received = max(received, session.last_inbound_at) if received else session.last_inbound_at
    window = bool(received and received > now() - timedelta(hours=23))
    return (customer, channel, brand, window), None


def acknowledgement(order, payment):
    body = (f'✅ *Payment verified*\n\nOrder: *{order.order_number}*\n'
        f'Received: *{money(payment.amount, order.currency)}*\n'
        f'Remaining balance: *{money(order.balance_due, order.currency)}*')
    if order.pickup_requested:
        body += ('\n\nYour order includes original-card pickup. After your details are submitted, '
                 'please confirm the pickup address and readiness on the secure form. '
                 'Your courier label and packing instructions will follow once collection is scheduled.')
    elif not order.card_details_submitted_at:
        body += '\n\nPlease complete your engraving and delivery details using the secure order form.'
    else:
        body += '\n\nYour order details are received. The team will prepare the selected design for your approval.'
    if not order.pickup_requested and order.service_type.value == 'full_service' and order.market == 'IN':
        from app.services.shipping_service import WAREHOUSE
        address = ', '.join(str(WAREHOUSE.get(key) or '') for key in ('address','city','state','pincode'))
        body += ('\n\nFor full service, send your original card securely packed in an envelope to our workshop:\n'
                 + address + '\nWrite your order number on the envelope and share your courier tracking receipt with the team.')

    return body


async def process(db, payment_id):
    from app.integrations.whatsapp_client import whatsapp_client_for, WhatsAppAPIError
    from app.integrations.http_pool import pooled_client
    from app.services.whatsapp_service import WhatsAppService
    from app.services.customer_pilot_receipt_notification import claim_details_template, release_details_claim
    from app.api.website.orders import CARD_DETAILS_TEMPLATES, _make_card_link_token
    from app.utils.phone import to_wa_send_number
    for _ in range(2):
        values = await locked(db, payment_id)
        if not values:
            return
        conv, session, order, payment = values
        state = deepcopy((payment.gateway_response or {})[KEY])
        if state['status'] in FINAL:
            return
        if state['status'] == 'sending':
            # A dead worker cannot prove the provider did not accept the message.
            if datetime.fromisoformat(state['attempted_at']) < now() - timedelta(minutes=3):
                state.update(status='unknown', reason='delivery_needs_review')
                save(payment, state); await db.commit()
            return
        info, reason = await context(db, conv, session, order, payment, state)
        if reason:
            state.update(status='blocked', reason=reason, retry_at=(now()+timedelta(minutes=2)).isoformat())
            save(payment, state); await db.commit(); return
        customer, channel, brand, window = info
        binding = (payment.gateway_response or {}).get('pilot') or {}
        if (not state.get('workflow_prepared') and session and binding.get('production_order')
            and binding.get('session_id') == str(session.id) and not binding.get('fulfilment_hold')):
            from app.services.customer_pilot_payments import apply_verified_order_workflow
            await apply_verified_order_workflow(db,payment,order,conv)
            state['workflow_prepared'] = True
        step = next((s for s in state['steps'] if s['status'] == 'pending'), None)
        if not step:
            state.update(status='complete', reason=None); save(payment, state); await db.commit(); return
        ordinal = state['steps'].index(step)
        claim = None
        if step['kind'] == 'confirmation':
            content = acknowledgement(order, payment)
            payload = {'type': 'text', 'text': {'body': content, 'preview_url': False}}
            if not window:
                # Reuse the already-approved CarbonCraft payment + details utility.
                if brand.slug != 'carboncraft' or order.card_details_submitted_at:
                    state.update(status='blocked', reason='customer_window_closed', retry_at=(now()+timedelta(minutes=2)).isoformat())
                    save(payment, state); await db.commit(); return
                try:
                    claim = await claim_details_template(order.id, return_token=True)
                except Exception:
                    claim = None
                if not claim:
                    state.update(status='blocked', reason='existing_form_delivery_review', retry_at=(now()+timedelta(minutes=2)).isoformat())
                    save(payment, state); await db.commit(); return
                from app.services.order_message_templates import (ORDER_CONFIRM_DETAILS_TEMPLATE_NAME,
                    ORDER_CONFIRM_DETAILS_TEMPLATE_LANGUAGE, combined_order_summary)
                name, design = customer.name or 'there', order.card_design or order.card_type.value
                amount = money(payment.amount, order.currency)
                payload = {'type':'template','template':{
                    'name':ORDER_CONFIRM_DETAILS_TEMPLATE_NAME,
                    'language':{'code':ORDER_CONFIRM_DETAILS_TEMPLATE_LANGUAGE},
                    'components':[
                        {'type':'body','parameters':[{'type':'text','text':value} for value in
                            [name,order.order_number,design,amount]]},
                        {'type':'button','sub_type':'url','index':'0','parameters':[
                            {'type':'text','text':_make_card_link_token(order.id)}]}]}}
                content = combined_order_summary(name,order.order_number,design,amount)
                step['includes_details'] = True
        else:
            if order.card_details_submitted_at:
                step.update(status='skipped', reason='details_already_submitted')
                state.update(status='complete', reason=None); save(payment, state); await db.commit(); return
            name = CARD_DETAILS_TEMPLATES.get(brand.slug)
            if not name:
                state.update(status='blocked', reason='details_template_unavailable', retry_at=(now()+timedelta(minutes=2)).isoformat())
                save(payment, state); await db.commit(); return
            try:
                claim = await claim_details_template(order.id, return_token=True)
            except Exception:
                state.update(status='blocked', reason='form_guard_unavailable', retry_at=(now()+timedelta(seconds=30)).isoformat())
                save(payment, state); await db.commit(); return
            if not claim:
                # No new send merely because another path's guard is occupied.
                import redis.asyncio as aioredis
                from app.core.config import settings
                r = aioredis.from_url(settings.redis_url, decode_responses=True)
                try: prior = await r.hgetall(f'cc:cardreq:status:{order.id}')
                finally: await r.aclose()
                if prior.get('wamid') and prior.get('status') in {'accepted', 'sent', 'delivered', 'read'}:
                    step.update(status='skipped', reason='existing_form_sent')
                    state.update(status='complete', reason=None)
                else:
                    state.update(status='review_required', reason='existing_form_delivery_review')
                save(payment, state); await db.commit(); return
            content = f'Card engraving and delivery details form sent for order {order.order_number}.'
            payload = {'type': 'template', 'template': {'name': name, 'language': {'code': 'en'},
                'components': [
                    {'type':'body','parameters':[{'type':'text','text':customer.name or 'there'},
                                                  {'type':'text','text':order.order_number}]},
                    {'type':'button','sub_type':'url','index':'0','parameters':[
                        {'type':'text','text':_make_card_link_token(order.id)}]}]}}
        if session and state.get('source_message_id'):
            from app.models.customer_pilot import PilotRun, PilotOutbound
            from sqlalchemy import update
            run_ids = list(await db.scalars(select(PilotRun.id).where(
                PilotRun.session_id == session.id, PilotRun.message_id == UUID(state['source_message_id']),
                PilotRun.status.in_(['queued','running']))))
            if run_ids:
                await db.execute(update(PilotRun).where(PilotRun.id.in_(run_ids))
                    .values(status='cancelled',error='verified_payment_received',lease_token=None,leased_until=None))
                await db.execute(update(PilotOutbound).where(PilotOutbound.run_id.in_(run_ids),
                    PilotOutbound.status=='pending').values(status='cancelled'))
        client, phone = whatsapp_client_for(channel), to_wa_send_number(customer.phone)
        payload = {**payload, 'messaging_product':'whatsapp', 'to':phone,
                   'biz_opaque_callback_data':PREFIX+str(payment.id)+':'+str(ordinal)}
        step.update(status='attempting', content=content, details_claim=claim)
        state.update(status='sending', reason=None, attempted_at=now().isoformat(),
                     retry_at=(now()+timedelta(minutes=3)).isoformat())
        save(payment, state)
        await db.commit()  # Durable provider reservation, after verified funds.
        provider_id = None
        try:
            async with pooled_client(timeout=25) as http:
                response = await http.post(client.base_url+'/messages', headers=client._get_headers(), json=payload)
            result = await client._handle_response(response)
            provider_id = ((result or {}).get('messages') or [{}])[0].get('id')
            if not provider_id:
                raise RuntimeError('Provider acceptance is uncertain')
        except Exception as exc:
            values = await locked(db, payment_id); _, _, _, payment = values
            state = deepcopy((payment.gateway_response or {})[KEY])
            # A verified receipt may already have reconciled this exact attempt.
            if state['steps'][ordinal]['status'] == 'sent':
                continue
            state.update(status='review_required' if isinstance(exc, WhatsAppAPIError) else 'unknown',
                         reason='provider_rejected' if isinstance(exc, WhatsAppAPIError) else 'delivery_needs_review')
            state['steps'][ordinal]['status'] = state['status']
            save(payment, state); await db.commit()
            if claim and isinstance(exc, WhatsAppAPIError):
                await release_details_claim(order.id, claim)
            return
        await record_receipt(db, provider_id, 'accepted', opaque=payload['biz_opaque_callback_data'],
                             channel_id=channel.id)
        if claim:
            from app.services.order_confirmation_delivery import register_card_details_message
            await register_card_details_message(str(order.id), provider_id, claim)


async def record_receipt(db, provider_id, status, *, opaque, channel_id):
    if not isinstance(opaque, str) or not opaque.startswith(PREFIX) or status not in {'accepted','sent','delivered','read','failed'}:
        return False
    try:
        pid, ordinal = opaque[len(PREFIX):].rsplit(':', 1); pid, ordinal = UUID(pid), int(ordinal)
    except (ValueError, TypeError):
        return False
    values = await locked(db, pid)
    if not values:
        return False
    conv, session, order, payment = values
    state = deepcopy((payment.gateway_response or {})[KEY])
    if (not conv or str(channel_id) != state.get('channel_id') or not 0 <= ordinal < len(state['steps'])
        or state['steps'][ordinal]['status'] not in {'attempting','unknown','sent','review_required'}):
        return False
    step = state['steps'][ordinal]
    if step.get('provider_id') and step['provider_id'] != provider_id:
        return False
    ranks = {'accepted':0,'sent':1,'failed':2,'delivered':3,'read':4}
    previous = step.get('delivery_status')
    if previous and ranks.get(previous,-1) > ranks[status]:
        status = previous
    if status == 'failed':
        if step.get('delivery_status') not in {'delivered','read'}:
            step.update(status='review_required', provider_id=provider_id, delivery_status=status)
            state.update(status='review_required', reason='provider_delivery_failed')
    else:
        step.update(status='sent', provider_id=provider_id, delivery_status=status)
        if step.get('includes_details'):
            state['steps'][1].update(status='skipped',reason='included_in_confirmation_template')
        state.update(status='complete' if all(s['status'] in {'sent','skipped'} for s in state['steps']) else 'queued',
                     reason=None, retry_at=now().isoformat())
    if not await db.scalar(select(Message.id).where(Message.whatsapp_message_id == provider_id)):
        from app.services.whatsapp_service import WhatsAppService
        message = await WhatsAppService().save_message(db, conversation_id=conv.id, content=step['content'],
            sender_type=SenderType.AGENT, whatsapp_message_id=provider_id, commit=False)
        state['new_message_id'] = str(message.id)
    message_id = state.pop('new_message_id', None)
    if ordinal == 0 and status != 'failed' and session and state.get('source_message_id'):
        from app.services import customer_pilot, customer_pilot_handback
        await customer_pilot_handback.on_answer(db,conv,session,await customer_pilot.config(db),
            source_message_id=UUID(state['source_message_id']))
    save(payment, state); await db.commit()
    if message_id:
        # Broadcast failure cannot undo a sent message or release the send guard.
        try:
            from app.websocket.manager import connection_manager
            from app.websocket.events import NewMessageEvent, ConversationListUpdateEvent
            message = await db.get(Message,UUID(message_id))
            event = NewMessageEvent.create(message_id=message_id,conversation_id=str(conv.id),
                customer_id=str(conv.customer_id),content=message.content,direction='outbound',
                sender_name='System',message_type='text',created_at=message.created_at.isoformat())
            await connection_manager.send_to_conversation_subscribers(conv.id,event)
            await connection_manager.broadcast_to_all(ConversationListUpdateEvent.create(
                conversation_id=str(conv.id),last_message_preview=message.content,
                last_message_at=message.created_at.isoformat(),direction='outbound',sender_name='System'))
        except Exception:
            pass
    return True


async def recover(ctx):
    from app.core.database import async_session_maker
    async with async_session_maker() as db:
        ids = list(await db.scalars(select(Payment.id).where(
            text("(gateway_response->'post_payment_followup'->>'status') IN ('queued','blocked','sending')"),
            or_(Payment.gateway_response[KEY]['retry_at'].astext.is_(None),
                cast(Payment.gateway_response[KEY]['retry_at'].astext, DateTime(timezone=True)) <= now()))
            .order_by(case((Payment.gateway_response[KEY]['status'].astext=='queued',0),else_=1),Payment.verified_at).limit(10)))
    for pid in ids:
        try:
            async with async_session_maker() as db:
                await process(db,pid)
        except Exception as exc:
            import structlog
            structlog.get_logger(__name__).error("Post-payment continuation deferred",
                payment_id=str(pid),error_type=type(exc).__name__)
