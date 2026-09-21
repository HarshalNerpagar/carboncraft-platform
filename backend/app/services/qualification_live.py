"""Production qualification router with durable evidence and at-most-one send attempts.

Lock order is Conversation then QualificationSession. The worker additionally owns
one PostgreSQL advisory lock across commits. Provider ambiguity never retries.
The switch is SystemSettings.qualification_flow_live; NULL is disabled.
"""
from __future__ import annotations

import copy
import hashlib
import re
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

import structlog
from sqlalchemy import select, update, text, exists
from sqlalchemy.orm import selectinload
from app.core.database import async_session_maker, engine
from app.models import Brand, Channel, Conversation, Customer, Message, MessageType, SenderType, SystemSettings
from app.models.conversation import ConversationChannel, ConversationStatus
from app.models.qualification import QualificationSession, QualificationEvent, QualificationOutbox
from app.services.qualification_flow import initial_state, transition, _intent
from app.services.qualification_preview import message_payload
from app.utils.phone import to_wa_send_number

logger = structlog.get_logger(__name__)
VERSION = 'live-v1'
TERMINAL = {'stopped', 'handoff', 'resolved', 'error', 'paused'}


def utcnow():
    return datetime.now(timezone.utc)


async def live_config(db):
    value = (await db.execute(select(SystemSettings.qualification_flow_live).where(SystemSettings.id == 1))).scalar_one_or_none()
    return value if isinstance(value, dict) else {}


def eligible(config, conversation, channel, brand, customer, now):
    """New cohort admission only. Existing sessions do not re-enroll."""
    try:
        cutover = datetime.fromisoformat(config['cutover_at'])
        if cutover.tzinfo is None:
            return False
        phone = to_wa_send_number(customer.phone or '')
        excluded = {to_wa_send_number(p) for p in config.get('excluded_phones', [])}
        return bool(config.get('enabled') is True and
            str(channel.id) == config.get('channel_id') and
            brand.slug == 'carboncraft' and channel.brand_id == brand.id and
            conversation.brand_id == brand.id and conversation.channel_id == channel.id and
            channel.channel_type == ConversationChannel.WHATSAPP and channel.is_active and
            cutover <= conversation.started_at <= now and
            conversation.last_agent_reply_at is None and conversation.assigned_to_id is None and
            phone and phone not in excluded)
    except (KeyError, TypeError, ValueError, AttributeError):
        return False


def production_message(message):
    """Keep the reviewed bilingual journey, remove every preview-only affordance."""
    result = copy.deepcopy(message)
    result.pop('footer', None)
    result['buttons'] = [b for b in result.get('buttons', []) if not b['id'].endswith(':restart')]
    body = result['body']
    for phrase in (' No payment is collected in this private test.',
                   ' इस निजी टेस्ट में payment नहीं लेना है।',
                   '\nPrivate test: no real payment.', '\nनिजी टेस्ट: असली payment नहीं।'):
        body = body.replace(phrase, '')
    body = body.replace('No reminder is scheduled automatically in this test.', 'No reminder is scheduled automatically.')
    body = body.replace('इस टेस्ट में अपने आप reminder schedule नहीं होगा।', 'अपने आप reminder schedule नहीं होगा।')
    result['body'] = body
    return result


def production_transition(state, event):
    # RESTART is a private testing control, never a way to undo human ownership
    # or opt-out in production. Process it as an ordinary unrecognized message.
    event = dict(event)
    if str(event.get('reply_id', '')).endswith(':restart'):
        return copy.deepcopy(state), []
    if str(event.get('text', '')).strip().casefold() in {'restart', 'restart test', 'टेस्ट फिर शुरू'}:
        event['text'] = 'Please show available options'
    updated, messages = transition(state, event)
    updated['available_actions'] = [a for a in updated.get('available_actions', []) if a != 'restart']
    # Deduplication is durable in QualificationEvent; do not grow session JSON
    # forever with every customer's message ID.
    updated['handled'] = updated.get('handled', [])[-100:]
    return updated, [production_message(m) for m in messages]


def evidence(db, session, kind, *, action=None, message_id=None, dedupe_key=None, **details):
    event = QualificationEvent(id=uuid4(), session_id=session.id, kind=kind, action=action,
        message_id=message_id, dedupe_key=dedupe_key, details=details)
    db.add(event)
    return event


