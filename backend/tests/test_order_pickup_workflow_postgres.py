"""Pickup intake state transitions and notification safety with fake providers."""
from types import SimpleNamespace
import importlib
from unittest.mock import AsyncMock
from uuid import UUID

import pytest
from sqlalchemy import select

from tests.test_customer_pilot_postgres import pilot, _ISOLATED
from tests.test_customer_pilot_orders_postgres import add_order
from app.core.database import async_session_maker
from app.models.order import Order, PaymentStatus, ServiceType
from app.models.order_pickup import OrderPickupTask
from app.models.customer_pilot import PilotSession
from app.services import order_pickup_workflow as flow
from app.api.admin.customer_pilot import pickup_action, PickupAction
from fastapi import HTTPException

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable DB required')]


def address(order):
    order.shipping_name, order.shipping_phone = 'Synthetic buyer', '+919000000001'
    order.shipping_address, order.shipping_city = '12 Test Road', 'Test City'
    order.shipping_state, order.shipping_pincode = 'Maharashtra', '422003'


async def order_for(pilot, **changes):
    cid = await pilot.conversation()
    ref = await add_order(cid, pickup_requested=True, advance_amount=1400, **changes)
    return cid, ref


async def test_paid_callback_idempotent_then_address_received(pilot):
    _, ref = await order_for(pilot)
    async with async_session_maker() as db:
        order = await db.scalar(select(Order).where(Order.order_number == ref))
        task = await flow.sync_order(db, order)
        await db.commit()
        assert task.status == 'awaiting_address'
        same = await flow.sync_order(db, order)
        assert same.id == task.id
        address(order)
        await flow.sync_order(db, order)
        await db.commit()
        assert task.status == 'verify_address'
        assert len(list(await db.scalars(select(OrderPickupTask).where(OrderPickupTask.order_id == order.id)))) == 1


@pytest.mark.parametrize('changes', [dict(payment_status=PaymentStatus.PENDING),
    dict(awaiting_payment_verification=True), dict(advance_paid=1000),
    dict(service_type=ServiceType.DIY), dict(pickup_requested=False), dict(market='AE')])
async def test_unpaid_ineligible_orders_do_not_start_pickup(pilot, changes):
    cid = await pilot.conversation()
    ref = await add_order(cid, **(dict(pickup_requested=True, advance_amount=1400) | changes))
    async with async_session_maker() as db:
        order = await db.scalar(select(Order).where(Order.order_number == ref))
        assert await flow.sync_order(db, order) is None


async def test_placeholder_address_is_not_ready(pilot):
    _, ref = await order_for(pilot)
    async with async_session_maker() as db:
        order = await db.scalar(select(Order).where(Order.order_number == ref))
        address(order)
        order.shipping_address = 'To be collected'
        assert (await flow.sync_order(db, order)).status == 'awaiting_address'


async def test_staff_verification_and_address_change_require_new_call(pilot):
    _, ref = await order_for(pilot)
    async with async_session_maker() as db:
        order = await db.scalar(select(Order).where(Order.order_number == ref))
        address(order)
        task = await flow.sync_order(db, order)
        await db.commit()
        await pickup_action(task.id, PickupAction(action='verify_address', note='Called buyer and verified collection address.'), db)
        assert task.status == 'ready_for_booking'
        order.shipping_address = '34 New Test Road'
        await db.commit()
        task = await flow.sync_order(db, order)
        assert task.status == 'verify_address'
        assert task.resolution_note is None
        with pytest.raises(HTTPException) as error:
            await pickup_action(task.id, PickupAction(action='complete', note='Synthetic courier reference'), db)
        assert error.value.status_code == 409


async def test_cancelled_request_is_not_reopened_by_reconciliation(pilot):
    _, ref = await order_for(pilot)
    async with async_session_maker() as db:
        order = await db.scalar(select(Order).where(Order.order_number == ref))
        task = await flow.sync_order(db, order)
        task.status = 'cancelled'
        await db.commit()
        assert (await flow.sync_order(db, order)).status == 'cancelled'


