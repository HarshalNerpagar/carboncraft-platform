"""Brand-isolated Meta routing and notification payloads, fake provider only."""
from contextlib import asynccontextmanager
import importlib
from datetime import timedelta
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import select

from tests.test_shiprocket_pickup_notifications import case, ISOLATED
from app.core.database import async_session_maker
from app.models import Brand, Channel, Conversation, Customer, Message
from app.models.conversation import ConversationChannel
from app.models.message import SenderType, MessageType
from app.models.order import Order
from app.models.payment import Payment, PaymentType, TransactionStatus
from app.models.qualification import QualificationSession
from app.models.shiprocket_pickup import ShiprocketPickupIntent as Intent, ShiprocketPickupStep as Step
from app.services import shiprocket_pickup_notifications as notices, shiprocket_pickup_service as flow
from app.services import shiprocket_pickup_metalexpress_form_templates as form
from app.services import shiprocket_pickup_metalexpress_templates as label

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not ISOLATED, reason='Exact disposable pickup message database required')]


@pytest_asyncio.fixture
async def me(case, monkeypatch):
    monkeypatch.setenv('SR_ME_FORWARD_PICKUP_ENABLED', 'true')
    monkeypatch.setenv('SR_ME_FORWARD_PICKUP_NOTIFICATIONS_ENABLED', 'true')
    monkeypatch.setenv('SR_ME_FORWARD_PICKUP_PRODUCTION_SINCE', (notices.now() - timedelta(minutes=1)).isoformat())
    monkeypatch.setattr(notices, 'routed_waba', AsyncMock(return_value='222'))
    clients = importlib.import_module('app.integrations.whatsapp_client')
    case.senders = []
    def client_for(channel):
        case.senders.append(channel.id)
        return NS(base_url='https://invalid.test', phone_number_id=channel.phone_number_id,
            _get_headers=lambda: {'Authorization': 'Bearer synthetic-me-token'})
    monkeypatch.setattr(clients, 'whatsapp_client_for', client_for)
    async with async_session_maker() as db:
        brand = await db.scalar(select(Brand).where(Brand.slug == 'metalexpress'))
        if not brand:
            brand = Brand(id=uuid4(), slug='metalexpress', name='Synthetic MetalExpress')
            db.add(brand)
            await db.flush()
        intent, order = await db.get(Intent, case.id), await db.get(Order, case.order_id)
        old_conv = await db.get(Conversation, case.cid)
        case.cc_cid, case.cc_channel = case.cid, case.channel
        channel = Channel(id=uuid4(), brand_id=brand.id, phone_number_id='me-synthetic-' + uuid4().hex,
            channel_type=ConversationChannel.WHATSAPP, access_token='synthetic-me-token')
        db.add(channel)
        await db.flush()
        conv = Conversation(id=uuid4(), brand_id=brand.id, customer_id=old_conv.customer_id,
            channel_id=channel.id, channel=ConversationChannel.WHATSAPP, last_customer_message_at=notices.now())
        db.add(conv)
        await db.flush()
        db.add(Message(conversation_id=conv.id, content='Synthetic inbound', sender_type=SenderType.CUSTOMER,
            message_type=MessageType.TEXT, provider_sent_at=notices.now()))
        order.brand_id, order.conversation_id = brand.id, conv.id
        order.order_number = 'ME-SYN-' + uuid4().hex[:12]
        order.razorpay_order_id = 'order-synthetic-' + uuid4().hex
        payment_id = 'pay-synthetic-' + uuid4().hex
        payment = Payment(id=uuid4(), order_id=order.id, brand_id=brand.id, currency='INR', amount=1400,
            payment_type=PaymentType.ADVANCE, status=TransactionStatus.SUCCESS,
            verified_at=notices.now(), razorpay_payment_id=payment_id, razorpay_order_id=order.razorpay_order_id,
            gateway_response={'id': payment_id, 'order_id': order.razorpay_order_id, 'currency': 'INR',
                'amount': 140000, 'amount_refunded': 0, 'status': 'captured', 'captured': True})
        db.add(payment)
        intent.brand_id = brand.id
        case.brand, case.channel, case.cid = brand.id, channel.id, conv.id
        case.payment_id = payment.id
        await db.commit()
    yield case


