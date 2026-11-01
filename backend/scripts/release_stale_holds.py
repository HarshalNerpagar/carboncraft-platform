"""
Release holds that predate the expiry rule. Prints counts only, never customer data.

Dry run unless --apply is given. Applying stamps an expiry of now on each eligible hold; the normal
handback sweep then returns Mira through every ordinary guard. Needs the founder's OK before --apply.

  docker exec carboncraft_backend python scripts/release_stale_holds.py
  docker exec carboncraft_backend python scripts/release_stale_holds.py --apply
"""
import argparse
import asyncio
import json

from app.core.database import async_session_maker
from app.services import customer_pilot as pilot
from app.services.customer_pilot_release import release


async def main(apply):
    async with async_session_maker() as db:
        counts = await release(db, await pilot.config(db), apply=apply)
        await (db.commit() if apply else db.rollback())
    print(json.dumps({'applied': apply, **counts}, sort_keys=True))


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--apply', action='store_true', help='stamp the expiry; default is a dry run')
    asyncio.run(main(parser.parse_args().apply))
