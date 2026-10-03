"""Real PostgreSQL task execution; all provider/Redis traffic is synthetic."""
import asyncio
from decimal import Decimal
from uuid import UUID, uuid4
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from sqlalchemy import select, func

from app.core.database import async_session_maker
from app.models import Agent, AgentRole, Conversation, Message
from app.models.order import Order, OrderStatus, PaymentStatus
from app.models.payment import Payment, PaymentType, TransactionStatus
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.models.order_audit_log import OrderAuditLog
from app.services import customer_pilot_collaboration as staff, customer_pilot_staff_actions as actions
from app.services import customer_pilot_receipt_notification as notifications
from test_customer_pilot_postgres import pilot, _ISOLATED
from test_customer_pilot_collaboration_postgres import prepare_chat
from test_customer_pilot_orders_postgres import add_order

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')]


async def ready(pilot, monkeypatch, *, kind='record_qr_advance', **changes):
    cid, actor = await prepare_chat(pilot)
    ref = await add_order(cid, **(dict(status=OrderStatus.PENDING, payment_status=PaymentStatus.PENDING,
        amount=4499, advance_paid=0, balance_paid=0, market='IN', currency='INR') | changes))
    monkeypatch.setattr(notifications, 'claim_details_template', AsyncMock(return_value=True))
    async with async_session_maker() as db:
        row = await db.scalar(select(Order).where(Order.order_number == ref))
        pending = Payment(id=uuid4(), order_id=row.id, brand_id=row.brand_id, amount=1000, currency='INR',
            payment_type=PaymentType.ADVANCE, status=TransactionStatus.PENDING,
            bank_reference='native-' + uuid4().hex, gateway_response={'mechanism': 'native'})
        db.add(pending)
        await db.commit()
        instruction = f'I received ₹1,000 via QR for {ref}. Record it, confirm the order and send the details form.'
        result = await staff.create(db, cid, actor, 'draft', instruction, uuid4().hex)
        job = await staff.claim(db)
        assert await staff.complete(db, UUID(job['id']), job['lease_token'], {
            'answer': 'Preparing an action.', 'draft': '', 'next_actions': [],
            'action_request': {'kind': kind, 'order_number': ref, 'amount_paise': 100000 if kind == 'record_qr_advance' else None},
        }) == {'status': 'ready'}
        return cid, actor, UUID(result['id']), row.id, pending.id


async def execute(cid, actor, eid, **kwargs):
    async with async_session_maker() as db:
        return await actions.execute(db, cid, await db.get(Agent, actor.id), eid, **kwargs)


async def test_preview_is_read_only_then_atomic_receipt_confirmation_and_template(pilot, monkeypatch):
    cid, actor, eid, oid, pending_id = await ready(pilot, monkeypatch)
    async with async_session_maker() as db:
        entry = await db.get(Entry, eid)
        assert entry.result['action_preview']['balance_after_inr'] == '3499.00'
        assert (await db.get(Order, oid)).advance_paid == 0
        with pytest.raises(HTTPException):
            await staff.send(db, cid, actor, eid, 'Pretend it is confirmed')
    assert pilot.sent == []
    assert await execute(cid, actor, eid, receipt_confirmed=True, reference=uuid4().hex) == {'status': 'completed'}
    assert [p['type'] for p in pilot.sent] == ['text', 'template']
    assert pilot.sent[1]['template']['name'] == 'card_details_request_v3'
    assert '₹1,000' in pilot.sent[0]['text']['body'] and '₹3,499' in pilot.sent[0]['text']['body']
    assert not any(k.startswith('_') for k in pilot.sent[1])
    async with async_session_maker() as db:
        order = await db.get(Order, oid)
        assert (order.status, order.advance_paid, order.payment_status) == (OrderStatus.CONFIRMED, Decimal('1000'), PaymentStatus.ADVANCE_PAID)
        payments = (await db.scalars(select(Payment).where(Payment.order_id == oid))).all()
        manual = next(p for p in payments if p.status == TransactionStatus.SUCCESS)
        pending = await db.get(Payment, pending_id)
        assert pending.status == TransactionStatus.PENDING and pending.gateway_response['manual_receipt_recorded'] == str(manual.id)
        assert manual.gateway_response['verified_by'] == str(actor.id) and manual.gateway_response['mechanism'] == 'manual_upi_qr'
        assert await db.scalar(select(func.count()).select_from(OrderAuditLog).where(OrderAuditLog.order_id == oid)) == 2
        assert len((await db.get(Entry, eid)).result['notifications']) == 2
        assert (await staff.overview(db, cid, actor))['owner'] == 'pilot'
        # The old native request must not make Mira say payment is still pending.
        order.conversation_id = cid
        pending.gateway_response = {**pending.gateway_response, 'pilot': {'conversation_id': str(cid)}}
        await db.commit()
        from app.services.customer_pilot_payments import payment_context
        context = await payment_context(db, await db.get(Conversation, cid))
        assert context['verified'] and context['status'] == 'success' and context['received_inr'] == '1000.00'