@pytest.mark.parametrize('uncertain', [False, True])
async def test_notice_only_once_and_uncertain_not_retried(pilot, monkeypatch, uncertain):
    cid, ref = await order_for(pilot)
    send = AsyncMock(side_effect=TimeoutError() if uncertain else None,
        return_value={'messages': [{'id': 'synthetic.pickup.notice'}]})
    monkeypatch.setattr(importlib.import_module('app.integrations.whatsapp_client'), 'whatsapp_client_for', lambda _: SimpleNamespace(send_text_message=send))
    monkeypatch.setattr('app.services.whatsapp_service.WhatsAppService.log_outbound_message', AsyncMock())
    async with async_session_maker() as db:
        order = await db.scalar(select(Order).where(Order.order_number == ref))
        address(order)
        task = await flow.sync_order(db, order)
        await db.commit()
        await flow.notify(db, order, task)
        await db.refresh(task)
        await db.refresh(order)
        await flow.notify(db, order, task)
        assert send.await_count == 1
        assert 'will call' in send.call_args.args[1]
        assert task.notice_state == ('unknown' if uncertain else 'sent')


async def test_human_takeover_suppresses_automatic_notice(pilot, monkeypatch):
    cid, ref = await order_for(pilot)
    await pilot.incoming(cid, 'Hello')
    send = AsyncMock()
    monkeypatch.setattr(importlib.import_module('app.integrations.whatsapp_client'), 'whatsapp_client_for', lambda _: SimpleNamespace(send_text_message=send))
    async with async_session_maker() as db:
        session = await db.scalar(select(PilotSession).where(PilotSession.conversation_id == cid))
        session.owner, session.status = 'human', 'paused'
        order = await db.scalar(select(Order).where(Order.order_number == ref))
        task = await flow.sync_order(db, order)
        await db.commit()
        await flow.notify(db, order, task)
        send.assert_not_called()


async def test_unlinked_reference_cannot_get_secure_form(pilot):
    from app.models import Conversation
    from app.services.customer_pilot_orders import secure_details_url
    from app.services import customer_pilot as live
    cid = await pilot.conversation()
    ref = await add_order(cid, other_customer=True)
    await pilot.incoming(cid, 'My order ' + ref)
    async with async_session_maker() as db:
        session = await db.scalar(select(PilotSession).where(PilotSession.conversation_id == cid))
        assert await secure_details_url(db, await db.get(Conversation, cid), session, live.context_start(pilot.cfg, session)) is None


async def test_checkout_builder_preserves_pickup_entitlement_and_fee(pilot):
    from app.api.website.orders import WebsiteOrderCreate, _build_website_order_create
    from app.models import Brand
    from app.services.order_service import OrderService
    from decimal import Decimal
    cart = WebsiteOrderCreate(service='full-service', paymentOption='installment', tier='classic',
        product={'name': 'Metal card', 'price': 3499},
        paymentDetails={'price': 3499, 'total': 3899, 'payNow': 1400}, needsPickup=True)
    data = _build_website_order_create(cart, Brand(id=pilot.brand_id, slug='carboncraft', name='CarbonCraft'),
        'Synthetic buyer', '+919000000001', None)
    assert data.pickup_requested and data.subtotal == Decimal('3899')
    assert data.website_advance_amount == Decimal('1400')
    existing = Order(pickup_requested=True)
    OrderService(None)._enrich_order(existing, {'pickup_requested': False})
    assert existing.pickup_requested


async def test_expired_window_does_not_send_free_text(pilot, monkeypatch):
    from datetime import datetime, timedelta, timezone
    from app.models import Conversation
    cid, ref = await order_for(pilot)
    send = AsyncMock()
    monkeypatch.setattr(importlib.import_module('app.integrations.whatsapp_client'), 'whatsapp_client_for', lambda _: SimpleNamespace(send_text_message=send))
    async with async_session_maker() as db:
        conv = await db.get(Conversation, cid)
        conv.last_customer_message_at = datetime.now(timezone.utc) - timedelta(days=2)
        order = await db.scalar(select(Order).where(Order.order_number == ref))
        task = await flow.sync_order(db, order)
        await db.commit()
        await flow.notify(db, order, task)
        send.assert_not_called()
