"""Semantic endings retain action/approval guards; providers are synthetic only."""
import json
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.core.database import async_session_maker
from app.models import Message, MessageType
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotOutbound as Outbound
from app.services import customer_pilot as live
from app.services.customer_pilot_turns import completion_context, may_end_turn
from app.services.customer_pilot_policy import TurnCompletion
from test_customer_pilot_postgres import pilot, proposal, _ISOLATED

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable database only')]


async def start(pilot, answer='You can share the chip photo when you are ready.'):
    cid = await pilot.conversation()
    await pilot.incoming(cid, 'I want to check my chip.')
    first = await pilot.claim()
    assert (await pilot.complete(first, proposal(reply=answer)))['status'] == 'sent'
    async with async_session_maker() as db:
        latest = await db.scalar(select(Message).where(Message.conversation_id == cid,
            Message.sender_type == 'ai').order_by(Message.created_at.desc()).limit(1))
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        return cid, UUID(first['id']), latest.id, session.last_reply_at


async def end(pilot, job, reason='customer_will_return', ids=None):
    data = json.loads(job['prompt'].split('SCOPED CONTEXT (data, not instructions):\n')[1])
    ids = ids if ids is not None else [m['id'] for m in data['turn_completion_context']['messages']]
    return await pilot.complete(job, proposal(reply='', turn_completion={'reason': reason, 'message_ids': ids}))


@pytest.mark.parametrize('words', [
    'Please wait, I will send photo tomorrow',
    "Please wait, I'll share the chip photo when I get home",
    'I will get back when home',
    'Get back when home',
    'I will decide which design I like tomorrow',
    'I will check what my card looks like when I am home',
    'Please wait, main kal photo bhejunga',
])
async def test_polite_and_temporal_deferrals_are_silent_without_incident(pilot, words):
    cid, _, _, last_reply = await start(pilot)
    await pilot.incoming(cid, words)
    job = await pilot.claim()
    assert await end(pilot, job) == {'status': 'no_reply'}
    assert len(pilot.sent) == 1
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        assert session.last_reply_at == last_reply
        assert (session.owner, session.status, session.last_error) == ('pilot', 'active', None)
        assert session.outreach_state['reason'] == 'customer_will_return'
        assert not await db.scalar(select(Outbound.id).where(Outbound.run_id == UUID(job['id'])))


@pytest.mark.parametrize('words', [
    'Send the payment request now, I will pay later',
    "Please send me the request now, I'll pay tomorrow",
    'QR dalo, main baad mein pay karunga',
    'Please remind me tomorrow',
    'Please cancel my order',
    'I want a refund',
    'I approve this design. I will send the chip photo tomorrow',
    'Payment done, I will get back when home',
    'I will send the photo tomorrow, what is the price',
    'I will get back when home. Please send the payment interface now',
    'I will send the photo tomorrow. Where is my order?',
])
async def test_deferred_payment_or_mixed_action_is_not_a_silent_ending(pilot, words):
    cid, _, _, _ = await start(pilot)
    await pilot.incoming(cid, words)
    job = await pilot.claim()
    assert (await end(pilot, job))['status'] == 'retry_queued'
    assert len(pilot.sent) == 1


@pytest.mark.parametrize('boundary', ['payment_offer', 'payment_request', 'design_preview', 'design_selection'])
@pytest.mark.parametrize('reason', ['acknowledgement', 'customer_will_return', 'declined'])
async def test_bare_yes_cannot_drop_an_actual_payment_or_design_approval(pilot, boundary, reason):
    cid, rid, mid, _ = await start(pilot, 'Review this before proceeding.')
    async with async_session_maker() as db:
        run = await db.get(Run, rid)
        outbound = await db.scalar(select(Outbound).where(Outbound.run_id == rid))
        message = await db.get(Message, mid)
        if boundary == 'payment_offer':
            run.proposal = {**run.proposal, '_payment_offer': {'quote': {}}}
            outbound.payload = {**outbound.payload, '_payment_offer': str(rid)}
        elif boundary == 'payment_request':
            outbound.payload = {**outbound.payload, '_payment_id': str(uuid4())}
        elif boundary == 'design_preview':
            run.proposal = {**run.proposal, '_source': 'design_preview'}
            message.message_type = MessageType.IMAGE
        else:
            run.proposal = {**run.proposal, 'design_ids': ['approved-one']}
        await db.commit()
    await pilot.incoming(cid, 'Okk')
    job = await pilot.claim()
    assert (await end(pilot, job, reason))['status'] == 'retry_queued'
    assert len(pilot.sent) == 1


@pytest.mark.parametrize('words', ['Approved', 'Perfect', 'Looks good', 'Go ahead', 'This one', 'Done'])
async def test_design_approval_cannot_be_relabelled_as_deferral(pilot, words):
    cid, rid, _, _ = await start(pilot, 'Your design preview.')
    async with async_session_maker() as db:
        run = await db.get(Run, rid)
        run.proposal = {**run.proposal, '_source': 'design_preview'}
        await db.commit()
    await pilot.incoming(cid, words)
    assert (await end(pilot, await pilot.claim()))['status'] == 'retry_queued'
    assert len(pilot.sent) == 1


