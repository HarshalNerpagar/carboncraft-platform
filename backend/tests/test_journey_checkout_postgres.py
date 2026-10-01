"""Durable intent and replay boundaries on an isolated PostgreSQL database.
No gateway operations or customer sends. Requires *_journey_backend_test_20261001.
"""
import asyncio
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from uuid import uuid4
import pytest
import pytest_asyncio
from sqlalchemy import select, func, update
from app.core.database import engine, async_session_maker
from app.models import Brand, Customer, Order, WebsiteEvent
from app.models.journey_checkout import JourneyCheckoutIntent as Intent
from app.schemas.journey import clean_journey
from app.services import journey_checkout as service
from app.api.website import events

ISOLATED = bool(engine.url.database and engine.url.database.endswith('_journey_backend_test_20261001'))
pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not ISOLATED, reason='Disposable journey database required')]

@pytest_asyncio.fixture
async def brand():
    assert ISOLATED
    async with async_session_maker() as db:
        row = Brand(slug='journey-'+uuid4().hex[:15], name='Synthetic journey')
        db.add(row)
        await db.commit()
        yield row
    await engine.dispose()

def context():
    session = str(uuid4())
    return {'schema_version':1,'session_id':session,'checkout_key':str(uuid4()),
        'collection_mode':'session','touches':[{'event_id':str(uuid4()),'session_id':session,
            'occurred_at':datetime.now(timezone.utc).isoformat(),'ad_id':'12345','landing_path':'/designs?secret=discard'}]}

def cart():
    return {'product':{'name':'Synthetic'},'journey_context':context(),'acquisition':{'ad_id':'original'}}

def provider(row, **changes):
    return {'id':'order_'+uuid4().hex, 'amount':100000,'currency':'INR',
        'notes':{'journey_intent_id':str(row.id)}} | changes

async def prepared(brand, payload=None):
    async with async_session_maker() as db:
        return (await service.prepare(db,brand.id,payload or cart(),100000,'INR'))[0]

async def test_prepared_commit_survives_connection_loss_and_sanitizes(brand):
    row = await prepared(brand)
    async with async_session_maker() as db:
        saved = await db.get(Intent,row.id)
        assert saved.state == 'creating' and saved.provider_order_id is None
        assert saved.context['touches'][0]['landing_path'] == '/designs'
        assert saved.cart['acquisition']['ad_id'] == 'original'

async def test_concurrent_same_attempt_allows_only_one_provider_create(brand):
    payload=cart()
    async def create():
        async with async_session_maker() as db:
            try:
                return (await service.prepare(db,brand.id,payload,100000,'INR'))[1]
            except service.IntentConflict:
                return 'conflict'
    assert sorted(await asyncio.gather(create(),create()),key=str) == [True,'conflict']
    async with async_session_maker() as db:
        assert await db.scalar(select(func.count()).select_from(Intent).where(Intent.brand_id==brand.id)) == 1

async def test_bound_attempt_retries_return_same_provider_order(brand):
    payload=cart(); row=await prepared(brand,payload); source=provider(row)
    async with async_session_maker() as db:
        await service.bind_provider(db,row.id,brand.id,source)
    async with async_session_maker() as db:
        reused,create=await service.prepare(db,brand.id,payload,100000,'INR')
        assert not create and reused.provider_order_id==source['id']

async def test_same_key_changed_cart_rejected(brand):
    payload=cart();await prepared(brand,payload)
    changed=deepcopy(payload);changed['product']['name']='Changed'
    async with async_session_maker() as db:
        with pytest.raises(service.IntentConflict):await service.prepare(db,brand.id,changed,100000,'INR')

@pytest.mark.parametrize('change',[{'amount':100001},{'currency':'AED'},{'notes':{}},{'id':'untrusted'}])
async def test_provider_binding_requires_exact_receipt_context(brand,change):
    row=await prepared(brand)
    async with async_session_maker() as db:
        with pytest.raises(service.IntentConflict):await service.bind_provider(db,row.id,brand.id,provider(row,**change))

async def test_provider_binding_rejects_other_brand_and_rebinding(brand):
    row=await prepared(brand);source=provider(row)
    async with async_session_maker() as db:
        with pytest.raises(service.IntentConflict):await service.bind_provider(db,row.id,uuid4(),source)
    async with async_session_maker() as db:
        await service.bind_provider(db,row.id,brand.id,source)
        with pytest.raises(service.IntentConflict):await service.bind_provider(db,row.id,brand.id,provider(row))

