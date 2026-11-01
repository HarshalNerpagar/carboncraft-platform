"""Handback through real inbound/claim/private lifecycles; synthetic PostgreSQL only.

The shared pilot fixture intercepts every provider call. No customer or model calls.
Use a separate *_customer_pilot_test database when running beside another suite.
"""
from datetime import timedelta
import json
from types import SimpleNamespace as NS
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy import select, update

from app.core.database import async_session_maker
from app.models import Agent, AgentRole, Conversation, Message, MessageType, SenderType
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotOutbound as Outbound
from app.services import customer_pilot as live, customer_pilot_collaboration as staff
from app.services import customer_pilot_handback as handback
from app.services import qualification_live as qualification
from test_customer_pilot_postgres import pilot, proposal, _ISOLATED

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')]


@pytest_asyncio.fixture
async def clock(pilot, monkeypatch):
    clock = NS(at=live.now())
    monkeypatch.setattr(live, 'now', lambda: clock.at)
    monkeypatch.setattr(handback, 'utcnow', lambda: clock.at)
    monkeypatch.setattr(qualification, 'utcnow', lambda: clock.at)
    pilot.cfg['auto_handback_enabled'] = True
    return clock


async def actor():
    async with async_session_maker() as db:
        row = Agent(id=uuid4(), email=f'{uuid4().hex}@invalid.test', password_hash='unused',
                    name='Handback test colleague', role=AgentRole.ADMIN, is_active=True)
        db.add(row)
        await db.commit()
        return row


async def state(cid):
    async with async_session_maker() as db:
        return await db.scalar(select(Session).where(Session.conversation_id == cid))


async def started(pilot, clock):
    cid = await pilot.conversation()
    await pilot.incoming(cid, 'What is the price?')
    # PostgreSQL server defaults use real time; move past the freshly inserted
    # run so the normal zero-second debounce does not see it as future-dated.
    async with async_session_maker() as db:
        created = await db.scalar(select(Run.created_at).join(Session, Session.id == Run.session_id)
            .where(Session.conversation_id == cid).order_by(Run.created_at.desc()).limit(1))
    clock.at = max(clock.at, created) + timedelta(seconds=1)
    job = await pilot.claim()
    assert job
    assert (await pilot.complete(job, proposal(reply='The self-transfer metal card starts at {{classic_self}}.')))['status'] == 'sent'
    async with async_session_maker() as db:
        await db.execute(update(Message).where(Message.conversation_id == cid,
            Message.sender_type == SenderType.AI).values(created_at=clock.at))
        await db.commit()
    clock.at += timedelta(seconds=1)
    return cid


async def takeover(cid, teammate, *, assign=False):
    async with async_session_maker() as db:
        conv = await db.scalar(select(Conversation).where(Conversation.id == cid).with_for_update())
        if assign:
            conv.assigned_to_id = teammate.id
        await qualification.human_takeover(db, cid, agent_id=teammate.id, reason='agent_reply')
        await db.commit()


async def sweep(pilot):
    async with async_session_maker() as db:
        result = await handback.sweep(db, pilot.cfg)
        await db.commit()
        return result


async def test_return_after_fifteen_minutes_uses_history_and_keeps_team_owner(pilot, clock):
    cid = await started(pilot, clock)
    teammate = await actor()
    await takeover(cid, teammate, assign=True)
    clock.at += timedelta(minutes=16)
    assert (await pilot.incoming(cid, 'Can I pay the advance now?'))[0]
    job = await pilot.claim()
    assert job and 'Can I pay the advance now?' in job['prompt']
    assert json.loads(job['prompt'].split('\n', 1)[1])['is_first_reply'] is False
    session = await state(cid)
    assert (session.owner, session.status) == ('pilot', 'active')
    async with async_session_maker() as db:
        assert (await db.get(Conversation, cid)).assigned_to_id == teammate.id
    assert len(pilot.sent) == 1  # The handback itself sends no filler or guide.


async def test_waiting_customer_is_rescued_without_another_inbound(pilot, clock):
    cid = await started(pilot, clock)
    await takeover(cid, await actor())
    clock.at += timedelta(seconds=10)
    _, mid = await pilot.incoming(cid, 'Please send the design options.')
    await sweep(pilot)
    assert await pilot.claim() is None
    clock.at += timedelta(seconds=121)
    await sweep(pilot)
    job = await pilot.claim()
    assert job and 'Please send the design options.' in job['prompt']
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        assert run.message_id == mid  # No fabricated inbound needed for rescue.
    assert (await state(cid)).owner == 'pilot'