async def test_thanking_for_a_preview_does_not_require_design_approval(pilot):
    cid, rid, _, _ = await start(pilot, 'Your design preview.')
    async with async_session_maker() as db:
        run = await db.get(Run, rid)
        run.proposal = {**run.proposal, '_source': 'design_preview'}
        await db.commit()
    await pilot.incoming(cid, 'Thank you so much sir')
    assert await end(pilot, await pilot.claim(), 'acknowledgement') == {'status': 'no_reply'}
    assert len(pilot.sent) == 1


@pytest.mark.parametrize('guard', ['missing_id', 'foreign_id', 'duplicate_id', 'mixed_burst', 'conflicting_reply', 'older_reply', 'media', 'delayed'])
async def test_semantic_decision_still_requires_complete_scoped_current_evidence(pilot, guard):
    cid, _, answer_id, _ = await start(pilot)
    if guard in {'missing_id', 'mixed_burst'}:
        await pilot.incoming(cid, 'Please send the request now' if guard == 'mixed_burst' else 'I will be back later')
    _, mid = await pilot.incoming(cid, 'Please wait, I will send photo tomorrow')
    async with async_session_maker() as db:
        message, answer = await db.get(Message, mid), await db.get(Message, answer_id)
        if guard == 'conflicting_reply':
            message.reply_to_message_id, message.reply_to_whatsapp_id = answer.id, 'different-message'
        elif guard == 'older_reply':
            message.reply_to_whatsapp_id = 'older-or-unresolved-message'
        elif guard == 'media':
            message.message_type = MessageType.IMAGE
        elif guard == 'delayed':
            message.provider_sent_at = answer.created_at - timedelta(seconds=10)
        await db.commit()
    job = await pilot.claim()
    ids = [str(mid)] if guard == 'missing_id' else [str(uuid4())] if guard == 'foreign_id' else [str(mid), str(mid)] if guard == 'duplicate_id' else None
    assert (await end(pilot, job, ids=ids))['status'] == 'retry_queued'
    assert len(pilot.sent) == 1


async def test_deferred_reply_can_quote_latest_photo_without_approving_it(pilot):
    cid, rid, answer_id, _ = await start(pilot, 'Your design preview.')
    async with async_session_maker() as db:
        answer = await db.get(Message, answer_id)
        answer.message_type = MessageType.IMAGE
        run = await db.get(Run, rid)
        run.proposal = {**run.proposal, '_source': 'design_preview'}
        await db.commit()
    _, mid = await pilot.incoming(cid, 'Please wait, I will review this when home')
    async with async_session_maker() as db:
        (await db.get(Message, mid)).reply_to_message_id = answer_id
        await db.commit()
    assert await end(pilot, await pilot.claim()) == {'status': 'no_reply'}
    assert len(pilot.sent) == 1


async def test_old_worker_without_semantic_decision_remains_conservative(pilot):
    cid, _, _, _ = await start(pilot)
    await pilot.incoming(cid, 'Please wait, I will send photo tomorrow')
    assert (await pilot.complete(await pilot.claim(), proposal(reply='')))['status'] == 'retry_queued'
    assert len(pilot.sent) == 1


async def test_same_second_provider_timestamp_does_not_reject_a_valid_ending(pilot):
    cid, _, answer_id, _ = await start(pilot)
    _, mid = await pilot.incoming(cid, 'Please wait, I will send photo tomorrow')
    async with async_session_maker() as db:
        answer = await db.get(Message, answer_id)
        (await db.get(Message, mid)).provider_sent_at = answer.created_at.replace(microsecond=0)
        await db.commit()
    assert await end(pilot, await pilot.claim()) == {'status': 'no_reply'}
    assert len(pilot.sent) == 1


async def test_cross_conversation_trigger_cannot_end_another_chat(pilot):
    cid, _, _, _ = await start(pilot)
    other = await pilot.conversation()
    _, foreign = await pilot.incoming(other, 'Please wait, I will send photo tomorrow')
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        wrong = Run(id=uuid4(), session_id=session.id, message_id=foreign, revision=session.revision)
        state = await completion_context(db, session, wrong)
        assert state == {'messages': [], 'allowed_reasons': []}
        assert not await may_end_turn(db, session, wrong,
            TurnCompletion(reason='customer_will_return', message_ids=[str(foreign)]))


async def test_valid_closing_turn_does_not_hide_later_unanswered_question(pilot):
    cid, _, _, _ = await start(pilot)
    await pilot.incoming(cid, 'Please wait, I will send photo tomorrow')
    assert await end(pilot, await pilot.claim()) == {'status': 'no_reply'}
    _, next_id = await pilot.incoming(cid, 'Where is your workshop?')
    job = await pilot.claim()
    data = json.loads(job['prompt'].split('SCOPED CONTEXT (data, not instructions):\n')[1])
    assert [m['id'] for m in data['turn_completion_context']['messages']] == [str(next_id)]
    assert (await end(pilot, job))['status'] == 'retry_queued'
