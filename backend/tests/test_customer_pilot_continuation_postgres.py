"""Explicit delegation after a fallback/handoff, with real isolated storage."""
from datetime import timedelta
from uuid import uuid4
import pytest
from fastapi import HTTPException
from sqlalchemy import select, func
from app.core.database import async_session_maker
from app.models import Conversation, Message, MessageType, SenderType
from app.models.conversation import ConversationStatus
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotOutbound as Outbound
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.models.qualification import QualificationSession as Legacy, QualificationOutbox as LegacyOutbound
from app.services import customer_pilot as live, customer_pilot_handback as hb, customer_pilot_collaboration as staff, customer_pilot_fallback as fallback
from test_customer_pilot_postgres import pilot, _ISOLATED
from test_customer_pilot_collaboration_postgres import prepare_chat

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL only')]


async def historical_handoff(pilot, *, owner='human', answered=False):
    cid, actor = await prepare_chat(pilot)
    pilot.cfg.update(auto_handback_enabled=True, runtime_health={'state':'ready','updated_at':live.now().isoformat()})
    async with async_session_maker() as db:
        conv = await db.get(Conversation,cid)
        session = await db.scalar(select(Session).where(Session.conversation_id==cid))
        await live.cancel_pending(db,session,'staff_continue')
        # The real incident enrolled under fallback with no Mira inference run.
        run=await db.scalar(select(Run).where(Run.session_id==session.id))
        mid=run.message_id;await db.delete(run)
        session.owner,session.status,session.last_error=owner,'fallback' if owner=='legacy' else 'paused','subscription_usage_fallback'
        session.handback_state={'mode':'auto','reason':'automatic','version':0}
        legacy=Legacy(id=uuid4(),conversation_id=cid,brand_id=pilot.brand_id,channel_id=pilot.channel_id,flow_version='test',status='handoff',
            state={'_pilot_quota_fallback':True,'owner':'human','suppression':True,'human_requested':True,'stage':'human_requested'})
        db.add(legacy);await db.flush()
        old=LegacyOutbound(id=uuid4(),session_id=legacy.id,source_message_id=mid,ordinal=0,status='pending',message={'body':'old flow reply'})
        db.add(old)
        if answered:
            reply=Message(id=uuid4(),conversation_id=cid,sender_type=SenderType.AGENT,message_type=MessageType.TEXT,
                content='We can help with the silver finish.',agent_id=actor.id,whatsapp_message_id='sent.'+uuid4().hex,created_at=live.now())
            db.add(reply);await db.flush()
            db.add(Entry(id=uuid4(),session_id=session.id,actor_id=actor.id,request_key=uuid4().hex,kind='draft',content='Continue chat.',status='sent',sent_message_id=reply.id))
        await db.commit()
        return cid,actor,session.id,legacy.id,old.id


@pytest.mark.parametrize('owner',['human','legacy'])
@pytest.mark.parametrize('answered',[False,True])
async def test_explicit_continue_restores_fallback_without_replaying_answered_turn(pilot,owner,answered):
    cid,actor,sid,lid,oid=await historical_handoff(pilot,owner=owner,answered=answered)
    async with async_session_maker() as db:
        state=await staff.overview(db,cid,actor)
        assert state['continue_available'] and state['continue_blocked_reason'] is None
        if owner=='human':assert state['handling']['reason']!='automatic'
        before=await db.scalar(select(func.count()).select_from(Message).where(Message.conversation_id==cid))
        key=uuid4().hex
        assert (await staff.control(db,cid,actor,'continue',key))['status']=='active'
        assert (await staff.control(db,cid,actor,'continue',key))['status']=='recorded'
        session=await db.get(Session,sid)
        assert (session.owner,session.status,session.last_error)==('pilot','active',None)
        assert session.handback_state['mode']=='auto'
        assert (await db.get(LegacyOutbound,oid)).status=='cancelled'
        assert (await db.get(Legacy,lid)).status=='paused'
        assert await db.scalar(select(func.count()).select_from(Message).where(Message.conversation_id==cid))==before
        runs=list(await db.scalars(select(Run).where(Run.session_id==sid)))
        assert len(runs)==(0 if answered else 1)
        if runs:assert runs[0].status=='queued' and runs[0].proposal=={'_handback':True}
    assert not pilot.sent


