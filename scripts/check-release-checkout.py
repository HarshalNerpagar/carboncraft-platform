#!/usr/bin/env python3
"""Read-only checkout contract preflight for an immutable backend release image.

Run before replacing API, queue worker or scheduler, including scoped overlays:
    python3 scripts/check-release-checkout.py IMAGE

The checker is host-owned deliberately: a stale image cannot pass by omitting
its own feature checker. It never creates a provider order, receipt or customer.
"""
import argparse
import json
import os
import subprocess
import tempfile


CHECK = r'''
import asyncio, inspect, json
from sqlalchemy import text
from app.api.website import orders, events
from app.api.webhooks import razorpay
from app.models.journey_checkout import JourneyCheckoutIntent
from app.models.website_event import WebsiteEvent
from app.services import journey_checkout
from app.schemas.journey import clean_journey
from app.core.database import async_session_maker, engine

assert 'journey_context' in orders.WebsiteOrderCreate.model_fields
assert {'event_id','occurred_at','journey_context'} <= set(events.BeaconEvent.model_fields)
assert {'event_id','occurred_at'} <= set(WebsiteEvent.__table__.columns.keys())
assert 'journey_touch' in events.ALLOWED_EVENTS
for func, tokens in [
    (orders.create_razorpay_order_for_checkout, ['journey_checkout.prepare','journey_checkout.bind_provider','journey_intent_id']),
    (orders.create_website_order, ['journey_checkout.restore_callback_cart','journey_checkout.link_order']),
    (razorpay._capture_website_order, ['journey_checkout.recover','journey_checkout.link_order']),
    (events.ingest_events, ['clean_journey','on_conflict_do_nothing']),
]:
    source = inspect.getsource(func)
    assert all(token in source for token in tokens), 'Checkout integration missing: '+func.__name__

async def main():
    async with async_session_maker() as db:
        await db.execute(text('SET TRANSACTION READ ONLY'))
        cols = set((await db.execute(text("SELECT column_name FROM information_schema.columns WHERE table_schema=current_schema() AND table_name='journey_checkout_intents'"))).scalars())
        assert set(JourneyCheckoutIntent.__table__.columns.keys()) <= cols, 'Durable intent schema incomplete'
        eventcols = set((await db.execute(text("SELECT column_name FROM information_schema.columns WHERE table_schema=current_schema() AND table_name='website_events'"))).scalars())
        assert {'event_id','occurred_at'} <= eventcols, 'Event schema incomplete'
        constraints = set((await db.execute(text("SELECT conname FROM pg_constraint WHERE conrelid IN ('journey_checkout_intents'::regclass,'website_events'::regclass) AND contype='u'"))).scalars())
        assert {'uq_journey_checkout_request','uq_website_event_producer','journey_checkout_intents_provider_order_id_key'} <= constraints, 'Checkout uniqueness schema incomplete'
    await engine.dispose()
    print(json.dumps({'checkout_contract':'ok','durable_intents':True,'event_replay':True,'database_read_only':True}))
asyncio.run(main())
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('image')
    parser.add_argument('--container', default='carboncraft_backend')
    args = parser.parse_args()
    container = json.loads(subprocess.check_output(['docker', 'inspect', args.container]))[0]
    values = container['Config']['Env']
    if any('\n' in value or '\r' in value for value in values):
        raise SystemExit('Multiline environment is not supported by env-file; use a reviewed release environment.')
    with tempfile.NamedTemporaryFile(mode='w', prefix='carboncraft-checkout-', suffix='.env') as env:
        os.chmod(env.name, 0o600)
        env.write('\n'.join(values) + '\n')
        env.flush()
        result = subprocess.run(['docker', 'run', '--rm', '-i', '--network', 'container:' + args.container,
            '--env-file', env.name, '--entrypoint', 'python', args.image, '-'], input=CHECK, text=True)
    raise SystemExit(result.returncode)


if __name__ == '__main__':
    main()
