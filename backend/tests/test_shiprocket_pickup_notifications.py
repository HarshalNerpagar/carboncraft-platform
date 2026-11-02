"""Single-shot pickup document sends on an isolated database, fake Meta only."""
import asyncio
from contextlib import asynccontextmanager
from datetime import timedelta
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import select, text
from fastapi import HTTPException

from app.core.database import Base, async_session_maker, engine
from app.models import Brand, Channel, Conversation, Customer, Message
from app.models.conversation import ConversationChannel
from app.models.customer_pilot import PilotSession
from app.models.order import Order, CardType, ServiceType, PaymentStatus, OrderStatus
from app.models.shiprocket_pickup import ShiprocketPickupIntent as Intent, ShiprocketPickupStep as Step
from app.services import shiprocket_pickup_notifications as notices, shiprocket_pickup_templates as template

ISOLATED = (engine.url.database or '').endswith('pickup_messaging_customer_pilot_test')
pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not ISOLATED, reason='Exact disposable pickup messaging DB required')]


@pytest_asyncio.fixture
async def case(monkeypatch):
    assert ISOLATED
    await engine.dispose()
    monkeypatch.setenv('SR_FORWARD_PICKUP_NOTIFICATIONS_ENABLED', 'true')
    monkeypatch.setenv('SR_FORWARD_PICKUP_ENABLED', 'true')
    monkeypatch.setenv('SR_FORWARD_PICKUP_PRODUCTION_SINCE', (notices.now() - timedelta(minutes=1)).isoformat())
    async with engine.begin() as conn:
        await conn.execute(text('CREATE EXTENSION IF NOT EXISTS vector'))
        await conn.run_sync(Base.metadata.create_all)
    from app.services import shiprocket_pickup_service, customer_pilot_media
    monkeypatch.setattr(shiprocket_pickup_service, 'label_bytes', AsyncMock(return_value=b'%PDF-1.4 synthetic'))
    monkeypatch.setattr(customer_pilot_media, 'upload_media', AsyncMock(return_value='synthetic-media'))
    monkeypatch.setattr(notices, 'approved_template', AsyncMock(return_value=False))
    state = NS(sent=[], failure=False, status=200, delay=False)
    async def send(client, payload):
        state.sent.append(payload)
        if state.delay:
            await asyncio.sleep(.1)
        if state.failure:
            raise TimeoutError('Synthetic response loss')
        return ('accepted', 'synthetic-wamid-' + uuid4().hex) if state.status == 200 else ('rejected', None)
    monkeypatch.setattr(notices, 'send_once', send)
    async with async_session_maker() as db:
        brand = await db.scalar(select(Brand).where(Brand.slug == 'carboncraft'))
        if not brand:
            brand = Brand(id=uuid4(), slug='carboncraft', name='Synthetic')
            db.add(brand)
            await db.flush()
        customer = Customer(id=uuid4(), name='Synthetic Buyer', phone='+919' + str(uuid4().int)[:9])
        channel = Channel(id=uuid4(), brand_id=brand.id, phone_number_id='synthetic-' + uuid4().hex,
            channel_type=ConversationChannel.WHATSAPP)
        db.add_all([customer, channel])
        await db.flush()
        conv = Conversation(id=uuid4(), brand_id=brand.id, customer_id=customer.id, channel_id=channel.id,
            channel=ConversationChannel.WHATSAPP, last_customer_message_at=notices.now())
        db.add(conv)
        await db.flush()
        session = PilotSession(id=uuid4(), conversation_id=conv.id, status='active', owner='pilot',
            last_inbound_at=notices.now())
        order = Order(id=uuid4(), brand_id=brand.id, customer_id=customer.id, conversation_id=conv.id,
            order_number='SYN-' + uuid4().hex[:12], card_type=CardType.MATTE_BLACK,
            service_type=ServiceType.FULL_SERVICE, amount=3899, advance_amount=1400, advance_paid=1400,
            pickup_requested=True, status=OrderStatus.CONFIRMED, payment_status=PaymentStatus.ADVANCE_PAID)
        db.add_all([order, session])
        await db.flush()
        intent = Intent(id=uuid4(), brand_id=brand.id, order_id=order.id, purpose='order',
            provider_reference='SYN-' + uuid4().hex[:20], state='pickup_scheduled', parcel={},
            address={'phone': '9000000000'}, awb='SYN-' + uuid4().hex[:10], courier='DTDC Air',
            label_url='https://shiprocket.in/synthetic.pdf', pickup_date='8 October 2026')
        db.add(intent)
        await db.flush()
        db.add(Step(intent_id=intent.id, step='pickup', state='succeeded',
            result={'pickup_date': intent.pickup_date, 'evidence': {'source': 'provider_response'}}))
        await db.commit()
        state.id, state.cid, state.sid, state.order_id, state.channel = intent.id, conv.id, session.id, order.id, channel.id
        state.recipient = customer.phone.removeprefix('+')
    yield state
    await engine.dispose()


