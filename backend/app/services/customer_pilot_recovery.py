"""Durable, bounded recovery of inference only. Never replay business effects."""
import re
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import func, select, text

from app.models import Message, MessageType, SenderType
from app.models.customer_pilot import PilotOutbound, PilotTask, PilotDesignJob, PilotRun

RETRYABLE = frozenset({'invalid_proposal', 'model_timeout', 'model_connection',
    'model_failed', 'model_start_failed', 'model_output_invalid', 'model_output_too_large', 'model_rate_limited'})
RETRY_DELAY_SECONDS = 8
# An account throttle (429 / "rate limit" the account read did not confirm) puts the same turn back after a minute,
# a few times, before the ordinary one-retry-then-team path. A confirmed usage limit holds the turn until capacity returns.
RATE_LIMIT_RETRY_SECONDS = 60
RATE_LIMIT_RETRIES = 3
CAPACITY_ALERT_TITLE = 'Mira is out of capacity: replies are queued'
CAPACITY_ALERT_LOCK = 0x4D69726143617061  # one alert per outage, even when several turns fail at once
# The one fixed line a customer gets when Mira's answer failed twice. No money, no promised time,
# no mention of a retry or of the team. Founder wording: change it here, both variants.
RECOVERY_NOTICE = {
    'hinglish': 'Ji, ek chhoti si dikkat aa gayi. Main dobara dekh rahi hoon, aap apna sawaal yahin rakhiye.',
    'english': 'Sorry, something went wrong on my side. I am looking at it again, please keep your question here.'}
# Words that mark Roman-script Hindi. A chat with none of them and real English words is English.
HINGLISH = re.compile(r"\b(?:hai|hain|hoga|hogi|kya|kyu|kyun|kaise|kaisa|kab|kahan|kitna|kitne|nahi|nahin|haan|ji|"
    r"aap|apka|aapka|mera|mujhe|mujhko|hum|humko|chahiye|chahie|karo|karna|karni|kar|bhej|bhejo|bata|batao|batana|"
    r"dikha|dikhao|dena|diya|liya|lena|raha|rahi|rahe|wala|wali|abhi|phir|lekin|aur|toh|mein|se|ko|ka|ki|ke|"
    r"accha|achha|theek|thik|bhai)\b", re.I)
ENGLISH = re.compile(r"\b(?:the|is|are|my|you|your|what|how|price|order|card|please|can|want|need|send|payment|"
    r"design|when|where|do|does|this|that|with|for|and|i)\b", re.I)


async def clean_failed_reply(db, run):
    """Allow one explicit retry of a known pre-effect inference failure.

    The automatic retry is intentionally bounded. Once the runtime has been
    restored, an operator may request one fresh inference for the same genuine
    customer turn, but only while its failure is known to be pre-effect. Never
    retry a provider attempt, quote, payment, follow-up or design operation.
    """
    value = run.proposal or {}
    if (run.status != 'failed' or run.error not in RETRYABLE or run.quote
        or int(value.get('_operator_retry_count', 0) or 0) >= 1
        or any(not k.startswith('_') for k in value)
        or any(value.get(k) for k in ('_source', '_payment_id', '_payment_confirmation', '_followup_id'))):
        return False
    if (await db.scalar(select(PilotOutbound.id).where(PilotOutbound.run_id == run.id).limit(1))
        or await db.scalar(select(PilotDesignJob.id).where(PilotDesignJob.run_id == run.id).limit(1))):
        return False
    tasks = list(await db.scalars(select(PilotTask).where(PilotTask.run_id == run.id)))
    return all(t.kind == 'other' and t.title == 'Reply needs team attention' for t in tasks)


async def resumable_reply_failure(db, session):
    from app.services import customer_pilot_handback as handback
    from app.services.customer_pilot_staff_control import dispatch_pending
    if (session.owner != 'human' or session.status != 'paused' or session.last_error not in RETRYABLE
        or handback.mode(session) != 'blocked'
        or (session.handback_state or {}).get('reason') != session.last_error
        or (session.handback_state or {}).get('manual_send', {}).get('status') in {'sending', 'unknown'}):
        return False
    if await dispatch_pending(db, session) or await handback._uncertain(db, session):
        return False
    run = await db.scalar(select(PilotRun).where(PilotRun.session_id == session.id)
        .order_by(PilotRun.created_at.desc()).limit(1))
    return bool(run and await clean_failed_reply(db, run))


