"""Coaching and reviewed operations preserve ownership without competing sends."""
from uuid import UUID, uuid4
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from sqlalchemy import select
from app.core.database import async_session_maker
from app.models import Conversation, Message, Payment
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotTask as Task
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.services import customer_pilot as live, customer_pilot_collaboration as staff
from app.services.customer_pilot_staff_control import begin_action, control_current
from test_customer_pilot_postgres import pilot, _ISOLATED
from test_customer_pilot_collaboration_postgres import prepare_chat, ready

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')]


async def test_private_question_keeps_live_customer_work_and_owner(pilot):
    cid, actor = await prepare_chat(pilot)
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        revision = session.revision
        await staff.create(db, cid, actor, 'draft', 'Summarise their question.', uuid4().hex)
        state = await staff.overview(db, cid, actor)
        assert (state['owner'], state['status']) == ('pilot', 'active')
        assert not (await db.get(Conversation, cid)).assigned_to_id
        assert session.revision == revision
        assert (await db.scalar(select(Run).where(Run.session_id == session.id))).status == 'queued'
    assert await pilot.claim()
    assert not pilot.sent


async def test_guidance_replaces_inflight_work_without_losing_customer_question(pilot):
    cid, actor = await prepare_chat(pilot)
    old_job = await pilot.claim()
    async with async_session_maker() as db:
        await staff.create(db, cid, actor, 'guidance', 'The customer prefers a short Hindi answer.', uuid4().hex)
    fresh = await pilot.claim()
    assert fresh['id'] == old_job['id'] and fresh['lease_token'] != old_job['lease_token']
    assert 'prefers a short Hindi answer' in fresh['prompt']
    async with async_session_maker() as db:
        with pytest.raises(HTTPException):
            await live.leased_run(db, UUID(old_job['id']), old_job['lease_token'])
        s = await db.scalar(select(Session).where(Session.conversation_id == cid))
        assert (s.owner, s.status) == ('pilot', 'active')
    assert not pilot.sent


async def test_task_outcome_does_not_take_over(pilot):
    cid, actor = await prepare_chat(pilot)
    async with async_session_maker() as db:
        s = await db.scalar(select(Session).where(Session.conversation_id == cid))
        r = await db.scalar(select(Run).where(Run.session_id == s.id))
        task = Task(id=uuid4(), session_id=s.id, run_id=r.id, kind='other', status='open',
                    title='Clarify design', summary='A specific design question.')
        db.add(task); await db.commit()
        await staff.resolve(db, cid, actor, task.id, 'Customer prefers the silver finish.', uuid4().hex)
        assert (s.owner, s.status) == ('pilot', 'active')
    job = await pilot.claim()
    assert job and 'prefers the silver finish' in job['prompt']


async def test_continue_active_is_noop_keeps_review_ready(pilot):
    cid, actor, eid = await ready(pilot)
    async with async_session_maker() as db:
        s = await db.scalar(select(Session).where(Session.conversation_id == cid))
        before = s.revision
        assert await staff.control(db, cid, actor, 'continue', uuid4().hex) == {'status': 'active'}
        assert s.revision == before
        assert (await staff.overview(db, cid, actor))['entries'][0]['status'] == 'ready'
    assert not pilot.sent


async def test_reviewed_message_keeps_mira_and_handles_next_inbound(pilot):
    cid, actor, eid = await ready(pilot)
    async with async_session_maker() as db:
        assert (await staff.send(db, cid, actor, eid, 'Here is the answer you asked for.'))['status'] == 'sent'
        s = await db.scalar(select(Session).where(Session.conversation_id == cid))
        conv = await db.get(Conversation, cid)
        assert (s.owner, s.status, conv.assigned_to_id) == ('pilot', 'active', None)
        assert not (await staff.overview(db, cid, actor))['operation_pending']
    await pilot.incoming(cid, 'Can I use my own photo?')
    assert await pilot.claim()
    assert len(pilot.sent) == 1


@pytest.mark.parametrize('status', ['sending', 'executing', 'unknown'])
async def test_durable_private_operation_holds_new_run_without_dropping_it(pilot, status):
    cid, actor, eid = await ready(pilot)
    async with async_session_maker() as db:
        conv = await db.get(Conversation, cid)
        s = await db.scalar(select(Session).where(Session.conversation_id == cid))
        e = await db.get(Entry, eid)
        await begin_action(db, conv, s, e)
        e.status = status
        await db.commit()
    await pilot.incoming(cid, 'Please also explain self-transfer')
    assert await pilot.claim() is None
    async with async_session_maker() as db:
        s = await db.scalar(select(Session).where(Session.conversation_id == cid))
        state = await staff.overview(db, cid, actor)
        assert state['owner'] == 'pilot' and state['operation_pending']
        run = await db.scalar(select(Run).where(Run.session_id == s.id, Run.revision == s.revision))
        assert run.status == 'queued'
        (await db.get(Entry, eid)).status = 'completed'
        await db.commit()
    assert await pilot.claim()
    assert not pilot.sent


async def test_explicit_takeover_invalidates_operation_and_stops_automatic_work(pilot):
    cid, actor, eid = await ready(pilot)
    async with async_session_maker() as db:
        conv = await db.get(Conversation, cid)
        s = await db.scalar(select(Session).where(Session.conversation_id == cid))
        e = await db.get(Entry, eid)
        await begin_action(db, conv, s, e)
        assert control_current(e, conv, s)
        await staff.control(db, cid, actor, 'pause', uuid4().hex)
        assert not control_current(e, conv, s)
        assert (s.owner, s.status) == ('human', 'paused')
    await pilot.incoming(cid, 'Hello again')
    assert await pilot.claim() is None