async def test_concurrent_approvals_credit_and_notify_only_once(pilot, monkeypatch):
    cid, actor, eid, oid, _ = await ready(pilot, monkeypatch)
    ref = uuid4().hex
    results = await asyncio.gather(*[execute(cid, actor, eid, receipt_confirmed=True, reference=ref) for _ in range(3)])
    assert all(r['status'] in {'executing', 'completed'} for r in results)
    assert len(pilot.sent) == 2
    async with async_session_maker() as db:
        assert (await db.get(Order, oid)).advance_paid == 1000
        assert await db.scalar(select(func.count()).select_from(Payment).where(Payment.bank_reference == ref.upper())) == 1
    await execute(cid, actor, eid, receipt_confirmed=True, reference=ref)
    assert len(pilot.sent) == 2


@pytest.mark.parametrize('restriction', ['no_attestation', 'no_reference', 'agent', 'stale_chat', 'changed_order', 'changed_payment', 'duplicate_reference'])
async def test_invalid_execution_never_records_or_sends(pilot, monkeypatch, restriction):
    cid, actor, eid, oid, pending_id = await ready(pilot, monkeypatch)
    ref = uuid4().hex
    if restriction == 'stale_chat':
        await pilot.incoming(cid, 'Wait, I want to cancel.')
    async with async_session_maker() as db:
        if restriction == 'agent':
            (await db.get(Agent, actor.id)).role = AgentRole.AGENT
        if restriction == 'changed_order':
            (await db.get(Order, oid)).amount = 4498
        if restriction == 'changed_payment':
            (await db.get(Payment, pending_id)).status = TransactionStatus.FAILED
        if restriction == 'duplicate_reference':
            (await db.get(Payment, pending_id)).bank_reference = ref.upper()
        await db.commit()
    with pytest.raises(HTTPException):
        await execute(cid, actor, eid, receipt_confirmed=restriction != 'no_attestation', reference=None if restriction == 'no_reference' else ref)
    async with async_session_maker() as db:
        assert (await db.get(Order, oid)).advance_paid == 0
    assert not pilot.sent


async def test_unknown_delivery_preserves_receipt_and_never_retries(pilot, monkeypatch):
    cid, actor, eid, oid, _ = await ready(pilot, monkeypatch)
    pilot.fail = True
    assert await execute(cid, actor, eid, receipt_confirmed=True, reference=uuid4().hex) == {'status': 'action_review_needed'}
    assert await execute(cid, actor, eid, receipt_confirmed=True, reference=uuid4().hex) == {'status': 'action_review_needed'}
    assert len(pilot.sent) == 2
    async with async_session_maker() as db:
        assert (await db.get(Order, oid)).advance_paid == 1000
        assert (await db.get(Conversation, cid)).needs_attention
        with pytest.raises(HTTPException):
            await staff.control(db, cid, actor, 'continue', uuid4().hex)