async def resolve_reply_incidents(db, session, note):
    """Resolve only this technical incident, never business/ownership tasks."""
    tasks = list(await db.scalars(select(PilotTask).where(PilotTask.session_id == session.id,
        PilotTask.kind == 'other', PilotTask.title == 'Reply needs team attention',
        PilotTask.status.in_(['open', 'in_progress']))))
    for task in tasks:
        run = await db.get(PilotRun, task.run_id)
        if run and await clean_failed_reply(db, run):
            task.status, task.resolution_note = 'resolved', note
            task.closed_at, task.closed_by = datetime.now(timezone.utc), 'recovery'


async def handoff(db, conv, session, run, code, *, status='failed', pause=True):
    from app.services import customer_pilot as pilot
    await pilot.cancel_pending(db, session, 'reply_recovery_handoff')
    if pause:
        session.owner, session.status, session.last_error = 'human', 'paused', code
    else:
        session.last_error = None
    from app.services import customer_pilot_handback as handback
    cfg = await pilot.config(db)
    if pause and handback.enabled(cfg):
        await handback.block(db, conv, session, cfg, reason=code)
    conv.needs_attention = True
    run.status, run.error, run.lease_token, run.leased_until = status, code, None, None
    exists = await db.scalar(select(PilotTask.id).where(PilotTask.run_id == run.id,
        PilotTask.title == 'Reply needs team attention').limit(1))
    if not exists:
        from app.services.customer_pilot_tasks import record_task
        await record_task(db, session, run, kind='other', title='Reply needs team attention',
            summary='Automatic reply could not finish (' + code + '). '
                + ('Mira is paused. ' if pause else 'Nothing was sent or changed. Mira remains available for new customer messages. ')
                + 'Review the latest customer messages and any delivery or payment records before replying. '
                'No automatic resend will be attempted.')


async def clean_attempt(db, run, previous):
    """An inference callback is safe to retry only before entering completion's effect phase. Do not extend this to
    abandoned leases or provider failures: those may have succeeded outside the transaction."""
    return (not run.quote and not previous.get('_payment_confirmation')
        and not any(not k.startswith('_') for k in previous)
        and not await db.scalar(select(PilotOutbound.id).where(PilotOutbound.run_id == run.id).limit(1))
        and not await db.scalar(select(PilotDesignJob.id).where(PilotDesignJob.run_id == run.id).limit(1)))


async def capacity_alert(db, cfg, session, run):
    """One open team alert for a whole usage-limit outage, never a task per chat. Closed when capacity returns."""
    await db.execute(text('SELECT pg_advisory_xact_lock(:key)'), {'key': CAPACITY_ALERT_LOCK})
    if await db.scalar(select(PilotTask.id).where(PilotTask.title == CAPACITY_ALERT_TITLE,
            PilotTask.status.in_(['open', 'in_progress'])).limit(1)):
        return False
    quota = ((cfg or {}).get('runtime_health') or {}).get('quota') or {}
    resets = [w.get('resets_at') for w in (quota.get('primary'), quota.get('secondary'))
        if isinstance(w, dict) and (w.get('used_percent') or 0) >= 99 and isinstance(w.get('resets_at'), int)]
    ist = timezone(timedelta(hours=5, minutes=30))
    when = (datetime.fromtimestamp(max(resets), ist).strftime('%a %d %b %H:%M IST') if resets
        else 'as soon as the account reads ready again')
    from app.services.customer_pilot_tasks import record_task
    from app.services.customer_pilot_fallback import quota_fallback
    if quota_fallback(cfg or {}):
        handling = ('Chats with an unanswered message are moved to the old WhatsApp flow (menu bot) and new messages '
            'go there too, as the founder ruled; chats a person owns, or with a payment, order or preview open, stay '
            'as they are. Every parked chat returns to Mira by itself when capacity returns (expected ' + when + '). ')
    else:
        handling = ('New customer messages wait in the queue; the old menu bot is not used and no per-chat tasks are '
            'opened. Mira answers the queued messages by herself when capacity returns (expected ' + when + '). '
            'A message older than 23 hours by then cannot be answered automatically. ')
    await record_task(db, session, run, kind='other', title=CAPACITY_ALERT_TITLE, summary=(
        'The ChatGPT usage limit is reached (confirmed by an account read). ' + handling
        + 'Reply by hand to anything urgent. This alert closes itself when Mira is ready.'))
    return True