async def test_webhook_note_recovers_uncertain_create_without_redis_after_48h(brand):
    row=await prepared(brand); source=provider(row)
    async with async_session_maker() as db:
        await db.execute(update(Intent).where(Intent.id==row.id).values(created_at=datetime.now(timezone.utc)-timedelta(days=4)))
        await db.commit()
    async with async_session_maker() as db:
        recovered=await service.recover(db,brand.id,source)
        assert recovered.id==row.id and recovered.cart['acquisition']['ad_id']=='original'
        assert recovered.context['touches'][0]['ad_id']=='12345'
        assert recovered.provider_order_id==source['id']

async def test_legacy_provider_order_without_note_does_not_invent_intent(brand):
    async with async_session_maker() as db:
        assert await service.recover(db,brand.id,{'id':'order_legacy','notes':{}}) is None

async def test_same_provider_cannot_bind_two_intents(brand):
    from sqlalchemy.exc import IntegrityError
    a=await prepared(brand);b=await prepared(brand);source=provider(a)
    async with async_session_maker() as db:await service.bind_provider(db,a.id,brand.id,source)
    async with async_session_maker() as db:
        with pytest.raises(IntegrityError):await service.bind_provider(db,b.id,brand.id,{**source,'notes':{'journey_intent_id':str(b.id)}})

async def test_invalid_optional_context_never_becomes_identity(brand):
    payload=cart();payload['journey_context']['customer_id']='claimed';payload['journey_context']['touches'][0]['phone']='not retained'
    row=await prepared(brand,payload)
    assert 'customer_id' not in row.context and 'phone' not in row.context['touches'][0]
    assert clean_journey({'schema_version':1,'session_id':'no-storage'}) is None
    bad=context();bad['touches'][0]['occurred_at']='2099-01-01T00:00:00Z'
    assert clean_journey(bad) is None
    bad=context();bad['touches']*=2
    assert clean_journey(bad) is None

async def test_order_link_idempotent_and_cross_order_rejected(brand):
    row=await prepared(brand);source=provider(row)
    async with async_session_maker() as db:
        await service.bind_provider(db,row.id,brand.id,source)
        customer=Customer(name='Synthetic',phone=None);db.add(customer);await db.flush()
        order=Order(customer_id=customer.id,brand_id=brand.id,razorpay_order_id=source['id'],
            amount=2999,subtotal=2999,advance_amount=1000,currency='INR',card_type='matte_black')
        db.add(order);await db.commit()
        await service.link_order(db,row,order)
        await service.link_order(db,row,order)
        assert (await db.get(Intent,row.id)).order_id==order.id
        with pytest.raises(service.IntentConflict):await service.link_order(db,row,
            SimpleNamespace(id=uuid4(),brand_id=brand.id,razorpay_order_id=source['id'],currency='INR'))

async def test_browser_event_replay_dedupes_and_legacy_events_remain_distinct(brand,monkeypatch):
    async def no_live(*args):pass
    monkeypatch.setattr(events,'_bump_live_session',no_live)
    identifier=uuid4()
    event={'event':'journey_touch','event_id':identifier,'occurred_at':datetime.now(timezone.utc),
        'session_id':str(uuid4()),'journey_context':context()}
    batch=events.BeaconBatch(events=[event,event],ua='Mozilla real browser')
    async with async_session_maker() as db:
        result=await events.ingest_events(batch,db,brand)
        assert result['stored']==1
        row=await db.scalar(select(WebsiteEvent).where(WebsiteEvent.brand_id==brand.id))
        assert row.occurred_at and row.meta['journey_context']['touches'][0]['ad_id']=='12345'
        assert 'customer_id' not in row.meta['journey_context']
        legacy=events.BeaconBatch(events=[{'event':'page_view','session_id':str(uuid4())}]*2,ua='Mozilla real browser')
        assert (await events.ingest_events(legacy,db,brand))['stored']==2

