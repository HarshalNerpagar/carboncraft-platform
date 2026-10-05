"""Controlled operator CLI. prepare reserves one AWB; submit makes ONE request.

A forward consignment with customer origin is experimental, not confirmed reverse
collection. No WhatsApp notification, automated retries or outbound order changes.
"""
import argparse
import asyncio
import json
from pathlib import Path
from uuid import UUID
from sqlalchemy import select
from sqlalchemy.orm import undefer
from app.core.database import async_session_maker
from app.models.dtdc_pickup import DtdcPickupAttempt
from app.schemas.dtdc import OutboundParcel
from app.services import dtdc_pickup_service as service

async def run(args):
    async with async_session_maker() as db:
        if args.action == 'prepare':
            if not args.order or not args.approval_note or not args.declared_value:
                raise SystemExit('prepare requires --order, --approval-note and --declared-value')
            attempt = await service.prepare(db, args.order, OutboundParcel(declared_value=args.declared_value,
                weight_kg=args.weight, length_cm=args.length, width_cm=args.width, height_cm=args.height), args.approval_note)
        else:
            if not args.id:
                raise SystemExit('--id is required')
            attempt = await getattr(service, args.action)(db, UUID(args.id))
        print(json.dumps(dict(id=str(attempt.id), awb=attempt.awb, state=attempt.state,
            tracking_status=(attempt.tracking or {}).get('status'), error=attempt.error)))
        if args.output:
            dest = Path(args.output); dest.mkdir(parents=True, exist_ok=True, mode=0o700)
            record = dict(id=str(attempt.id), awb=attempt.awb, state=attempt.state, payload=attempt.payload,
                response=attempt.response, tracking=attempt.tracking, error=attempt.error)
            p=dest/'evidence.json'; p.write_text(json.dumps(record,indent=2)); p.chmod(0o600)
            attempt = await db.scalar(select(DtdcPickupAttempt).where(DtdcPickupAttempt.id==attempt.id)
                .options(undefer(DtdcPickupAttempt.label_pdf)).execution_options(populate_existing=True))
            if attempt.label_pdf:
                p=dest/'label.pdf'; p.write_bytes(attempt.label_pdf); p.chmod(0o600)

if __name__ == '__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('action', choices=['prepare','submit','refresh'])
    p.add_argument('--order'); p.add_argument('--approval-note'); p.add_argument('--id'); p.add_argument('--output')
    p.add_argument('--declared-value'); p.add_argument('--weight',default='0.3')
    p.add_argument('--length',default='15'); p.add_argument('--width',default='10'); p.add_argument('--height',default='5')
    asyncio.run(run(p.parse_args()))