async def run(case):
    async with async_session_maker() as db:
        await notices.notify(db, case.id)


async def read(case):
    async with async_session_maker() as db:
        return await db.scalar(select(Step).where(Step.intent_id == case.id, Step.step == notices.STEP))


async def test_one_real_document_bound_to_buyer_not_collection_phone(case):
    case.delay = True
    await asyncio.gather(*(run(case) for _ in range(5)))
    assert len(case.sent) == 1
    payload = case.sent[0]
    assert payload['to'] == case.recipient and payload['to'] != '919000000000'
    assert payload['type'] == 'document' and payload['document']['id'] == 'synthetic-media'
    assert 'label_url' not in str(payload) and 'shiprocket.in' not in str(payload)
    assert payload['biz_opaque_callback_data'].startswith('cc-pickup-v1:')
    async with async_session_maker() as db:
        row = await db.scalar(select(Step).where(Step.intent_id == case.id, Step.step == notices.STEP))
        message = await db.get(Message, row.result['message_id'])
        assert message.message_type.value == 'document' and message.media_url == 'pickup-label:' + str(case.id)
        assert (await notices.message_label_bytes(db, message)).startswith(b'%PDF-')
    await run(case)
    assert len(case.sent) == 1


@pytest.mark.parametrize('kind', ['disabled', 'trial', 'historical_order', 'historical_intent', 'unpaid', 'cancelled', 'no_schedule_proof', 'already_collected'])
async def test_unsuited_requests_never_send(case, monkeypatch, kind):
    async with async_session_maker() as db:
        intent, order = await db.get(Intent, case.id), await db.get(Order, case.order_id)
        if kind == 'disabled': monkeypatch.setenv('SR_FORWARD_PICKUP_NOTIFICATIONS_ENABLED', 'false')
        if kind == 'trial': intent.purpose = 'founder_trial'
        if kind == 'historical_order': order.created_at = notices.now() - timedelta(days=1)
        if kind == 'historical_intent': intent.created_at = notices.now() - timedelta(days=1)
        if kind == 'unpaid': order.payment_status = PaymentStatus.PENDING
        if kind == 'cancelled': order.status = OrderStatus.CANCELLED
        if kind == 'already_collected': intent.state = 'collected'
        if kind == 'no_schedule_proof':
            row = await db.scalar(select(Step).where(Step.intent_id == case.id, Step.step == 'pickup'))
            row.state = 'unknown'
        await db.commit()
    await run(case)
    assert case.sent == []


@pytest.mark.parametrize('owner,status,reason', [('human', 'paused', 'human_owned'), ('human', 'stopped', 'stopped')])
async def test_human_takeover_and_stop_are_respected(case, owner, status, reason):
    async with async_session_maker() as db:
        session = await db.get(PilotSession, case.sid)
        session.owner, session.status = owner, status
        await db.commit()
    await run(case)
    assert case.sent == [] and (await read(case)).result['reason'] == reason


