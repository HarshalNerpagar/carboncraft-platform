"""Private collaboration boundaries and real database lifecycle. No external sends."""
from datetime import timedelta
from uuid import UUID, uuid4
import asyncio
import json
import pytest
from fastapi import HTTPException
from sqlalchemy import select, func
from app.core.database import async_session_maker
from app.models import Agent, AgentRole, Conversation, Message, SenderType
from app.models.customer_pilot import PilotSession as Session, PilotTask as Task, PilotRun as Run
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.services import customer_pilot_collaboration as staff, customer_pilot as live
from app.services import customer_pilot_usage as usage
from test_customer_pilot_postgres import pilot, _ISOLATED

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')]


async def prepare_chat(pilot):
    cid = await pilot.conversation()
    await pilot.incoming(cid, 'How much does a metal card cost?')
    async with async_session_maker() as db:
        actor = Agent(id=uuid4(), email=uuid4().hex+'@invalid.test', password_hash='unused', name='Test colleague', role=AgentRole.ADMIN, is_active=True)
        db.add(actor)
        await db.commit()
        return cid, actor


async def ready(pilot, text='Draft a concise reply'):
    cid, actor = await prepare_chat(pilot)
    async with async_session_maker() as db:
        result = await staff.create(db, cid, actor, 'draft', text, uuid4().hex)
        job = await staff.claim(db)
        assert job and job['job_kind'] == 'staff'
        assert 'PRIVATE STAFF COLLABORATION MODE' in job['developer_instructions']
        reply = {'answer': 'Customer asked about pricing. No action has been taken.',
            'draft': 'Our metal cards start at {{classic_self}} with self-transfer.', 'next_actions': []}
        assert await staff.complete(db, UUID(job['id']), job['lease_token'], reply) == {'status': 'ready'}
        return cid, actor, UUID(result['id'])


async def test_private_draft_preserves_handler_and_has_no_customer_effects(pilot):
    cid, actor, identifier = await ready(pilot)
    async with async_session_maker() as db:
        state = await staff.overview(db, cid, actor)
        assert state['owner'] == 'pilot' and state['status'] == 'active'
        assert state['entries'][0]['status'] == 'ready'
        assert '₹2,999' in state['entries'][0]['result']['draft']
        assert await db.scalar(select(func.count()).select_from(Message).where(Message.conversation_id == cid)) == 1
        assert state['summary'] == ''
    assert pilot.sent == []


async def test_guidance_scope_revoke_and_request_idempotency(pilot):
    cid, actor = await prepare_chat(pilot)
    other = await pilot.conversation()
    await pilot.incoming(other, 'Hello')
    async with async_session_maker() as db:
        key = uuid4().hex
        a = await staff.create(db, cid, actor, 'guidance', 'Customer prefers concise Hindi answers.', key)
        b = await staff.create(db, cid, actor, 'guidance', 'Customer prefers concise Hindi answers.', key)
        assert a == b
        with pytest.raises(HTTPException) as conflict:
            await staff.create(db, cid, actor, 'guidance', 'Different instruction', key)
        assert conflict.value.status_code == 409
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        prompt = await live.prompt_for(db, session, read_only=True)
        assert 'Customer prefers concise Hindi answers.' in prompt
        assert 'Customer prefers concise Hindi answers.' not in await live.prompt_for(db, await db.scalar(select(Session).where(Session.conversation_id == other)), read_only=True)
        await staff.revoke(db, cid, actor, UUID(a['id']), uuid4().hex)
        assert await staff.guidance(db, session) == []
    assert not pilot.sent


async def test_new_customer_message_makes_draft_unsendable(pilot):
    cid, actor, identifier = await ready(pilot)
    await pilot.incoming(cid, 'Actually I already paid on the website')
    async with async_session_maker() as db:
        assert (await staff.overview(db, cid, actor))['entries'][0]['status'] == 'stale'
        with pytest.raises(HTTPException) as error:
            await staff.send(db, cid, actor, identifier, 'Old reply')
        assert error.value.status_code == 409
    assert not pilot.sent


async def test_concurrent_duplicate_send_dispatches_once(pilot):
    cid, actor, identifier = await ready(pilot)
    async def send():
        async with async_session_maker() as db:
            return await staff.send(db, cid, actor, identifier, 'Our metal cards start at ₹2,999.')
    results = await asyncio.gather(send(), send())
    assert all(r['status'] in {'sent', 'sending'} for r in results)
    assert len(pilot.sent) == 1
    async with async_session_maker() as db:
        row = await db.get(Entry, identifier)
        message = await db.get(Message, row.sent_message_id)
        assert row.result['approved_by'] == str(actor.id)
        assert message.agent_id == actor.id and message.sender_type == SenderType.AGENT
        assert (await staff.overview(db, cid, actor))['owner'] == 'pilot'
        assert (await staff.send(db, cid, actor, identifier, 'Different text retry'))['status'] == 'sent'
    assert len(pilot.sent) == 1


