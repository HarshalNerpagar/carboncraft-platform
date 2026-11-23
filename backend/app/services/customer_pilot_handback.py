"""Temporary human control with durable, model-free return to Mira.

Every mutating helper requires the caller's Conversation -> PilotSession locks.
No helper commits or calls a provider. ``observe_inbound`` changes admission only;
normal inbound code queues its turn. ``sweep`` recovers the current genuine turn
without creating a fake message or retrying any attempted commercial effect.
"""
from __future__ import annotations

import re
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from fastapi import HTTPException
from sqlalchemy import delete, func, or_, select

from app.models import Conversation, Message, SenderType
from app.models.conversation import ConversationStatus
from app.models.customer_pilot import (PilotSession as Session, PilotRun as Run,
    PilotOutbound as Outbound, PilotTask as Task, PilotDesignJob as DesignJob,
    PilotControlEvent as Event)

HUMAN_SECONDS = 15 * 60
RESCUE_SECONDS = 120
ACTIVITY_SECONDS = 30
MANUAL_SEND_SECONDS = 300
BLOCK_SECONDS = 30 * 60
# Blocks that carry their own end: Mira returns after BLOCK_SECONDS through the normal
# resume guards. Anything not listed (uncertain sends, opt-outs) never expires by itself.
SAFE_BLOCK = frozenset({'legacy_ownership_review', 'quota_fallback_staff_review', 'subscription_usage_fallback',
    'worker_lease_expired', 'model_failed', 'model_timeout', 'model_connection', 'model_start_failed',
    'runtime_unavailable', 'model_authentication'})
# Of those, the ones that also need a fresh ready signal from Mira's runtime before she returns.
NEEDS_READY = SAFE_BLOCK - {'legacy_ownership_review', 'worker_lease_expired'}
PAYMENT_HOLD = re.compile(r'payment|dispute|bank|refund|charge ?back|not received|fraud|scam', re.I)
# Tasks that mean a person must look: a payment dispute, damaged or lost goods, an urgent delivery.
PERSON_TASKS = ('payment_review', 'damage_loss', 'urgent_delivery')
# Failures of the preparation itself (a restart, a quota or runtime stop) that left nothing behind.
STALE_FAILURES = frozenset({'worker_lease_expired', 'quota_fallback_staff_review', 'runtime_unavailable',
    'model_authentication'})


def utcnow():
    return datetime.now(timezone.utc)


def enabled(cfg):
    return cfg.get('auto_handback_enabled') is True


def moment(value):
    try:
        result = datetime.fromisoformat(value) if isinstance(value, str) else value
        return result if isinstance(result, datetime) and result.tzinfo is not None else None
    except (ValueError, TypeError):
        return None


def state(session):
    return deepcopy(session.handback_state or {})


def human_hold_until(cfg, at=None):
    """When a customer-requested person hold ends: 4 team hours by default (a founder setting)."""
    hours = (cfg or {}).get('human_hold_team_hours', 4)
    if type(hours) not in (int, float) or hours <= 0:
        return None
    from app.services.customer_pilot_tasks import add_team_time, team_hours
    return add_team_time(at or utcnow(), timedelta(hours=hours), team_hours(cfg))


async def stays_with_person(db, conv, session, reason, *, wide=True):
    """A hold Mira must never end by herself: a payment dispute, a damage or urgent-delivery report, and (wide)
    any chat that already has an order or a payment. Money and goods are a person's job."""
    if PAYMENT_HOLD.search(str(reason or '')) or await db.scalar(select(Task.id).where(Task.session_id == session.id,
            Task.kind.in_(PERSON_TASKS if wide else ('payment_review',)),
            Task.status.in_(['open', 'in_progress'])).limit(1)):
        return True
    if not wide:
        return False
    from app.services.customer_pilot_payments import payment_context
    return bool(await payment_context(db, conv))


def mode(session):
    value = (session.handback_state or {}).get('mode')
    # State describes policy, but an operational pause must still win.
    if session.status == 'stopped':
        return 'blocked'
    if value in {'auto', 'temporary', 'human_only', 'blocked'}:
        if value in {'auto', 'temporary'} and session.last_error and session.owner == 'human':
            return 'blocked'
        return value
    return 'auto' if session.owner in {'pilot', 'legacy'} and session.status == 'active' else 'blocked'


def view(session, cfg=None):
    current = state(session)
    result = {key: current.get(key) for key in
        ('reason', 'human_until', 'rescue_due_at', 'activity_until', 'waiting_since')}
    result.update(mode=mode(session), enabled=enabled(cfg or {}))
    # An operational pause overrides an older automatic policy. Show its actual
    # cause, not the stale policy label ("automatic") as a review instruction.
    if result['mode'] == 'blocked' and current.get('mode') in {'auto', 'temporary'}:
        result['reason'] = session.last_error or 'ownership_review'
    if session.status == 'stopped':
        result['reason'] = 'customer_stop'
    if not result['reason'] and result['mode'] == 'blocked':
        result['reason'] = 'customer_stop' if session.status == 'stopped' else session.last_error or 'ownership_review'
    return result


