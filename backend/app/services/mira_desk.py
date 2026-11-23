"""Ranked "what needs a human" feed for Sales & Support.

The GET path is read-only: bounded, windowed batch queries keyed by conversation,
never per-session loops except the handback continuation check on human-held
chats. One item per conversation; ``signals`` keeps every lane that applies.
Writes reuse the collaboration resolve path so audit entries and Mira's context
refresh are identical to resolving from the chat panel.
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal, ROUND_HALF_UP
from uuid import UUID
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import String, func, or_, select, text
from sqlalchemy.dialects.postgresql import aggregate_order_by
from sqlalchemy.orm import lazyload

from app.models import Agent, Brand, Channel, Conversation, Customer, Message, MessageType, SenderType
from app.models.conversation import ConversationStatus
from app.models.customer_pilot import (PilotSession as Session, PilotRun as Run, PilotTask as Task,
    PilotOutbound as Outbound, PilotDesignJob as DesignJob, PilotFollowup as Followup,
    PilotControlEvent as Event)
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.models.order import Order, OrderStatus, PaymentStatus
from app.models.payment import Payment, PaymentType, TransactionStatus
from app.services import customer_pilot as pilot

IST = ZoneInfo('Asia/Kolkata')
# Lane windows, derived from production traffic. Keep the contract doc in sync.
QR_WINDOW = timedelta(days=30)            # money: pending direct-QR payments
PROBLEM_WINDOW = timedelta(days=14)       # money (payment_review) and problems
WAITING_WINDOW = timedelta(days=7)        # human-held chats with an unanswered customer
UNANSWERED_AFTER = timedelta(minutes=15)  # Mira normally answers well inside this
UNANSWERED_WINDOW = timedelta(days=7)     # legacy-owned chats (the WhatsApp flow answered, Mira did not)
UNANSWERED_NOW = timedelta(hours=24)      # Mira-owned chats, and the "No reply now" tile
REPLY_WINDOW = timedelta(hours=23)        # free-form reply possible: same margin as the pilot's replay checks
FULFIL_WINDOW = timedelta(days=45)
DRAFT_WINDOW = timedelta(days=3)
LEAD_QUIET = timedelta(hours=6)           # we answered, they went quiet at least this long
LEAD_WINDOW = timedelta(days=7)
CALLBACK_WINDOW = timedelta(days=7)
STALE_AFTER = timedelta(days=7)           # backlog: tasks on chats quiet this long
REQUEST_WINDOW = STALE_AFTER              # mira_requests: no gap between the lane and the backlog
ACTIVITY_WINDOW = timedelta(hours=24)
FOLLOWUP_TEXT = {
    'consideration': 'Followed up on their open choice',
    'silent_welcome': 'Nudged a new chat that went quiet',
    'payment_help': 'Offered help with their payment',
    'will_return_check': 'Checked back after they said they would return',
}
WORKER_STALE = timedelta(minutes=10)      # no heartbeat: treat Mira as offline
WORKER_FRESH = timedelta(seconds=120)     # same freshness as fallback.fresh_ready
QUOTA_LIMITED_PERCENT = 85
DEFAULT_LIMIT, MAX_LIMIT, MAX_PINNED, MAX_HYGIENE = 50, 200, 20, 50
MAX_ACTIVITY, MAX_CLOSE = 50, 500
SORTS = ('recent', 'waiting', 'value', 'priority')
WITHIN = {'1h': timedelta(hours=1), '6h': timedelta(hours=6), '24h': timedelta(hours=24),
    '3d': timedelta(days=3), '7d': timedelta(days=7), 'all': None}

BASE = {'money': 90, 'unanswered': 80, 'waiting': 75, 'fulfil': 65, 'problems': 60,
        'mira_requests': 45, 'leads': 35}
LANES = ('money', 'unanswered', 'waiting', 'problems', 'fulfil', 'mira_requests', 'leads')
NEEDS = tuple(lane for lane in LANES if lane != 'leads')  # the "needs a person" alias: everything but re-engagement
OPEN = ('open', 'in_progress')  # the statuses collaboration.resolve accepts
PROBLEM_KINDS = {'urgent_delivery': 70, 'pickup': 60, 'damage_loss': 60}
LANE_TASK_KINDS = {'payment_review', *PROBLEM_KINDS}  # surfaced up to PROBLEM_WINDOW, so never backlog
CLOSED_ORDERS = (OrderStatus.SHIPPED, OrderStatus.DELIVERED, OrderStatus.CANCELLED, OrderStatus.REFUNDED)

# Handback reason codes from customer_pilot_handback / _fallback / qualification_live.
REASONS = {
    'customer_requested_human': 'The customer asked to talk to a person.',
    'quota_fallback_staff_review': 'Mira ran out of capacity during this chat; the team needs to check it.',
    'subscription_usage_fallback': 'Mira hit her usage limit and handed this chat to the team.',
    'runtime_unavailable': 'Mira was unavailable and handed this chat to the team.',
    'model_authentication': 'Mira lost her sign-in and handed this chat to the team.',
    'model_failed': "Mira's reply failed, so she handed this chat to the team.",
    'worker_lease_expired': "Mira's reply was interrupted and needs a team check.",
    'staff_review_during_fallback': 'The team took this chat over while Mira was unavailable.',
    'legacy_ownership_review': 'An older handover needs the team to confirm who owns this chat.',
    'legacy_explicit_human_hold': 'The team kept this chat for a person before the handover update.',
    'legacy_manual_control': 'A teammate was handling this chat.',
    'ownership_review': 'Automatic replies are paused until the team confirms who owns this chat.',
    'provider_result_unknown': 'WhatsApp did not confirm a message was delivered; check before continuing.',
    'provider_outcome_review': 'WhatsApp did not confirm a message was delivered; check before continuing.',
    'manual_send_unknown': "A teammate's message may not have been delivered; check before continuing.",
    'manual_send_interrupted': "A teammate's message send was interrupted; check before continuing.",
    'pending_effect_review': 'An earlier payment, order or delivery action needs review before Mira continues.',
    'invalid_pending_message': 'The pending customer message could not be matched; check the chat.',
    'mira_staff_review': 'The team paused Mira to review this chat.',
    'human_takeover': 'A teammate took over this chat.',
    'manual_send': 'A teammate is replying in this chat.',
    'agent_reply': 'A teammate replied in this chat.',
    'agent_assigned': 'This chat is assigned to a teammate.',
    'agent_transferred': 'This chat was transferred to a teammate.',
    'agent_resolved': 'A teammate marked this chat resolved.',
    'customer_stop': 'The customer opted out of messages.',
}
RUN_ERRORS = {
    'quota_fallback_staff_review': 'Mira ran out of capacity',
    'subscription_usage_fallback': 'Mira hit her usage limit',
    'provider_result_unknown': 'WhatsApp did not confirm delivery',
    'runtime_unavailable': 'Mira was unavailable',
    'model_authentication': 'Mira lost her sign-in',
    'worker_lease_expired': 'the reply was interrupted',
}
TASK_WHY = {
    'urgent_delivery': 'Mira flagged an urgent delivery request.',
    'pickup': 'Mira flagged a card pickup that needs arranging.',
    'damage_loss': 'Mira flagged a damaged or lost card.',
    'design_review': 'Mira asked the team to review a design.',
    'compatibility_review': 'Mira asked the team to check card compatibility.',
    'order_change_notice': 'Mira flagged an order change for the team.',
    'order_ready': 'Mira marked an order ready for the team.',
    'callback': 'Mira asked the team to call this customer back.',
}
ACTIVITY_REASONS = {'staff_continue': 'returned to Mira by the team',
    'unanswered_customer_rescue': 'Mira picked up an unanswered customer',
    'customer_reopened': 'customer wrote again; Mira resumed', 'admin_resume': 'returned to Mira by an admin'}


def iso(value):
    return value.isoformat() if value else None


def safe(value, limit=None):
    text = pilot.redact_sensitive_text(str(value)).strip() if value else ''
    return (text[:limit] if limit else text) or None


def first_name(name):
    parts = (safe(name) or '').split()
    return parts[0][:40] if parts else None


def masked(phone):
    return '•••• ' + phone[-4:] if phone else None


def rupees_int(value):
    return int(Decimal(value).quantize(Decimal('1'), rounding=ROUND_HALF_UP)) if value is not None else None


def rupees(value):
    """Indian digit grouping: ₹1,00,000."""
    digits = str(abs(int(value)))
    head, tail = digits[:-3], digits[-3:]
    groups = [head[max(0, i - 2):i] for i in range(len(head), 0, -2)][::-1]
    return '₹' + ','.join([g for g in groups if g] + [tail])


def span(delta):
    minutes = max(0, int(delta.total_seconds() // 60))
    if minutes < 60:
        return f'{minutes} min'
    if minutes < 48 * 60:
        return f'{minutes // 60} h'
    return f'{minutes // 1440} days'


def epoch(value):
    return datetime.fromtimestamp(value, timezone.utc) if type(value) in (int, float) and value > 0 else None


def day_start(at):
    return at.astimezone(IST).replace(hour=0, minute=0, second=0, microsecond=0).astimezone(timezone.utc)


def reason_text(code, mode):
    """Readable handback reason. Staff free text is labelled, never shown as a bare code."""
    code = (code or '').strip()
    if code in REASONS:
        return REASONS[code]
    if not code:
        return 'Your team is handling this chat.' if mode != 'blocked' else 'Paused until the team checks this chat.'
    if mode == 'blocked' and re.fullmatch(r'[a-z0-9_]+', code):
        return f'Paused for a team check ({code.replace("_", " ")}).'
    return 'Team hold: ' + (safe(code, 200) or 'no reason given')


def mira_status(cfg, at):
    from app.services.customer_pilot_handback import moment
    from app.services.customer_pilot_usage import clean_quota
    health = cfg.get('runtime_health') or {}
    quota = clean_quota(health.get('quota'))
    windows = {k: ({'used_percent': w['used_percent'], 'resets_at': iso(epoch(w['resets_at']))} if (w := quota.get(k)) else None)
        for k in ('primary', 'secondary')}
    updated, cooldown = moment(health.get('updated_at')), epoch(health.get('cooldown_until'))
    busy = [w for k, w in quota.items() if k in {'primary', 'secondary'}
        and w['resets_at'] > at.timestamp() and w['used_percent'] >= QUOTA_LIMITED_PERCENT]
    if cfg.get('enabled') is not True:
        state, detail = 'off', 'Mira is switched off. Your team answers every chat.'
    elif pilot.runtime_blocked(cfg):
        why = 'Mira reached her subscription limit' if health.get('state') == 'usage_limit' else 'Mira needs to sign in again'
        state, detail = 'offline', why + (f'; she resumes around {cooldown.astimezone(IST):%H:%M} IST.' if cooldown else '.')
    elif health.get('state') == 'authentication':
        state, detail = 'offline', 'Mira needs to sign in again. Your team answers chats until then.'
    elif not updated or at - updated > WORKER_STALE:
        state, detail = 'offline', "Mira's worker has not checked in" + (f' for {span(at - updated)}.' if updated else '.')
    elif health.get('state') != 'ready':
        state, detail = 'limited', 'Mira is recovering from a capacity limit; some chats get the WhatsApp flow.'
    elif at - updated > WORKER_FRESH:
        state, detail = 'limited', f"Mira's last check-in was {span(at - updated)} ago."
    elif busy:
        top = max(busy, key=lambda w: w['used_percent'])
        hours = top['window_minutes'] / 60
        label = 'weekly' if hours >= 24 * 7 else f'{hours:g}-hour'
        state, detail = 'limited', f"Mira has used {top['used_percent']:g}% of her {label} allowance."
    else:
        state, detail = 'live', 'Mira is answering chats.'
    return {'state': state, 'detail': detail, 'model': cfg.get('model') or '', 'mode': cfg.get('mode') or '',
        'runtime_updated_at': iso(updated), 'cooldown_until': iso(cooldown), 'quota': windows}


def handler_view(conv, session, cfg, assigned):
    """Cheap projection of customer_pilot_handler.handler without its per-chat queries."""
    from app.services import customer_pilot_handback as handback

    def result(state, label):
        return {'state': state, 'label': label, 'assigned_to': assigned, 'continue_blocked_reason': None}
    if conv.status == ConversationStatus.CLOSED:
        return result('closed', 'Resolved')
    if not session:
        return result('unassigned', 'No active handler')
    if session.owner == 'human':
        current = handback.mode(session)
        if current == 'human_only':
            return result('human', 'Human only')
        if current == 'temporary':
            return result('human', 'Human handling')
        if current == 'blocked':
            return result('blocked', 'Team review needed')
        return result('human', 'Human handling') if assigned else result('paused', 'Mira paused')
    if session.owner == 'legacy':
        return result('flow', 'WhatsApp flow')
    if session.status != 'active':
        return result('paused', 'Mira paused')
    if pilot.runtime_blocked(cfg):
        return result('unavailable', 'Mira unavailable')
    return result('mira', 'Mira handling')


def scope_filters(cfg):
    # Never blend another brand/channel's chats into the desk (same as the overview).
    return [Conversation.brand_id == cfg.get('brand_id'), Conversation.channel_id == cfg.get('channel_id')]


def delivered_filter():
    return Message.failed_at.is_(None) | Message.delivered_at.is_not(None) | Message.read_at.is_not(None)


async def message_state(db, cids, since):
    """Per conversation: latest customer message and the last real answer.

    Scripted menu messages (agent with no agent_id) are not answers, and an
    undelivered failure is not an answer either.
    """
    if not cids:
        return {}
    ts = func.coalesce(Message.provider_sent_at, Message.created_at)
    bot = (Message.sender_type == SenderType.AGENT) & Message.agent_id.is_(None)
    delivered = delivered_filter()
    m = (select(Message.conversation_id.label('cid'), Message.id.label('mid'), Message.sender_type.label('sender'),
            Message.message_type.label('kind'), ts.label('ts'))
        .where(Message.conversation_id.in_(cids), Message.created_at >= since, ~bot,
            (Message.sender_type == SenderType.CUSTOMER) | delivered).cte('m'))
    answered = (select(m.c.cid, func.max(m.c.ts).label('at')).where(m.c.sender != SenderType.CUSTOMER)
        .group_by(m.c.cid).cte('a'))
    customer = m.c.sender == SenderType.CUSTOMER
    rows = await db.execute(select(m.c.cid, func.max(answered.c.at),
            func.max(m.c.ts).filter(customer),
            func.array_agg(aggregate_order_by(m.c.mid, m.c.ts.desc())).filter(customer),
            func.min(m.c.ts).filter(customer & ((answered.c.at.is_(None)) | (m.c.ts > answered.c.at))))
        .select_from(m).outerjoin(answered, answered.c.cid == m.c.cid).group_by(m.c.cid))
    return {cid: {'answered_at': a, 'customer_at': c, 'customer_id': (ids or [None])[0], 'first_unanswered': f}
        for cid, a, c, ids, f in rows}


def parse_lane(lane):
    """(lane keys, pinned strip applies). ``all`` and ``needs`` are the two views that show the strip."""
    value = (lane or 'all').strip().lower()
    if value == 'all':
        return set(LANES), True
    if value == 'needs':
        return set(NEEDS), True
    keys = {part.strip() for part in value.split(',') if part.strip()}
    if not keys or not keys <= set(LANES):
        raise HTTPException(422, 'Unknown lane')
    return keys, False


def recency(item):
    at = item['last_customer_at']
    return (at is None, -at.timestamp() if at else 0)


SORT_KEYS = {
    'recent': lambda i: (*recency(i), -i['priority'], i['waiting_since'], i['id']),
    'waiting': lambda i: (i['waiting_since'], -i['priority'], i['id']),
    'value': lambda i: (-(i['value_inr'] or 0), *recency(i), i['id']),
    'priority': lambda i: (-i['priority'], i['waiting_since'], i['id']),
}


async def team_replies(db, cids, since):
    """Latest delivered message from a real teammate per conversation (scripted menu messages have no agent_id)."""
    if not cids:
        return {}
    ts = func.coalesce(Message.provider_sent_at, Message.created_at)
    return dict((await db.execute(select(Message.conversation_id, func.max(ts))
        .where(Message.conversation_id.in_(cids), Message.sender_type == SenderType.AGENT, Message.agent_id.is_not(None),
            Message.created_at >= since, delivered_filter()).group_by(Message.conversation_id))).all())


async def build(db, *, now_at=None, lane='needs', sort='recent', within='all', limit=DEFAULT_LIMIT):
    """The desk. ``lane``: all, needs (all but leads), or comma-separated lane keys. Counts are taken before any cut."""
    lanes_wanted, strip = parse_lane(lane)
    if sort not in SORTS or within not in WITHIN:
        raise HTTPException(422, 'Unknown sort or time window')
    limit = max(1, min(int(limit), MAX_LIMIT))
    at = now_at or pilot.now()
    cfg = await pilot.config(db)
    scope = scope_filters(cfg)
    from app.services import customer_pilot_handback as handback
    signals: dict[UUID, dict[str, dict]] = {}
    used_tasks: set[UUID] = set()

    def add(cid, lane, since, title, why, *, base=None, value=None, order=None, says=None, tasks=(), order_id=None, needs_check=False):
        since = since or at
        hours = max(0, int((at - since).total_seconds() // 3600))
        base = base or BASE[lane]
        entry = {'lane': lane, 'base': base, 'priority': min(100, base + min(10, hours // 6) + (3 if value else 0)),
            'title': title, 'why': why, 'mira_says': says, 'waiting_since': since, 'value_inr': value,
            'order_number': order, 'task_ids': set(tasks), 'order_id': order_id, 'needs_check': needs_check}
        used_tasks.update(tasks)
        lanes = signals.setdefault(cid, {})
        previous = lanes.get(lane)
        if previous:  # One signal per lane: keep the stronger evidence, close every task.
            keep = previous if previous['priority'] >= entry['priority'] else entry
            keep['task_ids'] = previous['task_ids'] | entry['task_ids']
            keep['order_id'] = keep['order_id'] or previous['order_id'] or entry['order_id']
            keep['needs_check'] = previous['needs_check'] or entry['needs_check']
            entry = keep
        lanes[lane] = entry

    # Open tasks in scope. Stopped chats are excluded from lanes, not from backlog.
    task_rows = (await db.execute(select(Task, Session.conversation_id, Session.status, Conversation.last_customer_message_at)
        .join(Session, Session.id == Task.session_id).join(Conversation, Conversation.id == Session.conversation_id)
        .where(*scope, Task.status.in_(OPEN)).order_by(Task.created_at).limit(5000))).all()
    active_tasks = [(t, cid, last) for t, cid, status, last in task_rows
        if status != 'stopped' and last and last >= at - (PROBLEM_WINDOW if t.kind in LANE_TASK_KINDS else STALE_AFTER)]

    # Message-derived lanes only need chats where the customer spoke this week.
    base_rows = (await db.execute(select(Session, Conversation, Customer)
        .join(Conversation, Conversation.id == Session.conversation_id)
        .join(Customer, Customer.id == Conversation.customer_id)
        .where(*scope, Session.status != 'stopped', Conversation.last_customer_message_at >= at - WAITING_WINDOW)
        .options(lazyload('*')))).all()  # Customer relationships are selectin; never needed here.
    sessions = {c.id: s for s, c, _ in base_rows}
    convs = {c.id: c for _, c, _ in base_rows}
    customers = {c.id: cu for _, c, cu in base_rows}
    messages = await message_state(db, list(convs), at - WAITING_WINDOW - timedelta(hours=1))

    # --- money -----------------------------------------------------------------
    qr_at = func.coalesce(Payment.gateway_response['direct_qr']['created_at'].astext.cast(Payment.created_at.type), Payment.created_at)
    pending = (await db.execute(select(Payment.id, Payment.amount, qr_at, Order.conversation_id, Order.order_number,
            Order.id, Order.payment_status)
        .join(Order, Order.id == Payment.order_id).join(Conversation, Conversation.id == Order.conversation_id)
        .where(*scope, Payment.status == TransactionStatus.PENDING, Payment.created_at >= at - QR_WINDOW,
            Payment.gateway_response['direct_qr'].is_not(None))
        .order_by(Payment.created_at.desc()))).all()
    images = {}
    if pending:
        ts = func.coalesce(Message.provider_sent_at, Message.created_at)
        for cid, when in await db.execute(select(Message.conversation_id, ts)
                .where(Message.conversation_id.in_({p[3] for p in pending}), Message.sender_type == SenderType.CUSTOMER,
                    Message.message_type == MessageType.IMAGE, Message.created_at >= min(p[2] for p in pending) - timedelta(minutes=5))
                .order_by(ts)):
            images.setdefault(cid, []).append(when)
    latest_pending = {}
    for pid, amount, sent_at, cid, number, order_id, pay_status in pending:
        latest_pending.setdefault(cid, (amount, number, order_id, pay_status))
        after = [i for i in images.get(cid, []) if i > sent_at]
        if after:
            value = rupees_int(amount)
            add(cid, 'money', after[0], f'Confirm {rupees(value)} advance for {number}' if value and number else 'Check payment claim',
                'Customer sent an image after the payment QR, likely a payment screenshot. Not confirmed yet.',
                value=value, order=number, order_id=order_id)
    review_cids = {cid for t, cid, last in active_tasks if t.kind == 'payment_review'}
    verified = dict((await db.execute(select(Order.conversation_id, func.max(Payment.verified_at))
        .join(Payment, Payment.order_id == Order.id).where(Order.conversation_id.in_(review_cids),
            Payment.status == TransactionStatus.SUCCESS, Payment.payment_type != PaymentType.REFUND, Payment.verified_at.is_not(None))
        .group_by(Order.conversation_id))).all()) if review_cids else {}
    paid_tasks, paid_chats = [], set()  # hygiene: payment checks on chats whose payment was verified after the claim
    for t, cid, last in active_tasks:
        if t.kind == 'payment_review':
            amount, number, order_id, pay_status = latest_pending.get(cid, (None, None, None, None))
            paid_after = bool(verified.get(cid) and verified[cid] > t.created_at)
            if paid_after and (cid not in latest_pending or pay_status == PaymentStatus.FULLY_PAID):
                paid_tasks.append(t.id)
                paid_chats.add(cid)
                continue
            value = rupees_int(amount)
            add(cid, 'money', t.created_at, f'Confirm {rupees(value)} advance for {number}' if value and number else 'Check payment claim',
                'Mira flagged a payment to check: ' + (safe(t.title, 120) or 'payment review') + '.'
                + (' A payment on this chat was verified after the claim; check whether this is a balance claim.' if paid_after else ''),
                value=value, order=number, says=safe(t.summary, 600), tasks=[t.id], order_id=order_id, needs_check=paid_after)

    # --- waiting / unanswered ------------------------------------------------
    unanswered_ids, recent_unanswered = {}, set()
    for cid, session in sessions.items():
        state = messages.get(cid)
        if not state or not state['customer_at'] or (state['answered_at'] and state['answered_at'] >= state['customer_at']):
            continue
        held = session.owner != 'legacy' and (session.owner == 'human'
            or (session.handback_state or {}).get('mode') in {'human_only', 'blocked'})
        since = state['first_unanswered'] or state['customer_at']
        if held:
            current = handback.view(session)
            code = current.get('reason')
            add(cid, 'waiting', since, f"Reply to {first_name(customers[cid].name) or 'the customer'}"
                + (': asked for a person' if code == 'customer_requested_human' else ''),
                f'Customer waiting {span(at - since)} for the team. ' + reason_text(code, current.get('mode')),
                base=BASE['waiting'] + (8 if code == 'customer_requested_human' else 0))
        elif at - (UNANSWERED_WINDOW if session.owner == 'legacy' else UNANSWERED_NOW) <= state['customer_at'] <= at - UNANSWERED_AFTER:
            unanswered_ids[cid] = (state['customer_id'], since)
            if state['customer_at'] >= at - UNANSWERED_NOW:
                recent_unanswered.add(cid)
    runs = {r.message_id: r for r in await db.scalars(select(Run).where(Run.message_id.in_([m for m, _ in unanswered_ids.values()])))} if unanswered_ids else {}
    for cid, (mid, since) in unanswered_ids.items():
        run = runs.get(mid)
        # Silence we owe the customer for is a debt, not a closed turn: it stays on the desk.
        silent_owed = bool(run and run.status == 'no_reply' and (run.proposal or {}).get('_silent_owed'))
        if run and not silent_owed and (run.status in {'no_reply', 'queued', 'running', 'sending'}
                or (run.status not in {'failed', 'unknown'} and (not run.error or run.error in {'newer_inbound', 'filler_covered'}))):
            continue  # Deliberately ended, still in flight, or superseded by a newer turn.
        if silent_owed:
            cause = ' Mira stayed quiet on purpose, but the team still owes this customer an answer.'
        elif run:
            cause = " Mira's reply failed: " + RUN_ERRORS.get(run.error, (run.error or run.status).replace('_', ' ')) + '.'
        elif sessions[cid].owner == 'legacy':
            cause = ' Only the automated WhatsApp menu answered; Mira did not reply.'
        else:
            cause = ' Mira has not picked this message up.'
        add(cid, 'unanswered', since, f"Answer {first_name(customers[cid].name) or 'the customer'}"
            + (": Mira's reply failed" if run and not silent_owed else ': no reply yet'), f'No reply for {span(at - since)}.' + cause)

    # --- fulfil ------------------------------------------------------------------
    orders = (await db.execute(select(Order.id, Order.conversation_id, Order.order_number, Order.amount,
            Order.card_details_submitted_at).join(Conversation, Conversation.id == Order.conversation_id)
        .where(*scope, Order.brand_id == cfg.get('brand_id'), Order.created_at >= at - FULFIL_WINDOW,
            Order.status.notin_(CLOSED_ORDERS)).order_by(Order.created_at))).all()
    paid = dict((await db.execute(select(Payment.order_id, func.min(Payment.verified_at))
        .where(Payment.order_id.in_([o.id for o in orders]), Payment.status == TransactionStatus.SUCCESS,
            Payment.verified_at.is_not(None)).group_by(Payment.order_id))).all()) if orders else {}
    ready_tasks = {}
    for t, cid, last in active_tasks:
        if t.kind == 'order_ready':
            ready_tasks.setdefault(cid, []).append(t)
    for o in orders:
        if o.id not in paid:
            continue
        tasks = ready_tasks.get(o.conversation_id, [])
        missing = o.card_details_submitted_at is None
        if not missing and not tasks:
            continue
        value = rupees_int(o.amount)
        need = 'collect card details' if missing else 'prepare for production'
        add(o.conversation_id, 'fulfil', paid[o.id], f'Paid order {o.order_number}: {need}',
            f'Advance verified {span(at - paid[o.id])} ago' + ('; card details not received yet.' if missing else '; Mira marked it ready.'),
            value=value, order=o.order_number, says=safe(tasks[-1].summary, 600) if tasks else None, tasks=[t.id for t in tasks])

    # --- problems / mira_requests / callbacks ----------------------------------
    grouped = {}
    for t, cid, last in active_tasks:
        if t.id in used_tasks:
            continue
        if t.kind in PROBLEM_KINDS:
            add(cid, 'problems', t.created_at, safe(t.title, 120) or t.kind.replace('_', ' ').capitalize(),
                TASK_WHY[t.kind], base=PROBLEM_KINDS[t.kind],
                says=safe(t.summary, 600), tasks=[t.id])
        elif t.kind not in LANE_TASK_KINDS and last >= at - REQUEST_WINDOW:
            grouped.setdefault(cid, []).append(t)
    for cid, tasks in grouped.items():
        newest = max(tasks, key=lambda t: t.created_at)
        add(cid, 'mira_requests', min(t.created_at for t in tasks), safe(newest.title, 120) or 'Mira needs the team',
            TASK_WHY.get(newest.kind, 'Mira asked the team for help.') + (f' {len(tasks)} open requests.' if len(tasks) > 1 else ''),
            says=safe(newest.summary, 600), tasks=[t.id for t in tasks])
    drafts = (await db.execute(select(Entry, Session.conversation_id).join(Session, Session.id == Entry.session_id)
        .join(Conversation, Conversation.id == Session.conversation_id)
        .where(*scope, Session.status != 'stopped', Entry.kind.in_(['draft', 'design']), Entry.status == 'ready',
            Entry.created_at >= at - DRAFT_WINDOW, Entry.sent_message_id.is_(None)))).all()
    for entry, cid in drafts:
        add(cid, 'mira_requests', entry.created_at, "Send or discard Mira's prepared reply",
            'Mira prepared a reply for this chat; nobody sent it.', says=safe((entry.result or {}).get('answer'), 600))

    # --- leads -------------------------------------------------------------------
    leads = {cid: s for cid, s in sessions.items() if isinstance(s.lead, dict) and (s.lead.get('heat') == 'hot'
        or (s.lead.get('heat') == 'warm' and s.lead.get('intent') == 'buying'))}
    buyers = set(await db.scalars(select(Order.customer_id).where(Order.brand_id == cfg.get('brand_id'),
        Order.customer_id.in_({convs[c].customer_id for c in leads}), Order.status != OrderStatus.CANCELLED).distinct())) if leads else set()
    for cid, session in leads.items():
        state = messages.get(cid) or {}
        last = state.get('customer_at')
        if (convs[cid].customer_id in buyers or not last or not state.get('answered_at') or state['answered_at'] < last
                or not at - LEAD_WINDOW <= last <= at - LEAD_QUIET):
            continue
        hot = session.lead.get('heat') == 'hot'
        add(cid, 'leads', last, f"Follow up with {first_name(customers[cid].name) or 'this lead'}" + (' (hot lead)' if hot else ''),
            safe(session.lead.get('reason'), 300) or f'Interested customer went quiet {span(at - last)} ago.',
            base=BASE['leads'] + (10 if hot else 0), says=safe(session.lead.get('next_action'), 600))
    for t, cid, last in active_tasks:
        if t.kind == 'callback' and t.id not in used_tasks and last >= at - CALLBACK_WINDOW:
            add(cid, 'leads', t.created_at, safe(t.title, 120) or 'Call the customer back',
                TASK_WHY['callback'], says=safe(t.summary, 600), tasks=[t.id])

    # --- assemble ----------------------------------------------------------------
    missing = [cid for cid in signals if cid not in convs]
    if missing:
        for conv, session, customer in (await db.execute(select(Conversation, Session, Customer)
                .outerjoin(Session, Session.conversation_id == Conversation.id)
                .join(Customer, Customer.id == Conversation.customer_id).where(Conversation.id.in_(missing))
                .options(lazyload('*')))).all():
            convs[conv.id], customers[conv.id] = conv, customer
            if session:
                sessions[conv.id] = session
    for cid in [c for c in signals if sessions.get(c) and sessions[c].status == 'stopped']:
        signals.pop(cid)  # Opted out: no lane may prompt the team to message them.
    agents = dict((await db.execute(select(Agent.id, Agent.name).where(Agent.id.in_(
        {convs[c].assigned_to_id for c in signals if convs[c].assigned_to_id})))).all()) if signals else {}

    replies = await team_replies(db, list(signals), min((e['waiting_since'] for lanes in signals.values() for e in lanes.values()), default=at) - timedelta(hours=1))
    items = []
    for cid, lanes in signals.items():
        top = max(lanes.values(), key=lambda e: (e['base'], e['priority'], -LANES.index(e['lane'])))
        conv, session, customer = convs[cid], sessions.get(cid), customers[cid]
        tasks = set().union(*(e['task_ids'] for e in lanes.values()))
        last_customer = conv.last_customer_message_at
        money = lanes.get('money') or {}
        items.append({'id': f"{top['lane']}:{cid}", 'lane': top['lane'],
            'signals': [e['lane'] for e in sorted(lanes.values(), key=lambda e: (-e['base'], -e['priority']))],
            'priority': top['priority'], 'conversation_id': str(cid), 'session_id': str(session.id) if session else None,
            'customer': {'name': safe(customer.name, 80), 'phone_masked': masked(customer.phone)},
            'title': top['title'], 'why': top['why'],
            'mira_says': top['mira_says'] or next((e['mira_says'] for e in lanes.values() if e['mira_says']), None),
            'waiting_since': top['waiting_since'], 'last_customer_at': last_customer,
            'team_replied_after': bool(replies.get(cid) and replies[cid] > top['waiting_since']),
            'window_open': bool(last_customer and last_customer >= at - REPLY_WINDOW),
            'value_inr': top['value_inr'] or next((e['value_inr'] for e in lanes.values() if e['value_inr']), None),
            'order_number': top['order_number'] or next((e['order_number'] for e in lanes.values() if e['order_number']), None),
            'order_id': str(money['order_id']) if money.get('order_id') else None, 'needs_check': bool(money.get('needs_check')),
            'payment_task_ids': sorted(str(t) for t in money.get('task_ids', ())),
            'handler': handler_view(conv, session, cfg, agents.get(conv.assigned_to_id)),
            'task_ids': sorted(str(t) for t in tasks), '_conv': conv, '_session': session})

    # Counts come before any cut: per lane over the time window, and over everything for "N older".
    windowed = [i for i in items if within == 'all' or (i['last_customer_at'] and i['last_customer_at'] >= at - WITHIN[within])]
    counts, counts_all = {lane: 0 for lane in LANES}, {lane: 0 for lane in LANES}
    for item in items:
        counts_all[item['lane']] += 1
    for item in windowed:
        counts[item['lane']] += 1
    # Payments to confirm stay pinned above the list, whatever their age; the list never repeats them.
    pool = sorted((i for i in items if strip and i['lane'] == 'money'), key=SORT_KEYS['recent'])
    pinned = pool[:MAX_PINNED]
    pinned_ids = {i['id'] for i in pinned}
    matching = sorted((i for i in windowed if i['lane'] in lanes_wanted and i['id'] not in pinned_ids), key=SORT_KEYS[sort])
    page = matching[:limit]
    held = [(i['_conv'], i['_session'], customers[i['_conv'].id]) for i in page + pinned if i['_session']
        and (i['_session'].owner == 'human' or (i['_session'].owner == 'legacy' and i['window_open']))]
    blockers = await continue_blockers(db, cfg, held, messages, at)
    for item in page + pinned:
        conv, session = item.pop('_conv'), item.pop('_session')
        actions = ['open_chat'] + (['resolve_tasks'] if item['task_ids'] else [])
        if conv.id in blockers:
            # The continue executor repeats this under the chat lock; here it only labels the button.
            item['handler']['continue_blocked_reason'] = blockers[conv.id]
            if not blockers[conv.id]:
                actions.append('return_to_mira')
        if item['task_ids'] and item['team_replied_after']:
            actions.append('close_answered')
        if item['lane'] == 'money' and item['order_id']:
            actions.append('verify_payment')
        item['actions'] = actions
        item['waiting_since'] = iso(item['waiting_since'])
        item['last_customer_at'] = iso(item['last_customer_at'])

    unanswered_now = sum(1 for cid, lanes in signals.items() if ('unanswered' in lanes and cid in recent_unanswered)
        or ('waiting' in lanes and lanes['waiting']['waiting_since'] >= at - UNANSWERED_NOW))
    return {'generated_at': iso(at), 'mira': mira_status(cfg, at), 'stuck': await desk_stuck(db, cfg, now_at),
        'today': await today(db, cfg, at, unanswered_now), 'counts': counts, 'counts_all': counts_all,
        'total': len(matching), 'items': page, 'pinned': pinned, 'pinned_count': len(pool),
        'pinned_total_inr': sum(i['value_inr'] or 0 for i in pool),
        'hygiene': {'paid_money_tasks': [str(t) for t in paid_tasks[:MAX_HYGIENE]], 'paid_money_tasks_total': len(paid_tasks),
            'paid_money_chats': len(paid_chats)},
        'activity': await activity(db, cfg, at), 'backlog': await backlog(db, cfg, at)}


_stuck_cache = {}


async def desk_stuck(db, cfg, now_at):
    """The one number at the top of the desk: intent chats with nobody responsible. Cached for a minute."""
    from time import monotonic
    from app.services.customer_pilot_owed import stuck_snapshot
    if now_at is not None:  # A fixed clock (tests) never reads or fills the cache.
        return await stuck_snapshot(db, cfg, now_at)
    key = (cfg.get('channel_id'), cfg.get('brand_id'))
    stamp, value = _stuck_cache.get(key, (0.0, None))
    if value is None or monotonic() - stamp > 60:
        value = await stuck_snapshot(db, cfg)
        _stuck_cache[key] = (monotonic(), value)
    return value


async def continue_blockers(db, cfg, held, messages, at):
    """Exact handback.continuation_blocker text for human-held chats.

    The helper costs ~10 lookups per chat. A batched pre-check mirrors its
    conditions conservatively: only a chat for which every condition is
    provably clear is reported as unblocked without it; any doubt runs the
    helper itself. Continue re-checks everything under the chat lock anyway.
    """
    from app.models.qualification import QualificationSession, QualificationOutbox
    from app.services import customer_pilot_handback as handback
    from app.services.order_payment_continuation import KEY
    if not held:
        return {}
    cids, sids = [c.id for c, _, _ in held], [s.id for _, s, _ in held]
    channel, brand = await db.get(Channel, held[0][0].channel_id), await db.get(Brand, held[0][0].brand_id)
    legacy = {q.conversation_id: q for q in await db.scalars(select(QualificationSession)
        .where(QualificationSession.conversation_id.in_(cids)).options(lazyload('*')))}
    doubt = set(await db.scalars(select(QualificationSession.conversation_id)
        .join(QualificationOutbox, QualificationOutbox.session_id == QualificationSession.id)
        .where(QualificationSession.conversation_id.in_(cids), QualificationOutbox.status.in_(['attempting', 'unknown']))))
    doubt |= {UUID(v) for v in await db.scalars(select(Payment.gateway_response[KEY]['conversation_id'].astext)
        .where(Payment.gateway_response[KEY]['conversation_id'].astext.in_([str(c) for c in cids]),
            Payment.gateway_response[KEY]['status'].astext.in_(['sending', 'unknown'])))}
    busy = set(await db.scalars(select(Run.session_id).join(Outbound, Outbound.run_id == Run.id)
        .where(Run.session_id.in_(sids), Outbound.status.in_(['attempting', 'unknown']))))
    busy |= set(await db.scalars(select(Entry.session_id).where(Entry.session_id.in_(sids),
        Entry.status.in_(['sending', 'executing', 'unknown', 'action_review_needed']))))
    recent = {messages[c.id]['customer_id']: c.id for c, _, _ in held
        if c.last_customer_message_at and c.last_customer_message_at >= at - timedelta(hours=23) and messages.get(c.id)}
    for message_id, status in (await db.execute(select(Run.message_id, Run.status).where(Run.message_id.in_(list(recent))))).all() if recent else []:
        if status not in {'sent', 'completed', 'no_reply'}:
            doubt.add(recent[message_id])
    risky_errors = {'subscription_usage_fallback', 'quota_fallback_staff_review', 'runtime_unavailable',
        'model_authentication', 'staff_review_during_fallback'}
    from app.services.customer_pilot_fallback import fresh_ready
    ready, result = fresh_ready(cfg), {}
    for conv, session, customer in held:
        q = legacy.get(conv.id)
        fallback = (session.owner == 'legacy' or (q and (q.state or {}).get('_pilot_quota_fallback'))
            or session.last_error in risky_errors)
        clear = (conv.id not in doubt and session.id not in busy and conv.status != ConversationStatus.CLOSED
            and not (fallback and not ready) and not pilot.runtime_blocked(cfg)
            and pilot.eligible(cfg, conv, channel, brand, customer)
            and (handback.state(session).get('manual_send') or {}).get('status') not in {'sending', 'unknown'}
            and not (q and (q.status == 'stopped' or (q.state or {}).get('stage') == 'stopped')))
        result[conv.id] = None if clear else await handback.continuation_blocker(db, conv, session, cfg)
    return result


async def today(db, cfg, at, unanswered_now):
    start, scope = day_start(at), scope_filters(cfg)
    conversations = await db.scalar(select(func.count()).select_from(Conversation).where(*scope, Conversation.started_at >= start))
    by_sender = dict((await db.execute(select(Message.sender_type, func.count())
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(*scope, Message.created_at >= start,
            (Message.sender_type == SenderType.CUSTOMER) | Message.agent_id.is_not(None))
        .group_by(Message.sender_type))).all())
    run_counts = dict((await db.execute(select(Run.status, func.count()).join(Session, Session.id == Run.session_id)
        .join(Conversation, Conversation.id == Session.conversation_id)
        .where(*scope, Run.created_at >= start, Run.status.in_(['sent', 'failed', 'unknown'])).group_by(Run.status))).all())
    # Median customer turn -> first Mira message, for turns Mira answered today.
    asked = func.coalesce(Message.provider_sent_at, Message.created_at)
    reply = Message.__table__.alias('reply')
    answered = (select(func.min(func.coalesce(reply.c.provider_sent_at, reply.c.created_at)))
        .where(reply.c.conversation_id == Message.conversation_id, reply.c.sender_type == SenderType.AI,
            reply.c.created_at >= Message.created_at, reply.c.created_at < Message.created_at + timedelta(hours=1))
        .correlate(Message).scalar_subquery())
    delay = func.extract('epoch', answered - asked)
    median = await db.scalar(select(func.percentile_cont(0.5).within_group(delay))
        .select_from(Message).join(Run, Run.message_id == Message.id).join(Conversation, Conversation.id == Message.conversation_id)
        .where(*scope, Message.created_at >= start, Message.sender_type == SenderType.CUSTOMER, Run.status == 'sent'))
    orders = await db.scalar(select(func.count()).select_from(Order).where(Order.brand_id == cfg.get('brand_id'), Order.created_at >= start))
    collected = await db.scalar(select(func.coalesce(func.sum(func.coalesce(Payment.verified_amount, Payment.amount)), 0))
        .where(Payment.brand_id == cfg.get('brand_id'), Payment.status == TransactionStatus.SUCCESS,
            Payment.payment_type != PaymentType.REFUND, Payment.verified_at >= start))
    requests = await db.scalar(select(func.count(func.distinct(Outbound.payload['_payment_id'].astext)))
        .join(Run, Run.id == Outbound.run_id).join(Session, Session.id == Run.session_id)
        .join(Conversation, Conversation.id == Session.conversation_id)
        .where(*scope, Outbound.created_at >= start, Outbound.status == 'sent', Outbound.payload['_payment_id'].is_not(None)))
    return {'conversations': conversations or 0, 'customer_messages': by_sender.get(SenderType.CUSTOMER, 0),
        'mira_replies': run_counts.get('sent', 0), 'human_replies': by_sender.get(SenderType.AGENT, 0),
        'mira_median_response_seconds': round(median) if median is not None else None,
        'unanswered_now': unanswered_now, 'orders': orders or 0, 'advance_collected_inr': rupees_int(collected) or 0,
        'payment_requests_sent': requests or 0, 'failures': run_counts.get('failed', 0) + run_counts.get('unknown', 0)}


async def activity(db, cfg, at):
    """Notable events in the last day, newest first. Customer shown by first name only."""
    from app.services.customer_pilot_policy import QuoteSpec, compute_quote, product_name
    since, scope, events = at - ACTIVITY_WINDOW, scope_filters(cfg), []
    via_session = lambda q: (q.join(Session, Session.id == Run.session_id).join(Conversation, Conversation.id == Session.conversation_id)
        .join(Customer, Customer.id == Conversation.customer_id).where(*scope))

    def push(when, kind, cid, name, text):
        events.append({'at': when, 'kind': kind, 'conversation_id': str(cid), 'customer': first_name(name), 'text': text})

    first_sent = (select(Outbound.payload['_payment_id'].astext.label('pid'), func.min(Outbound.created_at).label('at'))
        .where(Outbound.created_at >= since, Outbound.status == 'sent',
            Outbound.payload['_payment_id'].is_not(None)).group_by(text('1')).subquery())  # positional: bound JSON keys differ per occurrence
    for when, amount, number, cid, name in await db.execute(select(first_sent.c.at, Payment.amount, Order.order_number, Conversation.id, Customer.name)
            .join(Payment, Payment.id.cast(String) == first_sent.c.pid).join(Order, Order.id == Payment.order_id)
            .join(Conversation, Conversation.id == Order.conversation_id).join(Customer, Customer.id == Conversation.customer_id)
            .where(*scope).order_by(first_sent.c.at.desc()).limit(MAX_ACTIVITY)):
        push(when, 'payment_request', cid, name, f'Payment request sent: {rupees(rupees_int(amount))} for {number}')
    for o, name in await db.execute(select(Order, Customer.name).join(Conversation, Conversation.id == Order.conversation_id)
            .join(Customer, Customer.id == Order.customer_id).where(*scope, Order.created_at >= since)
            .order_by(Order.created_at.desc()).limit(MAX_ACTIVITY)):
        push(o.created_at, 'order', o.conversation_id, name, f'Order {o.order_number} created: {rupees(rupees_int(o.amount))}'
            + (f' · {o.card_design}' if (o.card_design or '')[:1].isdigit() and ' cards: ' in o.card_design else ''))
    seen = set()
    for run, cid, name in await db.execute(via_session(select(Run, Conversation.id, Customer.name))
            .where(Run.created_at >= since, Run.status == 'sent', Run.quote.is_not(None)).order_by(Run.created_at)):
        key = (cid, run.created_at.astimezone(IST).date())
        if key in seen:
            continue  # First quote per chat per day; requotes are noise here.
        seen.add(key)
        try:
            spec = QuoteSpec.model_validate(run.quote['spec'])
            total = run.quote.get('total_paise') or compute_quote(spec).total_paise
            push(run.created_at, 'quote', cid, name, f'Quoted {rupees(total // 100)} · {product_name(spec)}')
        except (KeyError, TypeError, ValueError):
            continue
    for job, cid, name in await db.execute(select(DesignJob, Conversation.id, Customer.name)
            .join(Session, Session.id == DesignJob.session_id).join(Conversation, Conversation.id == Session.conversation_id)
            .join(Customer, Customer.id == Conversation.customer_id)
            .where(*scope, DesignJob.created_at >= since, DesignJob.status == 'sent').order_by(DesignJob.created_at.desc()).limit(MAX_ACTIVITY)):
        push(job.created_at, 'design', cid, name, 'Design preview delivered')
    sent_at = func.coalesce(Followup.accepted_at, Followup.attempted_at, Followup.due_at)
    for when, purpose, cid, name in await db.execute(select(sent_at, Followup.purpose, Conversation.id, Customer.name)
            .join(Session, Session.id == Followup.session_id).join(Conversation, Conversation.id == Session.conversation_id)
            .join(Customer, Customer.id == Conversation.customer_id)
            .where(*scope, Followup.status == 'sent', sent_at >= since).order_by(sent_at.desc()).limit(MAX_ACTIVITY)):
        push(when, 'followup', cid, name, FOLLOWUP_TEXT.get(purpose, 'Followed up'))
    for e, name in await db.execute(select(Event, Customer.name).join(Conversation, Conversation.id == Event.conversation_id)
            .join(Customer, Customer.id == Conversation.customer_id)
            .where(*scope, Event.created_at >= since, or_(
                Event.from_mode.in_(['auto', 'temporary']) & Event.to_mode.in_(['human_only', 'blocked']),
                (Event.to_mode == 'auto') & (Event.from_mode.in_(['human_only', 'blocked']) | Event.reason.in_(list(ACTIVITY_REASONS)))))
            .order_by(Event.created_at.desc()).limit(MAX_ACTIVITY)):
        if e.to_mode == 'auto':
            push(e.created_at, 'returned', e.conversation_id, name, 'Back with Mira: ' + ACTIVITY_REASONS.get(e.reason, 'returned to Mira'))
        else:
            push(e.created_at, 'handback', e.conversation_id, name, 'Handed to the team: ' + reason_text(e.reason, e.to_mode))
    for run, cid, name in await db.execute(via_session(select(Run, Conversation.id, Customer.name))
            .where(Run.created_at >= since, Run.status.in_(['failed', 'unknown']), Run.error.is_not(None))
            .order_by(Run.created_at.desc()).limit(MAX_ACTIVITY)):
        push(run.created_at, 'failure', cid, name, "Mira's reply failed: " + RUN_ERRORS.get(run.error, run.error.replace('_', ' ')))
    events.sort(key=lambda e: e['at'], reverse=True)
    return [{**e, 'at': iso(e['at'])} for e in events[:MAX_ACTIVITY]]


def stale_query(cfg, cutoff, at):
    """Backlog: open tasks on chats quiet since cutoff. Payment and problem tasks
    stay in their lanes for PROBLEM_WINDOW, so they are never backlog meanwhile."""
    last = Conversation.last_customer_message_at
    return (select(Task.id).join(Session, Session.id == Task.session_id).join(Conversation, Conversation.id == Session.conversation_id)
        .where(*scope_filters(cfg), Task.status.in_(OPEN), or_(last.is_(None), last < cutoff),
            or_(Task.kind.notin_(LANE_TASK_KINDS), last.is_(None), last < at - PROBLEM_WINDOW)))


async def backlog(db, cfg, at):
    ids = stale_query(cfg, at - STALE_AFTER, at).add_columns(Session.conversation_id, Task.created_at).subquery()
    tasks, conversations, oldest = (await db.execute(select(func.count(), func.count(func.distinct(ids.c.conversation_id)),
        func.min(ids.c.created_at)))).one()
    return {'stale_tasks': tasks, 'stale_conversations': conversations, 'oldest_task_at': iso(oldest)}


def request_key(task_id):
    # Deterministic per task, so a retried desk request is the same collaboration request.
    return 'desk-' + UUID(str(task_id)).hex


async def _resolve_one(db, task_id, actor, outcome, *, cutoff=None):
    """Resolve through collaboration.resolve. Returns True when this call resolved it."""
    from app.services import customer_pilot_collaboration as collaboration
    row = (await db.execute(select(Task.status, Session.id, Session.conversation_id)
        .join(Session, Session.id == Task.session_id).where(Task.id == task_id))).first()
    if not row or row[0] not in OPEN:
        return False
    try:
        if cutoff is not None:
            # Re-check staleness under the chat lock; a new message keeps the task open.
            conv, _ = await pilot.lock_session(db, row[1])
            if conv.last_customer_message_at and conv.last_customer_message_at >= cutoff:
                await db.rollback()
                return False
        await collaboration.resolve(db, row[2], actor, task_id, outcome, request_key(task_id))
        return True
    except HTTPException:
        await db.rollback()
        return False


async def resolve_tasks(db, actor, task_ids, note):
    cfg, resolved = await pilot.config(db), 0
    ids = list(dict.fromkeys(UUID(str(t)) for t in task_ids))
    scoped = set(await db.scalars(select(Task.id).join(Session, Session.id == Task.session_id)
        .join(Conversation, Conversation.id == Session.conversation_id).where(*scope_filters(cfg), Task.id.in_(ids))))
    for task_id in ids:
        if task_id in scoped and await _resolve_one(db, task_id, actor, note.strip()):
            resolved += 1
    return {'resolved': resolved, 'skipped': len(ids) - resolved}


async def close_stale(db, actor, older_than_days, note):
    cfg = await pilot.config(db)
    at = pilot.now()
    cutoff = at - timedelta(days=older_than_days)
    ids = list(await db.scalars(stale_query(cfg, cutoff, at).order_by(Task.created_at).limit(MAX_CLOSE)))
    await db.rollback()  # End the read snapshot before taking per-chat locks.
    outcome = f'Closed as stale by {safe(actor.name, 80) or "an admin"}: {note.strip()}'
    closed = 0
    for task_id in ids:
        if await _resolve_one(db, task_id, actor, outcome, cutoff=cutoff):
            closed += 1
    return {'closed': closed}
