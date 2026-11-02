"""Run against a disposable Postgres DB named dtdc_test; never a production DB.
pytest --confcutdir=tests/dtdc tests/dtdc -q
"""
import asyncio
from datetime import timedelta
from decimal import Decimal
from unittest.mock import AsyncMock
import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy import select, text, func
from app.core.config import settings
from app.core.database import Base, engine, async_session_maker
from app.models import Agent, Brand, Customer, Order, CardType, OrderStatus
from app.models.dtdc import DtdcAwb, DtdcIntent
from app.models.shipment import Shipment, ShipmentStatus
from app.services.dtdc_service import DtdcService, process_due, now, set_safety
from app.schemas.dtdc import OutboundParcel, DeliveryAddress
from app.integrations.dtdc_client import dtdc_client, DtdcError

ADDRESS = DeliveryAddress(name='Test Recipient', phone='9000300900', address='802 Test Building',
    landmark='Test Road', pincode='500032', city='Hyderabad', state='Telangana')
PARCEL = OutboundParcel(declared_value=3999)


@pytest_asyncio.fixture
async def seeded(monkeypatch):
    assert (engine.url.database or '').endswith('dtdc_test'), 'Refusing destructive tests on any other database'
    monkeypatch.setattr(settings, 'dtdc_enabled', True)
    monkeypatch.setattr(settings, 'dtdc_api_key', 'mock-key')
    await engine.dispose()
    async with engine.begin() as c:
        await c.execute(text('CREATE EXTENSION IF NOT EXISTS vector'))
        await c.run_sync(Base.metadata.drop_all)
        await c.run_sync(Base.metadata.create_all)
    async with async_session_maker() as db:
        agent = Agent(name='Test', email='dtdc@test.invalid', password_hash='test')
        brand = Brand(slug='carboncraft', name='CarbonCraft')
        customer = Customer(name='Test', phone='+919000300900')
        db.add_all([agent, brand, customer]); await db.flush()
        orders = [Order(customer_id=customer.id, brand_id=brand.id, card_type=CardType.MATTE_BLACK,
            amount=Decimal('3999'), status=OrderStatus.READY_TO_SHIP) for _ in range(2)]
        db.add_all(orders)
        db.add_all([DtdcAwb(awb=f'7X{n}', customer_code='PO4362',
            state='used' if n == 123270319 else 'available', service_code='B2C PRIORITY')
            for n in range(123270319, 123270349)])
        await db.commit()
        ids = agent.id, [o.id for o in orders]
    yield ids
    await engine.dispose()


async def prepare(seeded, index=0):
    async with async_session_maker() as db:
        intent, url = await DtdcService(db).prepare(seeded[1][index], PARCEL, seeded[0])
        return intent.id, url.rsplit('/', 1)[-1]


async def submit(i, token=None):
    async with async_session_maker() as db:
        return (await DtdcService(db).submit(i, ADDRESS, token=token)).awb


async def due(i):
    async with async_session_maker() as db:
        intent = await db.get(DtdcIntent, i); intent.next_run_at = now() - timedelta(seconds=1); await db.commit()


def tracking(i, awb, status='pickup_awaited', events=None):
    stamp = int(now().timestamp() * 1000)
    return {'reference_number': awb, 'customer_reference_number': 'CC-' + str(i),
        'service_type_id': 'B2C PRIORITY', 'creation_date': stamp,
        'is_cod': False, 'cod_amount': 0, 'status': status,
        'events': [dict(e, event_time=e.get('event_time', stamp)) for e in (events or [])]}


async def preflight(i, monkeypatch):
    existing = dtdc_client.track
    monkeypatch.setattr(dtdc_client, 'track', AsyncMock(side_effect=DtdcError(
        'Reference number is not valid', reference_not_found=True)))
    async with async_session_maker() as db:
        await process_due(db)
        intent = await db.get(DtdcIntent, i)
        assert intent.state == 'ready_to_submit' and intent.submitted_at is None
    dispatch_absent_then(monkeypatch, existing)


def dispatch_absent_then(monkeypatch, existing):
    final_check = True
    async def track(awb):
        nonlocal final_check
        if final_check:
            final_check = False
            raise DtdcError('Reference number is not valid', reference_not_found=True)
        return await existing(awb)
    monkeypatch.setattr(dtdc_client, 'track', AsyncMock(side_effect=track))


