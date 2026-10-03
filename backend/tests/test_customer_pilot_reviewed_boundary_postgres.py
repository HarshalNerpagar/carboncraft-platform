"""Reviewed customer-visible sends end answered bursts; private text cannot."""
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from app.core.database import async_session_maker
from app.models import Agent, Message, MessageType, SenderType
from app.models.agent import AgentRole
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.services import customer_pilot as live
from app.services.customer_pilot_policy import TurnCompletion
from app.services.customer_pilot_turns import completion_context, may_end_turn
from test_customer_pilot_postgres import pilot, _ISOLATED
from test_customer_pilot_semantic_closing_postgres import start

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable database only')]


async def reviewed(pilot, cid, *, text='The transfer kit is included with your metal card.',
                   source='direct', state='sent', failed=False, delivered=False,
                   message_type=MessageType.TEXT, kind='draft', result=None):
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        actor = Agent(id=uuid4(), email=uuid4().hex+'@invalid.test', password_hash='unused',
                      name='Synthetic colleague', role=AgentRole.ADMIN, is_active=True)
        db.add(actor)
        message = Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.AGENT,
            agent_id=actor.id, message_type=message_type, content=text,
            whatsapp_message_id='wamid.reviewed.'+uuid4().hex,
            created_at=live.now(), failed_at=live.now() if failed else None,
            delivered_at=live.now() if delivered else None)
        db.add(message)
        await db.flush()
        metadata = dict(result or {})
        if source == 'notification':
            metadata['notifications'] = [{'status': 'sent', 'message_id': str(message.id)}]
        row = Entry(id=uuid4(), session_id=session.id, actor_id=actor.id,
            request_key=uuid4().hex, kind=kind, content='Private instruction', status=state,
            sent_message_id=message.id if source == 'direct' else None, result=metadata)
        db.add(row)
        # Deliberately do not advance session.last_reply_at: actual send evidence
        # must still recover the correct boundary for pre-release reviewed sends.
        await db.commit()
        return row.id, message.id, session.id


async def decision(pilot, cid, text='Thanks', *, reason='acknowledgement', quoted=None):
    _, mid = await pilot.incoming(cid, text)
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        run = await db.scalar(select(Run).where(Run.message_id == mid))
        if quoted:
            (await db.get(Message, mid)).reply_to_message_id = quoted
            await db.flush()
        state = await completion_context(db, session, run)
        allowed = await may_end_turn(db, session, run,
            TurnCompletion(reason=reason, message_ids=[str(mid)]))
        return state, allowed, mid


@pytest.mark.parametrize('source,state', [('direct','sent'), ('direct','completed'),
    ('notification','completed'), ('notification','action_review_needed')])
async def test_reviewed_reply_answers_old_customer_burst_and_allows_thanks(pilot, source, state):
    cid, _, _, _ = await start(pilot, 'Would you like help with the kit?')
    await pilot.incoming(cid, 'Is the kit included?')
    await reviewed(pilot, cid, source=source, state=state)
    context, allowed, mid = await decision(pilot, cid)
    assert allowed
    assert [m['id'] for m in context['messages']] == [str(mid)]
    assert 'acknowledgement' in context['allowed_reasons']
    assert len(pilot.sent) == 1  # No provider action from the boundary helper.


async def test_first_answer_can_be_reviewed_without_any_prior_mira_reply(pilot):
    cid = await pilot.conversation()
    await pilot.incoming(cid, 'What is the process?')
    await reviewed(pilot, cid)
    context, allowed, mid = await decision(pilot, cid)
    assert allowed
    assert [m['id'] for m in context['messages']] == [str(mid)]
    assert not pilot.sent


@pytest.mark.parametrize('boundary', ['question','payment_request','design'])
@pytest.mark.parametrize('reason', ['acknowledgement','customer_will_return'])
async def test_bare_yes_after_reviewed_approval_request_remains_actionable(pilot, boundary, reason):
    cid, _, _, _ = await start(pilot)
    await reviewed(pilot, cid,
        text='Would you like full service?' if boundary=='question' else 'Please review this.',
        kind='design' if boundary=='design' else 'draft',
        result={'action_request': {'kind': 'send_advance_request'}} if boundary=='payment_request' else None)
    _, allowed, _ = await decision(pilot, cid, 'Yes', reason=reason)
    assert not allowed