async def test_existing_form_claim_suppresses_duplicate_template(pilot, monkeypatch):
    cid, actor, eid, _, _ = await ready(pilot, monkeypatch)
    monkeypatch.setattr(notifications, 'claim_details_template', AsyncMock(return_value=False))
    assert await execute(cid, actor, eid, receipt_confirmed=True, reference=uuid4().hex) == {'status': 'completed'}
    assert len(pilot.sent) == 1
    async with async_session_maker() as db:
        assert (await db.get(Entry, eid)).result['notifications'][1]['status'] == 'already_requested'


@pytest.mark.parametrize('rejected', [False, True])
async def test_details_tracking_or_definitive_rejection_releases_own_claim(pilot, monkeypatch, rejected):
    cid, actor, eid, oid, _ = await ready(pilot, monkeypatch)
    from app.services import order_confirmation_delivery as tracking
    claim = uuid4().hex
    released, registered = AsyncMock(), AsyncMock()
    monkeypatch.setattr(notifications, 'claim_details_template', AsyncMock(return_value=claim))
    monkeypatch.setattr(notifications, 'release_details_claim', released)
    monkeypatch.setattr(tracking, 'register_card_details_message', registered)
    if rejected:
        pilot.rejection = {'error': {'code': 123, 'message': 'Synthetic rejection'}}
    result = await execute(cid, actor, eid, receipt_confirmed=True, reference=uuid4().hex)
    assert result['status'] == ('action_review_needed' if rejected else 'completed')
    if rejected:
        released.assert_awaited_once_with(oid, claim)
        registered.assert_not_awaited()
    else:
        registered.assert_awaited_once()
        assert registered.call_args.args[0] == str(oid) and registered.call_args.args[2] == claim
        released.assert_not_awaited()


async def test_send_form_for_verified_order_without_new_payment(pilot, monkeypatch):
    cid, actor, eid, oid, _ = await ready(pilot, monkeypatch, kind='send_order_details', status=OrderStatus.CONFIRMED,
        advance_paid=1000, payment_status=PaymentStatus.ADVANCE_PAID)
    assert await execute(cid, actor, eid) == {'status': 'completed'}
    assert [p['type'] for p in pilot.sent] == ['template']
    async with async_session_maker() as db:
        assert (await db.get(Order, oid)).advance_paid == 1000


async def test_paid_pickup_intake_created_without_booking_courier(pilot, monkeypatch):
    cid, actor, eid, oid, _ = await ready(pilot, monkeypatch, pickup_requested=True, advance_amount=1000)
    await execute(cid, actor, eid, receipt_confirmed=True, reference=uuid4().hex)
    from app.models.order_pickup import OrderPickupTask
    async with async_session_maker() as db:
        task = await db.scalar(select(OrderPickupTask).where(OrderPickupTask.order_id == oid))
        assert task.status == 'awaiting_address'


async def test_foreign_order_and_later_native_receipt_cannot_change_ledger(pilot, monkeypatch):
    cid, actor, eid, oid, pending_id = await ready(pilot, monkeypatch)
    async with async_session_maker() as db:
        conv = await db.get(Conversation, cid)
        with pytest.raises(HTTPException):
            await actions.preview(db, conv, actions.StaffAction(kind='record_qr_advance', order_number='CC-OTHER', amount_paise=100000))
    await execute(cid, actor, eid, receipt_confirmed=True, reference=uuid4().hex)
    from app.services.whatsapp_payment_service import WhatsAppPaymentService
    async with async_session_maker() as db:
        pending = await db.get(Payment, pending_id)
        result = await WhatsAppPaymentService(db).process_payment_webhook(pending.bank_reference, 'later-native-transaction', 'success', 100000, currency='INR')
        assert result['reconciliation_required'] is True
        assert (await db.get(Order, oid)).advance_paid == 1000
    assert len(pilot.sent) == 2