@pytest.mark.asyncio
async def test_view_reserves_nothing_and_reissue_invalidates(seeded):
    i, token = await prepare(seeded)
    async with async_session_maker() as db:
        service = DtdcService(db)
        assert (await service.by_token(token)).id == i
        assert (await service.inventory())['available'] == 29
        assert (await db.get(DtdcAwb, '7X123270319')).state == 'used'
    _, replacement = await prepare(seeded)
    assert replacement != token
    with pytest.raises(HTTPException):
        await submit(i, token)


@pytest.mark.asyncio
async def test_concurrent_double_submit_only_one_awb(seeded):
    i, token = await prepare(seeded)
    results = await asyncio.gather(submit(i, token), submit(i, token))
    assert results == ['7X123270320', '7X123270320']
    async with async_session_maker() as db:
        assert (await DtdcService(db).inventory())['reserved'] == 1
        order = await db.get(Order, seeded[1][0]); assert order.shipping_name == ADDRESS.name
        assert order.status == OrderStatus.READY_TO_SHIP


@pytest.mark.asyncio
async def test_concurrent_orders_get_distinct_awbs(seeded):
    first, _ = await prepare(seeded); second, _ = await prepare(seeded, 1)
    results = await asyncio.gather(submit(first), submit(second))
    assert set(results) == {'7X123270320', '7X123270321'}


@pytest.mark.asyncio
async def test_delayed_label_does_not_rebook(seeded, monkeypatch):
    i, _ = await prepare(seeded); awb = await submit(i)
    book = AsyncMock(return_value={'success': True, 'reference_number': awb})
    track = AsyncMock(return_value=tracking(i, awb))
    label = AsyncMock(side_effect=[DtdcError('Booking sync incomplete', pending=True), b'%PDF-test'])
    monkeypatch.setattr(dtdc_client, 'book', book); monkeypatch.setattr(dtdc_client, 'track', track); monkeypatch.setattr(dtdc_client, 'label', label)
    await preflight(i, monkeypatch)
    async with async_session_maker() as db: await process_due(db)
    await due(i)
    async with async_session_maker() as db: await process_due(db)
    await due(i)
    async with async_session_maker() as db: await process_due(db)
    assert book.await_count == 1
    async with async_session_maker() as db:
        intent = await db.get(DtdcIntent, i)
        assert intent.state == 'booked' and intent.label_ready
        assert await DtdcService(db).label_bytes(intent.shipment_id) == b'%PDF-test'
        assert (await db.get(Order, seeded[1][0])).status == OrderStatus.READY_TO_SHIP


@pytest.mark.asyncio
async def test_uncertain_response_never_rebooks_or_releases(seeded, monkeypatch):
    i, _ = await prepare(seeded); awb = await submit(i)
    book = AsyncMock(side_effect=DtdcError('timeout', uncertain=True))
    monkeypatch.setattr(dtdc_client, 'book', book)
    monkeypatch.setattr(dtdc_client, 'track', AsyncMock(side_effect=DtdcError('Reference number is not valid')))
    await preflight(i, monkeypatch)
    async with async_session_maker() as db: await process_due(db)
    await due(i)
    async with async_session_maker() as db: await process_due(db)
    assert book.await_count == 1
    async with async_session_maker() as db:
        assert (await db.get(DtdcIntent, i)).state == 'uncertain'
        assert (await db.get(DtdcAwb, awb)).state == 'uncertain'


@pytest.mark.asyncio
async def test_crash_after_submission_reconciles_without_booking(seeded, monkeypatch):
    i, _ = await prepare(seeded); awb = await submit(i)
    async with async_session_maker() as db:
        intent = await db.get(DtdcIntent, i); intent.state = 'submitting'; intent.submitted_at = now(); await db.commit()
    book = AsyncMock(); monkeypatch.setattr(dtdc_client, 'book', book)
    monkeypatch.setattr(dtdc_client, 'track', AsyncMock(return_value=tracking(i, awb)))
    monkeypatch.setattr(dtdc_client, 'label', AsyncMock(return_value=b'%PDF-test'))
    async with async_session_maker() as db: await process_due(db)
    book.assert_not_called()
    async with async_session_maker() as db: assert (await db.get(DtdcIntent, i)).state == 'booked'


