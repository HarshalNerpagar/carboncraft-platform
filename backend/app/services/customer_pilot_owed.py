"""Owed items: what the team owes a customer has a row, an owner, a clock and a way to close.

A task is an owed item once it has an owner (see ``customer_pilot_tasks.record_task``). This
module keeps the promises honest: a reply that says the team will act must have an open
item, a silent turn never closes a debt, items close only on evidence, one digest tells
the team what is still open, and ``stuck_snapshot`` counts every way a customer can be
left with nobody responsible. Nothing here sends to a customer or touches ownership.
"""
import re
from datetime import datetime, timedelta, timezone
from uuid import UUID

import structlog
from sqlalchemy import func, select, text

from app.core.database import async_session_maker
from app.models import Channel, Conversation, Message, SenderType
from app.models.conversation import ConversationStatus
from app.models.customer_pilot import PilotOutbound as Outbound, PilotRun as Run, PilotSession as Session, PilotTask as Task
from app.models.order import Order
from app.models.payment import Payment, PaymentType, TransactionStatus
from app.services import customer_pilot as pilot
from app.services.customer_pilot_tasks import IST, OPEN, add_team_time, blocking_tasks, owner_for, record_task, team_hours

log = structlog.get_logger(__name__)

TEMPLATE = 'owed_digest_v1'
LOCK_KEY = 7_310_202_611_03
DIGEST_GAP = timedelta(hours=2)
SILENT_DUE = timedelta(minutes=10)
DEFERRAL_WINDOW = timedelta(hours=72)
RECENT = timedelta(hours=23)
QUIET = timedelta(minutes=5)
DEFERRAL_TITLE = 'Mira told the customer the team will follow up'
STAFF_HOLD_TITLE = 'Chat on staff hold'
KIND_LABEL = {'callback': 'call requests', 'payment_review': 'payment checks', 'order_ready': 'paid orders',
    'urgent_delivery': 'urgent deliveries', 'damage_loss': 'damage reports', 'design_review': 'design checks',
    'other': 'questions'}
# Tasks that are not work for the team: test-mode drafts and audit records.
NOT_OWED = ('order_simulation', 'lead_review')

# A reply that promises team action: "our team will check", "I'll pass this to the team",
# "team aapko call karegi". Deliberately narrow: "our team can help" is an offer, not a promise.
DEFERRAL_RE = re.compile(
    r"\b(?:our|the|my)\s+team\b[^.!?\n]{0,60}?(?:\bwill\b|\bshall\b|\bwould\b|'ll\b|\bis going to\b)[^.!?\n]{0,40}?"
    r"\b(?:check|review|verify|confirm|call|contact|reach|get back|revert|respond|reply|update|arrange|look|follow|handle|assist|connect|help|share)"
    r"|\b(?:i(?:'ll| will|'m going to| am going to)|let me)\s+(?:check|confirm|verify|ask|pass|forward|share|take|raise|escalate|get)\b[^.!?\n]{0,60}"
    r"\b(?:team|colleague|senior|manager|staff|them)\b"
    r"|\b(?:pass|forward|escalate|route|hand)\w*\b[^.!?\n]{0,40}\b(?:to|with)\s+(?:our|the|my)\s+team\b"
    r"|\b(?:team|humari|hamari)\b[^.!?\n]{0,50}\b(?:karegi|karenge|karega|batayegi|batayenge|batayega|dekhegi|dekhenge|"
    r"check karke|confirm karke|call karegi|call karenge|contact karegi|contact karenge|sampark karegi|sampark karenge)\b",
    re.I)


def is_deferral(value):
    return bool(value and DEFERRAL_RE.search(value))


def now():
    return datetime.now(timezone.utc)


# ---------------------------------------------------------------- Spec A item 6, Spec B

