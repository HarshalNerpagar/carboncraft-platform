"""Operational workflows against disposable PostgreSQL, synthetic Meta only."""
import asyncio
import json
from decimal import Decimal
from uuid import UUID, uuid4
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from sqlalchemy import select, func
from app.core.database import async_session_maker
from app.models import Agent, AgentRole, Conversation, Customer
from app.models.order import Order, OrderStatus, PaymentStatus, CardType, ServiceType
from app.models.payment import Payment
from app.models.customer_pilot import PilotSession
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.models.order_audit_log import OrderAuditLog
from app.services import customer_pilot_collaboration as staff, customer_pilot_staff_actions as actions
from app.services import customer_pilot_receipt_notification as notifications
from app.services.customer_pilot_operations import CAPABILITIES
from test_customer_pilot_postgres import pilot, _ISOLATED
from test_customer_pilot_collaboration_postgres import prepare_chat
from test_customer_pilot_staff_actions_postgres import execute, ready as existing_ready

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')]


async def proposal(pilot, monkeypatch, *, kind='create_paid_order', amount=200000, human=False, distinct_customer=False):
    cid, actor = await prepare_chat(pilot)
    monkeypatch.setattr(notifications, 'claim_details_template', AsyncMock(return_value=True))
    async with async_session_maker() as db:
        if distinct_customer:
            customer = Customer(id=uuid4(), phone='+919000' + str(uuid4().int)[:6], name='Synthetic separate customer')
            db.add(customer)
            await db.flush()
            (await db.get(Conversation, cid)).customer_id = customer.id
            pilot.cfg['recipient'] = customer.phone.lstrip('+')
            await db.commit()
        if human:
            session = await db.scalar(select(PilotSession).where(PilotSession.conversation_id == cid))
            session.owner, session.status = 'human', 'paused'
            (await db.get(Conversation, cid)).assigned_to_id = actor.id
            await db.commit()
        row = await staff.create(db, cid, actor, 'draft', 'Create customised TapNpay full service: total ₹6,999, advance ₹2,000 received via QR. No pickup. Send the form.', uuid4().hex)
        job = await staff.claim(db)
        assert 'create_paid_order' in job['prompt']
        action = {'kind': kind, 'order_number': None, 'amount_paise': amount if kind == 'create_paid_order' else None,
            'order_terms': {'card_type': 'nfc', 'service_type': 'full_service', 'design': 'Customised design',
                'total_paise': 699900, 'advance_paise': 200000, 'pickup_requested': False, 'source_entry_ids': [str(row['id'])]}}
        result = await staff.complete(db, UUID(job['id']), job['lease_token'], {
            'answer': 'Review the complete order workflow.', 'draft': '', 'next_actions': [], 'action_request': action})
        assert result == {'status': 'ready'}
        return cid, actor, UUID(row['id']), action


async def test_create_paid_order_atomic_and_repeat_approval(pilot, monkeypatch):
    cid, actor, eid, _ = await proposal(pilot, monkeypatch)
    async with async_session_maker() as db:
        assert not await db.scalar(select(Order.id).where(Order.conversation_id == cid))
    ref = uuid4().hex
    results = await asyncio.gather(*[execute(cid, actor, eid, receipt_confirmed=True, reference=ref) for _ in range(3)])
    assert all(r['status'] in {'executing', 'completed'} for r in results)
    assert [p['type'] for p in pilot.sent] == ['text', 'template']
    async with async_session_maker() as db:
        order = (await db.scalars(select(Order).where(Order.conversation_id == cid))).one()
        assert (order.amount, order.advance_paid, order.balance_due) == (6999, 2000, 4999)
        assert (order.status, order.card_type, order.service_type) == (OrderStatus.CONFIRMED, CardType.NFC, ServiceType.FULL_SERVICE)
        assert await db.scalar(select(func.count()).select_from(Payment).where(Payment.order_id == order.id)) == 1
        assert await db.scalar(select(func.count()).select_from(OrderAuditLog).where(OrderAuditLog.order_id == order.id)) == 3
        assert (await db.get(Entry, eid)).result['action_preview']['order_number'] == order.order_number


