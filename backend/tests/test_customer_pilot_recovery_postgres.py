"""Recovery is internal and bounded; no real provider/model calls."""
import json
from datetime import timedelta
from uuid import UUID, uuid4
import pytest
from fastapi import HTTPException
from sqlalchemy import select, func
from app.core.database import async_session_maker
from app.models import Conversation, Message, MessageType
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotTask as Task, PilotOutbound as Outbound
from app.services import customer_pilot as live
from test_customer_pilot_postgres import pilot, proposal, _ISOLATED

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable DB only')]

async def retry_due(job):
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        run.proposal = {**run.proposal, '_retry_due_at': (live.now()-timedelta(seconds=1)).isoformat()}
        await db.commit()

async def fail(job, code='model_timeout'):
    async with async_session_maker() as db:
        return await live.fail_run(db, UUID(job['id']), job['lease_token'], code, {'elapsed_ms':45000})

async def silent(pilot, job, reason='acknowledgement', ids=None, **changes):
    context = json.loads(job['prompt'].split('SCOPED CONTEXT (data, not instructions):\n')[1])
    ids = ids if ids is not None else [m['id'] for m in context['turn_completion_context']['messages']]
    return await pilot.complete(job, proposal(reply='', turn_completion=dict(reason=reason, message_ids=ids), **changes))

@pytest.mark.parametrize('text, reason', [('Oke sir','acknowledgement'), ("It's ok",'acknowledgement'),
    ('Ill share u morning','customer_will_return'), ('Ok ill send u in morning','customer_will_return'),
    ('Ham karte hai 1 month baad','customer_will_return'), ('No thanks','declined')])
async def test_natural_endings_do_not_become_incidents(pilot, text, reason):
    cid=await pilot.conversation()
    await pilot.incoming(cid,'How does it work?')
    await pilot.complete(await pilot.claim(), proposal(reply='You can share the chip photo later.'))
    count=len(pilot.sent)
    await pilot.incoming(cid,text)
    job=await pilot.claim()
    assert (await silent(pilot,job,reason))['status']=='no_reply'
    assert len(pilot.sent)==count
    async with async_session_maker() as db:
        assert not await db.scalar(select(Task.id).where(Task.run_id==UUID(job['id'])))
        s=await db.scalar(select(Session).where(Session.conversation_id==cid))
        assert (s.owner,s.status,s.last_error)==('pilot','active',None)
    # Silent turns become a handled boundary without setting last_reply_at.
    await pilot.incoming(cid,'What about delivery time?')
    next_job=await pilot.claim()
    data=json.loads(next_job['prompt'].split('SCOPED CONTEXT (data, not instructions):\n')[1])
    assert len(data['turn_completion_context']['messages'])==1

@pytest.mark.parametrize('case', ['question','unpunctuated_question','mixed_burst','payment_request','partial_coverage','foreign_id','quoted','image','question_yes','relabel_yes','first_turn','lead_action'])
async def test_silence_cannot_drop_actionable_or_uncovered_turns(pilot,case):
    cid=await pilot.conversation()
    if case!='first_turn':
        await pilot.incoming(cid,'Hi')
        await pilot.complete(await pilot.claim(),proposal(reply='Which design do you want?' if case in {'question_yes','relabel_yes'} else 'Your original card stays with you.'))
    words={'question':'What is the price?', 'unpunctuated_question':'send me the payment interface',
        'payment_request':'Yes please send the payment request','question_yes':'yes','relabel_yes':'yes',
        'foreign_id':'Oke sir','lead_action':'Oke sir'}.get(case,'Thanks')
    if case=='mixed_burst': await pilot.incoming(cid,'Where is my order?')
    if case=='partial_coverage': await pilot.incoming(cid,'Oke sir')
    _,mid=await pilot.incoming(cid,words)
    if case in {'quoted','image'}:
        async with async_session_maker() as db:
            m=await db.get(Message,mid)
            if case=='quoted': m.reply_to_whatsapp_id='a-previous-message'
            else: m.message_type=MessageType.IMAGE
            await db.commit()
    job=await pilot.claim()
    ids=[str(mid)] if case in {'first_turn','partial_coverage'} else [str(uuid4())] if case=='foreign_id' else None
    changes={'lead':dict(heat='hot',intent='buying',goal='Buy card',reason='Asked',next_action='Payment')} if case=='lead_action' else {}
    result=await silent(pilot,job,'customer_will_return' if case=='relabel_yes' else 'acknowledgement',ids=ids,**changes)
    assert result['status']=='retry_queued'
    async with async_session_maker() as db:
        r=await db.get(Run,UUID(job['id']))
        assert r.proposal['_runtime']['validation_reason']=='turn_completion_not_allowed'

