"""Bounded reviewed lessons and periodic evidence reviews, never self-training.

No customer send/model API is imported here. Reports contain record identities
and counts only; their contents never become runtime instructions automatically.
"""
from __future__ import annotations

import hashlib
import json
import logging
import re
from collections import Counter
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

from sqlalchemy import String, case, cast, func, literal, select, union_all

VERSION = 'learning-v1-20261003'
MAX_LESSONS = 3
MAX_CONTEXT_CHARS = 1600
MAX_SESSIONS = 1000
MAX_RECORDS = 10000
REPORT_HISTORY = 6
logger = logging.getLogger(__name__)


def utc(value):
    if isinstance(value, str):
        value = datetime.fromisoformat(value.replace('Z', '+00:00'))
    return value.replace(tzinfo=timezone.utc) if value.tzinfo is None else value.astimezone(timezone.utc)


@lru_cache(maxsize=1)
def lessons():
    data = json.loads(Path(__file__).with_name('customer_pilot_learning.json').read_text())
    rows = data['lessons']
    if data['version'] != VERSION or len({r['id'] for r in rows}) != len(rows):
        raise ValueError('Invalid reviewed learning registry')
    for row in rows:
        if row['status'] != 'approved' or not row['source'] or len(row['lesson']) > 470:
            raise ValueError('Learning registry requires concise approved provenance')
    return rows


def prepare_context(data, owner=False):
    """Select guidance only, never determine intent, permissions or effects.

    Existing fixed business facts and the full current conversation stay intact.
    Replaces the all-turn heuristic list with at most three reviewed lessons.
    """
    if owner:
        # The owner brain carries every lesson in its developer message, so nothing is picked by keyword or sent twice.
        business = dict(data.get('business_memory') or {})
        business.pop('customer_understanding', None)
        return {**data, 'business_memory': business, 'reviewed_sales_lessons': {'version': VERSION, 'lessons': []}}
    customer_turns = [r for r in data.get('conversation', []) if r.get('speaker') == 'customer'][-4:]
    text = ' '.join(str(r.get('text', '')) for r in customer_turns).lower()[:6000]
    signals = set()
    if (data.get('order_support') or {}).get('orders'):
        signals.add('existing_order')
    if (data.get('checkout_context') or {}).get('quote'):
        signals.add('checkout')
    if data.get('active_chat_guidance') or data.get('staff_tasks'):
        signals.add('staff_context')
    ranked = []
    for position, row in enumerate(lessons()):
        score = sum(3 for value in row.get('signals', []) if value in signals)
        score += sum(1 for term in row.get('terms', []) if re.search(r'(?<!\w)' + re.escape(term) + r'(?!\w)', text))
        if score:
            ranked.append((-score, position, row))
    selected = []
    for _, _, row in sorted(ranked):
        item = {'id': row['id'], 'lesson': row['lesson']}
        trial = {'version': VERSION, 'lessons': selected + [item]}
        if len(json.dumps(trial, ensure_ascii=False, separators=(',', ':'))) <= MAX_CONTEXT_CHARS:
            selected.append(item)
        if len(selected) == MAX_LESSONS:
            break
    business = dict(data.get('business_memory') or {})
    business.pop('customer_understanding', None)
    return {**data, 'business_memory': business,
            'reviewed_sales_lessons': {'version': VERSION, 'lessons': selected}}


def cadence_days(state):
    days = (state or {}).get('cadence_days')
    return days if type(days) is int and 1 <= days <= 30 else None


def next_due(started_at, completed_at, days=None):
    started_at, completed_at = utc(started_at), utc(completed_at)
    interval = days or (3 if completed_at + timedelta(days=3) <= started_at + timedelta(days=14) else 7)
    return completed_at + timedelta(days=interval)


def review_view(cfg):
    from app.services.customer_pilot_learning_analysis import public_view
    state = cfg.get('learning_review') or {}
    last = state.get('last_review')
    if last and last.get('scope') != {'brand_id': str(cfg.get('brand_id')), 'channel_id': str(cfg.get('channel_id'))}:
        last = None
    if last:
        last = {**last, 'analysis': public_view(last.get('analysis'))}
    history = [{'id': item['id'], 'window_start': item['window_start'], 'window_end': item['window_end'],
        'analysis': public_view(item.get('analysis'))} for item in (state.get('history') or [])[:REPORT_HISTORY - 1]
        if item.get('scope') == {'brand_id': str(cfg.get('brand_id')), 'channel_id': str(cfg.get('channel_id'))}]
    days = cadence_days(state)
    return {'enabled': state.get('enabled') is True, 'cadence': (f'Every {days} day{"s" if days > 1 else ""}' if days
                else 'Every 3 days for 2 weeks, then weekly'),
            'next_due_at': state.get('next_due_at'), 'started_at': state.get('started_at'),
            'runtime_version': VERSION, 'last_review': last, 'analysis_history': history,
            'automatic_publication': False, 'model_calls_per_collection': 0,
            'max_model_attempts_per_review': 2}


