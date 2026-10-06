"""Admin inbound desk/receipt evidence on isolated PG; no courier/WhatsApp transport."""
from uuid import uuid4
from decimal import Decimal
from types import SimpleNamespace
import asyncio
import pytest
from fastapi import HTTPException
from sqlalchemy import func, select
from app.api.admin.forward_pickups import status
from app.core.database import async_session_maker
from app.models import Agent, AgentRole, Customer
from app.models.order import Order, OrderStatus, ServiceType, CardType
from app.models.order_audit_log import OrderAuditLog
from app.models.order_item import OrderItem
from app.models.shiprocket_pickup import ShiprocketPickupIntent as Intent, ShiprocketPickupStep as Step
from app.models.shiprocket_pickup_receipt import ShiprocketPickupReceipt as Receipt
from app.services.shiprocket_pickup_receipt_service import record
from app.services.shiprocket_pickup_quantities import expected_card_counts
from tests.test_shiprocket_forward_pickup_postgres import setup, ISOLATED
pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not ISOLATED, reason='Disposable shiprocket_test DB required')]


async def customer_collection(setup, state='in_transit', cards=None):
    async with async_session_maker() as db:
        customer = Customer(id=uuid4(), name='Synthetic card owner', phone='+919' + str(uuid4().int)[:9])
        agent = Agent(id=uuid4(), name='Synthetic receiver', email=uuid4().hex+'@example.invalid', password_hash='not-a-login', role=AgentRole.ADMIN)
        db.add_all([customer, agent]); await db.flush()
        order = Order(id=uuid4(), customer_id=customer.id, brand_id=setup.brand, order_number='SYN-'+uuid4().hex[:16],
            card_type=CardType.CUSTOM, service_type=ServiceType.FULL_SERVICE, status=OrderStatus.CONFIRMED,
            amount=Decimal('3999'), advance_paid=Decimal('1400'), balance_paid=Decimal('0'), card_quantity=cards)
        db.add(order); await db.flush()
        intent = Intent(id=uuid4(), brand_id=setup.brand, order_id=order.id, purpose='order', state=state,
            parcel={}, provider_reference='TEST-'+uuid4().hex, awb='TEST-'+uuid4().hex,
            address={'name': 'Synthetic card owner', 'city': 'Nashik', 'pincode': '422003'})
        db.add(intent); await db.commit()
        return SimpleNamespace(intent=intent.id, order=order.id, agent=agent.id)


async def desk(db, **kwargs):
    return await status(order_id=None, limit=100, offset=0, bucket=None, search='', show_trials=True, db=db, **kwargs)


async def test_full_counts_ignore_trial_and_do_not_fake_legacy_card_count(setup):
    known = await customer_collection(setup, cards=3)
    unknown = await customer_collection(setup, cards=None)
    async with async_session_maker() as db:
        result = await desk(db)
        assert result['counts']['travelling'] == 2
        assert result['counts']['cards_travelling'] == 3
        assert result['counts']['cards_travelling_unknown'] == 1
        lookup = {row['id']: row for row in result['intents']}
        assert lookup[str(known.intent)]['card_count'] == 3
        assert lookup[str(unknown.intent)]['card_count'] is None
        assert lookup[str(unknown.intent)]['workshop_received_at'] is None
        assert not setup.provider.calls


async def test_receipt_idempotent_preserves_order_and_carrier_state(setup):
    row = await customer_collection(setup, cards=2)
    async def receive():
        async with async_session_maker() as db:
            return await record(db, row.intent, row.agent, physically_received=True, card_count=2, note='Checked card envelope')
    outcomes = await asyncio.gather(*(receive() for _ in range(8)))
    assert len({value['received_at'] for value in outcomes}) == 1
    async with async_session_maker() as db:
        assert await db.scalar(select(func.count()).select_from(Receipt).where(Receipt.intent_id == row.intent)) == 1
        audit = list(await db.scalars(select(OrderAuditLog).where(OrderAuditLog.order_id == row.order)))
        assert len(audit) == 1 and audit[0].new_value['event'] == 'inbound_workshop_receipt'
        assert (await db.get(Order, row.order)).status == OrderStatus.CONFIRMED
        assert (await db.get(Intent, row.intent)).state == 'in_transit'
        result = await desk(db)
        assert result['counts']['received'] == 1 and result['counts']['travelling'] == 0
        assert not setup.provider.calls