def _schedule(session, current):
    due = None
    if current.get('mode') == 'temporary':
        dates = [moment(current.get(key)) for key in ('human_until', 'rescue_due_at')]
        dates = [item for item in dates if item]
        due = min(dates) if dates else None
        # An actual provider attempt is durable until completed, or reviewed if
        # the process disappears. Unlike typing it cannot be silently expired.
        manual = current.get('manual_send') or {}
        if manual.get('status') == 'sending':
            due = moment(manual.get('expires_at'))
        elif due and moment(current.get('activity_until')):
            due = max(due, moment(current['activity_until']))
    elif current.get('mode') == 'human_only':
        due = moment(current.get('hold_until'))
    elif current.get('mode') == 'blocked':
        due = moment(current.get('block_until'))
    session.handback_state = current
    session.handback_due_at = due


def _transition(db, conv, session, current, new_mode, reason, at, *, actor_id=None, message_id=None, details=None):
    old_mode = mode(session)
    version = int(current.get('version', 0)) + 1
    current.update(mode=new_mode, reason=str(reason)[:240], version=version,
        changed_at=at.isoformat())
    if actor_id:
        current['actor_id'] = str(actor_id)
    db.add(Event(id=uuid4(), conversation_id=conv.id, session_id=session.id,
        actor_id=UUID(str(actor_id)) if actor_id else None,
        message_id=UUID(str(message_id)) if message_id else None,
        from_mode=old_mode, to_mode=new_mode, reason=str(reason)[:120],
        version=version, details=details, created_at=at))
    _schedule(session, current)


async def _latest_customer(db, conv):
    return await db.scalar(select(Message).where(Message.conversation_id == conv.id,
        Message.sender_type == SenderType.CUSTOMER)
        .order_by(func.coalesce(Message.provider_sent_at, Message.created_at).desc(),
            Message.created_at.desc(), Message.id.desc()).limit(1))


async def _handled(db, session, message):
    """Accepted customer-facing response or deliberate completion is a boundary."""
    from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
    current = state(session)
    if current.get('answered_message_id') == str(message.id):
        return True
    run = await db.scalar(select(Run).where(Run.message_id == message.id))
    if run and run.status == 'no_reply':
        return True
    manual = current.get('manual_send') or {}
    later = select(Message.id).where(Message.conversation_id == session.conversation_id,
        Message.sender_type != SenderType.CUSTOMER,
        Message.created_at > (message.provider_sent_at or message.created_at),
        Message.whatsapp_message_id.is_not(None),
        Message.failed_at.is_(None) | Message.delivered_at.is_not(None) | Message.read_at.is_not(None))
    if manual.get('message_id') and manual.get('source_message_id') != str(message.id):
        later = later.where(Message.id != UUID(manual['message_id']))
    # Automatic videos, receipts and templates are not proof an unanswered
    # question was answered. Source-bound Mira replies and reviewed drafts are.
    staff_entry = select(Entry.id).where(Entry.sent_message_id == Message.id)
    pilot_output = select(Outbound.id).where(Outbound.provider_id == Message.whatsapp_message_id)
    manual_reply = Message.agent_id.is_not(None) & ~staff_entry.exists() & ~pilot_output.exists()
    reviewed_reply = staff_entry.where(Entry.status.in_(['sent', 'completed']), Entry.kind == 'draft').exists()
    mira_reply = select(Run.id).join(Outbound, Outbound.run_id == Run.id).where(
        Outbound.provider_id == Message.whatsapp_message_id, Run.message_id == message.id,
        Run.proposal['_source'].astext.is_(None)).exists()
    if await db.scalar(later.where(or_(manual_reply, reviewed_reply, mira_reply)).limit(1)):
        return True
    # A source-bound FAQ answer from the fallback flow is also a completed
    # reply. Its welcome, media, menus and handoff notices are not answers.
    from app.models.qualification import QualificationSession, QualificationOutbox
    return bool(await db.scalar(select(QualificationOutbox.id)
        .join(QualificationSession, QualificationSession.id == QualificationOutbox.session_id)
        .join(Message, Message.whatsapp_message_id == QualificationOutbox.provider_message_id)
        .where(QualificationSession.conversation_id == session.conversation_id,
            Message.conversation_id == session.conversation_id,
            QualificationOutbox.source_message_id == message.id,
            QualificationOutbox.status == 'sent',
            QualificationOutbox.message['card_id'].astext == 'faq_answer',
            Message.failed_at.is_(None) | Message.delivered_at.is_not(None) | Message.read_at.is_not(None)).limit(1)))


async def _seed_pending(db, conv, session, current):
    message = await _latest_customer(db, conv)
    if message and not await _handled(db, session, message):
        current.setdefault('waiting_since', (message.provider_sent_at or message.created_at).isoformat())
        current['pending_message_id'] = str(message.id)
    return message