async def last_seller_text(db, conversation_id, since):
    message = await db.scalar(select(Message).where(Message.conversation_id == conversation_id,
        Message.sender_type.in_([SenderType.AI, SenderType.AGENT]), Message.whatsapp_message_id.is_not(None),
        Message.failed_at.is_(None), Message.created_at >= since).order_by(Message.created_at.desc()).limit(1))
    return (message.content or '') if message else ''


async def has_open_item(db, session_id):
    return bool(await db.scalar(select(Task.id).where(Task.session_id == session_id, Task.status.in_(OPEN),
        Task.owner.is_not(None), Task.kind.not_in(NOT_OWED)).limit(1)))


async def enforce_deferral(db, conv, session, run):
    """A sent reply that promises team action must have an open item. Returns True when it made one."""
    proposal = run.proposal or {}
    if proposal.get('_followup_id') or proposal.get('_source') == 'recovery_notice':
        return False
    if not is_deferral(proposal.get('rendered_reply') or proposal.get('reply')) or await has_open_item(db, session.id):
        return False
    await record_task(db, session, run, kind='other', title=DEFERRAL_TITLE,
        summary='Mira told the customer the team will follow up and no task was open. Read the chat and reply.')
    conv.needs_attention = True
    run.proposal = {**proposal, '_deferral_item': True}
    log.info('owed_deferral_item_created', run_id=str(run.id))
    return True


async def silent_owed(db, conv, session, run):
    """Silence keeps its rules but never closes a debt: flag it and pull the clock forward.

    Owed means an open decision task, or the last thing we said was a team deferral.
    """
    at = now()
    tasks = await blocking_tasks(db, session.id)
    deferred = is_deferral(await last_seller_text(db, conv.id, at - DEFERRAL_WINDOW))
    if not tasks and not deferred:
        return False
    if not tasks:
        tasks = [await record_task(db, session, run, kind='other', title=DEFERRAL_TITLE,
            summary='The last message to the customer promised a team follow-up and no task was open. Read the chat and reply.')]
        log.info('owed_silent_item_created', run_id=str(run.id))
    due = add_team_time(at, SILENT_DUE, team_hours(await pilot.config(db)))
    for task in tasks:
        task.owner = task.owner or owner_for(task.kind)
        if task.due_at is None or due < task.due_at:
            task.due_at = due
    conv.needs_attention = True
    return True


# ---------------------------------------------------------------- close on evidence

EVIDENCE = (  # (closed_by, kinds it can close), first match wins
    ('payment_verified', {'payment_review', 'other', 'callback'}),
    ('order_created', {'other', 'callback'}),
    ('qr_sent', {'other', 'callback'}),
    ('human_message', {'other', 'callback', 'urgent_delivery', 'damage_loss'}))


async def evidence_times(db, session):
    """When each kind of closing evidence last happened in this chat. Mira's own replies are not evidence."""
    cid = session.conversation_id
    times = {
        'human_message': await db.scalar(select(func.max(Message.created_at)).where(Message.conversation_id == cid,
            Message.sender_type == SenderType.AGENT, Message.agent_id.is_not(None),
            Message.whatsapp_message_id.is_not(None), Message.failed_at.is_(None))),
        'order_created': await db.scalar(select(func.max(Order.created_at)).where(Order.conversation_id == cid)),
        'qr_sent': await db.scalar(select(func.max(Outbound.created_at)).join(Run, Run.id == Outbound.run_id)
            .where(Run.session_id == session.id, Outbound.status == 'sent', Outbound.payload.has_key('_direct_qr'))),
        'payment_verified': await db.scalar(select(func.max(Payment.verified_at)).join(Order, Order.id == Payment.order_id)
            .where(Order.conversation_id == cid, Payment.status == TransactionStatus.SUCCESS,
                Payment.payment_type != PaymentType.REFUND, Payment.verified_at.is_not(None)))}
    return {key: value for key, value in times.items() if value}