async def test_more_customer_messages_do_not_postpone_waiting_rescue(pilot, clock):
    cid = await started(pilot, clock)
    await takeover(cid, await actor())
    clock.at += timedelta(seconds=10)
    await pilot.incoming(cid, 'Are you there?')
    clock.at += timedelta(seconds=100)
    await pilot.incoming(cid, 'I want to order today.')
    clock.at += timedelta(seconds=21)
    await sweep(pilot)
    job = await pilot.claim()
    assert job
    assert 'Are you there?' in job['prompt'] and 'I want to order today.' in job['prompt']


async def test_human_activity_postpones_rescue_but_background_time_does_not(pilot, clock):
    cid = await started(pilot, clock)
    teammate = await actor()
    await takeover(cid, teammate)
    await pilot.incoming(cid, 'Which design do you suggest?')
    clock.at += timedelta(seconds=110)
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        conv, session = await live.lock_session(db, session.id)
        await handback.activity(db, conv, session, pilot.cfg, actor_id=teammate.id)
        await db.commit()
    clock.at += timedelta(seconds=20)
    await sweep(pilot)
    assert await pilot.claim() is None
    clock.at += timedelta(seconds=121)
    await sweep(pilot)
    assert await pilot.claim() is not None


async def test_idle_handback_without_pending_customer_sends_nothing(pilot, clock):
    cid = await started(pilot, clock)
    await takeover(cid, await actor())
    clock.at += timedelta(minutes=16)
    await sweep(pilot)
    assert (await state(cid)).owner == 'pilot'
    assert await pilot.claim() is None
    assert len(pilot.sent) == 1


async def test_late_duplicate_inbound_does_not_resurrect_answered_turn(pilot, clock):
    cid = await started(pilot, clock)
    async with async_session_maker() as db:
        mid = await db.scalar(select(Message.id).where(Message.conversation_id == cid,
            Message.sender_type == SenderType.CUSTOMER))
    await takeover(cid, await actor())
    clock.at += timedelta(minutes=16)
    await pilot.incoming(cid, message_id=mid)
    await sweep(pilot)
    assert await pilot.claim() is None
    assert len(pilot.sent) == 1


async def test_unknown_dispatch_never_becomes_a_rescue_retry(pilot, clock):
    cid = await started(pilot, clock)
    await pilot.incoming(cid, 'Show me your designs')
    job = await pilot.claim()
    pilot.fail = True
    assert (await pilot.complete(job, proposal(reply='Here are the options.')))['status'] == 'unknown'
    attempts = len(pilot.sent)
    clock.at += timedelta(minutes=20)
    await pilot.incoming(cid, 'Hello again')
    await sweep(pilot)
    assert await pilot.claim() is None
    async with async_session_maker() as db:
        assert await db.scalar(select(Outbound.id).join(Run).where(Run.session_id == (await state(cid)).id,
            Outbound.status == 'unknown'))
    assert len(pilot.sent) == attempts


async def test_opt_out_and_explicit_human_hold_do_not_expire(pilot, clock):
    cid = await started(pilot, clock)
    await pilot.incoming(cid, 'STOP')
    clock.at += timedelta(days=2)
    await pilot.incoming(cid, 'Hello')
    await sweep(pilot)
    assert (await state(cid)).status == 'stopped'
    assert await pilot.claim() is None

    held = await started(pilot, clock)
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == held))
        conv, session = await live.lock_session(db, session.id)
        await handback.hold(db, conv, session, pilot.cfg, reason='Customer expressly requested a person')
        await db.commit()
    clock.at += timedelta(days=2)
    await pilot.incoming(held, 'Any update?')
    await sweep(pilot)
    assert (await state(held)).owner == 'human'
    assert await pilot.claim() is None


async def test_cancelled_inference_is_recovered_once_after_human_idle(pilot, clock):
    cid = await started(pilot, clock)
    await pilot.incoming(cid, 'What is your workshop address?')
    old_job = await pilot.claim()
    await takeover(cid, await actor())
    with pytest.raises(HTTPException) as exc:
        await pilot.complete(old_job)
    assert exc.value.status_code == 409
    clock.at += timedelta(seconds=121)
    await sweep(pilot)
    await sweep(pilot)
    new_job = await pilot.claim()
    assert new_job and 'What is your workshop address?' in new_job['prompt']
    assert await pilot.claim() is None
    await pilot.complete(new_job, proposal(reply='Our workshop is in Nashik.'))
    await sweep(pilot)
    assert await pilot.claim() is None
    assert len(pilot.sent) == 2