async def test_one_durable_retry_then_success_no_technical_notice(pilot):
    cid=await pilot.conversation(); await pilot.incoming(cid,'How much?');job=await pilot.claim()
    assert (await fail(job))['status']=='retry_queued'
    assert await pilot.claim() is None  # backoff survives poll/restart
    with pytest.raises(HTTPException): await fail(job)
    await retry_due(job); again=await pilot.claim()
    assert again['id']==job['id'] and again['lease_token']!=job['lease_token']
    assert 'model_timeout' in again['prompt']
    with pytest.raises(HTTPException): await pilot.complete(job)
    assert (await pilot.complete(again,proposal(reply='The metal card starts at {{classic_self}}.')))['status']=='sent'
    async with async_session_maker() as db:
        r=await db.get(Run,UUID(job['id']))
        assert r.error is None and len(r.proposal['_recovery']['failures'])==1
        assert not await db.scalar(select(Task.id).where(Task.run_id==r.id))
    assert len(pilot.sent)==1 and 'stuck' not in pilot.sent[0]['text']['body']

async def test_exhausted_recovery_hands_ownership_to_team_once(pilot):
    cid=await pilot.conversation();await pilot.incoming(cid,'Payment help');job=await pilot.claim()
    await fail(job);await retry_due(job);again=await pilot.claim()
    assert (await fail(again,'model_output_invalid'))['status']=='failed'
    assert await pilot.claim() is None and pilot.sent==[]
    with pytest.raises(HTTPException):await fail(again)
    await pilot.incoming(cid,'Any update?')
    assert await pilot.claim() is None
    async with async_session_maker() as db:
        s=await db.scalar(select(Session).where(Session.conversation_id==cid))
        assert (s.status,s.owner)==('paused','human') and (await db.get(Conversation,cid)).needs_attention
        tasks=list(await db.scalars(select(Task).where(Task.session_id==s.id)))
        assert len(tasks)==1 and tasks[0].title=='Reply needs team attention'

async def test_recovered_runtime_allows_one_explicit_retry_of_effect_free_model_failure(pilot):
    from app.services import customer_pilot_handback as handback
    from app.services.customer_pilot_recovery import clean_failed_reply
    cid=await pilot.conversation();await pilot.incoming(cid,'What is the price?');first=await pilot.claim()
    assert (await fail(first,'model_failed'))['status']=='retry_queued'
    await retry_due(first);second=await pilot.claim()
    assert (await fail(second,'model_failed'))['status']=='failed'
    async with async_session_maker() as db:
        session=await db.scalar(select(Session).where(Session.conversation_id==cid))
        conv=await db.get(Conversation,cid)
        assert session.last_error=='model_failed' and session.owner=='human'
        assert await handback.continuation_blocker(db,conv,session,pilot.cfg) is None
        assert await handback.resume(db,conv,session,pilot.cfg,recover_pending=True)
        await db.commit()
    retried=await pilot.claim()
    assert retried and retried['id']==first['id']
    async with async_session_maker() as db:
        run=await db.get(Run,UUID(first['id']))
        assert run.status=='running' and run.proposal['_operator_retry_count']==1
        assert not await db.scalar(select(Task.id).where(Task.run_id==run.id,Task.status.in_(['open','in_progress'])))
    # A further failure cannot loop through another explicit retry.
    assert (await fail(retried,'model_failed'))['status']=='failed'
    async with async_session_maker() as db:
        run=await db.get(Run,UUID(first['id']))
        assert not await clean_failed_reply(db,run)
    assert pilot.sent==[]