async def close_on_evidence(db, at=None, limit=200):
    """Close owed items that have since been answered, ordered, paid or sent a QR. Keeps every row."""
    at = at or now()
    tasks = list(await db.scalars(select(Task).where(Task.owner.is_not(None), Task.status.in_(OPEN),
        Task.kind.not_in(NOT_OWED)).order_by(Task.created_at).limit(limit).with_for_update(skip_locked=True)))
    evidence, closed = {}, 0
    for task in tasks:
        if task.session_id not in evidence:
            session = await db.get(Session, task.session_id)
            evidence[task.session_id] = await evidence_times(db, session) if session else {}
        for by, kinds in EVIDENCE:
            when = evidence[task.session_id].get(by)
            if when and when > task.created_at and task.kind in kinds:
                task.status, task.closed_at, task.closed_by = 'resolved', at, by
                task.resolution_note = task.resolution_note or f'Closed automatically: {by.replace("_", " ")}.'
                closed += 1
                break
    return closed


def reopen_task(task):
    """A human message is weak evidence, so a closed item can always be reopened."""
    task.status, task.closed_at, task.closed_by, task.notified_at, task.escalated_at = 'open', None, None, None, None
    task.resolution_note = None


async def close_items(db, session, title, by):
    """Close this chat's open items with a given title, e.g. when a staff hold is released."""
    at, closed = now(), 0
    for task in await db.scalars(select(Task).where(Task.session_id == session.id, Task.title == title,
        Task.status.in_(OPEN))):
        task.status, task.closed_at, task.closed_by = 'resolved', at, by
        closed += 1
    return closed


async def note_hold(db, session, *, kind, title, summary, due_in=None):
    """An owed item for a hold that has a person to alert. Needs a run to hang on.

    It hangs on an answered run, never on a pending customer turn: a task on a run makes that run
    unreplayable, and a held chat must still be able to hand its unanswered turn back to Mira.
    """
    run = await db.scalar(select(Run).where(Run.session_id == session.id, Run.status.in_(['sent', 'no_reply']))
        .order_by(Run.created_at.desc()).limit(1))
    if run is None:
        log.info('owed_hold_item_skipped', session_id=str(session.id), reason='no_answered_run')
        return None
    task = await record_task(db, session, run, kind=kind, title=title, summary=summary)
    if due_in is not None:
        task.due_at = add_team_time(now(), due_in, team_hours(await pilot.config(db)))
    return task


# ---------------------------------------------------------------- the digest

def conf(cfg):
    """The digest mode. Unset or unrecognised is 'close': items still close on evidence, nothing is sent or logged.
    Only an explicit mode 'off' stops the tick altogether; 'shadow' also logs the digest, 'live' sends it."""
    c = (cfg or {}).get('owed_alerts')
    c = c if isinstance(c, dict) else {}
    return (c['mode'] if c.get('mode') in ('off', 'shadow', 'live') else 'close'), c


def in_hours(c, t):
    hours = team_hours({'owed_alerts': c})
    return hours[0] <= t.astimezone(IST).hour < hours[1]

_backoff_until = None
_shadow_logged_at = None


async def owed_items(db):
    return list(await db.execute(select(Task, Session.conversation_id).join(Session, Session.id == Task.session_id)
        .join(Conversation, Conversation.id == Session.conversation_id)
        .where(Task.owner.is_not(None), Task.status.in_(OPEN), Task.kind.not_in(NOT_OWED),
            Session.status != 'stopped', Conversation.status != ConversationStatus.CLOSED)
        .order_by(Task.created_at)))