async def test_private_reviewed_reply_does_not_create_temporary_human_control(pilot, clock):
    cid = await started(pilot, clock)
    teammate = await actor()
    async with async_session_maker() as db:
        entry = await staff.create(db, cid, teammate, 'draft', 'Explain the next step.', uuid4().hex)
        job = await staff.claim(db)
        await staff.complete(db, UUID(job['id']), job['lease_token'],
            {'answer': 'Draft prepared.', 'draft': 'Please share your preferred design.', 'next_actions': []})
        await staff.send(db, cid, teammate, UUID(entry['id']), 'Please share your preferred design.')
        conv = await db.get(Conversation, cid)
        assert conv.last_agent_reply_at is not None
    session = await state(cid)
    assert (session.owner, session.status) == ('pilot', 'active')
    clock.at += timedelta(seconds=1)
    await pilot.incoming(cid, 'I prefer gold.')
    assert await pilot.claim() is not None


async def test_manual_send_reservation_blocks_rescue_until_known_success(pilot, clock):
    cid = await started(pilot, clock)
    teammate = await actor()
    await takeover(cid, teammate)
    await pilot.incoming(cid, 'Please send the sample.')
    token = uuid4().hex
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        conv, session = await live.lock_session(db, session.id)
        await handback.manual_start(db, conv, session, pilot.cfg, token, actor_id=teammate.id)
        await db.commit()
    clock.at += timedelta(minutes=3)
    await sweep(pilot)
    assert await pilot.claim() is None
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        conv, session = await live.lock_session(db, session.id)
        msg = Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.AGENT,
                      agent_id=teammate.id, message_type=MessageType.TEXT, content='Here is your sample.',
                      whatsapp_message_id=f'wamid.manual.{uuid4().hex}', created_at=clock.at)
        db.add(msg)
        await db.flush()
        await handback.manual_finish(db, conv, session, pilot.cfg, token, 'sent', message_id=msg.id)
        await db.commit()
    clock.at += timedelta(minutes=16)
    await sweep(pilot)
    assert (await state(cid)).owner == 'pilot'
    assert await pilot.claim() is None


async def test_historical_assignment_does_not_pause_fresh_production_enrollment(pilot, clock):
    pilot.cfg.update(mode='production', production_enabled=True, welcome_video=True, welcome_delay_seconds=180)
    cid, teammate = await pilot.conversation(), await actor()
    old = clock.at - timedelta(days=2)
    async with async_session_maker() as db:
        conv = await db.get(Conversation, cid)
        conv.assigned_to_id, conv.last_agent_reply_at = teammate.id, old
        db.add(Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.AGENT,
            agent_id=teammate.id, message_type=MessageType.TEXT, content='Happy to help with your metal card.',
            whatsapp_message_id=f'wamid.manual.{uuid4().hex}', created_at=old))
        await db.commit()
    await pilot.incoming(cid, 'Can we continue my order?')
    clock.at += timedelta(seconds=1)
    job = await pilot.claim()
    assert job and 'Can we continue my order?' in job['prompt']
    assert json.loads(job['prompt'].split('\n', 1)[1])['is_first_reply'] is False
    assert (await state(cid)).owner == 'pilot'
    assert pilot.sent == []  # No welcome video or delayed intro for an established chat.


async def test_delayed_webhook_does_not_turn_older_question_into_new_work(pilot, clock):
    cid = await started(pilot, clock)
    original = clock.at
    clock.at += timedelta(minutes=5)
    await takeover(cid, await actor())
    clock.at += timedelta(minutes=16)
    provider_at = original - timedelta(seconds=30)
    async with async_session_maker() as db:
        # Match webhook.save_message: receipt time is now; provider time is old.
        delayed = Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.CUSTOMER,
            message_type=MessageType.TEXT, content='Old delayed question',
            whatsapp_message_id=f'in.delayed.{uuid4().hex}', created_at=clock.at,
            provider_sent_at=provider_at)
        db.add(delayed)
        await db.commit()
    await pilot.incoming(cid, message_id=delayed.id, timestamp=str(int(provider_at.timestamp())))
    await sweep(pilot)
    assert await pilot.claim() is None
    assert len(pilot.sent) == 1