async def test_trial_and_false_confirmation_cannot_record_receipt(setup):
    row = await customer_collection(setup)
    async with async_session_maker() as db:
        with pytest.raises(HTTPException):
            await record(db, setup.id, row.agent, physically_received=True, card_count=1, note=None)
        with pytest.raises(HTTPException):
            await record(db, row.intent, row.agent, physically_received=False, card_count=1, note=None)
        assert await db.scalar(select(func.count()).select_from(Receipt)) == 0


async def test_carrier_delivery_is_not_workshop_receipt_and_staff_can_record_lagging_scan(setup):
    delivered = await customer_collection(setup, state='completed')
    lagging = await customer_collection(setup, state='pickup_scheduled')
    async with async_session_maker() as db:
        result = await desk(db)
        assert result['counts']['carrier_delivered'] == 1 and result['counts']['received'] == 0
        with pytest.raises(HTTPException):
            await record(db, lagging.intent, lagging.agent, physically_received=True, card_count=1, note=None)
        await record(db, lagging.intent, lagging.agent, physically_received=True, card_count=1, note='Envelope hand-delivered and checked')
        assert (await db.get(Intent, lagging.intent)).state == 'pickup_scheduled'


async def test_paginated_totals_filter_order_and_failed_message_attention(setup):
    row = await customer_collection(setup)
    async with async_session_maker() as db:
        db.add(Step(intent_id=row.intent, step='whatsapp:scheduled:v1', state='accepted', result={'delivery_status': 'failed', 'private': 'never exposed'}))
        await db.commit()
        result = await status(order_id=None, limit=1, offset=0, bucket=None, search='', show_trials=False, db=db)
        assert result['counts']['attention'] == 1 and result['total'] == 1
        result = await status(order_id=row.order, limit=1, offset=0, bucket='attention', search='TEST-', show_trials=False, db=db)
        assert result['intents'][0]['id'] == str(row.intent)
        assert 'private' not in str(result['intents'][0]['notifications'])
        assert not setup.provider.calls


async def test_pickup_fee_never_counts_as_card_and_new_exact_quantity_wins(setup):
    row = await customer_collection(setup)
    async with async_session_maker() as db:
        db.add(OrderItem(order_id=row.order, product_name='Doorstep pickup', product_sku='CC-PICKUP', quantity=10, unit_price=400, total=4000))
        await db.commit()
        assert (await expected_card_counts(db, [row.order]))[row.order] is None
        db.add(OrderItem(order_id=row.order, product_name='Custom metal card', quantity=2, unit_price=3000, total=6000))
        await db.commit()
        assert (await expected_card_counts(db, [row.order]))[row.order] == 2
        order = await db.get(Order, row.order); order.card_quantity = 4; await db.commit()
        assert (await expected_card_counts(db, [row.order]))[row.order] == 4


async def test_totals_count_all_matching_orders_beyond_current_page(setup):
    for i in range(7):
        await customer_collection(setup, state='pickup_scheduled', cards=i+1)
    async with async_session_maker() as db:
        result = await status(order_id=None, limit=2, offset=2, bucket='scheduled', search='', show_trials=False, db=db)
        assert result['total'] == 7 and result['truncated'] and len(result['intents']) == 2
        assert result['counts']['scheduled'] == 7
        assert not setup.provider.calls


async def test_partial_receipt_remains_explicit_attention_instead_of_fake_full_receipt(setup):
    row = await customer_collection(setup, cards=3)
    async with async_session_maker() as db:
        await record(db, row.intent, row.agent, physically_received=True, card_count=1, note='One card present; team checking remainder')
        result = await status(order_id=row.order, limit=100, offset=0, bucket='attention', search='', show_trials=False, db=db)
        assert result['counts']['attention'] == 1
        assert result['intents'][0]['receipt_count_mismatch'] is True
        assert result['intents'][0]['workshop_receipt']['card_count'] == 1
        assert result['counts']['cards_travelling'] == 0
