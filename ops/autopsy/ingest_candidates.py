"""Runs INSIDE the backend container (stdin to `docker exec -i -w /app carboncraft_backend python -`).

The host prepends one line, `PAYLOAD = {...}`, before this file. Each candidate goes through the backend's own
lessons service, so today's rules apply exactly as for the weekly self-review: validate_lesson (amounts, digits,
links, Hermes threat scan, money-topic ban), the duplicate check against every stored lesson (retired included),
then store_review_candidates (status candidate, source self_review, evaluation material in lesson_evals).
Never live. Without PAYLOAD['write'] the transaction is READ ONLY and only the checks run.
Prints one line: AUTOPSY_RESULT <json list>.
"""
import asyncio
import json
import uuid
from types import SimpleNamespace

PAYLOAD = globals().get('PAYLOAD') or {'write': False, 'candidates': [], 'conversations': {}, 'report_id': ''}


async def main():
    from sqlalchemy import select, text
    from app.core.database import async_session_maker
    from app.models.customer_pilot_lessons import PilotLesson
    from app.services import customer_pilot_lessons as lessons
    from app.services.customer_pilot_policy import redact_sensitive_text

    write = PAYLOAD.get('write') is True
    conversations = {k: uuid.UUID(v) for k, v in (PAYLOAD.get('conversations') or {}).items()}
    out = []
    async with async_session_maker() as db:
        if not write:
            await db.execute(text('SET TRANSACTION READ ONLY'))
        for c in PAYLOAD.get('candidates') or []:
            r = {'key': c.get('key'), 'ok': False, 'stored': False, 'reason': ''}
            try:
                situation, lesson, stages = lessons.validate_lesson(c['situation'], c['lesson'], c.get('stages') or [])
            except lessons.LessonRejected as error:
                r['reason'] = error.reason
                out.append(r)
                continue
            if await lessons.duplicate(db, lesson, retired=True):
                r['reason'] = 'duplicate'
                out.append(r)
                continue
            r['ok'] = True
            if write:
                item = SimpleNamespace(situation=situation, lesson=lesson, stages=stages,
                                       case_aliases=list(c.get('case_aliases') or []), evidence=c.get('evidence', ''),
                                       counterexample=c.get('counterexample', ''),
                                       evaluation_scenario=c.get('evaluation_scenario', ''))
                stored = await lessons.store_review_candidates(db, [item], conversations, sanitize=redact_sensitive_text,
                                                               report_id=PAYLOAD.get('report_id'))
                r['stored'] = bool(stored)
                if stored:
                    row = await db.scalar(select(PilotLesson).where(PilotLesson.lesson == lesson, PilotLesson.status == 'candidate')
                                          .order_by(PilotLesson.created_at.desc()).limit(1))
                    r['id'] = str(row.id)[:8] if row else None
            out.append(r)
        if write:
            await db.commit()
        else:
            await db.rollback()
    print('AUTOPSY_RESULT ' + json.dumps(out))


asyncio.run(main())
