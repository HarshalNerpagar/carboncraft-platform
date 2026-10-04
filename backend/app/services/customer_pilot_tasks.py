"""Separate background workshop work from decisions that block sales outreach.

Callers hold the pilot session lock when writing. Tasks remain visible to staff;
an open task is neither a completed action nor a change of chat ownership.
"""
from uuid import uuid4

from sqlalchemy import select

from app.models.customer_pilot import PilotTask as Task

BACKGROUND_KINDS = frozenset({'design_review', 'callback'})
OPEN = ('open', 'in_progress')


def sales_effect(kind):
    return 'background' if kind in BACKGROUND_KINDS else 'decision_required'


async def blocking_tasks(db, session_id):
    return list(await db.scalars(select(Task).where(Task.session_id == session_id,
        Task.status.in_(OPEN), Task.kind.not_in(BACKGROUND_KINDS)).limit(8)))


async def background_tasks(db, session_id, limit=3):
    return list(await db.scalars(select(Task).where(Task.session_id == session_id,
        Task.status.in_(OPEN), Task.kind.in_(BACKGROUND_KINDS))
        .order_by(Task.created_at.desc(), Task.id).limit(min(max(limit, 1), 8))))


async def record_task(db, session, run, *, kind, title, summary):
    """Reuse an open obligation; never close a real task merely to unlock sales.

    Background work has one active thread per kind. The originating task/run
    remains stable and the current run retains the full proposal as evidence.
    Other decisions are deduplicated only for the same kind and normalized title.
    """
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
        return existing
    task = Task(id=uuid4(), session_id=session.id, run_id=run.id, kind=kind,
        title=title, summary=summary, status='open')
    db.add(task)
    await db.flush()
    return task