async def test_webhook_interleaving_links_order_created_between_checks(brand, monkeypatch):
    """Browser committed Order but crashed before intent link; webhook repairs edge."""
    from app.api.webhooks import razorpay as webhook
    import razorpay
    from unittest.mock import AsyncMock
    row=await prepared(brand);source=provider(row)
    async with async_session_maker() as db:
        await service.bind_provider(db,row.id,brand.id,source)
        customer=Customer(name='Synthetic');db.add(customer);await db.flush()
        order=Order(customer_id=customer.id,brand_id=brand.id,razorpay_order_id=source['id'],
            amount=2999,subtotal=2999,advance_amount=1000,currency='INR',card_type='matte_black')
        db.add(order);await db.commit()
        real_execute=db.execute
        first=True
        async def interleaved(statement,*args,**kwargs):
            nonlocal first
            if first:
                first=False
                return SimpleNamespace(scalars=lambda:SimpleNamespace(first=lambda:None))
            return await real_execute(statement,*args,**kwargs)
        monkeypatch.setattr(db,'execute',interleaved)
        monkeypatch.setattr(razorpay,'Client',lambda **kw:SimpleNamespace(order=SimpleNamespace(fetch=lambda _:source)))
        monkeypatch.setattr(webhook,'_reconcile_existing_website_order',AsyncMock(return_value=True))
        source['notes']['brand']=brand.slug;source['notes']['kind']='website_order'
        assert await webhook._capture_website_order(db,'pay_synthetic',source['id']) is True
        assert (await db.get(Intent,row.id)).order_id==order.id

async def test_missed_browser_webhook_reads_durable_cart_not_redis(brand,monkeypatch):
    from app.api.webhooks import razorpay as webhook
    from app.api.website import orders as api
    from app.services.order_service import OrderService
    from app.services.payment_service import PaymentService
    import razorpay
    import redis.asyncio
    from unittest.mock import AsyncMock
    payload={'product':{'name':'Synthetic original','price':2999},'paymentDetails':{'price':2999,'total':2999,'payNow':1000},
        'paymentOption':'advance','tier':'classic','journey_context':context(),
        'acquisition':{'ad_id':'original'}}
    row=await prepared(brand,payload);source=provider(row)
    source['notes'].update(brand=brand.slug,kind='website_order')
    # Durable intent survives despite no Redis connection and an expired old stash.
    class BrokenRedis:
        async def get(self,*a):raise AssertionError('durable checkout must not read Redis')
        async def set(self,*a,**kw):raise AssertionError('durable checkout must not lock Redis')
        async def aclose(self):pass
    monkeypatch.setattr(redis.asyncio,'from_url',lambda _:BrokenRedis())
    monkeypatch.setattr(razorpay,'Client',lambda **kw:SimpleNamespace(order=SimpleNamespace(fetch=lambda _:source),
        payment=SimpleNamespace(fetch=lambda _:{'id':'pay_synthetic','order_id':source['id'],'status':'captured','amount':100000,'currency':'INR'})))
    for name in ('_link_custom_uploads','_attach_product_image','_send_order_confirmation_notification','schedule_card_details_request'):
        monkeypatch.setattr(api,name,AsyncMock())
    seen=[]
    async def create(self,data,**kw):
        seen.append(data)
        customer=Customer(name='Synthetic');self.db.add(customer);await self.db.flush()
        order=Order(customer_id=customer.id,brand_id=brand.id,razorpay_order_id=source['id'],
            amount=2999,subtotal=2999,advance_amount=1000,currency='INR',card_type='matte_black')
        self.db.add(order);await self.db.commit()
        return order
    monkeypatch.setattr(OrderService,'create_order',create)
    monkeypatch.setattr(PaymentService,'record_website_payment',AsyncMock(return_value=SimpleNamespace(amount=1000)))
    async with async_session_maker() as db:
        assert await webhook._capture_website_order(db,'pay_synthetic',source['id'])
        saved=await db.get(Intent,row.id)
        assert saved.order_id is not None
        assert seen[0].card_design=='Synthetic original'
        assert seen[0].acquisition.ad_id=='original'

async def test_callback_cannot_rewrite_frozen_selection_or_untagged_source(brand):
    original={'product':{'name':'Original'},'paymentDetails':{'price':2999},'journey_context':context()}
    row=await prepared(brand,original)
    restored=service.restore_callback_cart(row,{'product':{'name':'Other'},'paymentDetails':{'price':6999},
        'acquisition':{'ad_id':'invented'},'campaign':'invented','journey_context':context(),
        'razorpayPaymentId':'pay_callback','razorpaySignature':'signed','customerName':'Completed contact'})
    assert restored['product']['name']=='Original' and restored['paymentDetails']['price']==2999
    assert 'acquisition' not in restored and 'campaign' not in restored
    assert restored['journey_context']==row.context
    assert restored['razorpayPaymentId']=='pay_callback' and restored['customerName']=='Completed contact'