async def test_unknown_provider_result_never_retries_or_continues(pilot):
    cid, actor, identifier = await ready(pilot)
    pilot.fail = True
    async with async_session_maker() as db:
        assert (await staff.send(db, cid, actor, identifier, 'Reviewed reply'))['status'] == 'unknown'
        assert (await staff.send(db, cid, actor, identifier, 'Reviewed reply'))['status'] == 'unknown'
        with pytest.raises(HTTPException):
            await staff.control(db, cid, actor, 'continue', uuid4().hex)
    assert len(pilot.sent) == 1


async def test_continue_does_not_replay_an_old_message(pilot):
    cid, actor, identifier = await ready(pilot)
    async with async_session_maker() as db:
        await staff.control(db, cid, actor, 'pause', uuid4().hex)
        assert (await staff.control(db, cid, actor, 'continue', uuid4().hex))['status'] == 'active'
        state = await staff.overview(db, cid, actor)
        assert state['owner'] == 'pilot' and next(e for e in state['entries'] if str(e['id']) == str(identifier))['status'] == 'stale'
        assert await db.scalar(select(func.count()).select_from(Run).where(Run.session_id == state['session_id'], Run.status.in_(['queued', 'running']))) == 0
    assert not pilot.sent
    await pilot.incoming(cid, 'Thank you, please tell me more')
    job = await pilot.claim()
    assert job


@pytest.mark.parametrize('restriction', ['viewer', 'assigned_elsewhere', 'other_channel', 'inactive'])
async def test_permissions(pilot, restriction):
    cid, actor = await prepare_chat(pilot)
    async with async_session_maker() as db:
        actor = await db.get(Agent, actor.id)
        conv = await db.get(Conversation, cid)
        if restriction == 'viewer': actor.role = AgentRole.VIEWER
        if restriction == 'inactive': actor.is_active = False
        if restriction == 'other_channel': pilot.cfg['channel_id'] = str(uuid4())
        if restriction == 'assigned_elsewhere':
            other = Agent(id=uuid4(), email=uuid4().hex+'@invalid.test', password_hash='unused', name='Other', role=AgentRole.AGENT, is_active=True)
            db.add(other); await db.flush()
            actor.role, conv.assigned_to_id = AgentRole.AGENT, other.id
        await db.commit()
        with pytest.raises(HTTPException) as error:
            await staff.create(db, cid, actor, 'guidance', 'Some guidance', uuid4().hex)
        assert error.value.status_code in {403, 404}
    assert not pilot.sent


async def test_expired_service_window_and_optout(pilot):
    cid, actor, identifier = await ready(pilot)
    async with async_session_maker() as db:
        conv = await db.get(Conversation, cid)
        conv.last_customer_message_at = live.now() - timedelta(days=2)
        await db.commit()
        with pytest.raises(HTTPException): await staff.send(db, cid, actor, identifier, 'Do not send')
        await db.rollback()
    await pilot.incoming(cid, 'stop')
    async with async_session_maker() as db:
        await staff.create(db, cid, actor, 'draft', 'Explain what happened privately.', uuid4().hex)
        assert (await staff.overview(db, cid, actor))['status'] == 'stopped'
        with pytest.raises(HTTPException): await staff.control(db, cid, actor, 'continue', uuid4().hex)
    assert not pilot.sent


async def test_staff_usage_report_survives_stale_result(pilot):
    cid, actor = await prepare_chat(pilot)
    async with async_session_maker() as db:
        await staff.create(db, cid, actor, 'draft', 'Draft a helpful response', uuid4().hex)
        job = await usage.issue_attempt(db, await staff.claim(db), kind='staff')
        identifier, token = UUID(job['attempt_id']), job['attempt_token']
        assert (await usage.attempt_active(db, identifier, token))['active']
    await pilot.incoming(cid, 'I have another question')
    async with async_session_maker() as db:
        assert (await usage.attempt_active(db, identifier, token))['active']
        assert (await usage.record_attempt(db, identifier, token, 'completed', {'input_tokens': 10}))['status'] == 'recorded'
        assert (await staff.complete(db, UUID(job['id']), job['lease_token'], {'answer': 'Saved privately', 'draft': 'Earlier reply', 'next_actions': []}))['status'] == 'ready'
        entry = (await staff.overview(db, cid, actor))['entries'][0]
        assert entry['status'] == 'stale' and entry['result']['draft'] == 'Earlier reply'
    assert not pilot.sent


async def test_task_outcome_attributed_and_no_automatic_update(pilot):
    cid, actor, identifier = await ready(pilot)
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        run = await db.scalar(select(Run).where(Run.session_id == session.id))
        task = Task(id=uuid4(), session_id=session.id, run_id=run.id, kind='other', title='Workshop check', summary='Check approved design.', status='open')
        db.add(task); await db.commit()
        await staff.resolve(db, cid, actor, task.id, 'Workshop confirmed the design is ready for review.', uuid4().hex)
        state = await staff.overview(db, cid, actor)
        assert state['tasks'][0]['status'] == 'resolved'
        assert state['entries'][0]['author'] == actor.name
        assert next(e for e in state['entries'] if str(e['id']) == str(identifier))['status'] == 'stale'
    assert not pilot.sent