@pytest.mark.asyncio
async def test_tracking_uppercase_reference_and_hub_booking_reconcile(seeded, monkeypatch):
    i, _ = await prepare(seeded); awb = await submit(i)
    monkeypatch.setattr(dtdc_client, 'book', AsyncMock(return_value={
        'success': True, 'reference_number': awb}))
    response = tracking(i, awb, 'booked_at_hub', events=[
        {'type': 'softdata_upload'}, {'type': 'pickup_awaited'},
        {'type': 'pickup_scheduled'}, {'type': 'booked_at_hub'}])
    response['customer_reference_number'] = response['customer_reference_number'].upper()
    monkeypatch.setattr(dtdc_client, 'track', AsyncMock(return_value=response))
    await preflight(i, monkeypatch)
    monkeypatch.setattr(dtdc_client, 'label', AsyncMock(return_value=b'%PDF-test'))
    async with async_session_maker() as db: await process_due(db)
    async with async_session_maker() as db: await process_due(db)
    async with async_session_maker() as db:
        intent = await db.get(DtdcIntent, i)
        shipment = await db.get(Shipment, intent.shipment_id)
        assert intent.state == 'booked' and intent.error is None and intent.label_ready
        assert shipment.status == ShipmentStatus.PICKUP_SCHEDULED
        assert shipment.sr_status_label == 'Booked At Hub'
        assert (await db.get(DtdcAwb, awb)).state == 'used'


@pytest.mark.asyncio
async def test_stock_exhaustion_preserves_address_and_can_revoke(seeded):
    i, _ = await prepare(seeded)
    async with async_session_maker() as db:
        from sqlalchemy import update
        await db.execute(update(DtdcAwb).values(state='used')); await db.commit()
    assert await submit(i) is None
    async with async_session_maker() as db:
        intent = await db.get(DtdcIntent, i)
        assert intent.state == 'awaiting_stock' and intent.payload['destination_details']['phone'] == ADDRESS.phone
        await DtdcService(db).revoke(i)
        assert (await db.get(Order, seeded[1][0])).shipment_id is None


@pytest.mark.asyncio
async def test_reject_cod_and_expired_links(seeded):
    with pytest.raises(HTTPException):
        async with async_session_maker() as db:
            await DtdcService(db).prepare(seeded[1][0], OutboundParcel(declared_value=3999, cod_amount=100), seeded[0])
    i, token = await prepare(seeded)
    async with async_session_maker() as db:
        intent = await db.get(DtdcIntent, i); intent.expires_at = now() - timedelta(seconds=1); await db.commit()
    with pytest.raises(HTTPException): await submit(i, token)


@pytest.mark.asyncio
async def test_reconciliation_reference_mismatch_needs_review(seeded, monkeypatch):
    i, _ = await prepare(seeded); awb = await submit(i)
    monkeypatch.setattr(dtdc_client, 'book', AsyncMock(side_effect=DtdcError('timeout', uncertain=True)))
    await preflight(i, monkeypatch)
    async with async_session_maker() as db: await process_due(db)
    monkeypatch.setattr(dtdc_client, 'track', AsyncMock(return_value={'reference_number': awb, 'customer_reference_number': 'another-order'}))
    await due(i)
    async with async_session_maker() as db: await process_due(db)
    async with async_session_maker() as db:
        intent = await db.get(DtdcIntent, i); assert intent.state == 'review' and intent.next_run_at is None


@pytest.mark.asyncio
async def test_explicit_rejection_keeps_docket_for_review(seeded, monkeypatch):
    i, _ = await prepare(seeded); awb = await submit(i)
    book = AsyncMock(side_effect=DtdcError('Service type does not match'))
    monkeypatch.setattr(dtdc_client, 'book', book)
    await preflight(i, monkeypatch)
    async with async_session_maker() as db: await process_due(db)
    async with async_session_maker() as db:
        intent = await db.get(DtdcIntent, i)
        assert intent.state == 'review' and intent.next_run_at is None
        assert (await db.get(DtdcAwb, awb)).state == 'reserved'
        with pytest.raises(HTTPException): await DtdcService(db).revoke(i)


@pytest.mark.asyncio
async def test_legacy_shiprocket_cannot_cancel_dtdc(seeded):
    from app.services.shipment_service import ShipmentService, ShipmentError
    i, _ = await prepare(seeded)
    async with async_session_maker() as db:
        intent = await db.get(DtdcIntent, i)
        with pytest.raises(ShipmentError): await ShipmentService(db).cancel_shipment(intent.shipment_id)
        assert (await db.get(Order, seeded[1][0])).shipment_id == intent.shipment_id