async def resolve_capacity_alerts(db):
    """Capacity is back: queued turns resume through the normal claim path, so the outage alert is done."""
    tasks = list(await db.scalars(select(PilotTask).where(PilotTask.title == CAPACITY_ALERT_TITLE,
        PilotTask.status.in_(['open', 'in_progress']))))
    for task in tasks:
        task.status, task.resolution_note = 'resolved', 'Capacity returned; queued replies resumed automatically.'
        task.closed_at, task.closed_by = datetime.now(timezone.utc), 'recovery'
    return len(tasks)


async def hold_for_capacity(db, cfg, conv, session, run, code, metrics):
    """A throttle or a confirmed usage limit is an account condition, not this customer's turn failing.

    The clean turn goes back to the queue: a throttle after a minute (at most RATE_LIMIT_RETRIES times), a usage
    limit until the worker reports the account ready (claims stop while it is limited). Nothing is sent and the old
    menu bot is never used. A usage limit raises one team alert for the whole outage, not a task per chat.
    Returns None when the turn cannot be held; the caller then recovers or hands off as for any other failure.
    """
    from app.services import customer_pilot as pilot
    previous = run.proposal or {}
    at = pilot.now()
    retries = int(previous.get('_rate_limit_retries', 0) or 0)
    active = bool(run.status == 'running' and run.leased_until and run.leased_until > at)
    if (not active or (code == 'model_rate_limited' and retries >= RATE_LIMIT_RETRIES)
            or not await clean_attempt(db, run, previous)):
        return None
    proposal = {**previous, '_runtime': metrics or {}, '_capacity_hold': {'code': code, 'at': at.isoformat()}}
    if code == 'model_rate_limited':
        proposal.update(_rate_limit_retries=retries + 1,
            _retry_due_at=(at + timedelta(seconds=RATE_LIMIT_RETRY_SECONDS)).isoformat())
    run.proposal = proposal
    run.status, run.lease_token, run.leased_until, run.error = 'queued', None, None, code
    run.latency_ms = (metrics or {}).get('elapsed_ms')
    if code == 'model_usage_limit':
        await capacity_alert(db, cfg, session, run)
    await db.commit()
    return {'status': 'retry_queued' if code == 'model_rate_limited' else 'held'}


async def recover_or_handoff(db, conv, session, run, code, metrics):
    from app.services import customer_pilot as pilot
    previous = run.proposal or {}
    history = list(previous.get('_recovery', {}).get('failures', []))[:1]
    retry_already_used = bool(history)
    failed_at = pilot.now()
    history.append({'code': code, 'at': failed_at.isoformat(), 'metrics': metrics or {}})
    clean = await clean_attempt(db, run, previous)
    # Queue age is not attempt age. An old queued turn may have only just been
    # claimed. The active inference lease bounds this actual failure callback;
    # fail_run and the next claim separately enforce revision/owner/window checks.
    # Expired/abandoned attempts and any commercial effects remain non-retryable.
    active_attempt = bool(run.status == 'running' and run.leased_until and run.leased_until > failed_at)
    retry = code in RETRYABLE and not retry_already_used and clean and active_attempt
    run.proposal = {**previous, '_recovery': {'failures': history}, '_runtime': metrics or {}}
    run.error = code
    if not previous.get('_followup_v2'):
        session.last_error = code
    run.latency_ms = (metrics or {}).get('elapsed_ms')
    notice = False
    if retry:
        run.status, run.lease_token, run.leased_until = 'queued', None, None
        run.proposal = {**run.proposal,
            '_retry_due_at': (failed_at + timedelta(seconds=RETRY_DELAY_SECONDS)).isoformat()}
    elif previous.get('_followup_v2'):
        from app.services.customer_pilot_followups import finish_without_send
        await finish_without_send(db, run, code, status='failed')
    elif previous.get('_design_failure_turn'):
        # The customer is waiting to hear why their preview failed. This turn cannot finish, so they still get the
        # fixed words and Mira stays on the chat; the desk task records the incident.
        await handoff(db, conv, session, run, code, pause=False)
        await queue_failure_notice(db, session, run)
        notice = True
    else:
        # Rejected preparation has no uncertain provider effects. Keep the
        # unanswered turn visible without disabling every future conversation.
        soft = code == 'invalid_proposal' and clean
        notice = soft and await notice_allowed(db, session, previous)
        await handoff(db, conv, session, run, code, pause=not soft)
        if notice:
            await queue_notice(db, session, run)
    await db.commit()
    if notice:
        await pilot.dispatch(db, run.id)  # Normal outbox and guards; the run ends 'sent' or 'cancelled'.
        return {'status': run.status}
    return {'status': 'retry_queued' if retry else run.status}