async def test_verified_order_change_invalidates_ready_draft(pilot):
    from tests.test_customer_pilot_orders_postgres import add_order
    from app.models import Order, OrderStatus
    cid, actor, identifier = await ready(pilot)
    await add_order(cid)
    async with async_session_maker() as db:
        with pytest.raises(HTTPException): await staff.send(db, cid, actor, identifier, 'Old sales reply')
    assert not pilot.sent


async def test_foreign_entry_and_task_cannot_be_used(pilot):
    cid, actor, identifier = await ready(pilot)
    other = await pilot.conversation()
    await pilot.incoming(other, 'Hello there')
    async with async_session_maker() as db:
        with pytest.raises(HTTPException) as error: await staff.send(db, other, actor, identifier, 'Wrong customer')
        assert error.value.status_code == 404
        with pytest.raises(HTTPException): await staff.resolve(db, other, actor, uuid4(), 'Pretend completion', uuid4().hex)
    assert not pilot.sent


async def test_private_reply_cannot_submit_commercial_actions(pilot):
    cid, actor = await prepare_chat(pilot)
    async with async_session_maker() as db:
        await staff.create(db, cid, actor, 'draft', 'Please collect payment', uuid4().hex)
        job = await staff.claim(db)
        invalid = {'answer': 'Done', 'draft': 'Payment collected', 'next_actions': [], 'payment_offer': True}
        assert (await staff.complete(db, UUID(job['id']), job['lease_token'], invalid))['status'] == 'queued'
        retry = await staff.claim(db)
        assert retry['id'] == job['id'] and 'extra_forbidden' in retry['prompt']
        assert (await staff.complete(db, UUID(retry['id']), retry['lease_token'], invalid))['status'] == 'failed'
        assert await db.scalar(select(func.count()).select_from(Message).where(Message.conversation_id == cid)) == 1
    assert not pilot.sent


async def test_read_receipts_do_not_invalidate_a_draft(pilot):
    cid, actor, identifier = await ready(pilot)
    async with async_session_maker() as db:
        msg = await db.scalar(select(Message).where(Message.conversation_id == cid))
        msg.read_at = live.now()
        await db.commit()
        assert (await staff.overview(db, cid, actor))['entries'][0]['status'] == 'ready'


async def test_unchanged_draft_is_reviewable_after_twenty_minutes(pilot):
    cid, actor, identifier = await ready(pilot)
    async with async_session_maker() as db:
        row = await db.get(Entry, identifier)
        row.created_at = live.now() - timedelta(minutes=21)
        await db.commit()
        assert (await staff.send(db, cid, actor, identifier, 'Reviewed reply'))['status'] == 'sent'
    assert len(pilot.sent) == 1


async def test_private_draft_uses_verified_order_amounts(pilot):
    from tests.test_customer_pilot_orders_postgres import add_order
    cid, actor = await prepare_chat(pilot)
    await add_order(cid)
    async with async_session_maker() as db:
        await staff.create(db, cid, actor, 'draft', 'Draft the recorded balance', uuid4().hex)
        job = await staff.claim(db)
        result = await staff.complete(db, UUID(job['id']), job['lease_token'], {
            'answer': 'Use the order ledger.', 'draft': 'Your order total is {{order_total}}. Received: {{order_paid}}. Remaining: {{order_balance}}.', 'next_actions': []})
        assert result['status'] == 'ready'
        row = await db.get(Entry, UUID(job['id']))
        assert row.result['draft'] == 'Your order total is ₹3,899. Received: ₹1,400. Remaining: ₹2,499.'
        assert (await staff.send(db, cid, actor, row.id, row.result['draft']))['status'] == 'sent'
    assert len(pilot.sent) == 1


async def test_private_schema_repair_finishes_original_request_without_customer_effects(pilot):
    cid, actor = await prepare_chat(pilot)
    async with async_session_maker() as db:
        entry = await staff.create(db, cid, actor, 'draft', 'Draft the official website address.', uuid4().hex)
        job = await staff.claim(db)
        assert (await staff.complete(db, UUID(job['id']), job['lease_token'], {'answer': 'Website'}))['status'] == 'queued'
        retry = await staff.claim(db)
        assert retry['id'] == entry['id'] and 'reply_schema' in retry['prompt']
        assert (await staff.complete(db, UUID(retry['id']), retry['lease_token'], {
            'answer': 'Ready for review.', 'draft': 'Visit {{website}}.', 'next_actions': []}))['status'] == 'ready'
        row = await db.get(Entry, UUID(entry['id']))
        assert row.result['draft'] == 'Visit https://carboncraft.in.'
        assert len(row.result['_preparation_recovery']) == 1
        assert (await staff.overview(db, cid, actor))['owner'] == 'pilot'
    assert not pilot.sent