@pytest.mark.parametrize('fault', ['ready_draft','private_note','missing_provider','failed',
    'foreign_session','foreign_message','notification_unknown','notification_draft',
    'before_reset','unbound_human'])
async def test_untrusted_or_out_of_scope_private_evidence_cannot_close_turn(pilot, fault):
    cid, _, _, _ = await start(pilot)
    await pilot.incoming(cid, 'Where is my order?')
    source = 'notification' if fault.startswith('notification') else 'direct'
    rid, mid, sid = await reviewed(pilot, cid, source=source,
        state='ready' if fault in {'ready_draft','notification_draft'} else 'completed',
        failed=fault=='failed', kind='note' if fault=='private_note' else 'draft')
    async with async_session_maker() as db:
        row, message = await db.get(Entry,rid), await db.get(Message,mid)
        if fault=='missing_provider':message.whatsapp_message_id=None
        if fault=='notification_unknown':
            row.result={'notifications':[{'status':'unknown','message_id':str(mid)}]}
        if fault=='foreign_session':
            other = await pilot.conversation()
            await pilot.incoming(other, 'Hello')
            foreign = await db.scalar(select(Session).where(Session.conversation_id==other))
            row.session_id=foreign.id
        if fault=='foreign_message':
            other = await pilot.conversation()
            message.conversation_id=other
        if fault=='before_reset':
            pilot.cfg['context_resets']={str(sid):live.now().isoformat()}
        if fault=='unbound_human':row.sent_message_id=None
        await db.commit()
    _, allowed, _ = await decision(pilot,cid)
    assert not allowed


async def test_failed_send_later_delivered_can_be_a_real_boundary(pilot):
    cid, _, _, _ = await start(pilot)
    await pilot.incoming(cid,'Is the kit included?')
    await reviewed(pilot,cid,failed=True,delivered=True)
    assert (await decision(pilot,cid))[1]


async def test_quoted_thanks_binds_actual_reviewed_message(pilot):
    cid, _, _, _ = await start(pilot)
    _, mid, _ = await reviewed(pilot,cid)
    assert (await decision(pilot,cid,quoted=mid))[1]


async def test_later_human_question_is_not_skipped_for_old_mira_answer(pilot):
    cid, _, _, _ = await start(pilot)
    rid, _, _ = await reviewed(pilot,cid,text='Which service would you prefer?')
    async with async_session_maker() as db:
        (await db.get(Entry,rid)).sent_message_id=None
        await db.commit()
    assert not (await decision(pilot,cid,'Yes'))[1]


async def test_new_unanswered_question_is_not_erased_by_reviewed_send(pilot):
    cid, _, _, _ = await start(pilot)
    await reviewed(pilot,cid)
    _, question = await pilot.incoming(cid,'Where is my order?')
    state,allowed,thanks=await decision(pilot,cid)
    assert not allowed
    assert [m['id'] for m in state['messages']]==[str(question),str(thanks)]


async def test_delayed_inbound_cannot_be_answered_by_later_reviewed_send(pilot):
    cid, _, _, _ = await start(pilot)
    _, sent, _ = await reviewed(pilot,cid)
    _, mid=await pilot.incoming(cid,'Thanks')
    async with async_session_maker() as db:
        message=await db.get(Message,mid);reply=await db.get(Message,sent)
        message.provider_sent_at=reply.created_at-timedelta(seconds=10)
        await db.flush()
        session=await db.scalar(select(Session).where(Session.conversation_id==cid))
        run=await db.scalar(select(Run).where(Run.message_id==mid))
        assert not await may_end_turn(db,session,run,
            TurnCompletion(reason='acknowledgement',message_ids=[str(mid)]))