async def test_master_disable_preserves_pending_obligation_without_a_send(pilot, clock):
    cid = await started(pilot, clock)
    await takeover(cid, await actor())
    await pilot.incoming(cid, 'Where should I send my card?')
    pilot.cfg['enabled'] = False
    clock.at += timedelta(minutes=16)
    await sweep(pilot)
    assert await pilot.claim() is None
    assert len(pilot.sent) == 1


@pytest.mark.parametrize('human_text,customer_text,can_close', [
    ('You can share the chip photo tomorrow.', 'Okay thank you', True),
    ('Shall I send the payment request?', 'Yes', False),
])
async def test_rescued_turn_uses_human_reply_to_distinguish_thanks_from_acceptance(
        pilot, clock, human_text, customer_text, can_close):
    from app.services.customer_pilot_turns import completion_context
    from app.services import customer_pilot_manual_send as manual
    cid, teammate = await started(pilot, clock), await actor()
    await takeover(cid, teammate)
    async with async_session_maker() as db:
        token = await manual.begin(db, cid, teammate.id)
        reply = Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.AGENT,
            agent_id=teammate.id, message_type=MessageType.TEXT, content=human_text,
            whatsapp_message_id=f'wamid.manual.{uuid4().hex}', created_at=clock.at)
        db.add(reply)
        await db.flush()
        await manual.finish(db, cid, token, 'sent', message_id=reply.id)
        await db.commit()
    clock.at += timedelta(seconds=1)
    _, mid = await pilot.incoming(cid, customer_text)
    clock.at += timedelta(seconds=121)
    await sweep(pilot)
    job = await pilot.claim()
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        run = await db.scalar(select(Run).where(Run.message_id == mid))
        context = await completion_context(db, session, run)
        assert ('acknowledgement' in context['allowed_reasons']) is can_close
    if can_close:
        # A bare thanks after a human answer is finished as silence without the model (D2).
        assert job is None and run.status == 'no_reply' and run.proposal['_runtime']['reason'] == 'deterministic_ack'
        await sweep(pilot)
        assert await pilot.claim() is None
    else:
        assert job
    assert len(pilot.sent) == 1


async def test_inbox_ai_toggle_changes_control_policy_and_not_only_display(pilot, clock):
    from app.api.admin.conversations import UpdateConversationRequest, update_conversation
    cid, teammate = await started(pilot, clock), await actor()
    async with async_session_maker() as db:
        await update_conversation(str(cid), UpdateConversationRequest(ai_enabled=False), db, teammate)
    assert (await state(cid)).handback_state['mode'] == 'human_only'
    clock.at += timedelta(minutes=16)
    await pilot.incoming(cid, 'Can you help me order?')
    await sweep(pilot)
    assert await pilot.claim() is None
    async with async_session_maker() as db:
        await update_conversation(str(cid), UpdateConversationRequest(ai_enabled=True), db, teammate)
        assert (await db.get(Conversation, cid)).ai_handled is True
    assert (await state(cid)).owner == 'pilot'
    assert await pilot.claim() is not None


async def test_inbox_status_work_is_temporary_not_a_permanent_hold(pilot, clock):
    from app.api.admin.conversations import UpdateConversationRequest, update_conversation
    cid, teammate = await started(pilot, clock), await actor()
    async with async_session_maker() as db:
        await update_conversation(str(cid), UpdateConversationRequest(status='active'), db, teammate)
    assert (await state(cid)).handback_state['mode'] == 'temporary'
    clock.at += timedelta(minutes=16)
    await sweep(pilot)
    assert (await state(cid)).owner == 'pilot'


async def test_inbox_ai_enable_cannot_erase_customer_opt_out(pilot, clock):
    from app.api.admin.conversations import UpdateConversationRequest, update_conversation
    cid, teammate = await started(pilot, clock), await actor()
    await pilot.incoming(cid, 'STOP')
    async with async_session_maker() as db:
        with pytest.raises(HTTPException) as exc:
            await update_conversation(str(cid), UpdateConversationRequest(ai_enabled=True), db, teammate)
        assert exc.value.status_code == 409
        await db.rollback()
    assert (await state(cid)).status == 'stopped'
    assert await pilot.claim() is None