async def test_no_inbound_window_requires_approved_document_template(case, monkeypatch):
    async with async_session_maker() as db:
        conv = await db.get(Conversation, case.cid)
        conv.last_customer_message_at = notices.now() - timedelta(days=2)
        session = await db.get(PilotSession, case.sid)
        session.last_inbound_at = notices.now() - timedelta(days=2)
        await db.commit()
    await run(case)
    assert not case.sent and (await read(case)).result['reason'] == 'template_required'
    monkeypatch.setattr(notices, 'approved_template', AsyncMock(return_value=True))
    await run(case)
    assert case.sent[0]['type'] == 'template'
    assert case.sent[0]['template']['name'] == template.NAME
    assert case.sent[0]['template']['components'][0]['parameters'][0]['document']['id'] == 'synthetic-media'


async def test_unknown_send_retained_and_late_correlated_receipt_recovers_without_send(case):
    case.failure = True
    await run(case)
    row = await read(case)
    assert row.state == 'unknown'
    await run(case)
    assert len(case.sent) == 1
    async with async_session_maker() as db:
        await notices.record_receipt(db, 'late-synthetic', 'delivered',
            opaque='cc-pickup-v1:' + str(row.id), channel_id=uuid4())
        assert (await notices.summary(db, case.id))['state'] == 'unknown'
        await notices.record_receipt(db, 'late-synthetic', 'delivered',
            opaque='cc-pickup-v1:' + str(row.id), channel_id=case.channel)
        result = await notices.summary(db, case.id)
        assert result['state'] == 'accepted' and result['delivery_status'] == 'delivered'
        await notices.record_receipt(db, 'late-synthetic', 'sent', channel_id=case.channel)
        assert (await notices.summary(db, case.id))['delivery_status'] == 'delivered'
    await run(case)
    assert len(case.sent) == 1


async def test_rejected_not_automatically_retried(case):
    case.status = 400
    await run(case)
    await run(case)
    assert len(case.sent) == 1 and (await read(case)).state == 'rejected'


async def test_lost_worker_claim_becomes_unknown_not_replayed(case):
    async with async_session_maker() as db:
        db.add(Step(intent_id=case.id, step=notices.STEP, state='attempting',
            result={'lease_until': (notices.now() - timedelta(minutes=1)).isoformat()}))
        await db.commit()
    await run(case)
    assert not case.sent and (await read(case)).state == 'unknown'


async def test_private_label_rejects_other_customer_conversation(case):
    await run(case)
    async with async_session_maker() as db:
        row = await db.scalar(select(Step).where(Step.intent_id == case.id, Step.step == notices.STEP))
        message = await db.get(Message, row.result['message_id'])
        order = await db.get(Order, case.order_id)
        unrelated = Customer(phone='+918' + str(uuid4().int)[:9])
        db.add(unrelated)
        await db.flush()
        order.customer_id = unrelated.id
        await db.commit()
        with pytest.raises(HTTPException):
            await notices.message_label_bytes(db, message)


@pytest.mark.parametrize('change', ['human_takeover', 'recipient_changed'])
async def test_upload_is_not_authorization_to_ignore_changed_control(case, monkeypatch, change):
    from app.services import customer_pilot_media
    async def upload(*args):
        async with async_session_maker() as other:
            if change == 'human_takeover':
                session = await other.get(PilotSession, case.sid)
                session.owner, session.status = 'human', 'paused'
            else:
                order = await other.get(Order, case.order_id)
                customer = await other.get(Customer, order.customer_id)
                customer.phone = '+918' + str(uuid4().int)[:9]
            await other.commit()
        return 'synthetic-media'
    monkeypatch.setattr(customer_pilot_media, 'upload_media', upload)
    await run(case)
    assert not case.sent
    assert (await read(case)).state == 'blocked'


async def test_polling_does_not_enrol_historical_and_trial_notifications(case):
    async with async_session_maker() as db:
        row = await db.get(Intent, case.id)
        row.created_at = notices.now() - timedelta(days=1)
        await db.commit()
    await notices.process_due()
    # Other synthetic cases deliberately remain in this shared disposable schema;
    # the polling boundary must exclude this historical identity specifically.
    assert all(payload['to'] != case.recipient for payload in case.sent)
    assert await read(case) is None