def _renew(current, at):
    current['human_activity_at'] = at.isoformat()
    current['human_until'] = (at + timedelta(seconds=HUMAN_SECONDS)).isoformat()
    waiting = moment(current.get('waiting_since'))
    current['rescue_due_at'] = (max(waiting, at) + timedelta(seconds=RESCUE_SECONDS)).isoformat() if waiting else None


async def takeover(db, conv, session, cfg, *, actor_id=None, reason='human_takeover', now_at=None):
    from app.services import customer_pilot as pilot
    if not enabled(cfg) or session.status == 'stopped':
        return False
    at, current = now_at or utcnow(), state(session)
    await pilot.cancel_pending(db, session, 'human_takeover')
    previous_mode = current.get('mode')
    await _seed_pending(db, conv, session, current)
    _renew(current, at)
    if previous_mode == 'human_only' and current.get('hold_until'):
        # A teammate working a requested hold restarts its clock; the team hours count from their last move.
        until = human_hold_until(cfg, at)
        current['hold_until'] = until.isoformat() if until else None
    # Direct sending while held does not discard a deliberate human-only choice
    # or pretend an uncertain previous provider attempt has been reconciled.
    new_mode = previous_mode if previous_mode in {'human_only', 'blocked'} else 'temporary'
    if new_mode == 'temporary':
        session.last_error = None
    _transition(db, conv, session, current, new_mode, reason if new_mode == 'temporary' else current.get('reason', reason),
        at, actor_id=actor_id)
    session.owner, session.status, conv.ai_handled = 'human', 'paused', False
    return True


async def hold(db, conv, session, cfg, *, actor_id=None, reason, until=None, now_at=None):
    from app.services import customer_pilot as pilot
    at = now_at or utcnow()
    if session.status == 'stopped':
        return False
    await pilot.cancel_pending(db, session, 'human_only_hold')
    current = state(session)
    if reason == 'agent_resolved' and current.get('mode') in {'human_only', 'blocked'}:
        reason = current.get('reason') or reason
    current.update(hold_until=until.isoformat() if until else None, block_until=None,
        human_until=None, rescue_due_at=None, activity_until=None)
    _transition(db, conv, session, current, 'human_only', reason, at, actor_id=actor_id)
    session.owner, session.status, conv.ai_handled = 'human', 'paused', False
    return True


async def block(db, conv, session, cfg, *, reason, now_at=None):
    at, current = now_at or utcnow(), state(session)
    keep = current.get('mode') == 'blocked' and current.get('reason') == reason and current.get('block_until')
    current.update(human_until=None, rescue_due_at=None, activity_until=None, hold_until=None,
        block_until=keep or ((at + timedelta(seconds=BLOCK_SECONDS)).isoformat() if reason in SAFE_BLOCK else None))
    if current.get('mode') != 'blocked' or current.get('reason') != reason:
        _transition(db, conv, session, current, 'blocked', reason, at)
    else:
        _schedule(session, current)
    session.owner = 'human'
    if session.status != 'stopped':
        session.status = 'paused'
    conv.ai_handled, conv.needs_attention = False, True


async def activity(db, conv, session, cfg, *, actor_id=None, now_at=None):
    if not enabled(cfg) or mode(session) != 'temporary' or session.status == 'stopped':
        return False
    at, current = now_at or utcnow(), state(session)
    _renew(current, at)
    current['activity_until'] = (at + timedelta(seconds=ACTIVITY_SECONDS)).isoformat()
    if actor_id:
        current['activity_actor_id'] = str(actor_id)
    _schedule(session, current)
    return True


async def manual_start(db, conv, session, cfg, token, *, actor_id=None, now_at=None):
    if not enabled(cfg):
        return False
    at, current = now_at or utcnow(), state(session)
    prior = current.get('manual_send') or {}
    if prior.get('token') == str(token):
        return False  # Completed, rejected and ambiguous attempts are idempotent too.
    # A teammate's new message is not a replay of an uncertain send. Only a send
    # really in flight holds the composer; uncertainty still keeps Mira out.
    expires = moment(prior.get('expires_at'))
    if prior.get('status') == 'sending' and (not expires or expires > at):
        raise HTTPException(409, 'Another manual send is in progress. Try again in a moment.')
    if await _dispatch_state(db, session, at) == 'busy':
        raise HTTPException(409, 'Another customer message is sending. Try again in a moment.')
    await takeover(db, conv, session, cfg, actor_id=actor_id, reason='manual_send', now_at=at)
    current = state(session)
    latest = await _latest_customer(db, conv)
    current['manual_send'] = {'token': str(token), 'status': 'sending', 'started_at': at.isoformat(),
        'expires_at': (at + timedelta(seconds=MANUAL_SEND_SECONDS)).isoformat(),
        'source_message_id': str(latest.id) if latest else None}
    _schedule(session, current)
    return True