async def digest(db, t):
    """Counts and references only, never customer text. None when nothing is owed."""
    rows = await owed_items(db)
    if not rows:
        return None
    counts = {}
    for task, _ in rows:
        label = KIND_LABEL.get(task.kind, 'other items')
        counts[label] = counts.get(label, 0) + 1
    overdue = [task for task, _ in rows if task.due_at and task.due_at <= t]
    oldest = []
    for task, conversation_id in rows[:3]:
        number = await db.scalar(select(Order.order_number).where(Order.conversation_id == conversation_id,
            Order.order_number.is_not(None)).order_by(Order.created_at.desc()).limit(1))
        hours = max(0, int((t - task.created_at).total_seconds() // 3600))
        oldest.append(f"{number or 'ref ' + str(conversation_id)[:6]} ({hours}h)")
    summary = ', '.join(f'{n} {label}' for label, n in sorted(counts.items(), key=lambda item: -item[1]))
    return {'summary': summary, 'overdue': len(overdue), 'oldest': ', '.join(oldest),
        'tasks': [task for task, _ in rows], 'overdue_tasks': overdue, 'total': len(rows)}


async def send(db, cfg, c, report):
    from app.integrations.whatsapp_client import whatsapp_client_for
    from app.services.payment_approval import _digits, flat
    to = '+' + _digits(c.get('phone'))
    client = whatsapp_client_for(await db.get(Channel, UUID(cfg['channel_id'])))
    values = [report['summary'], str(report['overdue']), report['oldest']]
    result = await client.send_template_message(to, TEMPLATE, 'en', [
        {'type': 'body', 'parameters': [{'type': 'text', 'text': flat(v)} for v in values]}])
    return (((result or {}).get('messages') or [{}])[0]).get('id')


async def tick(db):
    """Close on evidence, then (shadow or live) report at most one digest per two hours. Never raises."""
    try:
        return await _tick(db)
    except Exception as exc:
        try:
            await db.rollback()
        except Exception:
            pass
        log.error('owed_tick_failed', error_type=type(exc).__name__)
        return {'error': type(exc).__name__}


async def _tick(db):
    global _backoff_until, _shadow_logged_at
    cfg = await pilot.config(db)
    mode, c = conf(cfg)
    if mode == 'off':
        return {'mode': 'off'}
    t = now()
    # Held until commit: ticks from the cron never overlap across workers.
    if not await db.scalar(text('SELECT pg_try_advisory_xact_lock(:k)'), {'k': LOCK_KEY}):
        await db.rollback()
        return {'busy': True}
    closed = await close_on_evidence(db, t)
    out = {'closed': closed, 'sent': False}
    if mode == 'close':
        await db.commit()
        return out
    if not in_hours(c, t):
        await db.commit()
        return {**out, 'outside_hours': True}
    last = await db.scalar(select(func.max(Task.notified_at)))
    report = await digest(db, t)
    if report is None or (last and t - last < DIGEST_GAP):
        await db.commit()
        return out
    if mode == 'shadow':
        if not _shadow_logged_at or t - _shadow_logged_at >= DIGEST_GAP:
            _shadow_logged_at = t
            log.info('owed_digest_shadow', total=report['total'], overdue=report['overdue'], summary=report['summary'])
        await db.commit()
        return {**out, 'shadow': report['total']}
    if _backoff_until and t < _backoff_until:
        await db.commit()
        return {**out, 'backoff': True}
    try:
        provider_id = await send(db, cfg, c, report)
    except Exception as exc:
        _backoff_until = t + timedelta(minutes=10)
        log.warning('owed_digest_send_failed', error_type=type(exc).__name__)
        await db.commit()
        return {**out, 'send_failed': True}
    for task in report['tasks']:
        task.notified_at = t
    for task in report['overdue_tasks']:
        task.escalated_at = task.escalated_at or t
    log.info('owed_digest_sent', total=report['total'], overdue=report['overdue'], provider_id=bool(provider_id))
    await db.commit()
    return {**out, 'sent': True, 'total': report['total']}


async def owed_tick_task(ctx):
    async with async_session_maker() as db:
        await tick(db)


# ---------------------------------------------------------------- the invariant watcher

def _intent(lead):
    return isinstance(lead, dict) and (lead.get('heat') == 'hot'
        or (lead.get('heat') == 'warm' and lead.get('intent') == 'buying'))


async def stuck_snapshot(db, cfg, now_at=None):
    """Counts of the ways a customer is left with nobody responsible. Read-only, no customer data.

    inv1: the latest customer message is over 5 minutes old and is not answered, deliberately
    unanswered, or covered by an open owed item. inv2: a chat that is not Mira's and has neither
    an end date nor an owed item with a due time. intent_unowned (invariant 12) is the number of
    those chats where the customer is a hot or buying lead. Looks at chats active in the last 23 h.
    """
    t = now_at or now()
    result = {'checked_at': t.isoformat(), 'inv1_unanswered': 0, 'inv2_no_end': 0, 'intent_unowned': 0,
        'deferral_items_24h': 0, 'recovery_notices_24h': 0}
    try:
        channel_id, brand_id = UUID(cfg['channel_id']), UUID(cfg['brand_id'])
    except (KeyError, TypeError, ValueError):
        return result
    day = t - timedelta(hours=24)
    scoped = (Conversation.channel_id == channel_id, Conversation.brand_id == brand_id)

    async def runs_where(*conditions):
        return await db.scalar(select(func.count()).select_from(Run).join(Session, Session.id == Run.session_id)
            .join(Conversation, Conversation.id == Session.conversation_id).where(Run.created_at >= day, *scoped, *conditions)) or 0
    result['deferral_items_24h'] = await runs_where(Run.proposal.has_key('_deferral_item'))
    result['recovery_notices_24h'] = await runs_where(Run.proposal['_source'].astext == 'recovery_notice')
    sessions = (await db.execute(select(Session.id, Session.conversation_id, Session.owner, Session.status,
        Session.handback_due_at, Session.lead).join(Conversation, Conversation.id == Session.conversation_id)
        .where(Conversation.channel_id == channel_id, Conversation.brand_id == brand_id,
            Conversation.status != ConversationStatus.CLOSED, Session.status != 'stopped',
            Session.last_inbound_at >= t - RECENT))).all()
    if not sessions:
        return result
    sids, cids = [s.id for s in sessions], [s.conversation_id for s in sessions]
    latest = {row.conversation_id: row for row in (await db.execute(select(Message.conversation_id, Message.id, Message.created_at)
        .where(Message.conversation_id.in_(cids), Message.sender_type == SenderType.CUSTOMER, Message.created_at >= t - RECENT)
        .distinct(Message.conversation_id).order_by(Message.conversation_id, Message.created_at.desc())))}
    replied = dict((await db.execute(select(Message.conversation_id, func.max(Message.created_at))
        .where(Message.conversation_id.in_(cids), Message.sender_type.in_([SenderType.AI, SenderType.AGENT]),
            Message.whatsapp_message_id.is_not(None), Message.failed_at.is_(None))
        .group_by(Message.conversation_id))).all())
    silent = set(await db.scalars(select(Run.message_id).where(Run.session_id.in_(sids), Run.status == 'no_reply')))
    owed = {}
    for sid, due in (await db.execute(select(Task.session_id, Task.due_at).where(Task.session_id.in_(sids),
        Task.status.in_(OPEN), Task.owner.is_not(None), Task.kind.not_in(NOT_OWED)))).all():
        owed[sid] = owed.get(sid, False) or due is not None
    stuck_intent = 0
    for s in sessions:
        message = latest.get(s.conversation_id)
        answered = bool(message and (replied.get(s.conversation_id) or message.created_at) > message.created_at)
        inv1 = bool(message and message.created_at <= t - QUIET and not answered
            and message.id not in silent and s.id not in owed)
        inv2 = bool((s.owner != 'pilot' or s.status != 'active') and s.owner != 'legacy'
            and s.handback_due_at is None and not owed.get(s.id))
        result['inv1_unanswered'] += inv1
        result['inv2_no_end'] += inv2
        stuck_intent += bool((inv1 or inv2) and _intent(s.lead))
    result['intent_unowned'] = stuck_intent
    return result


async def stuck_snapshot_task(ctx):
    async with async_session_maker() as db:
        snapshot = await stuck_snapshot(db, await pilot.config(db))
    (log.warning if snapshot['intent_unowned'] else log.info)('stuck_snapshot', **snapshot)