async def locked_session(db, conversation_id):
    conv = (await db.execute(select(Conversation).where(Conversation.id == conversation_id)
                            .options(selectinload(Conversation.customer), selectinload(Conversation.channel_account))
                            .with_for_update().execution_options(populate_existing=True))).scalar_one_or_none()
    session = (await db.execute(select(QualificationSession).where(QualificationSession.conversation_id == conversation_id)
                               .with_for_update().execution_options(populate_existing=True))).scalar_one_or_none()
    return conv, session


async def cancel_pending(db, session):
    await db.execute(update(QualificationOutbox).where(QualificationOutbox.session_id == session.id,
        QualificationOutbox.status == 'pending').values(status='cancelled'))


async def human_takeover(db, conversation_id, *, agent_id=None, reason='agent_reply'):
    """Called BEFORE an inbox provider send. Caller commits before sending."""
    conv, session = await locked_session(db, conversation_id)
    if not session:
        return False
    await cancel_pending(db, session)
    state = copy.deepcopy(session.state)
    state.update(owner='human', suppression=True, handoff_reason=reason, _agent_takeover=True)
    session.state = state
    session.status = 'resolved' if reason == 'agent_resolved' or session.status == 'resolved' else 'handoff'
    evidence(db, session, 'human_takeover', action=reason, agent_id=str(agent_id) if agent_id else None)
    return True


async def record_inbound(db, conversation, channel, brand, customer, message, *, reply_id=None, context_id=None, provider_timestamp=None):
    """Inside inbound transaction; return whether the flow owns first-touch.

    Inbound message, admission and durable pending event commit together. No HTTP
    or Redis availability is required for the transaction to succeed.
    """
    # Caller already holds Conversation lock, but this query refreshes after any
    # concurrent human takeover and standardizes the order for all entry points.
    conversation, session = await locked_session(db, conversation.id)
    config = await live_config(db)
    try:
        inbound_at = datetime.fromtimestamp(int(provider_timestamp), timezone.utc) if provider_timestamp else message.created_at
        if inbound_at > utcnow() + timedelta(minutes=5):
            inbound_at = message.created_at
    except (ValueError, TypeError, OverflowError):
        inbound_at = message.created_at
    if session is None:
        if (not eligible(config, conversation, channel, brand, customer, utcnow()) or
            message.content.strip().casefold().startswith('flow test') or
            not 0 <= (utcnow()-inbound_at).total_seconds() < 23*3600):
            return None
        outbound = (await db.execute(select(Message.id).where(Message.conversation_id == conversation.id,
            Message.sender_type != SenderType.CUSTOMER).limit(1))).scalar_one_or_none()
        if outbound:
            return None
        session = QualificationSession(id=uuid4(), conversation_id=conversation.id,
            brand_id=brand.id, channel_id=channel.id, state=initial_state(uuid4().hex[:12]),
            flow_version=VERSION, status='active')
        db.add(session)
        await db.flush()
        evidence(db, session, 'enrolled', flow_version=VERSION)
        conversation.last_greeted_at = utcnow()
    dedupe = 'inbound:' + str(channel.id) + ':' + (message.whatsapp_message_id or str(message.id))
    prior = (await db.execute(select(QualificationEvent.id).where(QualificationEvent.dedupe_key == dedupe))).scalar_one_or_none()
    if prior is None:
        evidence(db, session, 'inbound', message_id=message.whatsapp_message_id, dedupe_key=dedupe,
            input_message_id=str(message.id), reply_id=reply_id, context_id=context_id,
            inbound_at=inbound_at.isoformat(), processed=False)
    return session.id


async def finalize_enrollment_cohort(db, session_id, conversation_id):
    conv, session = await locked_session(db, conversation_id)
    if session and '_enrollment_cohort' not in session.state:
        session.state = {**session.state,
            '_enrollment_cohort': 'ads' if conv.first_ad_at else 'other',
            '_enrollment_ad_id': conv.first_ad_id}


async def enqueue_session(session_id):
    from app.queue.client import get_arq_pool
    try:
        pool = await get_arq_pool()
        # Multiple harmless jobs are preferable to losing a wakeup while an
        # earlier same-key job is finishing; database/advisory locks deduplicate.
        await pool.enqueue_job('process_qualification_session_task', str(session_id))
    except Exception as exc:
        logger.warning('Qualification queue unavailable; durable recovery pending', error_type=type(exc).__name__)