async def form_ready(me):
    async with async_session_maker() as db:
        intent = await db.get(Intent, me.id)
        intent.state = 'awaiting_confirmation'
        intent.awb = intent.label_url = intent.pickup_date = intent.courier = None
        intent.address = {'name': 'Synthetic collection person', 'phone': '9000000000',
            'address': '12 Test Road', 'landmark': '', 'city': 'Nashik', 'state': 'Maharashtra',
            'pincode': '422003', 'email': 'synthetic@example.invalid'}
        intent.address_digest = flow.digest(intent.address)
        await db.commit()


async def test_me_form_uses_own_sender_and_site_even_with_same_customer_cc_chat(me):
    await form_ready(me)
    async with async_session_maker() as db:
        await notices.notify_form(db, me.id)
        step = await db.scalar(select(Step).where(Step.intent_id == me.id, Step.step == notices.FORM_STEP))
        assert step.result['channel_id'] == str(me.channel)
        assert step.result['brand_slug'] == 'metalexpress'
        message = await db.get(Message, step.result['message_id'])
        assert message.conversation_id == me.cid and 'MetalExpress' in message.content
        assert 'CarbonCraft' not in message.content
    assert me.senders == [me.channel] and me.cc_channel not in me.senders
    payload = me.sent[0]
    assert 'https://metalexpress.in/pickup/forward/' in payload['text']['body']
    assert 'carboncraft' not in str(payload).lower()


async def test_me_label_uses_own_brand_and_private_filename(me):
    async with async_session_maker() as db:
        await notices.notify(db, me.id)
    assert me.senders == [me.channel]
    assert me.sent[0]['document']['filename'].startswith('MetalExpress-collection-')
    assert 'MetalExpress' in me.sent[0]['document']['caption']
    assert 'CarbonCraft' not in str(me.sent[0])


async def test_me_template_checks_own_definition_for_closed_window(me, monkeypatch):
    await form_ready(me)
    async with async_session_maker() as db:
        message = await db.scalar(select(Message).where(Message.conversation_id == me.cid))
        message.provider_sent_at = notices.now() - timedelta(days=2)
        await db.commit()
    approved = AsyncMock(return_value=True)
    monkeypatch.setattr(notices, 'approved_template', approved)
    async with async_session_maker() as db:
        await notices.notify_form(db, me.id)
    assert approved.call_args.args[1] is form
    assert me.sent[0]['template']['name'] == form.NAME


@pytest.mark.parametrize('problem', ['me_off', 'wrong_cc_conversation', 'invalid_waba', 'stop'])
async def test_me_fail_closed_without_touching_cc(me, monkeypatch, problem):
    await form_ready(me)
    async with async_session_maker() as db:
        order = await db.get(Order, me.order_id)
        if problem == 'me_off': monkeypatch.setenv('SR_ME_FORWARD_PICKUP_ENABLED', 'false')
        if problem == 'wrong_cc_conversation': order.conversation_id = me.cc_cid
        if problem == 'invalid_waba': monkeypatch.setattr(notices, 'routed_waba', AsyncMock(return_value=None))
        if problem == 'stop':
            db.add(QualificationSession(conversation_id=me.cid, brand_id=me.brand,
                channel_id=me.channel, status='stopped', state={}, flow_version='synthetic'))
        await db.commit()
        await notices.notify_form(db, me.id)
    assert not me.sent


async def test_me_scheduler_works_when_cc_notification_flag_is_off(me, monkeypatch):
    await form_ready(me)
    monkeypatch.setenv('SR_FORWARD_PICKUP_NOTIFICATIONS_ENABLED', 'false')
    await notices.process_due()
    own = [payload for payload in me.sent if payload['to'] == me.recipient]
    assert len(own) == 1 and 'MetalExpress' in own[0]['text']['body']


@pytest.mark.parametrize('kind', ['form', 'label'])
async def test_late_receipt_restores_correct_me_brand_and_rejects_cc_sender(me, kind):
    if kind == 'form': await form_ready(me)
    me.failure = True
    async with async_session_maker() as db:
        await (notices.notify_form(db, me.id) if kind == 'form' else notices.notify(db, me.id))
        key = notices.FORM_STEP if kind == 'form' else notices.STEP
        prefix = 'cc-pickup-form-v1:' if kind == 'form' else 'cc-pickup-v1:'
        step = await db.scalar(select(Step).where(Step.intent_id == me.id, Step.step == key))
        identity = 'me-receipt-' + uuid4().hex
        await notices.record_receipt(db, identity, 'delivered', opaque=prefix + str(step.id), channel_id=me.cc_channel)
        await db.refresh(step)
        assert step.state == 'unknown'
        await notices.record_receipt(db, identity, 'delivered', opaque=prefix + str(step.id), channel_id=me.channel)
        await db.refresh(step)
        message = await db.get(Message, step.result['message_id'])
        assert message.conversation_id == me.cid and 'MetalExpress' in message.content
        assert 'CarbonCraft' not in message.content
        assert message.message_type == (MessageType.TEXT if kind == 'form' else MessageType.DOCUMENT)


