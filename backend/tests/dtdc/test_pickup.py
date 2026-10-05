import pytest_asyncio
import asyncio
from unittest.mock import AsyncMock
import pytest
from sqlalchemy import select, func
from fastapi import HTTPException
from test_outbound import seeded, ADDRESS
from app.core.database import async_session_maker
from app.models import Order
from app.models.order_pickup import OrderPickupTask
from app.models.dtdc_pickup import DtdcPickupAttempt
from app.models.dtdc import DtdcAwb, DtdcIntent
from app.schemas.dtdc import OutboundParcel
from app.services import dtdc_pickup_service as service
from app.integrations.dtdc_client import dtdc_client, DtdcError

@pytest_asyncio.fixture
async def pickup(seeded, monkeypatch):
    monkeypatch.setattr(service, 'eligible', lambda o: True)
    monkeypatch.setattr(dtdc_client, 'pickup_origin_hub', AsyncMock(return_value='TEST_ORIGIN_HUB'))
    async with async_session_maker() as db:
        order=await db.get(Order,seeded[1][0])
        for k,v in ADDRESS.model_dump().items(): setattr(order,'shipping_'+k,v)
        db.add(OrderPickupTask(order_id=order.id,status='verify_address'))
        await db.commit()
        return order.order_number,order.id

async def prepare(pickup):
    async with async_session_maker() as db:
        return await service.prepare(db,pickup[0],OutboundParcel(declared_value=100),'Founder authorized one live inbound trial')

@pytest.mark.asyncio
async def test_concurrent_prepare_has_one_docket_and_preserves_outbound(pickup):
    a,b=await asyncio.gather(prepare(pickup),prepare(pickup))
    assert a.id==b.id and a.awb==b.awb
    assert a.payload['origin_details']['pincode']==ADDRESS.pincode
    assert a.payload['destination_details']['pincode']=='422003'
    assert 'cod_amount' not in a.payload
    assert a.payload['hub_code']=='TEST_ORIGIN_HUB'
    assert a.payload['origin_details']['address_hub_code']=='TEST_ORIGIN_HUB'
    async with async_session_maker() as db:
        assert (await db.get(Order,pickup[1])).shipment_id is None
        assert await db.scalar(select(func.count()).select_from(DtdcIntent))==0
        assert await db.scalar(select(func.count()).select_from(DtdcAwb).where(DtdcAwb.state=='pickup_reserved'))==1

@pytest.mark.asyncio
async def test_submit_twice_books_once(pickup,monkeypatch):
    a=await prepare(pickup)
    book=AsyncMock(return_value={'success':True,'reference_number':a.awb})
    monkeypatch.setattr(dtdc_client,'book_pickup',book)
    async def submit():
        async with async_session_maker() as db: return await service.submit(db,a.id)
    await asyncio.gather(submit(),submit())
    assert book.await_count==1

@pytest.mark.asyncio
@pytest.mark.parametrize('uncertain',[True,False])
async def test_failed_booking_never_releases_or_rebooks(pickup,monkeypatch,uncertain):
    a=await prepare(pickup)
    book=AsyncMock(side_effect=DtdcError('carrier failed',uncertain=uncertain))
    monkeypatch.setattr(dtdc_client,'book_pickup',book)
    async with async_session_maker() as db:
        await service.submit(db,a.id); result=await service.submit(db,a.id)
        assert result.state==('uncertain' if uncertain else 'rejected')
        assert (await db.get(DtdcAwb,a.awb)).state=='pickup_reserved'
    assert book.await_count==1

@pytest.mark.asyncio
async def test_tracking_delivery_does_not_deliver_customer_order(pickup,monkeypatch):
    a=await prepare(pickup)
    monkeypatch.setattr(dtdc_client,'book_pickup',AsyncMock(return_value={'success':True}))
    monkeypatch.setattr(dtdc_client,'track',AsyncMock(return_value={'reference_number':a.awb,
        'customer_reference_number':a.payload['customer_reference_number'].upper(),'status':'delivered'}))
    monkeypatch.setattr(dtdc_client,'label',AsyncMock(return_value=b'%PDF-test'))
    async with async_session_maker() as db:
        order=await db.get(Order,pickup[1]); status=order.status
        await service.submit(db,a.id); await service.refresh(db,a.id)
        await db.refresh(order)
        assert order.status==status and order.shipment_id is None

@pytest.mark.asyncio
async def test_changed_address_prevents_submission(pickup,monkeypatch):
    a=await prepare(pickup)
    book=AsyncMock(); monkeypatch.setattr(dtdc_client,'book_pickup',book)
    async with async_session_maker() as db:
        order=await db.get(Order,pickup[1]); order.shipping_address='A different address'; await db.commit()
        with pytest.raises(HTTPException): await service.submit(db,a.id)
    book.assert_not_awaited()

@pytest.mark.asyncio
async def test_bulk_client_preserves_prepaid_payload_and_docket(monkeypatch):
    from app.integrations.dtdc_client import DtdcClient
    c=DtdcClient()
    request=AsyncMock(return_value={'status':'OK','data':[{'success':True,'reference_number':'7XTEST'}]})
    monkeypatch.setattr(c,'request',request)
    payload={'reference_number':'7XTEST','consignment_type':'Forward','hub_code':'U10'}
    assert (await c.book_pickup(payload))['success'] is True
    request.assert_awaited_once_with('POST','/softdata',payload={'consignments':[payload]})

@pytest.mark.asyncio
@pytest.mark.parametrize('entry,uncertain',[
    ({'reference_number':'7XTEST','success':False,'message':'Forward customer only'},False),
    ({'reference_number':'ANOTHER','success':True},True),
    ({'reference_number':'7XTEST'},True),
])
async def test_bulk_client_checks_semantic_result(monkeypatch,entry,uncertain):
    from app.integrations.dtdc_client import DtdcClient
    c=DtdcClient()
    monkeypatch.setattr(c,'request',AsyncMock(return_value={'status':'OK','data':[entry]}))
    with pytest.raises(DtdcError) as e:await c.book_pickup({'reference_number':'7XTEST'})
    assert e.value.uncertain is uncertain
