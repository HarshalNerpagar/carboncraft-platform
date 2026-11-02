"""
Return specific chats from a safe block to Mira. Prints a status per chat, never customer data.

Dry run unless --apply is given. A chat is acted on only when it sits in one of the blocks that end by themselves
(handback.SAFE_BLOCK) and passes every refusal the staff Continue button applies (runtime readiness, opt-outs,
uncertain sends, scope, an unfinished action). It then goes through handback.resume(recover_pending=True), so an
unanswered customer turn that left nothing behind is queued once and nothing else is replayed. A chat the
resume declines is left exactly as it was. At most 10 chats per run.

  docker exec carboncraft_backend python scripts/mira_resume_chats.py --session 1a2b3c4d
  docker exec carboncraft_backend python scripts/mira_resume_chats.py --session 1a2b3c4d 5e6f7a8b --apply
"""
import argparse
import asyncio
import json
import re
import sys

from sqlalchemy import String, cast, select

from app.core.database import async_session_maker
from app.models import Conversation
from app.models.customer_pilot import PilotSession as Session
from app.services import customer_pilot as pilot
from app.services import customer_pilot_handback as handback
from app.services.customer_pilot_fallback import fresh_ready

MAX_SESSIONS = 10
PREFIX = re.compile(r'^[0-9a-f-]{6,36}$')


async def refusal(db, cfg, conv, session):
    """Why this chat must not be resumed here, or None. Read only; the same rules run again under the lock."""
    current = handback.state(session)
    if current.get('mode') != 'blocked' or session.owner != 'human' or session.status == 'stopped':
        return 'not_in_a_block'
    if current.get('reason') not in handback.SAFE_BLOCK:
        return 'block_does_not_end_by_itself'
    if not handback.enabled(cfg):
        return 'handback_disabled'
    health = cfg.get('runtime_health') or {}
    if pilot.runtime_blocked(cfg) or health.get('state') in {'usage_limit', 'authentication'}:
        return 'runtime_not_ready'
    if current['reason'] in handback.NEEDS_READY and not fresh_ready(cfg):
        return 'runtime_not_confirmed_ready'
    if await handback.continuation_blocker(db, conv, session, cfg):
        return 'continuation_refused'
    return None


async def one(db, cfg, prefix, apply):
    ids = list(await db.scalars(select(Session.id).where(cast(Session.id, String).like(prefix + '%')).limit(2)))
    if len(ids) != 1:
        return 'not_found' if not ids else 'ambiguous_prefix'
    try:
        if apply:  # Conversation then Session, like every other writer.
            conv, session = await pilot.lock_session(db, ids[0])
        else:
            session = await db.get(Session, ids[0])
            conv = await db.get(Conversation, session.conversation_id)
        why = await refusal(db, cfg, conv, session)
        if why:
            await db.rollback()
            return 'refused:' + why
        if not apply:
            await db.rollback()
            return 'would_resume'
        if not await handback.resume(db, conv, session, cfg, reason='operator_resume', recover_pending=True):
            await db.rollback()  # resume may have re-blocked the chat for review; leave it as it was
            return 'refused:resume_declined'
        outcome = handback.state(session).get('last_pending_outcome')
        await db.commit()
        return 'resumed:' + str(outcome)
    except Exception as exc:
        await db.rollback()
        return 'error:' + type(exc).__name__


async def main(prefixes, apply):
    results = {}
    async with async_session_maker() as db:
        cfg = await pilot.config(db)
        for prefix in prefixes:
            results[prefix] = await one(db, cfg, prefix, apply)
        await db.rollback()
    print(json.dumps({'applied': apply, 'sessions': results}, sort_keys=True))


def parse(argv=None):
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--session', action='extend', nargs='+', required=True, metavar='UUID_PREFIX',
        help='first 6 or more characters of a pilot session id; up to %d' % MAX_SESSIONS)
    parser.add_argument('--apply', action='store_true', help='resume the chats; default is a dry run')
    args = parser.parse_args(argv)
    wanted = list(dict.fromkeys(p.lower() for p in args.session))
    if len(wanted) > MAX_SESSIONS:
        sys.exit('Refusing to act on more than %d sessions' % MAX_SESSIONS)
    if not all(PREFIX.match(p) for p in wanted):
        sys.exit('Each --session must be 6 to 36 hex characters (a session id or its start)')
    return wanted, args.apply


if __name__ == '__main__':
    asyncio.run(main(*parse()))
