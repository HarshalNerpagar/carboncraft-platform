#!/usr/bin/env python3
"""Read-only durable inbound-media contract on the actual immutable release."""
import argparse
import json
import os
import subprocess
import tempfile

CHECK = r"""
import asyncio, inspect, json
from sqlalchemy import text
from app.core.database import async_session_maker, engine
from app.models.whatsapp_webhook import WhatsAppWebhookInbox
from app.schemas.message import WhatsAppContext
from app.api.webhooks.whatsapp import receive_webhook
from app.queue.tasks import process_whatsapp_webhook_task
from app.queue.worker import WorkerSettings
from app.services.whatsapp_webhook_inbox import recover_whatsapp_webhooks_task
assert not WhatsAppContext.model_fields['id'].is_required()
assert {'forwarded','frequently_forwarded'} <= set(WhatsAppContext.model_fields)
assert 'receipt_id' in inspect.signature(process_whatsapp_webhook_task).parameters
assert any(job.coroutine is recover_whatsapp_webhooks_task for job in WorkerSettings.cron_jobs)
source=inspect.getsource(receive_webhook)
assert source.index('inbox.receive(body)') < source.index('WhatsAppWebhookPayload.model_validate(body)')
async def main():
    async with async_session_maker() as db:
        await db.execute(text('SET TRANSACTION READ ONLY'))
        cols=set((await db.execute(text("SELECT column_name FROM information_schema.columns WHERE table_schema=current_schema() AND table_name='whatsapp_webhook_inbox'"))).scalars())
        assert set(WhatsAppWebhookInbox.__table__.columns.keys()) <= cols, 'Webhook inbox schema missing'
        indexes=set((await db.execute(text("SELECT indexname FROM pg_indexes WHERE schemaname=current_schema() AND tablename='whatsapp_webhook_inbox'"))).scalars())
        assert {'whatsapp_webhook_inbox_pkey','ix_whatsapp_webhook_inbox_recovery','ix_whatsapp_webhook_inbox_cleanup'} <= indexes
    await engine.dispose()
    print(json.dumps({'whatsapp_inbound_contract':'ok','forwarded_context':True,'durable_recovery':True,'database_read_only':True}))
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