NOTICE_CHAT_HOURS = 6        # at most one notice per chat in this window
NOTICE_HOURLY_LIMIT = 5      # and at most this many across all chats in an hour


async def notice_allowed(db, session, previous):
    """Whether the fixed line may go out. A refused turn is still handed to the team either way.

    Never when the customer wrote nothing to answer (a preview turn or the intro), never twice to one chat in
    6 hours, and never more than 5 an hour across chats, so a prompt or schema fault cannot message everyone.
    """
    if previous.get('_preview_turn') or previous.get('_onboarding_intro'):
        return False
    at = datetime.now(timezone.utc)
    marker = PilotRun.proposal['_source'].astext == 'recovery_notice'
    if await db.scalar(select(PilotRun.id).where(PilotRun.session_id == session.id, marker,
            PilotRun.created_at >= at - timedelta(hours=NOTICE_CHAT_HOURS)).limit(1)):
        return False
    return (await db.scalar(select(func.count(PilotRun.id)).where(marker,
        PilotRun.created_at >= at - timedelta(hours=1))) or 0) < NOTICE_HOURLY_LIMIT


def roman_language(texts):
    """'english' only when the texts are plainly English; 'hinglish' otherwise."""
    joined = ' '.join(texts)
    return 'english' if len(ENGLISH.findall(joined)) >= 2 and not HINGLISH.search(joined) else 'hinglish'


async def notice_language(db, session):
    """English only when the customer's recent messages are plainly English; Hinglish otherwise."""
    texts = list(await db.scalars(select(Message.content).where(Message.conversation_id == session.conversation_id,
        Message.sender_type == SenderType.CUSTOMER, Message.message_type == MessageType.TEXT)
        .order_by(Message.created_at.desc()).limit(3)))
    return roman_language([t or '' for t in texts])


async def queue_notice(db, session, run):
    """One fixed line through the normal outbox. The run keeps its customer message, so the
    `_source` marker keeps the turn unanswered for rescue and `clean_failed_reply`."""
    from app.services import customer_pilot as pilot
    body = RECOVERY_NOTICE[await notice_language(db, session)]
    run.revision = session.revision  # handoff advanced the session; this is still the current turn
    run.proposal = {**(run.proposal or {}), '_source': 'recovery_notice', 'reply': body,
        'rendered_reply': body, 'request_human': False}
    run.status, run.leased_until = 'sending', pilot.now() + timedelta(seconds=180)
    db.add(PilotOutbound(id=uuid4(), run_id=run.id, ordinal=0, status='pending', payload=pilot.reply_payload(body, [])))


async def queue_failure_notice(db, session, run):
    """The last resort for a failed design failure turn: the owner-brain wording, which promises no team."""
    from app.services import customer_pilot as pilot
    from app.services.customer_pilot_designs import OWNER_FAILURE_NOTICE
    run.revision = session.revision
    run.proposal = {**(run.proposal or {}), '_source': 'design_failure_notice', 'reply': OWNER_FAILURE_NOTICE,
        'rendered_reply': OWNER_FAILURE_NOTICE, 'request_human': False}
    run.status, run.leased_until = 'sending', pilot.now() + timedelta(seconds=180)
    db.add(PilotOutbound(id=uuid4(), run_id=run.id, ordinal=0, status='pending',
        payload=pilot.reply_payload(OWNER_FAILURE_NOTICE, [])))


