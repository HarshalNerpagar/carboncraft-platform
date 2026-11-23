"""Separate background workshop work from decisions that block sales outreach.

Callers hold the pilot session lock when writing. Tasks remain visible to staff;
an open task is neither a completed action nor a change of chat ownership.

A task is also an owed item: it carries a named owner, a due time counted in team
hours, and (set elsewhere) when someone was told and how it closed.
"""
from datetime import datetime, timedelta, timezone
from uuid import uuid4

from sqlalchemy import select

from app.models.customer_pilot import PilotTask as Task

BACKGROUND_KINDS = frozenset({'design_review', 'callback'})
OPEN = ('open', 'in_progress')

IST = timezone(timedelta(hours=5, minutes=30))
TEAM_HOURS = (10, 21)  # IST, start inclusive, end exclusive
BUYING_DUE = timedelta(minutes=10)
DEFAULT_DUE = timedelta(hours=1)
# Who owes the work. customer_pilot_owed_alerts sends each item to this person on WhatsApp.
OWNER_BY_KIND = {'callback': 'hitesh', 'payment_review': 'father', 'order_ready': 'piyush',
    'design_review': 'piyush', 'damage_loss': 'founder', 'urgent_delivery': 'sayali'}
DEFAULT_OWNER = 'sayali'


def sales_effect(kind):
    return 'background' if kind in BACKGROUND_KINDS else 'decision_required'


def owner_for(kind):
    return OWNER_BY_KIND.get(kind, DEFAULT_OWNER)


def team_hours(cfg=None):
    """The configured [start, end) IST window, else the default 10:00-21:00."""
    hours = ((cfg or {}).get('owed_alerts') or {}).get('hours_ist')
    if (isinstance(hours, list) and len(hours) == 2 and all(type(h) is int for h in hours)
        and 0 <= hours[0] < hours[1] <= 24):
        return tuple(hours)
    return TEAM_HOURS


def add_team_time(start, delta, hours=TEAM_HOURS):
    """`start` plus `delta`, counting only minutes inside the team window (IST)."""
    opens, closes = hours
    at, remaining = start.astimezone(IST), delta
    while True:
        opening = at.replace(hour=opens, minute=0, second=0, microsecond=0)
        closing = opening + timedelta(hours=closes - opens)
        if at < opening:
            at = opening
        if at >= closing:
            at = opening + timedelta(days=1)
            continue
        if remaining <= closing - at:
            return (at + remaining).astimezone(timezone.utc)
        remaining -= closing - at
        at = opening + timedelta(days=1)


def buying_signal(session, run, kind):
    """A customer close to paying: hot, warm with buying intent, or a payment claim."""
    if kind == 'payment_review':
        return True
    for lead in ((run.proposal or {}).get('lead') if run else None, session.lead):
        if isinstance(lead, dict) and (lead.get('heat') == 'hot'
            or (lead.get('heat') == 'warm' and lead.get('intent') == 'buying')):
            return True
    return False


async def blocking_tasks(db, session_id):
    return list(await db.scalars(select(Task).where(Task.session_id == session_id,
        Task.status.in_(OPEN), Task.kind.not_in(BACKGROUND_KINDS)).limit(8)))


async def background_tasks(db, session_id, limit=3):
    return list(await db.scalars(select(Task).where(Task.session_id == session_id,
        Task.status.in_(OPEN), Task.kind.in_(BACKGROUND_KINDS))
        .order_by(Task.created_at.desc(), Task.id).limit(min(max(limit, 1), 8))))


def _adopt(task, owner, due):
    """Give an owed item an owner and a clock. The clock only ever moves earlier."""
    if task.owner is None:
        task.owner = owner
    if task.due_at is None or due < task.due_at:
        task.due_at = due


async def record_task(db, session, run, *, kind, title, summary, status='open', resolution_note=None, owner=None):
    """Reuse an open obligation; never close a real task merely to unlock sales.

    Background work has one active thread per kind. The originating task/run
    remains stable and the current run retains the full proposal as evidence.
    Other decisions are deduplicated only for the same kind and normalized title.
    Every task created anywhere goes through here, so each one has an owner and
    a due time. A row written already closed is an audit record, not an owed item.
    ``owner`` overrides the owner by kind for a new item (an existing item keeps its owner).
    """
    now = datetime.now(timezone.utc)
    if status not in OPEN:
        task = Task(id=uuid4(), session_id=session.id, run_id=run.id, kind=kind, title=title,
            summary=summary, status=status, resolution_note=resolution_note, closed_at=now, closed_by='staff')
        db.add(task)
        await db.flush()
        return task
    from app.services import customer_pilot as pilot
    due = add_team_time(now, BUYING_DUE if buying_signal(session, run, kind) else DEFAULT_DUE,
        team_hours(await pilot.config(db)))
    candidates = list(await db.scalars(select(Task).where(Task.session_id == session.id,
        Task.kind == kind, Task.status.in_(OPEN)).order_by(Task.created_at.desc())))
    title_key = ' '.join(title.casefold().split())
    existing = next((t for t in candidates if kind in BACKGROUND_KINDS
        or ' '.join(t.title.casefold().split()) == title_key), None)
    if existing:
        if summary.strip() not in existing.summary:
            # Preserve original request and the latest concrete update. Full
            # history remains in immutable run proposals and customer messages.
            original = existing.summary.split('\nLatest request (run ', 1)[0][:1200]
            existing.summary = f'{original}\nLatest request (run {run.id}): {summary[:1200]}'
        _adopt(existing, owner or owner_for(kind), due)
        return existing
    task = Task(id=uuid4(), session_id=session.id, run_id=run.id, kind=kind,
        title=title, summary=summary, status='open', owner=owner or owner_for(kind), due_at=due)
    db.add(task)
    await db.flush()
    return task


async def record_order_task(db, order_id, *, kind, title, summary, owner=None):
    """Best-effort owed item on the order's chat (its pilot session and latest run). None when the order has no
    pilot chat to hang it on (e.g. a website or sister-brand order); callers log instead. Never raises."""
    import structlog
    from app.models.customer_pilot import PilotRun, PilotSession
    from app.models.order import Order
    try:
        async with db.begin_nested():
            order = await db.get(Order, order_id)
            session = await db.scalar(select(PilotSession).where(PilotSession.conversation_id == order.conversation_id)) \
                if order and order.conversation_id else None
            run = await db.scalar(select(PilotRun).where(PilotRun.session_id == session.id)
                .order_by(PilotRun.created_at.desc()).limit(1)) if session else None
            if session and run:
                return await record_task(db, session, run, kind=kind, title=title, summary=summary, owner=owner)
    except Exception as exc:
        structlog.get_logger(__name__).warning('order_task_failed', kind=kind, error_type=type(exc).__name__)
    return None