async def _verified_event(db, session, incoming, details):
    event = {'id': str(incoming.id), 'text': incoming.content, 'message_type': incoming.message_type.value}
    context = details.get('context_id')
    reply = details.get('reply_id')
    if reply or context:
        sent = (await db.execute(select(QualificationOutbox).where(
            QualificationOutbox.session_id == session.id, QualificationOutbox.status == 'sent',
            QualificationOutbox.provider_message_id == context))).scalar_one_or_none() if context else None
        choices = [*sent.message.get('buttons', []), *sent.message.get('rows', [])] if sent else []
        match = next((b for b in choices if b['title'] == incoming.content and
                      (not reply or b['id'] == reply)), None)
        if match:
            event.update(reply_id=match['id'], verified_reply_id=match['id'], message_type='interactive', source_stage=sent.message.get('flow_stage'))
        elif reply:
            # Never interpret a forged/old-run interactive title as free text.
            event.update(reply_id='unverified', message_type='interactive')
    return event


async def _reduce_pending(db, conv, session):
    pending = (await db.execute(select(QualificationEvent).where(
        QualificationEvent.session_id == session.id, QualificationEvent.kind == 'inbound',
        QualificationEvent.details['processed'].as_boolean() == False
    ).order_by(QualificationEvent.created_at, QualificationEvent.id))).scalars().all()
    for entry in pending:
        incoming = await db.get(Message, UUID(entry.details['input_message_id']))
        entry.details = {**entry.details, 'processed': True}
        if not incoming or incoming.conversation_id != conv.id:
            continue
        if conv.last_agent_reply_at is not None or conv.assigned_to_id is not None:
            if session.status not in {'handoff','resolved'}:
                await human_takeover(db, conv.id, reason='human_ownership')
        if session.status == 'resolved':
            session.status = 'handoff'
            session.state = {**session.state, 'owner':'human', 'suppression':True, '_agent_takeover':True}
            conv.needs_attention = True
            conv.status = ConversationStatus.ESCALATED
            evidence(db, session, 'customer_reopened', message_id=incoming.whatsapp_message_id)
        if session.status in {'error','paused'}:
            continue
        await cancel_pending(db, session)
        event = await _verified_event(db, session, incoming, entry.details)
        before = session.state
        new_state, messages = production_transition(before, event)
        previous_at = new_state.get('_last_customer_at', '')
        new_state['_last_customer_at'] = max(previous_at, entry.details.get('inbound_at', incoming.created_at.isoformat()))
        session.state = new_state
        session.updated_at = utcnow()
        if event.get('verified_reply_id'):
            evidence(db, session, 'button_selected', action=event['reply_id'].rsplit(':',1)[-1],
                message_id=incoming.whatsapp_message_id, source_stage=event.get('source_stage'))
        else:
            evidence(db, session, 'intent_detected', action=_intent(incoming.content), message_id=incoming.whatsapp_message_id)
        if new_state.get('stage') == 'stopped':
            session.status = 'stopped'
            evidence(db, session, 'stopped', action='customer_opt_out')
        elif new_state.get('owner') == 'human':
            if session.status != 'handoff':
                evidence(db, session, 'handoff', action=new_state.get('stage'))
            session.status = 'handoff'
            conv.needs_attention = True
            conv.status = ConversationStatus.ESCALATED
        else:
            session.status = 'active'
        for ordinal, message in enumerate(messages):
            message['flow_stage'] = new_state.get('stage')
            db.add(QualificationOutbox(id=uuid4(), session_id=session.id,
                source_message_id=incoming.id, ordinal=ordinal, message=message, status='pending'))
        # autoflush=False: the next inbound event must be able to cancel these
        # drafts, including when a STOP arrives in the same worker batch.
        await db.flush()
    await db.flush()


async def _fail(db, conv, session, reason):
    session.status = 'error'
    session.state = {**session.state, 'owner':'human', 'suppression':True, 'blocker':reason}
    conv.needs_attention = True
    conv.status = ConversationStatus.ESCALATED
    await cancel_pending(db, session)
    evidence(db, session, 'runtime_error', action=reason)