async def on_answer(db, conv, session, cfg, *, source_message_id=None, now_at=None):
    """Clear only the answered turn. A newer inbound keeps its own obligation."""
    if not enabled(cfg):
        return
    at, current = now_at or utcnow(), state(session)
    clears_pending = bool(source_message_id and current.get('pending_message_id') == str(source_message_id))
    if (not clears_pending and source_message_id and current.get('pending_message_id')
        and current.get('mode') == 'auto'):
        answered = await db.get(Message, UUID(str(source_message_id)))
        pending = await db.get(Message, UUID(current['pending_message_id']))
        clears_pending = bool(answered and pending and answered.conversation_id == conv.id
            and pending.conversation_id == conv.id and answered.sender_type == SenderType.CUSTOMER
            and (answered.provider_sent_at or answered.created_at) >= (pending.provider_sent_at or pending.created_at))
    if clears_pending:
        current['answered_message_id'] = str(source_message_id)
        for key in ('waiting_since', 'pending_message_id', 'rescue_due_at', 'pending_after_send_at'):
            current.pop(key, None)
    elif current.get('pending_after_send_at'):
        current['waiting_since'] = current.pop('pending_after_send_at')
    if current.get('mode') == 'temporary':
        _renew(current, at)
    _schedule(session, current)


async def manual_finish(db, conv, session, cfg, token, status, *, message_id=None, now_at=None):
    if not enabled(cfg):
        return False
    if status not in {'sent', 'failed', 'unknown'}:
        raise ValueError('Unsupported manual-send outcome')
    at, current = now_at or utcnow(), state(session)
    reservation = current.get('manual_send') or {}
    if reservation.get('token') != str(token) or reservation.get('status') != 'sending':
        return False
    reservation.update(status=status, finished_at=at.isoformat(),
        message_id=str(message_id) if message_id else None)
    current['manual_send'] = reservation
    _schedule(session, current)
    if status == 'unknown':
        await block(db, conv, session, cfg, reason='manual_send_unknown', now_at=at)
    elif status == 'sent':
        await on_answer(db, conv, session, cfg,
            source_message_id=reservation.get('source_message_id'), now_at=at)
    else:
        # Rejected/pre-provider failures leave the customer turn pending. They
        # do not buy a new 15-minute lease merely because the HTTP call ended.
        _schedule(session, current)
    return True


async def _dispatch_state(db, session, at=None):
    """A live dispatch is briefly busy; an uncertain one needs reconciliation."""
    from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
    at, busy = at or utcnow(), False
    from app.services.order_payment_continuation import active_send
    post_payment = await active_send(db, session.conversation_id)
    if post_payment:
        return 'unknown' if post_payment == 'unknown' else 'busy'
    outputs = await db.execute(select(Outbound.status, Run.leased_until)
        .join(Run, Run.id == Outbound.run_id).where(Run.session_id == session.id,
            Outbound.status.in_(['attempting', 'unknown'])))
    for status, lease_until in outputs:
        if status == 'unknown' or not lease_until or lease_until <= at:
            return 'unknown'
        busy = True
    for entry in await db.scalars(select(Entry).where(Entry.session_id == session.id,
        Entry.status.in_(['sending', 'executing', 'unknown', 'action_review_needed']))):
        notifications = (entry.result or {}).get('notifications', [])
        if entry.status == 'unknown' or any(item.get('status') == 'unknown' for item in notifications):
            return 'unknown'
        sending = entry.status in {'sending', 'executing'} or any(item.get('status') == 'sending' for item in notifications)
        if sending:
            if not entry.leased_until or entry.leased_until <= at:
                return 'unknown'
            busy = True
    return 'busy' if busy else None


async def _uncertain(db, session):
    return bool(await _dispatch_state(db, session))


async def continuation_blocker(db, conv, session, cfg):
    """One read-only decision for explicit staff delegation and the panel.

    Historical handoffs are not irreversible. Current opt-outs, runtime failure
    and uncertain effects are; the executor repeats this under the chat lock.
    """
    from app.services import customer_pilot as pilot
    from app.services.customer_pilot_fallback import fresh_ready
    from app.models.qualification import QualificationSession, QualificationOutbox
    legacy = await db.scalar(select(QualificationSession).where(QualificationSession.conversation_id == conv.id))
    if session.status == 'stopped' or (legacy and (legacy.status == 'stopped' or (legacy.state or {}).get('stage') == 'stopped')):
        return 'The customer opted out. Continue cannot restart messages.'
    if conv.status == ConversationStatus.CLOSED:
        return 'Reopen this conversation before giving it to Mira.'
    if pilot.runtime_blocked(cfg) or not await pilot.scoped(db, cfg, conv):
        return 'Mira is currently unavailable for this chat. Your team can continue manually.'
    if (session.owner == 'legacy' or (legacy and (legacy.state or {}).get('_pilot_quota_fallback')) or session.last_error in {'subscription_usage_fallback',
        'quota_fallback_staff_review', 'runtime_unavailable', 'model_authentication', 'staff_review_during_fallback'}) and not fresh_ready(cfg):
        return 'Waiting for Mira to confirm that her connection and capacity have recovered.'
    if (state(session).get('manual_send') or {}).get('status') in {'sending', 'unknown'} or await _uncertain(db, session):
        return 'A previous customer action is sending or needs delivery review before Mira can continue.'
    if legacy and await db.scalar(select(QualificationOutbox.id).where(
        QualificationOutbox.session_id == legacy.id, QualificationOutbox.status.in_(['attempting', 'unknown'])).limit(1)):
        return 'Check delivery of the previous fallback message before Mira continues.'
    message = await _latest_customer(db, conv)
    if message and (message.provider_sent_at or message.created_at) >= utcnow() - timedelta(hours=23) and not await _handled(db, session, message):
        run = await db.scalar(select(Run).where(Run.message_id == message.id))
        if run and run.status not in {'sent', 'completed', 'no_reply'} and not await _replayable_pending(db, run):
            return 'The latest request has an unfinished action. Review its delivery or payment result before continuing.'
    return None


