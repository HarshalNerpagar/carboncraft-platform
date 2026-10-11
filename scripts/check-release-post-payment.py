#!/usr/bin/env python3
"""Read-only post-verification continuation contract on the actual immutable release."""
import argparse
import json
import os
import subprocess
import tempfile

CHECK = r"""
import asyncio,inspect,json
from sqlalchemy import text
from app.core.database import async_session_maker,engine
from app.services.payment_service import PaymentService
from app.services.order_payment_continuation import schedule,process,record_receipt,KEY
from app.queue.worker import WorkerSettings
from app.queue.tasks import continue_verified_payment_task
from app.schemas.order import OrderResponse
assert 'schedule(' in inspect.getsource(PaymentService.verify_payment)
assert continue_verified_payment_task in WorkerSettings.functions
assert 'post_payment_followup' in OrderResponse.model_fields
assert 'proof_attachment_id' in inspect.signature(PaymentService.verify_payment).parameters
from app.api.website.orders import submit_card_details
source=inspect.getsource(submit_card_details)
assert 'OrderStatus.ADVANCE_RECEIVED' in source and 'order.advance_amount' in source, 'Paid details handoff missing'
async def main():
    async with async_session_maker() as db:
        await db.execute(text('SET TRANSACTION READ ONLY'))
        indexes=set((await db.execute(text("SELECT indexname FROM pg_indexes WHERE schemaname=current_schema() AND tablename='payments'"))).scalars())
        assert 'ix_payments_post_payment_due' in indexes, 'Post-payment recovery index missing'
    await engine.dispose()
    print(json.dumps({'post_payment_contract':'ok','durable_event':True,'database_read_only':True}))
asyncio.run(main())
"""



def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image')
    args=parser.parse_args()
    container=json.loads(subprocess.check_output(['docker','inspect','carboncraft_backend']))[0]
    values=container['Config']['Env']
    if any('\n' in v or '\r' in v for v in values):
        raise SystemExit('Multiline environment requires an explicit release environment')
    with tempfile.NamedTemporaryFile(mode='w',prefix='cc-inbound-',suffix='.env') as env:
        os.chmod(env.name,0o600)
        env.write('\n'.join(values)+'\n');env.flush()
        result=subprocess.run(['docker','run','--rm','-i','--network','container:carboncraft_backend',
            '--env-file',env.name,'--entrypoint','python',args.image,'-'],input=CHECK,text=True)
    raise SystemExit(result.returncode)


if __name__=='__main__':
    main()