@pytest.mark.parametrize('blocker',['quota','auth','stale_ready','optout','legacy_stop','closed','manual_unknown','legacy_unknown','legacy_attempting','public_unknown','private_executing','unfinished_payment'])
async def test_frontend_decision_and_executor_agree_on_real_blockers(pilot,blocker):
    cid,actor,sid,lid,oid=await historical_handoff(pilot)
    async with async_session_maker() as db:
        conv=await db.get(Conversation,cid);s=await db.get(Session,sid)
        mid=await db.scalar(select(Message.id).where(Message.conversation_id==cid,Message.sender_type==SenderType.CUSTOMER))
        if blocker in {'quota','auth'}:pilot.cfg['runtime_health']={'state':'usage_limit' if blocker=='quota' else 'authentication','cooldown_until':live.now().timestamp()+3600}
        elif blocker=='stale_ready':pilot.cfg['runtime_health']['updated_at']=(live.now()-timedelta(minutes=3)).isoformat()
        elif blocker=='optout':s.status='stopped'
        elif blocker=='legacy_stop':(await db.get(Legacy,lid)).status='stopped'
        elif blocker=='closed':conv.status=ConversationStatus.CLOSED
        elif blocker=='manual_unknown':s.handback_state={**s.handback_state,'manual_send':{'status':'unknown'}}
        elif blocker.startswith('legacy_'):(await db.get(LegacyOutbound,oid)).status=blocker.removeprefix('legacy_')
        elif blocker=='private_executing':db.add(Entry(id=uuid4(),session_id=sid,actor_id=actor.id,request_key=uuid4().hex,kind='draft',content='Existing action',status='executing'))
        else:
            run=Run(id=uuid4(),session_id=sid,message_id=mid,revision=s.revision,status='failed',error='payment_failed',proposal={'_payment_id':str(uuid4())})
            db.add(run);await db.flush()
            if blocker=='public_unknown':db.add(Outbound(id=uuid4(),run_id=run.id,ordinal=0,status='unknown',payload={}))
        await db.commit()
        state=await staff.overview(db,cid,actor)
        assert not state['continue_available'] and state['continue_blocked_reason']
        with pytest.raises(HTTPException) as e:await staff.control(db,cid,actor,'continue',uuid4().hex)
        assert e.value.status_code==409 and e.value.detail==state['continue_blocked_reason']
    assert not pilot.sent


async def test_delivery_changes_after_overview_are_checked_again_under_lock(pilot):
    cid,actor,sid,lid,oid=await historical_handoff(pilot)
    async with async_session_maker() as db:
        assert (await staff.overview(db,cid,actor))['continue_available']
        (await db.get(LegacyOutbound,oid)).status='attempting';await db.commit()
        with pytest.raises(HTTPException):await staff.control(db,cid,actor,'continue',uuid4().hex)
        assert (await db.get(Session,sid)).owner=='human'


async def test_customer_handoff_keeps_human_control_and_records_correct_reason(pilot):
    cid,actor,sid,lid,oid=await historical_handoff(pilot,owner='legacy')
    async with async_session_maker() as db:
        conv,s=await live.lock_session(db,sid);legacy=await db.get(Legacy,lid)
        assert not await fallback.restore_on_inbound(db,pilot.cfg,conv,s,legacy)
        assert (s.owner,s.status,s.last_error)==('human','paused',None)
        assert hb.view(s)['reason']=='customer_requested_human'
        # A requested person is a timed hold now (4 team hours), not an open-ended block.
        assert hb.view(s)['mode']=='human_only' and s.handback_due_at is not None
        await db.commit()
        assert (await staff.overview(db,cid,actor))['continue_available']
    assert not pilot.sent