@pytest.mark.parametrize('invalid', ['no_attestation', 'no_reference', 'nonadmin', 'new_inbound'])
async def test_invalid_create_rolls_back_entire_order(pilot, monkeypatch, invalid):
    cid, actor, eid, _ = await proposal(pilot, monkeypatch)
    if invalid == 'nonadmin':
        async with async_session_maker() as db:
            (await db.get(Agent, actor.id)).role = AgentRole.AGENT
            await db.commit()
    if invalid == 'new_inbound':
        await pilot.incoming(cid, 'Cancel this order please')
    with pytest.raises(HTTPException):
        await execute(cid, actor, eid, receipt_confirmed=invalid != 'no_attestation', reference=None if invalid == 'no_reference' else uuid4().hex)
    async with async_session_maker() as db:
        assert not await db.scalar(select(Order.id).where(Order.conversation_id == cid))
    assert not pilot.sent


async def test_exact_receipt_decimals_and_human_ownership(pilot, monkeypatch):
    cid, actor, eid, _ = await proposal(pilot, monkeypatch, amount=199999, human=True)
    async with async_session_maker() as db:
        review = (await db.get(Entry, eid)).result['action_preview']
        assert Decimal(review['receipt_difference_inr']) == Decimal('-.01')
        assert Decimal(review['balance_after_inr']) == Decimal('4999.01')
    await execute(cid, actor, eid, receipt_confirmed=True, reference=uuid4().hex)
    assert '₹1,999.99' in pilot.sent[0]['text']['body'] and '₹4,999.01' in pilot.sent[0]['text']['body']
    async with async_session_maker() as db:
        state = await staff.overview(db, cid, actor)
        assert state['owner'] == 'human' and state['status'] == 'paused'
        assert (await db.get(Conversation, cid)).assigned_to_id == actor.id


async def test_unpaid_creation_then_reuse_for_paid_workflow(pilot, monkeypatch):
    cid, actor, eid, action = await proposal(pilot, monkeypatch, kind='create_order')
    await execute(cid, actor, eid)
    assert not pilot.sent
    async with async_session_maker() as db:
        order = (await db.scalars(select(Order).where(Order.conversation_id == cid))).one()
        assert order.status == OrderStatus.PENDING and order.advance_paid == 0
        action.update(kind='create_paid_order', order_number=order.order_number, amount_paise=200000)
        row = await staff.create(db, cid, actor, 'draft', 'Record the ₹2,000 received against the order just created and send the details form.', uuid4().hex)
        job = await staff.claim(db)
        assert await staff.complete(db, UUID(job['id']), job['lease_token'], {'answer': 'Prepared.', 'draft': '', 'next_actions': [], 'action_request': action}) == {'status': 'ready'}
    await execute(cid, actor, UUID(row['id']), receipt_confirmed=True, reference=uuid4().hex)
    async with async_session_maker() as db:
        assert await db.scalar(select(func.count()).select_from(Order).where(Order.conversation_id == cid)) == 1
    assert len(pilot.sent) == 2


async def test_existing_active_order_blocks_second_creation(pilot, monkeypatch):
    cid, actor, eid, action = await proposal(pilot, monkeypatch, kind='create_order')
    await execute(cid, actor, eid)
    async with async_session_maker() as db:
        with pytest.raises(HTTPException, match='active order already exists'):
            await actions.preview(db, await db.get(Conversation, cid), actions.StaffAction.model_validate(action))


async def test_cross_chat_evidence_rejected(pilot, monkeypatch):
    cid, actor, eid, action = await proposal(pilot, monkeypatch)
    other, _, _, _ = await proposal(pilot, monkeypatch)
    async with async_session_maker() as db:
        with pytest.raises(HTTPException, match='staff instructions'):
            await actions.preview(db, await db.get(Conversation, other), actions.StaffAction.model_validate(action))