# What to change next time, by why the last answer was refused. Plain, private, never shown to the customer.
INSTRUCTIONS = {
    'proposal_schema': 'Return the complete JSON schema with every required field and the right types.',
    'turn_completion_not_allowed': 'Silence is not allowed this turn. Write a short, useful reply or take the needed action.',
    'turn_completion_with_reply': 'A reply and turn_completion cannot be combined. Write the reply and set turn_completion=null.',
    'unknown_design': 'Use only design ids from the supplied catalogue, or no design.',
    'quote_or_trusted_reply_value': 'Use only the trusted price placeholders and a valid quote, or no quote.',
    'real_photo_needs_one_photo': 'A real-photo render needs exactly one customer photo in reference_message_ids. Otherwise use render generated and do not promise their own photo.',
    'failure_turn_needs_reply': 'The preview failed and the customer is waiting. Write a short reply that says plainly what happened and the next step.',
    'design_generation_unavailable': 'Do not request a design preview now. Answer in text.',
    'design_reference_invalid': 'Use only message ids that appear in the conversation as design references, or none.',
    'order_change_must_be_only_action': 'An order change must be the only action. Remove every other action.',
    'payment_decision_must_be_only_action': 'A payment decision must be the only action. Remove every other action.'}
CHECKOUT_INSTRUCTION = ('Do not use payment_decision or payment_offer this turn. Answer the customer\'s latest message '
    'in plain text only, with no payment decision, so they get a reply.')


def feedback(run):
    history = (run.proposal or {}).get('_recovery', {}).get('failures', []) if run else []
    if not history:
        return None
    last = history[-1]
    reason = last.get('metrics', {}).get('validation_reason')
    instruction = (CHECKOUT_INSTRUCTION if str(reason or '').startswith('checkout_') else INSTRUCTIONS.get(reason))
    return {'attempt': 2, 'previous_error': last['code'], 'validation_reason': reason,
        'validation_errors': last.get('metrics', {}).get('validation_errors', []),
        **({'instruction': instruction} if instruction else {})}


async def mark_not_delivered(db, outbound_id, actor, reason):
    """Clear an uncertain send that cannot have been delivered, with an audit event and an owed item.

    Only `unknown` rows with no provider id qualify: a delivered message always gets a provider id
    and a messages row in dispatch, so a row with neither was never accepted by WhatsApp. The
    customer's turn is not lost: it becomes an owed item for the team. Never sends or retries.
    """
    from fastapi import HTTPException
    from app.models.customer_pilot import PilotControlEvent
    from app.services import customer_pilot as pilot
    from app.services import customer_pilot_handback as handback
    from app.services.customer_pilot_tasks import record_task
    row = await db.get(PilotOutbound, outbound_id)
    run = await db.get(PilotRun, row.run_id) if row else None
    if not row or not run:
        raise HTTPException(404, 'Outbound row not found')
    conv, session = await pilot.lock_session(db, run.session_id)
    row = await db.get(PilotOutbound, outbound_id, populate_existing=True)
    run = await db.get(PilotRun, run.id, populate_existing=True)
    if row.status != 'unknown' or row.provider_id:
        raise HTTPException(409, 'Only an unknown send with no WhatsApp message id can be marked not delivered')
    row.status = 'rejected'
    from app.services.customer_pilot_payments import mark_dispatch
    await mark_dispatch(db, row.payload, 'rejected')  # Payment rows always go through here.
    if run.status == 'unknown':
        run.status, run.error = 'failed', 'marked_not_delivered'
    mode = handback.mode(session)
    db.add(PilotControlEvent(id=uuid4(), conversation_id=conv.id, session_id=session.id, actor_id=actor.id,
        message_id=run.message_id, from_mode=mode, to_mode=mode, reason='outbound_marked_not_delivered',
        version=int((session.handback_state or {}).get('version', 0)), details={
            'outbound_id': str(row.id), 'run_id': str(run.id), 'note': reason[:400]}))
    await record_task(db, session, run, kind='other', title='Reply could not be delivered',
        summary='A staff member confirmed a reply never reached WhatsApp. Read the chat and answer the customer.')
    conv.needs_attention = True
    await db.commit()
    return {'status': 'rejected', 'run_status': run.status}
