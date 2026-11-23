"""Cold storage for Mira's self-review state, kept out of the hot customer_pilot config row.

The hot row (system_settings id 1, column customer_pilot) is read on every claim, status poll and outbox row.
The self-review's report history (learning_review, about 91 KB of a 97 KB row) is read once a week. It lives
here instead, with each review candidate's evaluation material (lesson_evals).

system_settings is a single-row table of typed columns, so a new column would need a migration. The cold state
therefore uses a second row (id COLD_ID) of the same table, in the same customer_pilot JSONB column. Every other
reader selects id 1 explicitly (settings_service, customer_pilot.config, raw SQL in scripts), so nothing else sees it.

Read-through: until scripts/mira_move_learning_review.py has run, a cold row without learning_review falls back
to the hot row's copy. The first write lands in the cold row, and from then on the hot copy is ignored.
"""
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.models import SystemSettings

HOT_ID, COLD_ID = 1, 2
EVALS_KEEP = 200  # candidates' evaluation material kept, newest first; about 2 KB each


async def hot_config(db):
    value = (await db.execute(select(SystemSettings.customer_pilot).where(SystemSettings.id == HOT_ID))).scalar_one_or_none()
    return dict(value) if isinstance(value, dict) else {}


async def cold_row(db, *, lock=False):
    """The cold row. With lock it is created on first use and held FOR UPDATE until the caller commits."""
    await db.flush()  # the fresh read below must not discard a change this session has not flushed yet
    statement = select(SystemSettings).where(SystemSettings.id == COLD_ID).execution_options(populate_existing=True)
    if lock:
        statement = statement.with_for_update()
    row = await db.scalar(statement)
    if row is None and lock:
        try:
            async with db.begin_nested():
                db.add(SystemSettings(id=COLD_ID, customer_pilot={}))
        except IntegrityError:
            pass  # another writer created it first; the locked read below waits for it
        row = await db.scalar(statement)
    return row


def value_of(row):
    return dict(row.customer_pilot) if row is not None and isinstance(row.customer_pilot, dict) else {}


def state_from(cold, hot):
    """learning_review from the cold copy, or from the hot row until the cold copy exists."""
    return dict((cold['learning_review'] if 'learning_review' in cold else hot.get('learning_review')) or {})


async def review_state(db, hot=None):
    """learning_review for readers (dashboard, weekly scripts). No lock."""
    return state_from(value_of(await cold_row(db)), await hot_config(db) if hot is None else hot)


async def locked_review(db):
    """(cold row, hot config, learning_review) with the cold row locked. None for the row when nothing is configured.

    Writers to learning_review serialise on the cold row, never on the hot one, so a weekly review no longer
    holds the lock every claim and poll needs.
    """
    hot = await hot_config(db)
    if not hot:
        return None, {}, {}
    row = await cold_row(db, lock=True)
    return row, hot, state_from(value_of(row), hot)


def save_review(row, state):
    """Write learning_review into the cold row. The caller commits."""
    row.customer_pilot = {**value_of(row), 'learning_review': state}


async def store_lesson_evals(db, evals):
    """Keep each review candidate's evidence, counterexample and evaluation scenario beside its lesson id.

    evals: {lesson_id: {...}}. The caller commits. Oldest entries go first beyond EVALS_KEEP.
    """
    if not evals:
        return
    row = await cold_row(db, lock=True)
    current = value_of(row)
    stamp = datetime.now(timezone.utc).isoformat()
    kept = {**(current.get('lesson_evals') or {}), **{str(k): {**v, 'stored_at': v.get('stored_at') or stamp} for k, v in evals.items()}}
    if len(kept) > EVALS_KEEP:
        kept = dict(sorted(kept.items(), key=lambda item: (item[1].get('stored_at') or '', item[0]))[-EVALS_KEEP:])
    row.customer_pilot = {**current, 'lesson_evals': kept}


async def lesson_evals(db):
    """{lesson_id: evaluation material} for every stored candidate."""
    return dict(value_of(await cold_row(db)).get('lesson_evals') or {})