async def test_update_terms_preserves_receipt_and_has_no_customer_send(pilot, monkeypatch):
    cid, actor, eid, action = await proposal(pilot, monkeypatch)
    await execute(cid, actor, eid, receipt_confirmed=True, reference=uuid4().hex)
    async with async_session_maker() as db:
        order = (await db.scalars(select(Order).where(Order.conversation_id == cid))).one()
        row = await staff.create(db, cid, actor, 'draft', 'Set the agreed total to ₹6,799 and design to Custom portrait. Keep all payments.', uuid4().hex)
        action.update(kind='update_order_terms', order_number=order.order_number, amount_paise=None)
        action['order_terms'].update(total_paise=679900, design='Custom portrait', source_entry_ids=[str(row['id'])])
        job = await staff.claim(db)
        await staff.complete(db, UUID(job['id']), job['lease_token'], {'answer': 'Prepared.', 'draft': '', 'next_actions': [], 'action_request': action})
    assert await execute(cid, actor, UUID(row['id'])) == {'status': 'completed'}
    assert len(pilot.sent) == 2
    async with async_session_maker() as db:
        order = await db.get(Order, order.id)
        assert (order.advance_paid, order.amount, order.card_design) == (2000, 6799, 'Custom portrait')


async def test_retry_only_rejected_notifications_not_ledger(pilot, monkeypatch):
    cid, actor, eid, _ = await proposal(pilot, monkeypatch)
    # Definitively rejected sends can be retried without recording money again.
    monkeypatch.setattr(notifications, 'claim_details_template', AsyncMock(side_effect=lambda *a, **k: True))
    pilot.rejection = {'error': {'code': 123, 'message': 'Synthetic rejected'}}
    await execute(cid, actor, eid, receipt_confirmed=True, reference=uuid4().hex)
    pilot.rejection = None
    async def retry():
        async with async_session_maker() as db:
            return await actions.retry_notifications(db, cid, actor, eid)
    results = await asyncio.gather(retry(), retry())
    assert all(r['status'] in {'executing', 'completed'} for r in results)
    assert len(pilot.sent) == 4
    await retry()
    assert len(pilot.sent) == 4
    async with async_session_maker() as db:
        order = (await db.scalars(select(Order).where(Order.conversation_id == cid))).one()
        assert order.advance_paid == 2000
        assert await db.scalar(select(func.count()).select_from(Payment).where(Payment.order_id == order.id)) == 1


async def test_retry_skips_completed_confirmation(pilot, monkeypatch):
    cid, actor, eid, oid, _ = await existing_ready(pilot, monkeypatch)
    monkeypatch.setattr(notifications, 'claim_details_template', AsyncMock(side_effect=RuntimeError('synthetic cache failure')))
    await execute(cid, actor, eid, receipt_confirmed=True, reference=uuid4().hex)
    assert len(pilot.sent) == 1
    monkeypatch.setattr(notifications, 'claim_details_template', AsyncMock(return_value=True))
    async with async_session_maker() as db:
        assert await actions.retry_notifications(db, cid, actor, eid) == {'status': 'completed'}
    assert [p['type'] for p in pilot.sent] == ['text', 'template']


@pytest.mark.parametrize('block', ['unknown', 'changed_order', 'expired_window'])
async def test_recovery_respects_changed_state(pilot, monkeypatch, block):
    cid, actor, eid, _ = await proposal(pilot, monkeypatch)
    pilot.fail = block == 'unknown'
    if not pilot.fail:
        pilot.rejection = {'error': {'code': 123, 'message': 'Synthetic rejected'}}
    await execute(cid, actor, eid, receipt_confirmed=True, reference=uuid4().hex)
    before = len(pilot.sent)
    async with async_session_maker() as db:
        if block == 'changed_order':
            (await db.scalar(select(Order).where(Order.conversation_id == cid))).amount += 1
        if block == 'expired_window':
            from datetime import timedelta
            from app.services import customer_pilot as live
            (await db.get(Conversation, cid)).last_customer_message_at = live.now()-timedelta(days=2)
        await db.commit()
        with pytest.raises(HTTPException):
            await actions.retry_notifications(db, cid, actor, eid)
    assert len(pilot.sent) == before


@pytest.mark.parametrize('kind', ['needs_information', 'capability_missing'])
async def test_missing_work_is_recorded_not_false_ready(pilot, kind):
    cid, actor = await prepare_chat(pilot)
    async with async_session_maker() as db:
        row = await staff.create(db, cid, actor, 'draft', 'Please prepare this operation.', uuid4().hex)
        job = await staff.claim(db)
        assert await staff.complete(db, UUID(job['id']), job['lease_token'], {'answer': 'Missing.', 'draft': '', 'next_actions': [],
            'operation_issue': {'kind': kind, 'summary': 'Please provide the agreed total for this order.'}}) == {'status': kind}
        assert (await staff.overview(db, cid, actor))['entries'][0]['status'] == kind
    assert not pilot.sent


