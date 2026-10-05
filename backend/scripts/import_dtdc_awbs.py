"""Import an explicitly assigned CSV (awb,state) without resetting existing allocations.
Usage: python scripts/import_dtdc_awbs.py /path/to/assigned.csv
7D is B2C SMART EXPRESS (surface); 7X is B2C PRIORITY (air).
Only available/used states are accepted; no range expansion is performed.
"""
import asyncio
import csv
import re
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from sqlalchemy.dialects.postgresql import insert
from app.core.config import settings
from app.core.database import async_session_maker
from app.models.dtdc import DtdcAwb


async def main(filename):
    with open(filename, newline='') as f:
        rows = list(csv.DictReader(f))
    seen = set()
    values = []
    for row in rows:
        awb, state = row.get('awb', '').strip(), row.get('state', '').strip()
        if not re.fullmatch(r'7[DX][0-9]{9}', awb) or state not in ('available', 'used') or awb in seen:
            raise ValueError('Invalid or duplicate AWB/state in CSV; nothing imported')
        seen.add(awb)
        values.append(dict(awb=awb, state=state, customer_code=settings.dtdc_customer_code, service_code='B2C SMART EXPRESS' if awb.startswith('7D') else 'B2C PRIORITY'))
    if not values:
        raise ValueError('No dockets in CSV')
    async with async_session_maker() as db:
        result = await db.execute(insert(DtdcAwb).values(values).on_conflict_do_nothing().returning(DtdcAwb.awb))
        count = len(result.scalars().all())
        await db.commit()
    print(f'Imported {count} new dockets; {len(values) - count} existing allocations unchanged')


if __name__ == '__main__':
    asyncio.run(main(sys.argv[1]))