async def test_account_membership_precedes_approval_and_uses_actual_me_waba(me, monkeypatch):
    from app.core.config import settings
    import app.integrations.http_pool as pool
    # Exercise the actual resolver, replacing only the HTTP boundary.
    original_resolver = __import__('importlib').reload(notices).routed_waba
    monkeypatch.setattr(notices, 'routed_waba', original_resolver)
    monkeypatch.setattr(settings, 'whatsapp_business_account_id', '111')
    monkeypatch.setattr(settings, 'whatsapp_business_account_id_metalexpress', '222')
    calls = []
    state = NS(membership=True)
    client = NS(phone_number_id='me-phone', _get_headers=lambda: {'Authorization': 'Bearer me-token'})
    @asynccontextmanager
    async def fake_pool(**kwargs):
        async def get(url, **values):
            calls.append((url, values))
            if url.endswith('/phone_numbers'):
                return NS(status_code=200, json=lambda: {'data': [{'id': 'me-phone' if state.membership else 'cc-phone'}]})
            return NS(status_code=200, json=lambda: {'data': [form.registration_payload() | {'status': 'APPROVED'}]})
        yield NS(get=get)
    monkeypatch.setattr(pool, 'pooled_client', fake_pool)
    assert await notices.approved_template(client, form)
    assert [url for url, _ in calls] == ['https://graph.facebook.com/v21.0/222/phone_numbers',
        'https://graph.facebook.com/v21.0/222/message_templates']
    state.membership = False
    calls.clear()
    assert not await notices.approved_template(client, form)
    assert len(calls) == 1


async def test_me_template_schema_names_brand_and_correct_site():
    value = form.registration_payload() | {'status': 'APPROVED'}
    assert form.matches(value) and 'CarbonCraft' not in str(value)
    value['components'][-1]['buttons'][0]['url'] = 'https://shiprocket.carboncraft.in/pickup/forward/{{1}}'
    assert not form.matches(value)
    pdf = label.registration_payload('synthetic-handle') | {'status': 'APPROVED'}
    assert label.matches(pdf) and 'CarbonCraft' not in str(pdf)


async def test_me_receipt_requires_original_brand_stamp(me):
    await form_ready(me)
    me.failure = True
    async with async_session_maker() as db:
        await notices.notify_form(db, me.id)
        step = await db.scalar(select(Step).where(Step.intent_id == me.id, Step.step == notices.FORM_STEP))
        step.result = {key: value for key, value in step.result.items() if key != 'brand_slug'}
        await db.commit()
        await notices.record_receipt(db, 'wrong-brand-stamp-' + uuid4().hex, 'delivered',
            opaque='cc-pickup-form-v1:' + str(step.id), channel_id=me.channel)
        await db.refresh(step)
        assert step.state == 'unknown' and not step.result.get('message_id')


@pytest.mark.parametrize('evidence', ['unverified', 'authorized', 'wrong_provider_order'])
async def test_me_order_status_alone_cannot_authorize_form_send(me, evidence):
    await form_ready(me)
    async with async_session_maker() as db:
        payment = await db.get(Payment, me.payment_id)
        if evidence == 'unverified': payment.verified_at = None
        if evidence == 'authorized': payment.gateway_response = {**payment.gateway_response, 'status': 'authorized', 'captured': False}
        if evidence == 'wrong_provider_order': payment.gateway_response = {**payment.gateway_response, 'order_id': 'different-order'}
        await db.commit()
        await notices.notify_form(db, me.id)
        step = await db.scalar(select(Step).where(Step.intent_id == me.id, Step.step == notices.FORM_STEP))
        assert step.state == 'blocked' and step.result['reason'] == 'payment_not_verified'
    assert not me.sent
