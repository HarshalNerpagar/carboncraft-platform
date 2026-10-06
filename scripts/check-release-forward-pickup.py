"""Read-only pickup schema/route preflight from the actual immutable image."""
import argparse
import json
import os
import subprocess
import tempfile

CHECK = r'''
import asyncio,json,re
from sqlalchemy import text
from app.core.database import async_session_maker,engine
from app.models.shiprocket_pickup import ShiprocketPickupIntent,ShiprocketPickupStep,ShiprocketOtpReservation
from app.models.shiprocket_pickup_receipt import ShiprocketPickupReceipt
from app.models.shiprocket_pickup_tracking import ShiprocketPickupTrackingEvent
from app.models.order import Order
from app.api.website.forward_pickups import router
from app.services.shiprocket_pickup_service import view
async def main():
 async with async_session_maker() as db:
  await db.execute(text('SET TRANSACTION READ ONLY'))
  for model in (ShiprocketPickupIntent,ShiprocketPickupStep,ShiprocketOtpReservation,ShiprocketPickupReceipt,ShiprocketPickupTrackingEvent,Order):
   actual=set((await db.execute(text("SELECT column_name FROM information_schema.columns WHERE table_schema=current_schema() AND table_name=:name"),{'name':model.__tablename__})).scalars())
   assert set(model.__table__.columns.keys()) <= actual, 'Incomplete pickup schema: '+model.__tablename__
  indexes=set((await db.execute(text("SELECT indexname FROM pg_indexes WHERE tablename='shiprocket_pickup_intents'"))).scalars())
  assert 'uq_shiprocket_pickup_active_trial' in indexes
  predicate = await db.scalar(text("SELECT pg_get_expr(indpred, indrelid) FROM pg_index WHERE indexrelid='uq_shiprocket_pickup_active_trial'::regclass"))
  expected = next(index for index in ShiprocketPickupIntent.__table__.indexes if index.name == 'uq_shiprocket_pickup_active_trial')
  expected_states = set(re.findall(r"'([^']+)'", str(expected.dialect_options['postgresql']['where'])))
  assert expected_states <= set(re.findall(r"'([^']+)'", predicate)), 'Pickup trial index is older than the candidate model'
  constraints=set((await db.execute(text("SELECT conname FROM pg_constraint WHERE conrelid='shiprocket_pickup_steps'::regclass AND contype='u'"))).scalars())
  assert 'uq_shiprocket_pickup_step' in constraints
  for table, required in [('orders', {'ck_order_card_quantity'}), ('shiprocket_pickup_receipts', {'ck_shiprocket_pickup_receipt_cards'}), ('shiprocket_pickup_tracking_events', {'uq_shiprocket_pickup_tracking_fingerprint','ck_shiprocket_pickup_tracking_source'})]:
   found=set((await db.execute(text("SELECT conname FROM pg_constraint WHERE conrelid=CAST(:table AS regclass)"), {'table':table})).scalars())
   assert required <= found, 'Incomplete pickup constraints: '+table
 assert any(route.path.endswith('/otp/verify') for route in router.routes)
 from app.services.shiprocket_pickup_notifications import process_due, record_receipt
 from app.services.customer_pilot_pickup_context import context
 from app.api.admin.forward_pickups import router as admin_router
 assert any(route.path.endswith('/receipt') for route in admin_router.routes)
 await engine.dispose()
 print(json.dumps({'forward_pickup_schema':'ok','token_routes':True,'database_read_only':True}))
asyncio.run(main())
'''


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image')
    args = parser.parse_args()
    container = json.loads(subprocess.check_output(['docker','inspect','carboncraft_backend'],text=True))[0]
    values = container['Config']['Env']
    if any('\n' in value or '\r' in value for value in values):
        raise SystemExit('Multiline environment cannot be represented safely')
    with tempfile.NamedTemporaryFile(mode='w',prefix='cc-pickup-preflight-',suffix='.env') as env:
        os.chmod(env.name,0o600)
        env.write('\n'.join(values)+'\n');env.flush()
        result = subprocess.run(['docker','run','--rm','-i','--network','container:carboncraft_backend',
            '--env-file',env.name,'--entrypoint','python',args.image,'-'],input=CHECK,text=True)
    raise SystemExit(result.returncode)
