"""Read-only audit; run inside the backend container before the identity migration.

python scripts/audit_phone_identities.py --backup /private/phone-backup.json
The optional backup contains phone identities; keep it private. This script never
writes to the database and never sends a WhatsApp message.
"""
import argparse
import asyncio
import json
import os
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy import text
from app.core.database import async_session_maker
from app.utils.phone_migration import EVIDENCE_QUERY, plan_customer_phones


async def audit(backup=None):
    async with async_session_maker() as db:
        await db.execute(text("SET TRANSACTION READ ONLY"))
        rows = (await db.execute(text(EVIDENCE_QUERY))).mappings().all()
    plan = plan_customer_phones(rows)
    misrouted = [p for p in plan if p['new'][1:] != ('91' + p['old'] if len(p['old']) == 10 else p['old'].lstrip('+'))]
    if backup:
        fd = os.open(backup, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(fd, 'w') as f:
            json.dump([dict(r) for r in rows], f)
    print(json.dumps({'customers_with_phone': len(rows), 'planned_updates': len(plan),
                      'without_inbound_evidence': sum(not r['wamids'] for r in rows),
                      'misrouted_count': len(misrouted),
                      'misrouted_customer_ids': [p['id'] for p in misrouted]}, indent=2))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--backup')
    asyncio.run(audit(parser.parse_args().backup))