async def _stale_failure(db, run):
    """A restart or a quota, runtime or sign-in stop that left nothing behind, replayed once when its block ends.

    No reply, quote, payment, design or public proposal, and only plain staff tasks on it. Without this the
    block that follows these four would end in pending_effect_review, which has no end.
    """
    proposal = run.proposal or {}
    if (run.status != 'failed' or run.error not in STALE_FAILURES or run.quote
        or int(proposal.get('_operator_retry_count', 0) or 0) >= 1
        or any(not key.startswith('_') for key in proposal)
        or any(proposal.get(key) for key in ('_source', '_payment_id', '_payment_confirmation', '_followup_id', '_followup_v2'))):
        return False
    if (await db.scalar(select(Outbound.id).where(Outbound.run_id == run.id).limit(1))
        or await db.scalar(select(DesignJob.id).where(DesignJob.run_id == run.id).limit(1))):
        return False
    return all(t.kind == 'other' for t in await db.scalars(select(Task).where(Task.run_id == run.id)))


async def _replayable_pending(db, run):
    """Only preparation with no attempted effects can be queued again."""
    from app.services.customer_pilot_recovery import clean_failed_reply
    if await clean_failed_reply(db, run) or await _stale_failure(db, run):
        return True
    proposal = run.proposal or {}
    outputs = list(await db.scalars(select(Outbound).where(Outbound.run_id == run.id)))
    quota_preparation = (run.status == 'cancelled' and run.error == 'subscription_usage_fallback'
        and proposal.get('_source') == 'subscription_usage_fallback')
    return bool((run.status in {'queued', 'running'} or
        quota_preparation or (run.status == 'cancelled' and run.error in {'human_takeover', 'staff_continue', 'staff_pause', 'human_only_hold', 'newer_inbound'}))
        and not run.quote and not any(not key.startswith('_') for key in proposal)
        and (not proposal.get('_source') or quota_preparation)
        and not any(proposal.get(key) for key in ('_payment_id', '_payment_confirmation', '_followup_id'))
        and all(row.status == 'cancelled' and not row.provider_id for row in outputs)
        # The one outage alert (customer_pilot_recovery.capacity_alert) may sit on this run; it is not about the turn.
        and not await db.scalar(select(Task.id).where(Task.run_id == run.id,
            Task.title != 'Mira is out of capacity: replies are queued').limit(1))
        and not await db.scalar(select(DesignJob.id).where(DesignJob.run_id == run.id).limit(1)))