async def test_native_request_and_real_receipt_path_keep_mira_active(pilot, monkeypatch):
    from test_customer_pilot_staff_payments_postgres import chat, prepare, execute
    from test_customer_pilot_staff_payment_receipt_postgres import pay
    from app.services import customer_pilot_receipt_notification as receipt
    original_notify = receipt.notify_verified_payment
    cid, actor, _, _ = await chat(pilot, monkeypatch)
    monkeypatch.setattr(receipt, 'notify_verified_payment', original_notify)
    monkeypatch.setattr(receipt, 'claim_details_template', AsyncMock(return_value=True))
    async with async_session_maker() as db:
        conv = await db.get(Conversation, cid)
        s = await db.scalar(select(Session).where(Session.conversation_id == cid))
        s.owner, s.status, conv.assigned_to_id = 'pilot', 'active', None
        await db.commit()
    eid = await prepare(pilot, cid, actor)
    assert await execute(cid, actor, eid) == {'status': 'completed'}
    assert len(pilot.sent) == 1
    async with async_session_maker() as db:
        e = await db.get(Entry, eid)
        pid = UUID(e.result['payment_id'])
    assert (await pay(pid, pilot))['success']
    assert len(pilot.sent) == 3 and pilot.sent[-1]['template']['name'] == 'card_details_request_v3'
    assert (await pay(pid, pilot))['duplicate']
    assert len(pilot.sent) == 3
    async with async_session_maker() as db:
        s = await db.scalar(select(Session).where(Session.conversation_id == cid))
        assert (s.owner, s.status) == ('pilot', 'active')
        assert not (await db.get(Conversation, cid)).assigned_to_id
        assert (await db.get(Payment, pid)).verified_at


async def test_reviewed_intro_does_not_restart_automatic_guide(pilot):
    cid, actor, eid = await ready(pilot)
    async with async_session_maker() as db:
        await staff.send(db, cid, actor, eid, 'Namaste, how can I help with your metal card?')
    pilot.cfg.update(welcome_video=True, welcome_delay_seconds=180)
    await pilot.incoming(cid, 'Please show me the AMEX designs')
    job = await pilot.claim()
    assert job and len(pilot.sent) == 1
    async with async_session_maker() as db:
        from app.services.customer_pilot_onboarding import state
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        info = await state(db, pilot.cfg, session)
        assert not info['first_reply'] and not info['pending_intro']

    from test_customer_pilot_postgres import proposal
    assert (await pilot.complete(job, proposal(reply='You can browse the AMEX range at {{amex_catalogue}}.')))['status'] == 'sent'
    assert len(pilot.sent) == 2 and pilot.sent[-1]['type'] == 'text'


async def test_guidance_replaces_unattempted_reply_outbox(pilot, monkeypatch):
    from app.models.customer_pilot import PilotOutbound as Outbound
    from test_customer_pilot_postgres import proposal
    cid, actor = await prepare_chat(pilot)
    job = await pilot.claim()
    dispatch = live.dispatch
    monkeypatch.setattr(live, 'dispatch', AsyncMock())
    await pilot.complete(job, proposal(reply='Original explanation.'))
    async with async_session_maker() as db:
        await staff.create(db, cid, actor, 'guidance', 'Explain in Hindi.', uuid4().hex)
        run = await db.get(Run, UUID(job['id']))
        assert run.status == 'queued'
        assert not list(await db.scalars(select(Outbound).where(Outbound.run_id == run.id)))
    monkeypatch.setattr(live, 'dispatch', dispatch)
    fresh = await pilot.claim()
    assert fresh and fresh['id'] == job['id']
    assert (await pilot.complete(fresh, proposal(reply='Nayi jaankari yahan hai.')))['status'] == 'sent'
    assert len(pilot.sent) == 1 and pilot.sent[0]['text']['body'].startswith('Nayi jaankari yahan hai.')


async def test_guidance_preserves_promised_independent_design(pilot):
    from app.models.customer_pilot import PilotDesignJob as DesignJob
    from test_customer_pilot_postgres import proposal
    cid, actor = await prepare_chat(pilot)
    job = await pilot.claim()
    await pilot.complete(job, proposal(reply='I will prepare your preview.'))
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        design = DesignJob(id=uuid4(), session_id=run.session_id, run_id=run.id,
            status='running', brief='A black card with a mountain.', finish_id='black_gold')
        db.add(design); await db.commit()
        await staff.create(db, cid, actor, 'guidance', 'Use short Hindi answers.', uuid4().hex)
        await db.refresh(design)
        assert design.status == 'running'
        assert (await db.get(Run, run.id)).status == 'sent'


async def test_guidance_during_committed_action_does_not_invalidate_stamp(pilot):
    cid, actor, eid = await ready(pilot)
    async with async_session_maker() as db:
        conv = await db.get(Conversation, cid)
        s = await db.scalar(select(Session).where(Session.conversation_id == cid))
        e = await db.get(Entry, eid)
        await begin_action(db, conv, s, e)
        e.status = 'executing'
        await db.commit()
        await staff.create(db, cid, actor, 'guidance', 'Use Hindi for future replies.', uuid4().hex)
        assert control_current(e, conv, s) and e.status == 'executing'