async def _send_one(session_id, outbox_id):
    """Attempt marker was committed before entry. Keep ownership lock over HTTP."""
    from app.integrations.whatsapp_client import whatsapp_client_for
    from app.integrations.http_pool import pooled_client
    from app.services.qualification_tracking import tracked_message_url
    async with async_session_maker() as db:
        found = await db.get(QualificationSession, session_id)
        if not found:
            return False
        conv, session = await locked_session(db, found.conversation_id)
        row = await db.get(QualificationOutbox, outbox_id)
        config = await live_config(db)
        channel = await db.get(Channel, session.channel_id)
        customer = await db.get(Customer, conv.customer_id)
        brand = await db.get(Brand, session.brand_id)
        now = utcnow()
        window = conv.last_customer_message_at
        if session.state.get('_last_customer_at'):
            genuine = datetime.fromisoformat(session.state['_last_customer_at'])
            window = min(window, genuine) if window else genuine
        if (not row or row.status != 'attempting'):
            return False
        if (config.get('enabled') is not True or session.status in {'error','resolved','paused'} or session.state.get('_agent_takeover') is True or
            conv.last_agent_reply_at is not None or conv.assigned_to_id is not None or conv.status == ConversationStatus.CLOSED or
            not window or not 0 <= (now-window).total_seconds() < 23*3600 or
            not channel or not channel.is_active or channel.channel_type != ConversationChannel.WHATSAPP or
            not brand or brand.slug != 'carboncraft' or channel.brand_id != session.brand_id or
            conv.channel_id != session.channel_id or conv.brand_id != session.brand_id or
            str(channel.id) != config.get('channel_id') or not customer or
            to_wa_send_number(customer.phone or '') in {to_wa_send_number(p) for p in config.get('excluded_phones', [])}):
            row.status = 'cancelled'
            await cancel_pending(db, session)
            if conv.last_agent_reply_at is not None or conv.assigned_to_id is not None:
                await human_takeover(db, conv.id, reason='human_ownership')
            await db.commit()
            return False
        # A customer response committed while the attempt claim was being made
        # supersedes stale drafts, before any HTTP request is made.
        waiting = (await db.execute(select(QualificationEvent.id).where(
            QualificationEvent.session_id == session.id, QualificationEvent.kind == 'inbound',
            QualificationEvent.details['processed'].as_boolean() == False).limit(1))).scalar_one_or_none()
        if waiting:
            row.status = 'cancelled'
            await db.commit()
            return True
        provider_error = {}
        try:
            payload = message_payload(to_wa_send_number(customer.phone), row.message, config.get('media_assets'))
            tracked = None
            if row.message.get('kind') == 'cta':
                tracked = tracked_message_url(session.id, row.id, row.message['url'])
                if not tracked:
                    raise ValueError('Untrackable CTA destination')
                payload['interactive']['action']['parameters']['url'] = tracked
            # FAQ re-entry includes a plain URL rather than another cover card.
            from app.services.qualification_flow import FAQ_URL
            if FAQ_URL in row.message['body']:
                faq = tracked_message_url(session.id, row.id, FAQ_URL)
                if not faq:
                    raise ValueError('Untrackable FAQ destination')
                if payload['type'] == 'interactive':
                    payload['interactive']['body']['text'] = payload['interactive']['body']['text'].replace(FAQ_URL, faq)
                elif payload['type'] == 'text':
                    payload['text']['body'] = payload['text']['body'].replace(FAQ_URL, faq)
            client = whatsapp_client_for(channel)
            async with pooled_client(timeout=20.0) as http:
                response = await http.post(f'{client.base_url}/messages', headers=client._get_headers(), json=payload)
            if response.status_code >= 400:
                provider_error['http_status'] = response.status_code
                try:
                    error = response.json().get('error', {})
                    for key in ('code', 'error_subcode'):
                        if isinstance(error.get(key), int):
                            provider_error[key] = error[key]
                except (ValueError, TypeError, AttributeError):
                    pass
                raise RuntimeError('Provider did not accept message')
            wamid = (response.json().get('messages') or [{}])[0].get('id')
            if not isinstance(wamid, str) or not wamid:
                raise RuntimeError('Provider acceptance unknown')
        except Exception as exc:
            row.status = 'unknown'
            await _fail(db, conv, session, 'provider_attempt_unconfirmed')
            evidence(db, session, 'send_unconfirmed', outbox_id=str(row.id), error_type=type(exc).__name__, **provider_error)
            await db.commit()
            return False
        row.status, row.provider_message_id, row.sent_at = 'sent', wamid, utcnow()
        body = row.message['body']
        choices = [*row.message.get('buttons',[]), *row.message.get('rows',[])]
        if choices:
            body += '\n\n' + ' | '.join(b['title'] for b in choices)
        if tracked:
            body += f"\n[{row.message['button_text']}] {tracked}"
        stored = Message(id=uuid4(), conversation_id=conv.id, sender_type=SenderType.AGENT,
            agent_id=None, message_type=MessageType.TEXT, content=body, whatsapp_message_id=wamid)
        db.add(stored)
        evidence(db, session, 'message_sent', message_id=wamid, outbox_id=str(row.id),
            stage=row.message.get('flow_stage'), message_kind=row.message.get('kind','buttons' if choices else 'text'))
        await db.commit()
        try:
            await _broadcast(stored, conv)
        except Exception as exc:
            logger.warning('Qualification broadcast delayed', error_type=type(exc).__name__)
        return True