async def _legacy_state(db, conv, session, cfg, at):
    """Migrate only on a fresh inbound, using affirmative manual ownership evidence."""
    from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
    from app.models.qualification import QualificationSession, QualificationEvent
    current = state(session)
    if current.get('mode'):
        return
    if session.status == 'stopped' or session.last_error:
        await block(db, conv, session, cfg, reason='customer_stop' if session.status == 'stopped' else session.last_error, now_at=at)
        return
    if session.owner in {'pilot', 'legacy'} and session.status == 'active':
        _schedule(session, {'mode': 'auto', 'version': 0, 'reason': 'automatic'})
        return
    if await _uncertain(db, session):
        await block(db, conv, session, cfg, reason='provider_outcome_review', now_at=at)
        return
    explicit = await db.scalar(select(Entry).where(Entry.session_id == session.id,
        Entry.kind.in_(['pause', 'hold', 'continue'])).order_by(Entry.created_at.desc()).limit(1))
    requested = await db.scalar(select(Run).where(Run.session_id == session.id,
        Run.status == 'sent', Run.proposal['request_human'].astext == 'true')
        .order_by(Run.created_at.desc()).limit(1))
    if requested and explicit and explicit.kind == 'continue' and explicit.created_at > requested.created_at:
        requested = None
    if (explicit and explicit.kind in {'pause', 'hold'}) or requested:
        await hold(db, conv, session, cfg, reason='legacy_explicit_human_hold', now_at=at)
        return
    legacy = await db.scalar(select(QualificationSession).where(QualificationSession.conversation_id == conv.id))
    latest_event = await db.scalar(select(QualificationEvent).where(
        QualificationEvent.session_id == legacy.id, QualificationEvent.kind == 'human_takeover')
        .order_by(QualificationEvent.created_at.desc()).limit(1)) if legacy else None
    allowed = {'agent_reply', 'agent_assignment', 'agent_assign', 'agent_transfer', 'agent_unassignment',
        'agent_unassign', 'agent_reopened', 'agent_resolved', 'human_ownership',
        'agent_assigned', 'agent_transferred', 'agent_unassigned', 'agent_status'}
    legacy_reason = (legacy.state or {}).get('handoff_reason') if legacy else None
    if legacy and (legacy.status == 'stopped' or legacy_reason not in allowed
        and ((legacy.state or {}).get('suppression') or (legacy.state or {}).get('owner') == 'human')):
        await block(db, conv, session, cfg, reason='legacy_ownership_review', now_at=at)
        return
    # A genuine manual message excludes approved Mira drafts with an agent_id.
    manual = await db.scalar(select(Message).where(Message.conversation_id == conv.id,
        Message.sender_type == SenderType.AGENT, Message.agent_id.is_not(None),
        Message.whatsapp_message_id.is_not(None), Message.failed_at.is_(None),
        ~select(Entry.id).where(Entry.sent_message_id == Message.id).exists())
        .order_by(Message.created_at.desc()).limit(1))
    evidence_at = max([item for item in (
        manual.created_at if manual else None,
        latest_event.created_at if latest_event and latest_event.action in allowed else None,
        conv.assigned_at if conv.assigned_to_id else None) if item], default=None)
    if not evidence_at:
        reviewed = await db.scalar(select(Entry.id).join(Message, Message.id == Entry.sent_message_id)
            .where(Entry.session_id == session.id, Entry.status.in_(['sent', 'completed']),
                Message.agent_id.is_not(None), Message.whatsapp_message_id.is_not(None),
                Message.failed_at.is_(None)).limit(1))
        if reviewed and not legacy and not explicit:
            # Older admission conflated reviewed Mira replies with manual work.
            # Positive private-entry provenance lets those chats recover while
            # unidentified historical pauses still need a visible review.
            current.update(skip_onboarding=True, resumed_at=at.isoformat())
            _transition(db, conv, session, current, 'auto', 'reviewed_reply_kept_mira', at)
            session.owner, session.status, conv.ai_handled = 'pilot', 'active', True
            return
        await block(db, conv, session, cfg, reason='legacy_ownership_review', now_at=at)
        return
    _renew(current, evidence_at)
    current['skip_onboarding'] = True
    _transition(db, conv, session, current, 'temporary', 'legacy_manual_control', at)


async def observe_inbound(db, conv, session, cfg, message, *, received, delayed=False, now_at=None):
    if not enabled(cfg) or delayed or message.sender_type != SenderType.CUSTOMER:
        return False
    at = now_at or utcnow()
    if received < at - timedelta(hours=23) or received > at + timedelta(minutes=5):
        return False
    await _legacy_state(db, conv, session, cfg, at)
    current = state(session)
    if (current.get('mode') == 'human_only' and current.get('reason') == 'agent_resolved'
        and conv.status != ConversationStatus.CLOSED
        and received >= (moment(current.get('changed_at')) or received)):
        from app.services import customer_pilot as pilot
        if not pilot.runtime_blocked(cfg):
            return await resume(db, conv, session, cfg, reason='customer_reopened', now_at=at)
    if mode(session) not in {'temporary', 'human_only'} or session.status == 'stopped':
        return False
    # Duplicate webhooks cannot restart, advance or reschedule the obligation.
    if current.get('pending_message_id') == str(message.id):
        return False
    current.setdefault('waiting_since', received.isoformat())
    current['pending_message_id'] = str(message.id)
    if (current.get('manual_send') or {}).get('status') == 'sending':
        current.setdefault('pending_after_send_at', received.isoformat())
    if current.get('mode') == 'human_only':
        _schedule(session, current)
        return False
    last_work = moment(current.get('human_activity_at')) or received
    current['rescue_due_at'] = (max(moment(current['waiting_since']), last_work) + timedelta(seconds=RESCUE_SECONDS)).isoformat()
    _schedule(session, current)
    if session.handback_due_at and session.handback_due_at <= at:
        return await _return_if_due(db, conv, session, cfg, at, recover_pending=False)
    return False