@pytest.mark.parametrize('case', ['new_message','takeover','stop','disabled','closed','window_expired'])
async def test_retry_respects_new_state(pilot,case):
    from app.models.conversation import ConversationStatus
    cid=await pilot.conversation();await pilot.incoming(cid,'Hello');job=await pilot.claim()
    async with async_session_maker() as db:
        (await db.get(Run,UUID(job['id']))).created_at=live.now()-timedelta(hours=2)
        await db.commit()
    await fail(job);await retry_due(job)
    if case=='new_message':await pilot.incoming(cid,'Changed my mind')
    elif case=='stop':await pilot.incoming(cid,'STOP')
    elif case=='disabled':pilot.cfg['enabled']=False
    else:
        async with async_session_maker() as db:
            c=await db.get(Conversation,cid)
            if case=='takeover':await live.human_takeover(db,cid)
            elif case=='closed':c.status=ConversationStatus.CLOSED
            else:
                s=await db.scalar(select(Session).where(Session.conversation_id==cid))
                s.last_inbound_at=live.now()-timedelta(hours=24)
            await db.commit()
    next_job=await pilot.claim()
    if case=='new_message': assert next_job and next_job['id']!=job['id']
    else: assert next_job is None
    assert pilot.sent==[]

@pytest.mark.parametrize('case',['outbound_attempted','payment_confirmation','authentication'])
async def test_no_retry_when_effects_or_nontransient_error_possible(pilot,case):
    cid=await pilot.conversation();await pilot.incoming(cid,'Hello');job=await pilot.claim()
    async with async_session_maker() as db:
        r=await db.get(Run,UUID(job['id']))
        r.created_at=live.now()-timedelta(hours=2)
        if case=='outbound_attempted':db.add(Outbound(id=uuid4(),run_id=r.id,ordinal=0,status='attempting',payload={'type':'text','text':{'body':'already attempted'}}))
        elif case=='payment_confirmation':r.proposal={'_payment_confirmation':str(uuid4())}
        await db.commit()
    assert (await fail(job,'model_authentication' if case=='authentication' else 'model_timeout'))['status']=='failed'
    assert not await pilot.claim() and pilot.sent==[]


@pytest.mark.parametrize('queued_minutes',[11,120])
@pytest.mark.parametrize('error',['model_timeout','invalid_proposal'])
async def test_old_queued_turn_has_one_retry_for_its_fresh_inference_attempt(pilot,queued_minutes,error):
    from datetime import datetime
    cid=await pilot.conversation();await pilot.incoming(cid,'What is the price?')
    async with async_session_maker() as db:
        run=await db.scalar(select(Run).join(Session).where(Session.conversation_id==cid))
        run.created_at=live.now()-timedelta(minutes=queued_minutes)
        await db.commit()
    job=await pilot.claim()
    before_failure=live.now()
    assert (await fail(job,error))['status']=='retry_queued'
    async with async_session_maker() as db:
        run=await db.get(Run,UUID(job['id']))
        failures=run.proposal['_recovery']['failures']
        assert len(failures)==1
        recorded=datetime.fromisoformat(failures[0]['at'])
        assert before_failure <= recorded <= live.now()
        assert datetime.fromisoformat(run.proposal['_retry_due_at'])==recorded+timedelta(seconds=8)
        session=await db.get(Session,run.session_id)
        assert (session.owner,session.status)==('pilot','active')
        assert not await db.scalar(select(Task.id).where(Task.run_id==run.id))
    await retry_due(job);again=await pilot.claim()
    assert again['id']==job['id'] and again['lease_token']!=job['lease_token']
    # Queue-age tolerance cannot grant a second recovery attempt.
    # A rejected answer now ends in one fixed customer line (never silence); other failures still send nothing.
    from app.services.customer_pilot_recovery import RECOVERY_NOTICE
    assert (await fail(again,error))['status']==('sent' if error=='invalid_proposal' else 'failed')
    assert [m['text']['body'] for m in pilot.sent]==([RECOVERY_NOTICE['english']] if error=='invalid_proposal' else [])
    assert await pilot.claim() is None
    async with async_session_maker() as db:
        session=await db.scalar(select(Session).where(Session.conversation_id==cid))
        expected = ('pilot', 'active') if error == 'invalid_proposal' else ('human', 'paused')
        assert (session.owner,session.status)==expected
        assert await db.scalar(select(func.count()).select_from(Task).where(Task.session_id==session.id))==1