async def test_feature_flag_off_continues_without_leaving_old_flow_active(pilot):
    cid,actor,sid,lid,oid=await historical_handoff(pilot,owner='legacy')
    pilot.cfg['auto_handback_enabled']=False
    async with async_session_maker() as db:
        await staff.control(db,cid,actor,'continue',uuid4().hex)
        assert (await db.get(Session,sid)).last_error is None
        assert (await db.get(Legacy,lid)).status=='paused'
        assert (await db.get(LegacyOutbound,oid)).status=='cancelled'
    assert not pilot.sent


async def test_continue_uses_newest_unanswered_message_not_stale_pending_pointer(pilot):
    cid,actor,sid,lid,oid=await historical_handoff(pilot,answered=True)
    async with async_session_maker() as db:
        s=await db.get(Session,sid)
        old=await db.scalar(select(Message.id).where(Message.conversation_id==cid,Message.sender_type==SenderType.CUSTOMER))
        s.handback_state={**s.handback_state,'pending_message_id':str(old)}
        latest=Message(id=uuid4(),conversation_id=cid,sender_type=SenderType.CUSTOMER,message_type=MessageType.TEXT,
            content='Actually I want gold.',whatsapp_message_id='incoming.'+uuid4().hex,created_at=live.now())
        db.add(latest);await db.commit()
        assert (await staff.overview(db,cid,actor))['continue_available']
        await staff.control(db,cid,actor,'continue',uuid4().hex)
        runs=list(await db.scalars(select(Run).where(Run.session_id==sid)))
        assert len(runs)==1 and runs[0].message_id==latest.id


async def test_converted_fallback_still_needs_fresh_runtime_heartbeat(pilot):
    cid,actor,sid,lid,oid=await historical_handoff(pilot,owner='legacy')
    async with async_session_maker() as db:
        conv,s=await live.lock_session(db,sid)
        await fallback.restore_on_inbound(db,pilot.cfg,conv,s,await db.get(Legacy,lid));await db.commit()
        pilot.cfg['runtime_health']['updated_at']=(live.now()-timedelta(minutes=10)).isoformat()
        assert not (await staff.overview(db,cid,actor))['continue_available']
        with pytest.raises(HTTPException):await staff.control(db,cid,actor,'continue',uuid4().hex)


async def test_clean_mid_run_usage_fallback_can_be_prepared_again(pilot):
    cid,actor,sid,lid,oid=await historical_handoff(pilot,owner='legacy')
    async with async_session_maker() as db:
        s=await db.get(Session,sid)
        mid=await db.scalar(select(Message.id).where(Message.conversation_id==cid,Message.sender_type==SenderType.CUSTOMER))
        r=Run(id=uuid4(),session_id=sid,message_id=mid,revision=s.revision,status='cancelled',error='subscription_usage_fallback',proposal={'_source':'subscription_usage_fallback','_runtime':{}})
        db.add(r);await db.commit()
        assert (await staff.overview(db,cid,actor))['continue_available']
        await staff.control(db,cid,actor,'continue',uuid4().hex)
        assert r.status=='queued' and r.proposal=={'_handback':True}
    assert not pilot.sent


@pytest.mark.parametrize('card_id,handled',[('faq_answer',True),('order_guide',False),('human_requested_text',False)])
async def test_source_bound_fallback_answer_prevents_replay_but_media_does_not(pilot,card_id,handled):
    cid,actor,sid,lid,oid=await historical_handoff(pilot,owner='legacy')
    async with async_session_maker() as db:
        out=await db.get(LegacyOutbound,oid)
        out.status='sent';out.provider_message_id='fallback.'+uuid4().hex;out.message={'card_id':card_id,'body':'Synthetic fallback reply'}
        db.add(Message(id=uuid4(),conversation_id=cid,sender_type=SenderType.AGENT,message_type=MessageType.TEXT,
            content='Synthetic fallback reply',whatsapp_message_id=out.provider_message_id,created_at=live.now()))
        await db.commit()
        assert (await staff.overview(db,cid,actor))['continue_available']
        await staff.control(db,cid,actor,'continue',uuid4().hex)
        runs=list(await db.scalars(select(Run).where(Run.session_id==sid)))
        assert len(runs)==(0 if handled else 1)
    assert not pilot.sent
