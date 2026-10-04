"""Pickup add-on accounting, replay protection and scoped address notifications."""
from decimal import Decimal
from uuid import UUID, uuid4
import asyncio
import pytest
from sqlalchemy import select, func
from fastapi import HTTPException
from app.core.database import async_session_maker
from app.models import Agent, Conversation
from app.models.order import Order, OrderStatus, PaymentStatus, ServiceType
from app.models.order_item import OrderItem
from app.models.order_pickup import OrderPickupTask
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.services import customer_pilot_collaboration as staff, customer_pilot_staff_actions as actions
from test_customer_pilot_postgres import pilot, _ISOLATED
from test_customer_pilot_collaboration_postgres import prepare_chat
from test_customer_pilot_orders_postgres import add_order

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable database only')]

async def prepare_pickup(pilot, *, address=False, items=False, **changes):
    cid, actor = await prepare_chat(pilot)
    attrs = dict(status=OrderStatus.CONFIRMED, payment_status=PaymentStatus.ADVANCE_PAID,
        amount=4499, subtotal=4499, advance_amount=1000, advance_paid=1000, balance_paid=0,
        discount=0, market='IN', currency='INR', service_type=ServiceType.FULL_SERVICE,
        shipping_country='IN', shipping_name=None, shipping_address=None, shipping_mode=None)
    if address:
        attrs.update(shipping_name='Synthetic Buyer', shipping_phone='+919000000000',
            shipping_address='Synthetic address', shipping_city='Nashik', shipping_state='Maharashtra', shipping_pincode='422003')
    ref = await add_order(cid, **(attrs | changes))
    async with async_session_maker() as db:
        order = await db.scalar(select(Order).where(Order.order_number == ref))
        if items:
            db.add(OrderItem(order_id=order.id, product_name='Synthetic customised card', quantity=1,
                unit_price=4499, total=4499, discount=0))
            await db.commit()
        made = await staff.create(db, cid, actor, 'draft', f'Add pickup to {ref}, add 400 to the balance and send the pickup form.', uuid4().hex)
        job = await staff.claim(db)
        await staff.complete(db, UUID(job['id']), job['lease_token'], {'answer':'Prepared', 'draft':'', 'next_actions':[],
            'action_request': {'kind':'add_pickup','order_number':ref,'amount_paise':None}})
        return cid, actor, UUID(made['id']), order.id

async def execute(cid, actor, eid):
    async with async_session_maker() as db:
        return await actions.execute(db, cid, await db.get(Agent, actor.id), eid)

@pytest.mark.parametrize('address', [False, True])
async def test_pickup_preserves_receipts_and_reuses_address_or_sends_bound_form(pilot, address):
    cid, actor, eid, oid = await prepare_pickup(pilot, address=address, items=True)
    async with async_session_maker() as db:
        review = (await db.get(Entry, eid)).result['action_preview']
        assert review['balance_after_inr'] == '3899.00'
        assert review['paid_after_inr'] == '1000.00'
        assert review['pickup_address_available'] == address
        assert (await db.get(Order, oid)).amount == 4499
    results = await asyncio.gather(execute(cid, actor, eid), execute(cid, actor, eid))
    assert any(r['status'] == 'completed' for r in results)
    assert len(pilot.sent) == 1
    text = pilot.sent[0]['text']['body']
    assert '₹3,899' in text and '₹400' in text
    assert ('https://carboncraft.in/card-details/' in text) == (not address)
    assert '/pickup' not in text and 'will call' in text
    async with async_session_maker() as db:
        order = await db.get(Order, oid)
        assert order.amount == order.subtotal == Decimal('4899')
        assert order.advance_paid == 1000 and order.balance_paid == 0 and order.pickup_requested
        assert order.payment_status == PaymentStatus.ADVANCE_PAID
        task = await db.scalar(select(OrderPickupTask).where(OrderPickupTask.order_id == oid))
        assert task.status == ('verify_address' if address else 'awaiting_address') and task.notice_state == 'sent'
        assert await db.scalar(select(func.sum(OrderItem.total)).where(OrderItem.order_id == oid)) == order.amount
        conv = await db.get(Conversation, cid)
        with pytest.raises(HTTPException, match=''):
            await actions.preview(db, conv, actions.StaffAction(kind='add_pickup', order_number=order.order_number, amount_paise=None))
    await execute(cid, actor, eid)
    assert len(pilot.sent) == 1

@pytest.mark.parametrize('changes', [dict(pickup_requested=True), dict(service_type=ServiceType.DIY),
    dict(advance_paid=0), dict(amount=4000), dict(status=OrderStatus.IN_PRODUCTION), dict(shipping_country='US')])
async def test_invalid_pickup_never_has_executable_preview(pilot, changes):
    _, _, eid, oid = await prepare_pickup(pilot, **changes)
    async with async_session_maker() as db:
        row = await db.get(Entry, eid)
        assert row.status == 'needs_information' and not row.result.get('action_preview')
        assert row.result['answer']
    assert not pilot.sent

async def test_address_change_invalidates_review(pilot):
    cid, actor, eid, oid = await prepare_pickup(pilot, address=True)
    async with async_session_maker() as db:
        (await db.get(Order, oid)).shipping_address = 'Different synthetic address'
        await db.commit()
    with pytest.raises(HTTPException):
        await execute(cid, actor, eid)
    async with async_session_maker() as db:
        assert (await db.get(Order, oid)).amount == 4499
    assert not pilot.sent

async def test_unknown_send_keeps_saved_change_and_prevents_retry(pilot):
    cid, actor, eid, oid = await prepare_pickup(pilot, address=True)
    pilot.fail = True
    assert (await execute(cid, actor, eid))['status'] == 'action_review_needed'
    assert (await execute(cid, actor, eid))['status'] == 'action_review_needed'
    assert len(pilot.sent) == 1
    async with async_session_maker() as db:
        assert (await db.get(Order, oid)).amount == 4899
        assert (await db.scalar(select(OrderPickupTask).where(OrderPickupTask.order_id == oid))).notice_state == 'unknown'
