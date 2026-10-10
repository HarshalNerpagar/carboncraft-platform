"""MetalExpress forward collections use owned verified funds and fake couriers only."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace
from uuid import uuid4
from unittest.mock import AsyncMock

import httpx
import pytest
import pytest_asyncio
from fastapi import FastAPI, HTTPException
from sqlalchemy import func, select

from app.api.website.deps import get_website_brand
from app.api.website import forward_pickups as public
from app.core.database import async_session_maker, get_db
from app.models import Brand, Customer
from app.models.order import Order, OrderStatus, PaymentStatus, ServiceType, CardType, OrderSource
from app.models.payment import Payment, PaymentType, TransactionStatus
from app.models.order_pickup import OrderPickupTask
from app.models.shiprocket_pickup import ShiprocketPickupIntent as Intent
from app.services import shiprocket_pickup_service as flow
from app.services import shiprocket_pickup_workshop as workshop
from app.services.order_pickup_workflow import sync_order
from app.services.shiprocket_pickup_payment_evidence import verified_pickup_payment
from tests.test_shiprocket_forward_pickup_postgres import setup, Provider, ADDRESS, ISOLATED

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not ISOLATED, reason='Disposable shiprocket_test DB required')]
WORKSHOP = {'id': 901, 'pickup_location': 'work', 'name': 'Synthetic merchant contact',
    'address': '321 Synthetic Metal Workshop Road', 'address_2': 'Workshop gate 2',
    'city': 'Pune', 'state': 'Maharashtra', 'country': 'India', 'pin_code': '411001',
    'phone': '9000000009', 'email': 'me-workshop@example.invalid', 'phone_verified': 1, 'status': 0}


class MeProvider(Provider):
    def __init__(self):
        super().__init__()
        self.rows = [dict(WORKSHOP)]
        self.courier_destination = None

    async def otp(self, action, payload):
        self.calls.append('otp_' + action)
        if action == 'verify' and self.verify_state == 'verified':
            row = next(row for row in self.rows if row['id'] == 123)
            row['phone_verified'] = 1
        return {'state': self.send_state if action in {'request', 'resend'} else self.verify_state,
            'verified': action == 'verify' and self.verify_state == 'verified'}

    async def create_order(self, payload):
        self.created_payload = dict(payload)
        return await super().create_order(payload)

    async def couriers(self, address, parcel, destination_pincode=None):
        self.courier_destination = destination_pincode
        return await super().couriers(address, parcel)


@pytest_asyncio.fixture
async def me(setup, monkeypatch):
    monkeypatch.setenv('SR_FORWARD_PICKUP_ENABLED', 'false')
    monkeypatch.setenv('SR_FORWARD_PICKUP_PILOT_ORDER_ID', '')
    monkeypatch.setenv('SR_ME_FORWARD_PICKUP_ENABLED', 'true')
    monkeypatch.setenv('SR_ME_FORWARD_PICKUP_PRODUCTION_SINCE', (flow.now()-timedelta(days=1)).isoformat())
    monkeypatch.setenv('SR_ME_FORWARD_PICKUP_EXISTING_ORDER_ID', '')
    async with async_session_maker() as db:
        brand = await db.scalar(select(Brand).where(Brand.slug == 'metalexpress'))
        if not brand:
            brand = Brand(id=uuid4(), slug='metalexpress', name='Synthetic MetalExpress')
            db.add(brand)
        brand.is_active, brand.shiprocket_pickup_location = True, 'work'
        await db.commit()
        identity = brand.id
    provider = MeProvider()
    monkeypatch.setattr(flow, 'pickup_client', provider)
    monkeypatch.setattr(workshop, 'pickup_client', provider)
    return SimpleNamespace(brand=identity, cc_brand=setup.brand, provider=provider)


async def order_and_payment(me, *, proof=True, payment=None, order_changes=None):
    async with async_session_maker() as db:
        customer = Customer(id=uuid4(), name='Synthetic Metal owner', phone='+919'+str(uuid4().int)[:9], email=ADDRESS['email'])
        db.add(customer); await db.flush()
        provider_order = 'order_synthetic_' + uuid4().hex
        values = {'id': uuid4(), 'customer_id': customer.id, 'brand_id': me.brand,
            'order_number': 'ME-TEST-' + uuid4().hex[:12], 'card_type': CardType.CUSTOM,
            'service_type': ServiceType.FULL_SERVICE, 'status': OrderStatus.CONFIRMED,
            'payment_status': PaymentStatus.ADVANCE_PAID, 'amount': Decimal('4399'),
            'advance_amount': Decimal('1000'), 'advance_paid': Decimal('1400'), 'balance_paid': Decimal('0'),
            'pickup_requested': True, 'market': 'IN', 'currency': 'INR', 'source': OrderSource.WEBSITE,
            'shipping_name': ADDRESS['name'], 'shipping_phone': ADDRESS['phone'], 'shipping_address': ADDRESS['address'],
            'shipping_landmark': ADDRESS['landmark'], 'shipping_city': ADDRESS['city'], 'shipping_state': ADDRESS['state'],
            'shipping_pincode': ADDRESS['pincode'], 'razorpay_order_id': provider_order, 'card_quantity': 1}
        values.update(order_changes or {})
        order = Order(**values); db.add(order); await db.flush()
        if proof:
            payment_id = 'pay_synthetic_' + uuid4().hex
            provider = {'id': payment_id, 'order_id': order.razorpay_order_id, 'status': 'captured',
                'captured': True, 'currency': 'INR', 'amount': 140000, 'amount_refunded': 0}
            overrides = dict(payment or {})
            provider.update(overrides.pop('provider', {}))
            fields = {'order_id': order.id, 'brand_id': order.brand_id, 'amount': Decimal('1400'),
                'currency': 'INR', 'status': TransactionStatus.SUCCESS, 'payment_type': PaymentType.ADVANCE,
                'verified_at': flow.now(), 'razorpay_payment_id': payment_id,
                'razorpay_order_id': order.razorpay_order_id, 'gateway_response': provider}
            fields.update(overrides); db.add(Payment(**fields))
        await db.commit()
        return order.id


async def enroll(order_id):
    async with async_session_maker() as db:
        order = await db.get(Order, order_id)
        intent = await flow.ensure_order_intent(db, order)
        await db.commit()
        return intent.id if intent else None


async def test_me_flag_cutoff_and_exact_old_order_do_not_use_cc_controls(me, monkeypatch):
    oid = await order_and_payment(me)
    async with async_session_maker() as db:
        order = await db.get(Order, oid)
        assert flow.order_enabled(order, 'metalexpress')
        monkeypatch.setenv('SR_ME_FORWARD_PICKUP_ENABLED', 'false')
        monkeypatch.setenv('SR_FORWARD_PICKUP_ENABLED', 'true')
        assert not flow.order_enabled(order, 'metalexpress')
        monkeypatch.setenv('SR_ME_FORWARD_PICKUP_ENABLED', 'true')
        monkeypatch.setenv('SR_ME_FORWARD_PICKUP_PRODUCTION_SINCE', (flow.now()+timedelta(days=1)).isoformat())
        assert not flow.order_enabled(order, 'metalexpress')
        monkeypatch.setenv('SR_ME_FORWARD_PICKUP_EXISTING_ORDER_ID', str(order.id))
        assert flow.order_enabled(order, 'metalexpress')
        monkeypatch.setenv('SR_ME_FORWARD_PICKUP_EXISTING_ORDER_ID', str(uuid4()))
        assert not flow.order_enabled(order, 'metalexpress')
        monkeypatch.setenv('SR_ME_FORWARD_PICKUP_EXISTING_ORDER_ID', str(order.id))
        monkeypatch.setenv('SR_ME_FORWARD_PICKUP_ENABLED', 'false')
        assert not flow.order_enabled(order, 'metalexpress')
    assert not me.provider.calls


async def test_sync_enrolls_once_with_me_reference_and_no_provider_side_effect(me):
    oid = await order_and_payment(me)
    async with async_session_maker() as db:
        order = await db.get(Order, oid)
        for _ in range(4):
            task = await sync_order(db, order)
            intent = await flow.ensure_order_intent(db, order)
        await db.commit()
        assert task.order_id == order.id and task.status == 'verify_address'
        assert intent.brand_id == me.brand and intent.provider_reference.startswith('MEP-')
        assert intent.state == 'awaiting_confirmation'
        assert await db.scalar(select(func.count()).select_from(Intent).where(Intent.order_id == oid)) == 1
        assert await db.scalar(select(func.count()).select_from(OrderPickupTask).where(OrderPickupTask.order_id == oid)) == 1
    assert not me.provider.calls


@pytest.mark.parametrize('scenario', ['missing', 'unverified', 'authorized', 'uncaptured', 'wrong_brand', 'wrong_order', 'wrong_currency', 'wrong_amount', 'refunded'])
async def test_unverified_or_mismatched_receipts_never_enroll_even_if_order_says_paid(me, scenario):
    overrides = {}
    if scenario == 'unverified': overrides['verified_at'] = None
    if scenario == 'authorized': overrides['provider'] = {'status': 'authorized'}
    if scenario == 'uncaptured': overrides['provider'] = {'captured': False}
    if scenario == 'wrong_brand': overrides['brand_id'] = me.cc_brand
    if scenario == 'wrong_order': overrides['provider'] = {'order_id': 'order_other'}
    if scenario == 'wrong_currency': overrides['provider'] = {'currency': 'AED'}
    if scenario == 'wrong_amount': overrides['provider'] = {'amount': 99900}
    if scenario == 'refunded': overrides['provider'] = {'amount_refunded': 140000}
    oid = await order_and_payment(me, proof=scenario != 'missing', payment=overrides)
    assert await enroll(oid) is None
    assert not me.provider.calls


async def test_duplicate_payment_ids_cannot_turn_underpayment_into_enough_receipts(me):
    oid = await order_and_payment(me, proof=False)
    async with async_session_maker() as db:
        order = await db.get(Order, oid)
        payment_id = 'pay_duplicate_' + uuid4().hex
        provider = {'id': payment_id, 'order_id': order.razorpay_order_id, 'status': 'captured',
            'captured': True, 'currency': 'INR', 'amount': 60000, 'amount_refunded': 0}
        for _ in range(2):
            db.add(Payment(order_id=oid, brand_id=me.brand, amount=Decimal('600'), currency='INR',
                status=TransactionStatus.SUCCESS, payment_type=PaymentType.ADVANCE, verified_at=flow.now(),
                razorpay_payment_id=payment_id, razorpay_order_id=order.razorpay_order_id, gateway_response=provider))
        await db.commit()
        assert not await verified_pickup_payment(db, order, 'metalexpress')
        assert await flow.ensure_order_intent(db, order) is None
    assert not me.provider.calls


async def test_refunds_reduce_verified_funds_without_changing_signed_payment_terms(me):
    oid = await order_and_payment(me, payment={'provider': {'amount_refunded': 50000}})
    async with async_session_maker() as db:
        order = await db.get(Order, oid)
        assert not await verified_pickup_payment(db, order, 'metalexpress')  # ₹900 net against stored ₹1,000.
        assert order.advance_amount == Decimal('1000') and order.balance_due == Decimal('2999')
    assert not me.provider.calls


@pytest.mark.parametrize('blank_email', [False, True])
async def test_customer_otp_full_flow_uses_registered_me_destination_and_sku(me, blank_email):
    oid = await order_and_payment(me)
    iid = await enroll(oid)
    async with async_session_maker() as db:
        intent = await db.get(Intent, iid)
        address = dict(ADDRESS, email='' if blank_email else ADDRESS['email'])
        await flow.confirm(db, intent, address, True)
        assert intent.location_name.startswith('MEP-')
        await flow.process_one(db, intent, auto_verify=False)
        assert intent.state == 'awaiting_otp' and not intent.phone_verified
        assert me.provider.calls == ['location']
        assert len(me.provider.orders) == 0
        await flow.request_otp(db, intent)
        await flow.verify_otp(db, intent, '198173')
        assert intent.phone_verified and intent.state == 'queued'
        await flow.process_one(db, intent, auto_verify=False)
        assert intent.state == 'pickup_scheduled' and intent.awb == 'SYNTHETIC-AWB'
        assert me.provider.courier_destination == WORKSHOP['pin_code']
        payload = me.provider.orders[0]
        assert payload['channel_order_id'].startswith('MEP-')
        created = me.provider.created_payload
        assert created['billing_customer_name'] == 'MetalExpress Workshop'
        assert created['billing_address'] == WORKSHOP['address'] and created['billing_address_2'] == WORKSHOP['address_2']
        assert created['billing_pincode'] == WORKSHOP['pin_code']
        assert created['billing_email'] == WORKSHOP['email'] and created['billing_phone'] == WORKSHOP['phone']
        assert created['order_items'][0]['sku'] == 'ME-INBOUND'
        assert created['order_tag'] == 'MetalExpress inbound pickup'
        assert created['pickup_location'] == intent.location_name
        order = await db.get(Order, oid)
        assert order.status == OrderStatus.CONFIRMED and order.shipment_id is None
        assert order.advance_paid == Decimal('1400') and order.balance_due == Decimal('2999')
        assert me.provider.calls.count('order') == me.provider.calls.count('awb') == me.provider.calls.count('pickup') == 1


async def test_me_customer_token_is_private_and_cross_brand_key_cannot_access(me, monkeypatch):
    oid = await order_and_payment(me)
    iid = await enroll(oid)
    async with async_session_maker() as db:
        link = flow.token_for(await db.get(Intent, iid))
    app = FastAPI(); app.include_router(public.router, prefix='/api/v1')
    async def db_session():
        async with async_session_maker() as db:
            yield db
    app.dependency_overrides[get_db] = db_session
    app.dependency_overrides[get_website_brand] = lambda: SimpleNamespace(id=me.brand)
    monkeypatch.setattr(public, 'throttle', AsyncMock())
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url='https://test.invalid') as client:
        response = await client.get('/api/v1/pickups/'+link)
        assert response.status_code == 200 and response.json()['state'] == 'awaiting_confirmation'
        assert 'no-store' in response.headers['cache-control']
        app.dependency_overrides[get_website_brand] = lambda: SimpleNamespace(id=me.cc_brand)
        assert (await client.get('/api/v1/pickups/'+link)).status_code == 404
        assert (await client.get('/api/v1/pickups/'+link+'/label')).status_code == 404
        assert (await client.post('/api/v1/pickups/'+link+'/confirm',json=dict(ADDRESS,ready=True))).status_code == 404
        assert (await client.post('/api/v1/pickups/'+link+'/otp/request',json={})).status_code == 404
    assert not me.provider.calls