async def test_registry_and_strict_schema_match():
    schema = staff.PrivateReply.model_json_schema()
    assert set(schema['$defs']['StaffAction']['properties']['kind']['enum']) == set(CAPABILITIES)
    for definition in [schema, *schema['$defs'].values()]:
        if 'properties' in definition:
            assert definition['required'] == list(definition['properties'])
            assert not any('default' in v for v in definition['properties'].values())


async def test_saved_order_work_can_finish_outside_messaging_window_without_sending(pilot, monkeypatch):
    from datetime import timedelta
    from app.services import customer_pilot as live
    cid, actor = await prepare_chat(pilot)
    async with async_session_maker() as db:
        (await db.get(Conversation, cid)).last_customer_message_at = live.now()-timedelta(days=2)
        await db.commit()
        row = await staff.create(db, cid, actor, 'draft', 'Create our agreed ₹6,999 customised TapNpay full service order, no pickup, ₹2,000 advance.', uuid4().hex)
        job = await staff.claim(db)
        await staff.complete(db, UUID(job['id']), job['lease_token'], {'answer': 'Internal order only.', 'draft': '', 'next_actions': [],
            'action_request': {'kind': 'create_order', 'order_number': None, 'amount_paise': None,
                'order_terms': {'card_type': 'nfc', 'service_type': 'full_service', 'design': 'Customised design',
                    'total_paise': 699900, 'advance_paise': 200000, 'pickup_requested': False, 'source_entry_ids': [str(row['id'])]}}})
    assert await execute(cid, actor, UUID(row['id'])) == {'status': 'completed'}
    assert not pilot.sent


async def test_approved_edited_message_is_in_private_history(pilot):
    from test_customer_pilot_collaboration_postgres import ready
    cid, actor, eid = await ready(pilot)
    async with async_session_maker() as db:
        # Use a valid reviewed customer reply, then confirm the actual sent edit is retained.
        edited = 'Please share your design idea. We can help with your customised design.'
        await staff.send(db, cid, actor, eid, edited)
        await staff.create(db, cid, actor, 'draft', 'Use the terms we sent in our previous reply.', uuid4().hex)
        job = await staff.claim(db)
        from app.services.customer_pilot_prompt import CONTEXT_MARKER
        context = json.loads(job['prompt'].split(CONTEXT_MARKER, 1)[1])
        previous = next(r for r in context['private_history'] if r['id'] == str(eid))
        assert previous['approved_text'] == edited and previous['draft'] != edited


async def test_duplicate_receipt_does_not_leave_second_order(pilot, monkeypatch):
    cid, actor, eid, _ = await proposal(pilot, monkeypatch)
    reference = uuid4().hex
    await execute(cid, actor, eid, receipt_confirmed=True, reference=reference)
    other, agent, entry, _ = await proposal(pilot, monkeypatch, distinct_customer=True)
    with pytest.raises(HTTPException, match='already recorded'):
        await execute(other, agent, entry, receipt_confirmed=True, reference=reference)
    async with async_session_maker() as db:
        assert not await db.scalar(select(Order.id).where(Order.conversation_id == other))
    assert len(pilot.sent) == 2


async def test_server_error_is_uncertain_and_cannot_be_retried(pilot, monkeypatch):
    from contextlib import asynccontextmanager
    from types import SimpleNamespace
    from app.integrations import http_pool
    cid, actor, eid, _ = await proposal(pilot, monkeypatch)
    async def post(*args, **kwargs):
        pilot.sent.append(kwargs['json'])
        return SimpleNamespace(status_code=503)
    @asynccontextmanager
    async def pool(**kwargs):
        yield SimpleNamespace(post=post)
    monkeypatch.setattr(http_pool, 'pooled_client', pool)
    await execute(cid, actor, eid, receipt_confirmed=True, reference=uuid4().hex)
    async with async_session_maker() as db:
        row = await db.get(Entry, eid)
        assert all(s['status'] == 'unknown' for s in row.result['notifications'])
        with pytest.raises(HTTPException, match='uncertain'):
            await actions.retry_notifications(db, cid, actor, eid)