async def _queue_pending(db, conv, session, current, at):
    identifier = current.get('pending_message_id')
    if not identifier:
        return 'quiet'
    message = await db.get(Message, UUID(identifier))
    if not message or message.conversation_id != conv.id or message.sender_type != SenderType.CUSTOMER:
        return 'invalid_pending_message'
    if (message.provider_sent_at or message.created_at) < at - timedelta(hours=23) or await _handled(db, session, message):
        return 'quiet'
    run = await db.scalar(select(Run).where(Run.message_id == message.id).with_for_update())
    if run:
        if run.status in {'sent', 'completed', 'no_reply'}:
            return 'quiet'
        safe = await _replayable_pending(db, run)
        recovery = dict(run.proposal or {})
        explicit_retry = False
        from app.services.customer_pilot_recovery import clean_failed_reply, resolve_reply_incidents
        if await clean_failed_reply(db, run):
            safe = True
            explicit_retry = True
            await resolve_reply_incidents(db, session, 'Staff continued Mira; unsent reply preparation retried with fresh context.')
        if not safe:
            return 'pending_effect_review'
        if not explicit_retry and await _stale_failure(db, run):
            explicit_retry = True  # Counts as the one retry; a second stale failure goes to a person.
            for task in await db.scalars(select(Task).where(Task.run_id == run.id, Task.status.in_(['open', 'in_progress']))):
                task.status, task.resolution_note = 'resolved', 'Mira replayed the turn after the block ended.'
                task.closed_at, task.closed_by = utcnow(), 'recovery'
        await db.execute(delete(Outbound).where(Outbound.run_id == run.id, Outbound.status == 'cancelled'))
        run.status, run.error, run.quote = 'queued', None, None
        run.lease_token, run.leased_until = None, None
        run.revision = session.revision
        run.proposal = {'_handback': True}
        if explicit_retry:
            run.proposal['_operator_retry_count'] = int(recovery.get('_operator_retry_count', 0) or 0) + 1
            if recovery.get('_recovery'):
                run.proposal['_recovery'] = recovery['_recovery']
    else:
        db.add(Run(id=uuid4(), session_id=session.id, message_id=message.id,
            revision=session.revision, status='queued', proposal={'_handback': True}))
    return 'queued'


async def resume(db, conv, session, cfg, *, actor_id=None, reason='staff_continue', recover_pending=False, now_at=None):
    from app.services import customer_pilot as pilot
    at, current = now_at or utcnow(), state(session)
    if session.status == 'stopped':
        return False
    from app.models.qualification import QualificationSession, QualificationOutbox
    legacy = await db.scalar(select(QualificationSession).where(QualificationSession.conversation_id == conv.id).with_for_update())
    if legacy and (legacy.status == 'stopped' or (legacy.state or {}).get('stage') == 'stopped' or
        await db.scalar(select(QualificationOutbox.id).where(QualificationOutbox.session_id == legacy.id,
            QualificationOutbox.status.in_(['attempting', 'unknown'])).limit(1))):
        return False
    reservation = current.get('manual_send') or {}
    if reservation.get('status') in {'sending', 'unknown'} or await _uncertain(db, session):
        return False
    await pilot.cancel_pending(db, session, 'staff_continue')
    if recover_pending:
        # Blocked chats can receive new inbound messages without refreshing the
        # old handback pointer. Match the decision's latest-customer candidate.
        current.pop('pending_message_id', None)
        await _seed_pending(db, conv, session, current)
    outcome = await _queue_pending(db, conv, session, current, at) if recover_pending else 'quiet'
    if outcome not in {'quiet', 'queued'}:
        await block(db, conv, session, cfg, reason=outcome, now_at=at)
        return False
    if outcome == 'quiet':
        from app.services.customer_pilot_recovery import resolve_reply_incidents
        await resolve_reply_incidents(db, session, 'Staff continued Mira; the question was already handled or its reply window ended. No old reply replayed.')
    current.update(human_until=None, rescue_due_at=None, activity_until=None,
        hold_until=None, block_until=None, resumed_at=at.isoformat(), skip_onboarding=True,
        last_pending_outcome=outcome)
    if outcome == 'quiet':
        current.pop('waiting_since', None)
        current.pop('pending_message_id', None)
    _transition(db, conv, session, current, 'auto', reason, at, actor_id=actor_id,
        message_id=current.get('pending_message_id'), details={'pending_outcome': outcome})
    session.owner, session.status, session.last_error = 'pilot', 'active', None
    conv.ai_handled = True
    if conv.status != ConversationStatus.CLOSED:
        conv.status = ConversationStatus.AI_HANDLING
    from app.services.customer_pilot_fallback import retire_legacy
    from app.models.qualification import QualificationSession
    await retire_legacy(db, conv, 'agent_restored')
    legacy = await db.scalar(select(QualificationSession).where(QualificationSession.conversation_id == conv.id))
    if legacy:
        legacy.state = {**legacy.state, '_agent_takeover': False}
    from app.services.customer_pilot_owed import STAFF_HOLD_TITLE, close_items
    await close_items(db, session, STAFF_HOLD_TITLE, 'hold_released')
    return True