async def collect_review(db, cfg, start, end):
    """Bounded scoped metadata sample. Human continuation is not a failure label."""
    from app.models import Conversation, Customer, Message, SenderType, SystemSettings
    from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotTask as Task, PilotOutbound as Outbound
    from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
    from app.models.order import Order
    from app.models.payment import Payment, PaymentType, TransactionStatus

    qualification = await db.scalar(select(SystemSettings.qualification_flow_live).where(SystemSettings.id == 1))
    excluded = {re.sub(r'\D', '', str(p))[-10:] for p in
                [cfg.get('recipient', '')] + list((qualification or {}).get('excluded_phones') or [])}
    excluded.discard('')
    verified = [Payment.status == TransactionStatus.SUCCESS, Payment.verified_at >= start,
                Payment.verified_at < end, Payment.payment_type != PaymentType.REFUND,
                Payment.gateway_response['pilot']['receipt_probe'].astext.is_distinct_from('true')]

    activity = union_all(
        select(Run.session_id.label('sid'), Run.created_at.label('at'),
               case((Run.status.in_(['failed', 'error', 'unknown']), 3), else_=0).label('priority'),
               literal(True).label('chat_activity'))
               .where(Run.created_at >= start, Run.created_at < end),
        select(Entry.session_id.label('sid'), Entry.updated_at.label('at'),
               case((Entry.status.in_(['failed', 'unknown']), 3), (Entry.kind.in_(['guidance', 'task_outcome']), 2), else_=1).label('priority'),
               literal(True).label('chat_activity'))
               .where(Entry.updated_at >= start, Entry.updated_at < end),
        select(Task.session_id.label('sid'), Task.created_at.label('at'), literal(2).label('priority'),
               literal(True).label('chat_activity'))
               .where(Task.created_at >= start, Task.created_at < end),
        select(Session.id.label('sid'), Message.created_at.label('at'), literal(0).label('priority'),
               literal(True).label('chat_activity'))
               .join(Message, Message.conversation_id == Session.conversation_id)
               .where(Message.created_at >= start, Message.created_at < end),
        select(Session.id.label('sid'), Payment.verified_at.label('at'), literal(1).label('priority'),
               literal(False).label('chat_activity'))
               .join(Conversation, Conversation.id == Session.conversation_id)
               .join(Order, (Order.customer_id == Conversation.customer_id) & (Order.brand_id == Conversation.brand_id))
               .join(Payment, Payment.order_id == Order.id).where(*verified),
    ).subquery()
    rows = (await db.execute(select(Session.id, Session.conversation_id, Conversation.customer_id,
        func.max(activity.c.at).label('latest_activity'),
        func.max(case((activity.c.chat_activity, activity.c.at))).label('latest_chat_activity'))
        .join(activity, activity.c.sid == Session.id).join(Conversation, Conversation.id == Session.conversation_id)
        .join(Customer, Customer.id == Conversation.customer_id)
        .where(Conversation.brand_id == cfg['brand_id'], Conversation.channel_id == cfg['channel_id'],
               func.right(func.regexp_replace(Customer.phone, '[^0-9]', '', 'g'), 10).notin_(sorted(excluded)))
        .group_by(Session.id, Session.conversation_id, Conversation.customer_id)
        .order_by(func.max(activity.c.priority).desc(), func.max(activity.c.at).desc(), Session.id)
        .limit(MAX_SESSIONS + 1))).all()
    capped = len(rows) > MAX_SESSIONS
    rows = rows[:MAX_SESSIONS]
    ids = [r.id for r in rows]
    conversation_ids = {r.conversation_id: r.id for r in rows}
    session_conversations = {str(r.id): str(r.conversation_id) for r in rows}
    scoped_conversations = {r.conversation_id: r for r in rows}
    customer_sessions = {}
    # A shared customer's payment must not make every chat look equally recent.
    # Prefer actual scoped chat activity, then a stable session-ID tie-break.
    for row in sorted(rows, key=lambda r: (-(r.latest_chat_activity or r.latest_activity).timestamp(), str(r.id))):
        customer_sessions.setdefault(row.customer_id, row.id)
    # Metadata projections intentionally exclude content, summaries and result JSON.
    runs = (await db.execute(select(Run.id, Run.session_id, Run.status, Run.created_at)
        .where(Run.session_id.in_(ids), Run.created_at >= start, Run.created_at < end)
        .order_by(Run.created_at.desc(), Run.id).limit(MAX_RECORDS + 1))).all()
    entries = (await db.execute(select(Entry.id, Entry.session_id, Entry.kind, Entry.status, Entry.updated_at)
        .where(Entry.session_id.in_(ids), Entry.updated_at >= start, Entry.updated_at < end)
        .order_by(Entry.updated_at.desc(), Entry.id).limit(MAX_RECORDS + 1))).all()
    tasks = (await db.execute(select(Task.id, Task.session_id, Task.kind, Task.status)
        .where(Task.session_id.in_(ids), Task.created_at >= start, Task.created_at < end)
        .order_by(Task.created_at.desc(), Task.id).limit(MAX_RECORDS + 1))).all()
    humans = (await db.execute(select(Message.id, Message.conversation_id, Message.created_at)
        .join(Session, Session.conversation_id == Message.conversation_id)
        .where(Message.conversation_id.in_(conversation_ids), Message.agent_id.is_not(None),
               Message.sender_type == SenderType.AGENT, Message.created_at >= start, Message.created_at < end,
               ~select(Entry.id).where(Entry.sent_message_id == Message.id).exists(),
               ~select(Entry.id).where(Entry.session_id == Session.id,
                   Entry.result['notifications'].contains(func.jsonb_build_array(
                       func.jsonb_build_object('message_id', cast(Message.id, String))))).exists())
        .order_by(Message.created_at.desc(), Message.id).limit(MAX_RECORDS + 1))).all()
    # Select orders directly rather than joining conversations: website orders
    # may have no conversation link, and multiple chats must not multiply them.
    paid = (await db.execute(select(Order.id, Order.conversation_id, Order.customer_id).where(
        Order.customer_id.in_(customer_sessions), Order.brand_id == cfg['brand_id'],
        select(Payment.id).where(Payment.order_id == Order.id, *verified).exists())
        .order_by(Order.updated_at.desc(), Order.id).limit(MAX_RECORDS + 1))).all()
    limits = {name: len(values) > MAX_RECORDS for name, values in
              [('runs', runs), ('entries', entries), ('tasks', tasks), ('human_messages', humans), ('orders', paid)]}
    runs, entries, tasks, humans, paid = [values[:MAX_RECORDS] for values in [runs, entries, tasks, humans, paid]]
    # Actual sent-message timestamps, not inference-created timestamps, prevent
    # counting a human reply written before Mira's response as a takeover.
    sent_at = dict((await db.execute(select(Run.session_id, func.min(Message.created_at))
        .join(Outbound, Outbound.run_id == Run.id)
        .join(Message, Message.whatsapp_message_id == Outbound.provider_id)
        .join(Session, Session.id == Run.session_id)
        .where(Run.session_id.in_(ids), Outbound.status == 'sent',
               Message.conversation_id == Session.conversation_id,
               Message.created_at >= start, Message.created_at < end)
        .group_by(Run.session_id))).all())
    continuations = {}
    for message in humans:
        sid = conversation_ids[message.conversation_id]
        if sid in sent_at and message.created_at > sent_at[sid]:
            continuations.setdefault(sid, message.id)
    candidates = []

    def candidate(kind, label, evidence):
        if evidence:
            candidates.append({'kind': kind, 'label': label, 'count': len(evidence),
                               'evidence': [{**item, 'conversation_id': session_conversations[item['session_id']]}
                                            for item in evidence[:5]]})

    candidate('staff_feedback', 'Review private staff guidance and corrections',
              [{'session_id': str(e.session_id), 'entry_id': str(e.id)} for e in entries if e.kind in {'guidance', 'task_outcome'}])
    candidate('private_requests', 'Review staff requests and Mira’s proposed actions',
              [{'session_id': str(e.session_id), 'entry_id': str(e.id)} for e in entries if e.kind == 'draft'])
    candidate('human_continuation', 'Compare Mira replies with subsequent human support',
              [{'session_id': str(sid), 'message_id': str(mid)} for sid, mid in continuations.items()])
    candidate('runtime_failure', 'Separate delivery or execution failures from answer quality',
              [{'session_id': str(r.session_id), 'run_id': str(r.id)} for r in runs if r.status in {'failed', 'error', 'unknown'}] +
              [{'session_id': str(e.session_id), 'entry_id': str(e.id)} for e in entries if e.status in {'failed', 'unknown'}])
    candidate('open_tasks', 'Check unresolved team tasks and missing business knowledge',
              [{'session_id': str(t.session_id), 'task_id': str(t.id)} for t in tasks if t.status not in {'resolved', 'cancelled'}])
    candidate('successful_order', 'Review successful orders without assuming AI attribution',
              [{'session_id': str(scoped_conversations[o.conversation_id].id
                  if o.conversation_id in scoped_conversations and scoped_conversations[o.conversation_id].customer_id == o.customer_id
                  else customer_sessions[o.customer_id]), 'order_id': str(o.id)} for o in paid])
    identity = f"{cfg['brand_id']}:{cfg['channel_id']}:{start.isoformat()}:{end.isoformat()}"
    return {'id': hashlib.sha256(identity.encode()).hexdigest()[:20], 'status': 'review_pending',
            'window_start': start.isoformat(), 'window_end': end.isoformat(),
            'scope': {'brand_id': str(cfg['brand_id']), 'channel_id': str(cfg['channel_id'])},
            'counts': {'sessions_sampled': len(rows), 'mira_runs': len(runs), 'staff_entries': len(entries),
                       'human_continuations': len(continuations), 'successful_orders': len(paid),
                       'failed_runs': sum(r.status in {'failed', 'error', 'unknown'} for r in runs)},
            'run_statuses': dict(Counter(r.status for r in runs)),
            'entry_statuses': dict(Counter(e.status for e in entries)),
            'coverage': {'session_cap': MAX_SESSIONS, 'session_sample_capped': capped, 'record_caps': limits,
                         'sampling': 'Failed runs, staff feedback and team tasks first, then recent scoped activity; metadata only',
                         'founder_and_excluded_tests_omitted': True,
                         'human_attribution': 'Direct human-authored messages after a recorded Mira send; reviewed Mira sends excluded',
                         'order_basis': 'Unique orders for an exact scoped customer and the configured brand, with a successful verified non-refund payment in this window; includes unlinked website orders and excludes receipt probes'},
            'candidates': candidates,
            'review_note': 'Evidence is ready for review, not learned policy. Compare full scoped conversations before proposing a lesson. Human follow-up or a paid order alone does not prove answer quality or AI conversion. Order outcomes cover only the configured brand; a purchase on the other brand website is not counted.'}