async def test_checkout_api_persists_before_gateway_and_handles_redis_loss(brand,monkeypatch):
    from app.api.website import orders as api
    import razorpay
    from unittest.mock import AsyncMock
    submitted={'product':{'name':'Synthetic','price':2999.29},'paymentDetails':{'price':2999.29,'total':2999.29,'payNow':2999.29},
        'paymentOption':'full-payment','tier':'classic','journey_context':context(),'unallowed_sensitive_field':'discard'}
    calls=[]
    def create(payload):
        assert payload['notes']['journey_intent_id']
        calls.append(payload)
        return {**payload,'id':'order_'+uuid4().hex}
    monkeypatch.setattr(razorpay,'Client',lambda **kw:SimpleNamespace(order=SimpleNamespace(create=create)))
    monkeypatch.setattr(api,'_stash_pending_order',AsyncMock(side_effect=ConnectionError('synthetic Redis loss')))
    scope=SimpleNamespace(id=brand.id,slug='carboncraft')
    async with async_session_maker() as db:
        first=await api.create_razorpay_order_for_checkout(amount=2999.29,order=submitted,db=db,brand=scope)
        second=await api.create_razorpay_order_for_checkout(amount=2999.29,order=submitted,db=db,brand=scope)
        assert first.razorpay_order_id==second.razorpay_order_id and len(calls)==1
        assert first.amount==299929
        intent=await service.by_provider(db,first.razorpay_order_id,brand.id)
        assert intent.cart['product']['name']=='Synthetic'
        assert 'unallowed_sensitive_field' not in intent.cart

async def test_checkout_provider_timeout_keeps_durable_uncertain_attempt(brand,monkeypatch):
    from app.api.website import orders as api
    from fastapi import HTTPException
    import razorpay
    payload={'product':{'name':'Synthetic','price':2999},'paymentDetails':{'price':2999,'total':2999,'payNow':1000},
        'paymentOption':'advance','tier':'classic','journey_context':context()}
    calls=[]
    def create(data):
        calls.append(data)
        raise TimeoutError('synthetic provider uncertainty')
    monkeypatch.setattr(razorpay,'Client',lambda **kw:SimpleNamespace(order=SimpleNamespace(create=create)))
    scope=SimpleNamespace(id=brand.id,slug='carboncraft')
    async with async_session_maker() as db:
        with pytest.raises(HTTPException) as first:
            await api.create_razorpay_order_for_checkout(amount=1000,order=payload,db=db,brand=scope)
        assert first.value.status_code==500
    async with async_session_maker() as db:
        with pytest.raises(HTTPException) as retry:
            await api.create_razorpay_order_for_checkout(amount=1000,order=payload,db=db,brand=scope)
        assert retry.value.status_code==409 and len(calls)==1
        intent=await db.scalar(select(Intent).where(Intent.brand_id==brand.id))
        assert intent.state=='creating' and intent.provider_order_id is None

async def test_webhook_provider_lookup_failure_is_retryable(brand,monkeypatch):
    from app.api.webhooks import razorpay as webhook
    import razorpay
    def fetch(_):raise TimeoutError('synthetic provider read')
    monkeypatch.setattr(razorpay,'Client',lambda **kw:SimpleNamespace(order=SimpleNamespace(fetch=fetch)))
    async with async_session_maker() as db:
        with pytest.raises(RuntimeError,match='Provider order lookup unavailable'):
            await webhook._capture_website_order(db,'pay_synthetic','order_synthetic_missing')

async def test_context_rejects_private_paths_cross_sessions_and_id_garbage(brand):
    for path in ('/order/private-token','/checkout','//evil.test/path','https://evil.test/path','/track/customer'):
        bad=context();bad['touches'][0]['landing_path']=path
        assert clean_journey(bad) is None
    bad=context();bad['touches'][0]['session_id']=str(uuid4())
    assert clean_journey(bad) is None
    bad=context();bad['touches'][0]['ad_id']='email@not-allowed.test'
    assert clean_journey(bad) is None
    bad=context();bad['touches'][0]['utm_content']='sensitive@example.test'
    assert 'utm_content' not in clean_journey(bad)['touches'][0]
    row=await prepared(brand,{'journey_context':{'session_id':'no-storage'},'product':{}})
    assert row.context is None and row.context_status=='invalid'
