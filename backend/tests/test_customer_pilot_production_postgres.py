"""Production admission, destination isolation and bounded follow-ups."""
from datetime import timedelta
from uuid import UUID
from sqlalchemy import select
import pytest

from tests.test_customer_pilot_postgres import pilot, proposal, _ISOLATED
from app.core.database import async_session_maker
from app.models import Conversation, Customer
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotFollowup as Followup, PilotTask as Task
from app.services import customer_pilot as live, customer_pilot_followups as followups

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable pilot database required')]
LEAD = dict(heat='hot',intent='buying',goal='Wants a black metal card',reason='Asked how to order',next_action='Help complete the order')


def production(pilot):
    pilot.cfg.update(mode='production',production_enabled=True,followups_enabled=True)


async def test_production_sends_to_each_customer_not_founder(pilot):
    production(pilot)
    first=await pilot.conversation();second=await pilot.conversation(allowed=False)
    await pilot.incoming(first);await pilot.incoming(second)
    await pilot.complete(await pilot.claim());await pilot.complete(await pilot.claim())
    assert len(pilot.sent)==2
    assert len({p['to'] for p in pilot.sent})==2
    assert all('Private pilot' not in p['text']['body'] for p in pilot.sent)


async def test_existing_human_chat_remains_human(pilot):
    production(pilot)
    cid=await pilot.conversation()
    async with async_session_maker() as db:
        conv=await db.get(Conversation,cid);conv.last_agent_reply_at=live.now();await db.commit()
    assert (await pilot.incoming(cid))[0] is True
    assert await pilot.claim() is None
    async with async_session_maker() as db:
        session=await db.scalar(select(Session).where(Session.conversation_id==cid))
        assert session.owner=='human'
    assert not pilot.sent


async def test_runtime_exhaustion_routes_new_message_to_staff_when_the_old_flow_is_unavailable(pilot):
    # quota_fallback_enabled absent = on: a confirmed limit sends the chat to the old flow, which is not configured
    # for this channel here, so the chat goes to staff review as before the council.
    production(pilot)
    pilot.cfg['runtime_health']={'state':'usage_limit','cooldown_until':int((live.now()+timedelta(hours=2)).timestamp())}
    cid=await pilot.conversation();await pilot.incoming(cid)
    assert await pilot.claim() is None
    async with async_session_maker() as db:
        session=await db.scalar(select(Session).where(Session.conversation_id==cid))
        conv=await db.get(Conversation,cid)
        assert session.owner=='human' and conv.needs_attention
        assert await db.scalar(select(Task.id).where(Task.session_id==session.id))
    assert not pilot.sent


async def test_runtime_exhaustion_holds_the_new_message_for_mira_with_one_alert(pilot):
    # quota_fallback_enabled false: the turn waits in the queue, one outage alert exists, and Mira answers when the
    # account is ready again; no per-chat staff task.
    production(pilot)
    pilot.cfg['quota_fallback_enabled']=False
    pilot.cfg['runtime_health']={'state':'usage_limit','cooldown_until':int((live.now()+timedelta(hours=2)).timestamp())}
    cid=await pilot.conversation();await pilot.incoming(cid)
    assert await pilot.claim() is None
    async with async_session_maker() as db:
        session=await db.scalar(select(Session).where(Session.conversation_id==cid))
        assert (session.owner,session.status)==('pilot','active')
        assert await db.scalar(select(Run.status).where(Run.session_id==session.id))=='queued'
        assert await db.scalar(select(Task.id).where(Task.title=='Mira is out of capacity: replies are queued',
            Task.status.in_(['open','in_progress'])))
    assert not pilot.sent
    pilot.cfg['runtime_health']={'state':'ready','updated_at':live.now().isoformat()}
    assert await pilot.claim()


async def schedule(pilot):
    production(pilot)
    cid=await pilot.conversation();await pilot.incoming(cid,'I would like to order a black card')
    job=await pilot.claim();await pilot.complete(job,proposal(lead=LEAD))
    async with async_session_maker() as db:
        run=await db.get(Run,UUID(job['id']))
        item=await db.scalar(select(Followup).where(Followup.source_run_id==run.id))
        assert item is not None
        return cid,item.id,item.due_at