async def test_unassign_keeps_explicit_human_hold_and_matching_display(pilot, clock):
    from app.api.admin.conversations import unassign_conversation
    cid, teammate = await started(pilot, clock), await actor()
    await takeover(cid, teammate, assign=True)
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        conv, session = await live.lock_session(db, session.id)
        await handback.hold(db, conv, session, pilot.cfg, actor_id=teammate.id, reason='Customer requests a person')
        await db.commit()
        await unassign_conversation(str(cid), current_agent=teammate, db=db)
        conv = await db.get(Conversation, cid)
        assert conv.assigned_to_id is None and conv.ai_handled is False
    assert (await state(cid)).owner == 'human'


async def test_manual_first_contact_reserves_before_new_inbound_and_retains_new_question(pilot, clock):
    from app.services import customer_pilot_manual_send as manual
    cid, teammate = await pilot.conversation(), await actor()
    async with async_session_maker() as db:
        old_message = Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.CUSTOMER,
            message_type=MessageType.TEXT, content='Please show a sample.',
            whatsapp_message_id=f'in.preenroll.{uuid4().hex}', created_at=clock.at)
        db.add(old_message)
        await db.commit()
        assert await db.scalar(select(Session).where(Session.conversation_id == cid)) is None
        token = await manual.begin(db, cid, teammate.id)
    assert token and (await state(cid)).owner == 'human'
    clock.at += timedelta(seconds=10)
    await pilot.incoming(cid, 'Also what is the price?')
    clock.at += timedelta(seconds=121)
    await sweep(pilot)
    assert await pilot.claim() is None
    async with async_session_maker() as db:
        reply = Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.AGENT,
            agent_id=teammate.id, message_type=MessageType.TEXT, content='Here is the sample you requested.',
            whatsapp_message_id=f'wamid.manual.{uuid4().hex}', created_at=clock.at)
        db.add(reply)
        await db.flush()
        await manual.finish(db, cid, token, 'sent', message_id=reply.id)
        await db.commit()
    clock.at += timedelta(seconds=121)
    await sweep(pilot)
    job = await pilot.claim()
    assert job and 'Also what is the price?' in job['prompt']
    assert (await state(cid)).owner == 'pilot'
    assert pilot.sent == []


@pytest.mark.parametrize('attempted,expected_mode,may_retry', [
    (False, 'temporary', True),
    (True, 'blocked', False),
])
async def test_manual_failure_distinguishes_unsent_from_ambiguous_provider_attempt(
        pilot, clock, attempted, expected_mode, may_retry):
    from app.services import customer_pilot_manual_send as manual
    cid, teammate = await started(pilot, clock), await actor()
    await pilot.incoming(cid, 'Please send me your workshop address.')
    async with async_session_maker() as db:
        token = await manual.begin(db, cid, teammate.id)
        await manual.failed(db, cid, token, attempted=attempted, error=TimeoutError('Synthetic timeout'))
    assert (await state(cid)).handback_state['mode'] == expected_mode
    clock.at += timedelta(minutes=16)
    await sweep(pilot)
    assert (await pilot.claim() is not None) is may_retry
    assert len(pilot.sent) == 1


async def test_waiting_desk_is_scoped_and_read_only(pilot, clock):
    from app.api.admin.customer_pilot import handback_waiting
    cid, teammate = await started(pilot, clock), await actor()
    await takeover(cid, teammate, assign=True)
    await pilot.incoming(cid, 'I need an update.')
    excluded = await pilot.conversation(allowed=False)
    async with async_session_maker() as db:
        db.add(Session(id=uuid4(), conversation_id=excluded, owner='human', status='paused',
            revision=0, summary='', handback_state={'mode': 'temporary'}))
        await db.commit()
        before = await state(cid)
        result = await handback_waiting(db)
    assert result['enabled'] is True and result['limit'] == 100
    assert [item['conversation_id'] for item in result['items']] == [str(cid)]
    assert result['items'][0]['assigned_to'] == teammate.name
    assert (await state(cid)).handback_state == before.handback_state
    assert len(pilot.sent) == 1


@pytest.mark.parametrize('fault', ['ready_draft', 'private_note', 'foreign_session',
    'notification_unknown', 'notification_draft', 'unbound_human'])
async def test_handback_does_not_reclassify_untrusted_private_evidence_as_manual(pilot, fault):
    from test_customer_pilot_reviewed_boundary_postgres import (
        test_untrusted_or_out_of_scope_private_evidence_cannot_close_turn as assert_boundary)
    pilot.cfg['auto_handback_enabled'] = True
    await assert_boundary(pilot, fault)
