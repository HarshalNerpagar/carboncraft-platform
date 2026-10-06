"""Mira inbound visibility is owned, read-only, and free of private courier artifacts."""
from datetime import datetime, timezone
from types import SimpleNamespace
from uuid import uuid4
import json
import pytest
from sqlalchemy import select
from app.core.database import async_session_maker
from app.models import Brand, Customer, Conversation
from app.models.message import Message, MessageType, SenderType
from app.models.shiprocket_pickup import ShiprocketPickupIntent as Intent, ShiprocketPickupStep as Step
from app.models.order import Order
from app.services.customer_pilot_pickup_context import context
from app.services.shiprocket_pickup_receipt_service import record
from app.services.shiprocket_pickup_notifications import recipient_fingerprint
from tests.test_shiprocket_forward_pickup_postgres import setup, ISOLATED
from tests.test_shiprocket_pickup_operations_postgres import customer_collection
pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not ISOLATED, reason='Disposable shiprocket_test DB required')]


async def owned(db, row):
    order = await db.get(Order, row.order)
    return order, order.customer_id, order.brand_id


async def notice(db, row, *, state='accepted', delivered=True):
    order, buyer, brand = await owned(db, row)
    customer = await db.get(Customer, buyer)
    conv = Conversation(id=uuid4(), customer_id=buyer, brand_id=brand)
    db.add(conv); await db.flush()
    msg = Message(id=uuid4(), conversation_id=conv.id, sender_type=SenderType.AGENT,
        message_type=MessageType.DOCUMENT, content='Synthetic label notice', media_url='pickup-label:'+str(row.intent),
        delivered_at=datetime.now(timezone.utc) if delivered else None)
    db.add(msg); await db.flush()
    step = Step(intent_id=row.intent, step='whatsapp:scheduled:v1', state=state,
        result={'conversation_id': str(conv.id), 'message_id': str(msg.id),
            'buyer_id': str(buyer), 'recipient_hash': recipient_fingerprint(customer.phone),
            'delivery_status': 'accepted', 'private': 'Never show notes or document links'})
    db.add(step); await db.commit()
    return conv.id, msg.id, step.id


async def test_inbound_facts_do_not_infer_outbound_or_workshop_production(setup):
    row = await customer_collection(setup, state='completed', cards=3)
    async with async_session_maker() as db:
        order, buyer, brand = await owned(db, row)
        intent = await db.get(Intent, row.intent)
        intent.label_url = 'https://private.example.invalid/secret-label.pdf'
        intent.pickup_token = 'private-token-do-not-output'
        intent.address = {'phone': '9000000001', 'email': 'private@example.invalid', 'address': 'private place'}
        intent.tracking_status = 'DELIVERED'; intent.tracking_at = datetime.now(timezone.utc)
        await db.commit()
        value = (await context(db, [order], buyer, brand))[order.id]
        assert value['carrier_delivered'] is True and value['workshop_receipt'] is None
        assert value['direction'] == 'customer_to_workshop' and value['expected_card_count'] == 3
        assert value['label_ready'] is True and value['label_notification'] is None
        text = json.dumps(value)
        for secret in ['secret-label', 'private-token', '9000000001', 'private@example', 'private place']:
            assert secret not in text
        assert 'shipped_at' not in value and 'production_started' not in value
        assert not setup.provider.calls


async def test_forged_foreign_order_objects_and_other_brand_never_leak(setup):
    row = await customer_collection(setup)
    other = await customer_collection(setup)
    async with async_session_maker() as db:
        order, buyer, brand = await owned(db, row)
        forged = SimpleNamespace(id=other.order, customer_id=buyer, brand_id=brand)
        result = await context(db, [order, forged], buyer, brand)
        assert set(result) == {row.order}
        assert await context(db, [order], uuid4(), brand) == {}
        assert await context(db, [order], buyer, uuid4()) == {}
        intent = await db.get(Intent, row.intent); intent.purpose = 'founder_trial'; await db.commit()
        assert await context(db, [order], buyer, brand) == {}


async def test_actual_partial_workshop_receipt_distinguished_from_carrier_status(setup):
    row = await customer_collection(setup, state='pickup_scheduled', cards=3)
    async with async_session_maker() as db:
        await record(db, row.intent, row.agent, physically_received=True, card_count=1, note='Private workshop note')
        order, buyer, brand = await owned(db, row)
        value = (await context(db, [order], buyer, brand))[order.id]
        assert value['carrier_delivered'] is False
        assert value['workshop_receipt']['cards_received'] == 1
        assert value['workshop_receipt']['quantity_mismatch'] is True
        assert 'Private workshop note' not in json.dumps(value)
        assert not setup.provider.calls


async def test_label_delivery_proof_requires_current_owner_and_phone(setup):
    row = await customer_collection(setup)
    async with async_session_maker() as db:
        conv_id, msg_id, step_id = await notice(db, row)
        order, buyer, brand = await owned(db, row)
        value = (await context(db, [order], buyer, brand))[order.id]
        assert value['label_notification'] == {'state': 'accepted', 'delivery_status': 'delivered'}
        assert not any(key in json.dumps(value) for key in ['conversation_id', 'recipient_hash', 'message_id', 'private'])
        customer = await db.get(Customer, buyer); original = customer.phone; customer.phone = '+919000000999'; await db.commit()
        assert (await context(db, [order], buyer, brand))[order.id]['label_notification'] is None
        customer.phone = original; await db.commit()
        conv = await db.get(Conversation, conv_id); conv.customer_id = (await db.get(Order, (await customer_collection(setup)).order)).customer_id; await db.commit()
        assert (await context(db, [order], buyer, brand))[order.id]['label_notification'] is None


async def test_historical_or_wrong_document_receipts_do_not_claim_delivery(setup):
    row = await customer_collection(setup)
    async with async_session_maker() as db:
        conv_id, msg_id, step_id = await notice(db, row)
        order, buyer, brand = await owned(db, row)
        message = await db.get(Message, msg_id); message.media_url = 'other-private-document'; await db.commit()
        assert (await context(db, [order], buyer, brand))[order.id]['label_notification'] is None
        message.media_url = 'pickup-label:'+str(row.intent); await db.commit()
        step = await db.get(Step, step_id); step.result = {'conversation_id': str(conv_id), 'delivery_status': 'delivered'}; await db.commit()
        assert (await context(db, [order], buyer, brand))[order.id]['label_notification'] is None


async def test_failed_label_is_not_reported_successful_even_with_stale_delivered_receipt(setup):
    row = await customer_collection(setup)
    async with async_session_maker() as db:
        conv_id, msg_id, step_id = await notice(db, row)
        message = await db.get(Message, msg_id); message.failed_at = datetime.now(timezone.utc); await db.commit()
        order, buyer, brand = await owned(db, row)
        assert (await context(db, [order], buyer, brand))[order.id]['label_notification']['delivery_status'] == 'failed'


async def test_dirty_foreign_orm_objects_do_not_flush_into_owned_records(setup):
    mine = await customer_collection(setup)
    foreign = await customer_collection(setup)
    async with async_session_maker() as db:
        order, buyer, brand = await owned(db, mine)
        other_order = await db.get(Order, foreign.order)
        foreign_buyer = other_order.customer_id
        other_order.customer_id = buyer
        assert await context(db, [other_order], buyer, brand) == {}
        # Raw SQL sees the unchanged persisted owner, despite a dirty ORM reference.
        assert await db.scalar(select(Order.customer_id).where(Order.id == foreign.order).execution_options(autoflush=False)) == foreign_buyer
        await db.rollback()