async def test_followup_runs_once_and_is_not_new_inbound(pilot,monkeypatch):
    cid,fid,due=await schedule(pilot)
    monkeypatch.setattr(live,'now',lambda:due+timedelta(seconds=1))
    async with async_session_maker() as db:
        await followups.enqueue_due(db,pilot.cfg)
    job=await pilot.claim();assert job
    assert '"is_followup":true' in job['prompt']
    await pilot.complete(job,proposal(reply='Would you like help choosing the black finish?',lead=LEAD))
    async with async_session_maker() as db:
        await followups.enqueue_due(db,pilot.cfg)
        item=await db.get(Followup,fid,populate_existing=True)
        assert item.status=='sent'
        session=await db.get(Session,item.session_id)
        assert session.last_inbound_at<due
        assert len((await db.scalars(select(Followup).where(Followup.session_id==session.id))).all())==1
    assert await pilot.claim() is None
    assert len(pilot.sent)==2


@pytest.mark.parametrize('action',['new_message','stop','takeover','staff_cancel','paid'])
async def test_followup_cancels_on_progress_or_ownership(pilot,monkeypatch,action):
    cid,fid,due=await schedule(pilot)
    if action in ('new_message','stop'):
        await pilot.incoming(cid,'No more messages please' if action=='stop' else 'I have another question')
    elif action=='takeover':
        async with async_session_maker() as db:
            await live.human_takeover(db,cid);await db.commit()
    elif action=='staff_cancel':
        async with async_session_maker() as db:
            item=await db.get(Followup,fid);await followups.cancel_one(db,item);await db.commit()
    else:
        from app.services import customer_pilot_payments
        async def paid(*args):return {'verified':True}
        monkeypatch.setattr(customer_pilot_payments,'payment_context',paid)
    monkeypatch.setattr(live,'now',lambda:due+timedelta(seconds=1))
    async with async_session_maker() as db:
        await followups.enqueue_due(db,pilot.cfg)
        item=await db.get(Followup,fid,populate_existing=True)
        assert item.status=='cancelled'
    assert len(pilot.sent)==1


async def test_secure_detail_token_does_not_enter_prompt(pilot):
    assert 'sensitive-token' not in live.clean_context_text('Fill https://carboncraft.in/card-details/sensitive-token')


@pytest.mark.parametrize('change',['cold','disabled','cancelled'])
async def test_inflight_followup_rechecks_review_and_switch(pilot,monkeypatch,change):
    cid,fid,due=await schedule(pilot)
    monkeypatch.setattr(live,'now',lambda:due+timedelta(seconds=1))
    async with async_session_maker() as db:
        await followups.enqueue_due(db,pilot.cfg)
    job=await pilot.claim()
    async with async_session_maker() as db:
        item=await db.get(Followup,fid)
        session=await db.get(Session,item.session_id)
        if change=='cold':session.lead={**LEAD,'heat':'cold','source':'staff_review'}
        elif change=='cancelled':await followups.cancel_one(db,item)
        else:pilot.cfg['followups_enabled']=False
        await db.commit()
    if change=='cancelled':
        from fastapi import HTTPException
        with pytest.raises(HTTPException):await pilot.complete(job,proposal(lead=LEAD))
    else:assert (await pilot.complete(job,proposal(lead=LEAD)))['status']=='cancelled'
    assert len(pilot.sent)==1


async def test_later_customer_decline_vetoes_older_staff_hot_review(pilot,monkeypatch):
    cid,fid,due=await schedule(pilot)
    async with async_session_maker() as db:
        item=await db.get(Followup,fid)
        session=await db.get(Session,item.session_id)
        session.lead={**LEAD,'source':'staff_review','model_suggestion':{**LEAD,'intent':'not_interested'}}
        await db.commit()
    monkeypatch.setattr(live,'now',lambda:due+timedelta(seconds=1))
    async with async_session_maker() as db:
        await followups.enqueue_due(db,pilot.cfg)
        assert (await db.get(Followup,fid)).status=='cancelled'
    assert len(pilot.sent)==1