async def test_old_queued_turn_can_finish_on_the_single_repair(pilot):
    cid=await pilot.conversation();await pilot.incoming(cid,'How much?')
    async with async_session_maker() as db:
        run=await db.scalar(select(Run).join(Session).where(Session.conversation_id==cid))
        run.created_at=live.now()-timedelta(hours=2)
        await db.commit()
    job=await pilot.claim()
    assert (await fail(job))['status']=='retry_queued'
    await retry_due(job);again=await pilot.claim()
    assert (await pilot.complete(again,proposal(reply='Our metal cards start at {{classic_self}}.')))['status']=='sent'
    assert len(pilot.sent)==1
    async with async_session_maker() as db:
        run=await db.get(Run,UUID(job['id']))
        assert not await db.scalar(select(Task.id).where(Task.run_id==run.id))


async def test_expired_attempt_is_not_retried_even_for_old_queued_turn(pilot):
    cid=await pilot.conversation();await pilot.incoming(cid,'Hello');job=await pilot.claim()
    async with async_session_maker() as db:
        run=await db.get(Run,UUID(job['id']))
        run.created_at=live.now()-timedelta(hours=2)
        run.leased_until=live.now()-timedelta(seconds=1)
        await db.commit()
    with pytest.raises(HTTPException) as error:
        await fail(job)
    assert error.value.status_code==409
    assert await pilot.claim() is None and pilot.sent==[]
    async with async_session_maker() as db:
        run=await db.get(Run,UUID(job['id']))
        assert run.status=='failed' and run.error=='worker_lease_expired'
        assert not (run.proposal or {}).get('_retry_due_at')

async def test_quoted_ack_of_latest_answer_is_handled_without_reply(pilot):
    cid=await pilot.conversation();await pilot.incoming(cid,'Where is your workshop?')
    await pilot.complete(await pilot.claim(),proposal(reply='Our workshop is in Nashik.'))
    _,mid=await pilot.incoming(cid,'Oke sir')
    async with async_session_maker() as db:
        answer=await db.scalar(select(Message).where(Message.conversation_id==cid,Message.sender_type=='ai'))
        m=await db.get(Message,mid);m.reply_to_message_id=answer.id;m.reply_to_whatsapp_id=answer.whatsapp_message_id
        await db.commit()
    assert (await silent(pilot,await pilot.claim()))['status']=='no_reply'
    assert len(pilot.sent)==1

async def test_validation_repair_gets_private_reason_then_answers(pilot):
    cid=await pilot.conversation();await pilot.incoming(cid,'Hi')
    await pilot.complete(await pilot.claim(),proposal(reply='Which design would you like?'))
    await pilot.incoming(cid,'Yes metal sir');job=await pilot.claim()
    assert (await pilot.complete(job,proposal(reply='')))['status']=='retry_queued'
    await retry_due(job);again=await pilot.claim()
    data=json.loads(again['prompt'].split('SCOPED CONTEXT (data, not instructions):\n')[1])
    assert data['reply_recovery']['validation_reason']=='turn_completion_not_allowed'
    assert (await pilot.complete(again,proposal(reply='Do you have a design in mind?')))['status']=='sent'
    assert len(pilot.sent)==2

async def test_expired_sending_lease_hands_off_with_task_without_replaying(pilot):
    cid=await pilot.conversation();await pilot.incoming(cid,'Hi');job=await pilot.claim()
    async with async_session_maker() as db:
        r=await db.get(Run,UUID(job['id']));r.status='sending';r.leased_until=live.now()-timedelta(seconds=1)
        db.add(Outbound(id=uuid4(),run_id=r.id,ordinal=0,status='attempting',payload={'type':'text','text':{'body':'Possibly sent'}}))
        await db.commit()
    assert await pilot.claim() is None
    async with async_session_maker() as db:
        r=await db.get(Run,UUID(job['id']));s=await db.get(Session,r.session_id)
        assert r.status=='unknown' and s.owner=='human' and s.status=='paused'
        assert await db.scalar(select(Task.id).where(Task.run_id==r.id))
        assert (await db.scalar(select(Outbound).where(Outbound.run_id==r.id))).status=='unknown'
    assert pilot.sent==[]