@pytest.mark.asyncio
async def test_cancelled_order_never_reaches_carrier(seeded, monkeypatch):
    i, _ = await prepare(seeded); await submit(i)
    async with async_session_maker() as db:
        o = await db.get(Order, seeded[1][0]); o.status = OrderStatus.CANCELLED; await db.commit()
    book = AsyncMock(); monkeypatch.setattr(dtdc_client, 'book', book)
    async with async_session_maker() as db: await process_due(db)
    book.assert_not_called()


@pytest.mark.asyncio
async def test_label_download_requires_agent_and_is_private(seeded):
    from fastapi import FastAPI
    from httpx import AsyncClient, ASGITransport
    from app.api.admin.dtdc import router
    from app.api.deps import get_current_agent
    from app.models.agent import AgentRole
    i, _ = await prepare(seeded)
    async with async_session_maker() as db:
        intent = await db.get(DtdcIntent, i); intent.label_pdf = b'%PDF-private'; intent.label_ready = True; intent.state = 'booked'; set_safety(intent, tracking={'state': 'valid'})
        sid = intent.shipment_id; await db.commit()
    app = FastAPI(); app.include_router(router)
    async with AsyncClient(transport=ASGITransport(app), base_url='http://test') as client:
        assert (await client.get(f'/dtdc/shipments/{sid}/label')).status_code == 401
        async def agent(): return Agent(id=seeded[0], role=AgentRole.ADMIN, name='Test')
        app.dependency_overrides[get_current_agent] = agent
        r = await client.get(f'/dtdc/shipments/{sid}/label')
        assert r.status_code == 200 and r.content == b'%PDF-private'
        assert r.headers['cache-control'] == 'private, no-store'
        async def viewer(): return Agent(id=seeded[0], role=AgentRole.VIEWER, name='Viewer')
        app.dependency_overrides[get_current_agent] = viewer
        assert (await client.get(f'/dtdc/shipments/{sid}/label')).status_code == 403


@pytest.mark.asyncio
async def test_print_bridge_uses_private_dtdc_pdf(seeded):
    from app.services.print_job_service import PrintJobService
    i, _ = await prepare(seeded)
    async with async_session_maker() as db:
        intent = await db.get(DtdcIntent, i); intent.label_pdf = b'%PDF-print'; intent.label_ready = True; intent.state = 'booked'; set_safety(intent, tracking={'state': 'valid'})
        await db.commit()
        service = PrintJobService(db)
        job = await service.create_job(intent.shipment_id, seeded[0])
        assert await service.get_label_pdf_bytes(job) == b'%PDF-print'


@pytest.mark.asyncio
async def test_existing_cod_order_cannot_silently_become_prepaid(seeded):
    from app.models.order import PaymentStatus
    async with async_session_maker() as db:
        order = await db.get(Order, seeded[1][0]); order.payment_status = PaymentStatus.COD; await db.commit()
        with pytest.raises(HTTPException):
            await DtdcService(db).prepare(order.id, PARCEL, seeded[0])


@pytest.mark.asyncio
async def test_surface_pool_is_excluded_even_if_service_is_mislabelled(seeded):
    from sqlalchemy import update
    async with async_session_maker() as db:
        db.add_all([
            DtdcAwb(awb='7D142829548', customer_code='PO4362', state='available', service_code='B2C SMART EXPRESS'),
            DtdcAwb(awb='7D142829549', customer_code='PO4362', state='available', service_code='B2C PRIORITY'),
        ])
        await db.commit()
        assert (await DtdcService(db).inventory())['available'] == 29
        await db.execute(update(DtdcAwb).where(DtdcAwb.awb.like('7X%')).values(state='used'))
        await db.commit()
    i, _ = await prepare(seeded)
    assert await submit(i) is None
    async with async_session_maker() as db:
        assert (await db.get(DtdcIntent, i)).state == 'awaiting_stock'
        assert (await db.get(DtdcAwb, '7D142829548')).state == 'available'
        assert (await db.get(DtdcAwb, '7D142829549')).state == 'available'
        assert (await DtdcService(db).inventory()).get('available', 0) == 0