async def _broadcast(message, conv):
    from app.websocket.events import NewMessageEvent, ConversationListUpdateEvent
    from app.websocket.manager import connection_manager
    full = NewMessageEvent.create(message_id=str(message.id), conversation_id=str(conv.id),
        customer_id=str(conv.customer_id), content=message.content, message_type='text', direction='outbound',
        sender_name='CarbonCraft flow', media_url=None, created_at=message.created_at.isoformat(),
        is_ai_generated=False, delivery_status='sent')
    small = ConversationListUpdateEvent.create(conversation_id=str(conv.id), last_message_preview=message.content[:80],
        last_message_at=message.created_at.isoformat(), direction='outbound', sender_name='CarbonCraft flow', is_ai_generated=False)
    await connection_manager.broadcast_new_message(conversation_id=conv.id, full_event=full,
        list_event=small, assigned_agent_id=conv.assigned_to_id)


async def process_qualification_session_task(ctx, session_id):
    session_id = UUID(str(session_id))
    key = int.from_bytes(hashlib.sha256(session_id.bytes).digest()[:8], 'big', signed=True)
    async with engine.connect() as lock:
        acquired = (await lock.execute(text('SELECT pg_try_advisory_lock(:key)'), {'key':key})).scalar()
        if not acquired:
            return
        try:
            for _ in range(30):
                async with async_session_maker() as db:
                    found = await db.get(QualificationSession, session_id)
                    if not found:
                        return
                    conv, session = await locked_session(db, found.conversation_id)
                    abandoned = (await db.execute(select(QualificationOutbox).where(
                        QualificationOutbox.session_id == session_id,
                        QualificationOutbox.status == 'attempting'))).scalars().all()
                    if abandoned:
                        for row in abandoned:
                            row.status = 'unknown'
                        await _fail(db, conv, session, 'interrupted_provider_attempt')
                        await db.commit()
                        return
                    config = await live_config(db)
                    if config.get('enabled') is not True:
                        return
                    await _reduce_pending(db, conv, session)
                    row = (await db.execute(select(QualificationOutbox).where(
                        QualificationOutbox.session_id == session_id, QualificationOutbox.status == 'pending'
                    ).order_by(QualificationOutbox.created_at, QualificationOutbox.ordinal).limit(1))).scalar_one_or_none()
                    if not row:
                        await db.commit()
                        return
                    row.status, row.attempted_at = 'attempting', utcnow()
                    outbox_id = row.id
                    await db.commit()
                if not await _send_one(session_id, outbox_id):
                    return
        finally:
            await lock.execute(text('SELECT pg_advisory_unlock(:key)'), {'key':key})
            await lock.commit()


async def recover_qualification_task(ctx):
    """Queue lifecycle recovery, every minute. Never enrolls historical contacts."""
    async with async_session_maker() as db:
        if (await live_config(db)).get('enabled') is not True:
            return
        inbound = exists(select(QualificationEvent.id).where(
            QualificationEvent.session_id == QualificationSession.id,
            QualificationEvent.kind == 'inbound', QualificationEvent.details['processed'].as_boolean() == False))
        output = exists(select(QualificationOutbox.id).where(
            QualificationOutbox.session_id == QualificationSession.id,
            QualificationOutbox.status.in_(['pending','attempting'])))
        ids = (await db.execute(select(QualificationSession.id).where(inbound | output).limit(200))).scalars().all()
    for session_id in ids:
        await enqueue_session(session_id)