async def _return_if_due(db, conv, session, cfg, at, *, recover_pending):
    from app.services import customer_pilot as pilot
    current = state(session)
    now_mode = mode(session)
    if now_mode not in {'temporary', 'human_only', 'blocked'} or session.status == 'stopped':
        session.handback_due_at = None
        return False
    if not session.handback_due_at or session.handback_due_at > at:
        return False
    if now_mode == 'blocked' and (current.get('mode') != 'blocked' or current.get('reason') not in SAFE_BLOCK
        or not moment(current.get('block_until'))):
        session.handback_due_at = None  # Only the listed operational blocks end by themselves.
        return False
    if conv.status == ConversationStatus.CLOSED:
        session.handback_due_at = None
        return False
    manual = current.get('manual_send') or {}
    if manual.get('status') == 'sending':
        if moment(manual.get('expires_at')) and moment(manual['expires_at']) <= at:
            manual['status'] = 'unknown'
            current['manual_send'] = manual
            session.handback_state = current
            await block(db, conv, session, cfg, reason='manual_send_interrupted', now_at=at)
        return False
    if now_mode == 'human_only' and not moment(current.get('hold_until')):
        session.handback_due_at = None
        return False
    if now_mode == 'human_only' and await stays_with_person(db, conv, session, current.get('reason')):
        session.handback_due_at = None  # A payment dispute, damage, urgent delivery or any order is a person's job.
        return False
    if now_mode == 'human_only' and conv.assigned_to_id:
        # A named teammate has this chat. Look again later; Mira returns once they let go.
        current['hold_until'] = (at + timedelta(seconds=HUMAN_SECONDS)).isoformat()
        _schedule(session, current)
        return False
    active = moment(current.get('human_activity_at'))
    if now_mode in {'human_only', 'blocked'} and active and at - active < timedelta(seconds=HUMAN_SECONDS):
        # A teammate worked this chat a moment ago. Look again once they have been quiet.
        current['hold_until' if now_mode == 'human_only' else 'block_until'] = (
            active + timedelta(seconds=HUMAN_SECONDS)).isoformat()
        _schedule(session, current)
        return False
    dispatch_state = await _dispatch_state(db, session, at)
    if dispatch_state == 'busy':
        session.handback_due_at = at + timedelta(seconds=30)
        return False
    if dispatch_state == 'unknown':
        await block(db, conv, session, cfg, reason='provider_outcome_review', now_at=at)
        return False
    if pilot.runtime_blocked(cfg):
        session.handback_due_at = at + timedelta(seconds=60)
        return False
    if now_mode == 'blocked' and current.get('reason') in NEEDS_READY:
        from app.services.customer_pilot_fallback import fresh_ready
        if not fresh_ready(cfg):
            session.handback_due_at = at + timedelta(seconds=60)
            return False
    reason_before = current.get('reason')
    resumed = await resume(db, conv, session, cfg, reason='unanswered_customer_rescue'
        if moment(current.get('rescue_due_at')) and moment(current['rescue_due_at']) <= at
        else 'returning_after_team' if now_mode == 'human_only'
        else 'block_expired' if now_mode == 'blocked' else 'human_inactivity_expired',
        recover_pending=recover_pending, now_at=at)
    if not resumed and now_mode == 'blocked':
        again = state(session)
        if again.get('mode') == 'blocked' and again.get('reason') == reason_before:
            # Resume refused (opt-out, uncertainty). Look again later instead of every sweep.
            again['block_until'] = (at + timedelta(seconds=BLOCK_SECONDS)).isoformat()
            _schedule(session, again)
    return resumed


async def sweep(db, cfg, *, limit=20, now_at=None):
    from app.services import customer_pilot as pilot
    if not enabled(cfg) or cfg.get('enabled') is not True:
        return 0
    try:
        channel_id, brand_id = UUID(cfg['channel_id']), UUID(cfg['brand_id'])
    except (KeyError, TypeError, ValueError):
        return 0
    at = now_at or utcnow()
    # Candidate reads do not lock Session first; all writers use the same lock
    # order. SKIP LOCKED avoids waiting on active inbox/provider transactions.
    candidates = list(await db.execute(select(Session.conversation_id, Session.id)
        .join(Conversation, Conversation.id == Session.conversation_id)
        .where(Session.handback_due_at.is_not(None), Session.handback_due_at <= at)
        .where(Conversation.channel_id == channel_id, Conversation.brand_id == brand_id)
        .order_by(Session.handback_due_at).limit(max(1, min(limit, 100)))))
    returned = 0
    for cid, sid in candidates:
        conv = await db.scalar(select(Conversation).where(Conversation.id == cid)
            .with_for_update(skip_locked=True).execution_options(populate_existing=True))
        if not conv:
            continue
        session = await db.scalar(select(Session).where(Session.id == sid)
            .with_for_update(skip_locked=True).execution_options(populate_existing=True))
        if not session:
            continue
        if not await pilot.scoped(db, cfg, conv):
            session.handback_due_at = None  # Re-enrollment requires fresh eligible input.
            continue
        if await _return_if_due(db, conv, session, cfg, at, recover_pending=True):
            returned += 1
    await db.flush()
    return returned