async def run_due(db, *, at=None):
    """Only review-state writes. Serialize with all other configuration writers."""
    from app.models import SystemSettings
    at = utc(at or datetime.now(timezone.utc))
    settings = await db.scalar(select(SystemSettings).where(SystemSettings.id == 1).with_for_update()
                               .execution_options(populate_existing=True))
    cfg = dict(settings.customer_pilot or {}) if settings else {}
    state = dict(cfg.get('learning_review') or {})
    if not settings or state.get('enabled') is not True or not cfg.get('brand_id') or not cfg.get('channel_id'):
        return None
    scope = {'brand_id': str(cfg['brand_id']), 'channel_id': str(cfg['channel_id'])}
    if state.get('scope') and state['scope'] != scope:
        state = {'enabled': True, **{k: state[k] for k in ('cadence_days',) if k in state}}
    if state.get('next_due_at') and utc(state['next_due_at']) > at:
        return None
    started = utc(state.get('started_at') or at)
    # First activation reviews only three days. Downtime catch-up stays bounded
    # and records coverage instead of pretending that skipped history was read.
    requested_start = utc(state.get('cursor_at') or at - timedelta(days=3))
    start = max(requested_start, at - timedelta(days=14))
    report = await collect_review(db, cfg, start, at)
    report['coverage']['older_history_omitted'] = requested_start < start
    history = ([state['last_review']] if state.get('last_review') else []) + list(state.get('history') or [])
    state.update(scope=scope, started_at=started.isoformat(), cursor_at=at.isoformat(),
                 next_due_at=next_due(started, at, cadence_days(state)).isoformat(), last_review=report, history=history[:REPORT_HISTORY - 1])
    settings.customer_pilot = {**cfg, 'learning_review': state}
    await db.commit()
    return report


async def scheduled_review():
    from app.core.database import async_session_maker
    async with async_session_maker() as db:
        try:
            report = await run_due(db)
            if report:
                logger.info('Mira learning review ready: %s', report['id'])
        except Exception:
            await db.rollback()
            logger.exception('Mira learning review failed; next poll can retry without customer effects')