async def test_delayed_callback_receipt_does_not_open_service_window(case):
    async with async_session_maker() as db:
        session = await db.get(PilotSession, case.sid)
        session.last_inbound_at = notices.now() - timedelta(days=2)
        conv = await db.get(Conversation, case.cid)
        conv.last_customer_message_at = notices.now()
        await db.commit()
    await run(case)
    assert not case.sent and (await read(case)).result['reason'] == 'template_required'


@pytest.mark.parametrize('failure', [False, True])
async def test_expired_preparation_owner_cannot_send_after_claim_changed(case, monkeypatch, failure):
    from app.services import customer_pilot_media
    async def upload(*args):
        async with async_session_maker() as other:
            step = await other.scalar(select(Step).where(Step.intent_id == case.id, Step.step == notices.STEP))
            step.result = {**step.result, 'claim': 'different-worker'}
            if failure:
                step.state = 'accepted'
            await other.commit()
        if failure:
            raise TimeoutError('Synthetic stale uploader failed')
        return 'synthetic-media'
    monkeypatch.setattr(customer_pilot_media, 'upload_media', upload)
    await run(case)
    assert not case.sent
    if failure:
        assert (await read(case)).state == 'accepted'


async def test_interrupted_send_marked_unknown_after_collection(case):
    async with async_session_maker() as db:
        intent = await db.get(Intent, case.id)
        intent.state = 'collected'
        db.add(Step(intent_id=case.id, step=notices.STEP, state='attempting',
            updated_at=notices.now() - timedelta(minutes=5),
            result={'lease_until': (notices.now() - timedelta(minutes=1)).isoformat()}))
        await db.commit()
    await notices.process_due()
    assert (await read(case)).state == 'unknown'
    assert all(payload['to'] != case.recipient for payload in case.sent)


async def test_template_exact_schema_and_synthetic_review_only():
    row = template.registration_payload('synthetic-header-handle')
    assert row['category'] == 'UTILITY'
    assert row['components'][0]['format'] == 'DOCUMENT'
    row['status'] = 'APPROVED'
    assert template.matches(row)
    row['components'][0]['format'] = 'IMAGE'
    assert not template.matches(row)


@pytest.mark.parametrize('status,payload,expected', [(200, {'messages': [{'id': 'synthetic'}]}, 'accepted'),
    (200, {}, 'unknown'), (400, {'error': {'code': 100}}, 'rejected'), (500, {}, 'unknown')])
async def test_transport_is_one_post_not_retry(case, monkeypatch, status, payload, expected):
    # Exercise the actual transport rather than the fixture's send stub.
    import importlib
    import app.integrations.http_pool as pool
    original = importlib.reload(notices).send_once
    calls = []
    @asynccontextmanager
    async def fake_pool(**kwargs):
        async def post(*args, **values):
            calls.append(values)
            return NS(status_code=status, json=lambda: payload)
        yield NS(post=post)
    monkeypatch.setattr(pool, 'pooled_client', fake_pool)
    result = await original(NS(base_url='https://invalid.test', _get_headers=lambda: {}), {'type': 'document'})
    assert result[0] == expected and len(calls) == 1


async def test_disabled_order_rollout_cannot_send_even_when_notifications_enabled(case, monkeypatch):
    monkeypatch.setenv('SR_FORWARD_PICKUP_ENABLED', 'false')
    monkeypatch.setenv('SR_FORWARD_PICKUP_PILOT_ORDER_ID', '')
    await run(case)
    assert not case.sent
    row = await read(case)
    assert row.state == 'blocked' and row.result['reason'] == 'order_unavailable'


async def test_exact_order_pilot_can_send_with_broad_rollout_disabled(case, monkeypatch):
    monkeypatch.setenv('SR_FORWARD_PICKUP_ENABLED', 'false')
    monkeypatch.setenv('SR_FORWARD_PICKUP_PILOT_ORDER_ID', str(case.order_id))
    await run(case)
    assert len(case.sent) == 1 and (await read(case)).state == 'accepted'
