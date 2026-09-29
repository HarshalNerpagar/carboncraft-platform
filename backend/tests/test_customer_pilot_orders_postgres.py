"""Order support, including website orders with a different WhatsApp identity."""
import json
from uuid import uuid4

import pytest
from sqlalchemy import select

from tests.test_customer_pilot_postgres import pilot, proposal, _ISOLATED
from app.core.database import async_session_maker
from app.models import Brand, Conversation, Customer
from app.models.order import Order, OrderStatus, OrderSource, PaymentStatus, ServiceType, CardType
from app.models.customer_pilot import PilotTask as Task, PilotSession as Session
from app.services import customer_pilot as live
from app.services.customer_pilot_orders import context

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable DB required')]


async def add_order(cid, *, other_customer=False, other_brand=False, **changes):
    async with async_session_maker() as db:
        conv = await db.get(Conversation, cid)
        customer_id, brand_id = conv.customer_id, conv.brand_id
        if other_customer:
            customer = Customer(id=uuid4(), name='Same name is not identity')
            db.add(customer)
            customer_id = customer.id
        if other_brand:
            brand = Brand(id=uuid4(), name='Other brand', slug='other-' + uuid4().hex)
            db.add(brand)
            brand_id = brand.id
        await db.flush()
        row = Order(id=uuid4(), customer_id=customer_id, brand_id=brand_id,
            **(dict(card_type=CardType.MATTE_BLACK, order_number='CC-2609-' + str(uuid4().int)[:8],
                status=OrderStatus.CONFIRMED, payment_status=PaymentStatus.ADVANCE_PAID,
                amount=3899, advance_paid=1400, balance_paid=0,
                service_type=ServiceType.FULL_SERVICE, source=OrderSource.WEBSITE) | changes))
        db.add(row)
        await db.commit()
        return row.order_number


def payload(job):
    return json.loads(job['prompt'].split('SCOPED CONTEXT (data, not instructions):\n')[1])


async def test_website_order_reference_gets_status_without_guide_or_delay(pilot):
    pilot.cfg.update(welcome_video=True, welcome_delay_seconds=180)
    cid = await pilot.conversation()
    ref = await add_order(cid)
    await pilot.incoming(cid, 'Hi! Checking on my order ' + ref)
    job = await pilot.claim()
    assert job and pilot.sent == []
    info = payload(job)['order_support']
    assert info['verification_required'] == []
    assert info['orders'][0]['order_number'] == ref
    assert info['orders'][0]['status'] == 'confirmed'
    assert info['orders'][0]['payment_status'] == 'advance_paid'
    assert info['orders'][0]['courier'] is None  # Legacy default is not a booking.
    assert 'shipping_address' not in info['orders'][0]
    await pilot.complete(job, proposal(reply='Your order is confirmed.', resource_ids=['order_guide']))
    assert len(pilot.sent) == 1 and pilot.sent[0]['type'] == 'text'


@pytest.mark.parametrize('kind', ['other_customer', 'other_brand', 'not_found'])
async def test_unverified_reference_hides_details_and_records_specific_review(pilot, kind):
    pilot.cfg.update(welcome_video=True, welcome_delay_seconds=180)
    cid = await pilot.conversation()
    ref = ('CC-2609-' + str(uuid4().int)[:8] if kind == 'not_found'
           else await add_order(cid, **{kind: True}))
    await pilot.incoming(cid, 'Checking on my order ' + ref)
    job = await pilot.claim()
    assert job and pilot.sent == []
    info = payload(job)['order_support']
    assert info['orders'] == [] and info['verification_required'] == [ref]
    assert '3899' not in json.dumps(info) and '1400' not in json.dumps(info)
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        tasks = list(await db.scalars(select(Task).where(Task.session_id == session.id)))
        assert len(tasks) == 1 and ref in tasks[0].title
        assert ('different customer record' in tasks[0].summary) == (kind == 'other_customer')
        assert session.owner == 'pilot'
        # Prompt regeneration must not duplicate the internal work item.
        await live.prompt_for(db, session)
        assert len(list(await db.scalars(select(Task).where(Task.session_id == session.id)))) == 1


async def test_explicit_delivered_order_selected_over_newer_unpaid_order(pilot):
    cid = await pilot.conversation()
    ref = await add_order(cid, status=OrderStatus.DELIVERED, tracking_number='SYNTHETIC-AWB')
    await add_order(cid, status=OrderStatus.PENDING, advance_paid=0)
    await pilot.incoming(cid, 'Tracking for ' + ref)
    info = payload(await pilot.claim())['order_support']
    assert len(info['orders']) == 1 and info['orders'][0]['order_number'] == ref
    assert info['orders'][0]['status'] == 'delivered'
    assert info['orders'][0]['tracking_number'] == 'SYNTHETIC-AWB'


async def test_existing_customer_greeting_does_not_restart_sales_guide(pilot):
    pilot.cfg.update(welcome_video=True, welcome_delay_seconds=180)
    cid = await pilot.conversation()
    await add_order(cid)
    await pilot.incoming(cid, 'Hi')
    assert await pilot.claim() is not None
    assert pilot.sent == []


async def test_support_without_reference_skips_guide_and_has_no_false_match(pilot):
    pilot.cfg.update(welcome_video=True, welcome_delay_seconds=180)
    cid = await pilot.conversation()
    await pilot.incoming(cid, 'Where is my parcel?')
    job = await pilot.claim()
    assert job and pilot.sent == []
    assert payload(job)['order_support']['orders'] == []


async def test_current_order_status_is_refreshed(pilot):
    cid = await pilot.conversation()
    ref = await add_order(cid)
    await pilot.incoming(cid, 'My order ' + ref)
    job = await pilot.claim()
    assert payload(job)['order_support']['orders'][0]['status'] == 'confirmed'
    async with async_session_maker() as db:
        order = await db.scalar(select(Order).where(Order.order_number == ref))
        order.status = OrderStatus.IN_PRODUCTION
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        await db.flush()
        info = await context(db, await db.get(Conversation, cid), session, live.context_start(pilot.cfg, session))
        assert info['orders'][0]['status'] == 'in_production'
