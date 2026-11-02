"""One-off release of holds that were made before holds had an end. Counts only, dry run by default.

Applying does not return Mira itself. It stamps an expiry of "now" on each eligible hold, and the
normal handback sweep then returns it through every ordinary guard: opt-out, uncertain sends,
recent human activity, runtime readiness, and the 23 hour reply window. Payment disputes, damage or urgent
delivery reports, chats with an order or a payment, and holds a person typed a reason for are never touched.
"""
from datetime import timedelta
from uuid import UUID

from sqlalchemy import select

from app.models import Conversation
from app.models.conversation import ConversationStatus
from app.models.customer_pilot import PilotSession as Session
from app.services import customer_pilot as pilot
from app.services import customer_pilot_handback as handback

CATEGORIES = ('holds_without_end', 'blocked_safe', 'human_only_requested', 'released', 'reply_would_go_out',
    'skipped_blocked_other', 'skipped_typed_hold', 'skipped_payment', 'skipped_closed', 'skipped_recent_human')


async def classify(db, session, conv, at):
    """Which bucket a hold falls in, and the state key an eligible one would get an expiry on."""
    current = handback.state(session)
    kind = current.get('mode')
    if kind not in {'human_only', 'blocked'} or session.owner != 'human' or session.handback_due_at is not None:
        return None, None
    reason = str(current.get('reason') or '')
    if conv.status == ConversationStatus.CLOSED:
        return 'skipped_closed', None
    # The same rule the sweep applies when a requested hold ends: disputes, damage, urgent delivery, any order.
    if await handback.stays_with_person(db, conv, session, reason, wide=kind == 'human_only'):
        return 'skipped_payment', None
    if kind == 'blocked' and reason not in handback.SAFE_BLOCK:
        return 'skipped_blocked_other', None
    if kind == 'human_only' and reason != 'customer_requested_human':
        return 'skipped_typed_hold', None
    active = handback.moment(current.get('human_activity_at'))
    if active and at - active < timedelta(seconds=handback.HUMAN_SECONDS):
        return 'skipped_recent_human', None
    return ('blocked_safe', 'block_until') if kind == 'blocked' else ('human_only_requested', 'hold_until')


async def release(db, cfg, *, apply=False, at=None, limit=2000):
    at = at or handback.utcnow()
    counts = dict.fromkeys(CATEGORIES, 0)
    try:
        channel_id, brand_id = UUID(cfg['channel_id']), UUID(cfg['brand_id'])
    except (KeyError, TypeError, ValueError):
        return counts
    rows = (await db.execute(select(Session.id, Session.conversation_id).join(Conversation, Conversation.id == Session.conversation_id)
        .where(Session.owner == 'human', Session.status != 'stopped', Session.handback_due_at.is_(None),
            Conversation.channel_id == channel_id, Conversation.brand_id == brand_id)
        .order_by(Session.last_inbound_at.nullslast()).limit(limit))).all()
    for sid, cid in rows:
        if apply:
            await db.commit()  # One chat at a time, Conversation then Session, like every other writer.
            conv, session = await pilot.lock_session(db, sid)
        else:
            session, conv = await db.get(Session, sid), await db.get(Conversation, cid)
        bucket, key = await classify(db, session, conv, at)
        if bucket is None:
            continue
        counts['holds_without_end'] += 1
        counts[bucket] += 1
        if key:
            counts['reply_would_go_out'] += bool(session.last_inbound_at and session.last_inbound_at >= at - timedelta(hours=23))
            if apply:
                current = handback.state(session)
                current[key] = at.isoformat()
                handback._schedule(session, current)
                counts['released'] += 1
    return counts
