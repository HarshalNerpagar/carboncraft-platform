"""Exercise the real worker claim/completion/outbox gateway, with fake transport."""
from datetime import timedelta
from uuid import UUID

import pytest
from sqlalchemy import select

from test_customer_pilot_postgres import pilot, _ISOLATED, proposal
from test_customer_pilot_followups_v2_postgres import plan, grant, due
from app.core.database import async_session_maker
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotFollowup as Followup, PilotOutbound as Outbound, PilotTask as Task
from app.services import customer_pilot as live, customer_pilot_followups as followups

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')]


def checkin(**changes):
    return dict(decision='send', reply='Would you like help choosing a design or understanding the transfer process?',
        reason='useful_next_step', defer_minutes=None) | changes


async def finish(job, raw):
    async with async_session_maker() as db:
        return await live.complete(db, UUID(job['id']), job['lease_token'], raw, 'gpt-6-astra', 1800,
            {'input_tokens': 1200, 'output_tokens': 55})


@pytest.mark.parametrize('human', [False, True])
async def test_compact_claim_sends_one_message_without_changing_owner_or_window(pilot, human):
    cid,sid,_,_,fid = await grant(pilot) if human else await plan(pilot)
    await due(fid)
    async with async_session_maker() as db:
        before = (await db.get(Session,sid)).last_inbound_at
    job = await pilot.claim()
    assert job and 'decision' in job['schema']['properties']
    assert 'quote' not in job['schema']['properties'] and len(job['prompt']) < 9000
    assert await finish(job, checkin()) == {'status': 'sent'}
    assert len(pilot.sent) == 1
    async with async_session_maker() as db:
        await followups.reconcile(db,pilot.cfg)
        s=await db.get(Session,sid); f=await db.get(Followup,fid)
        assert s.owner == ('human' if human else 'pilot') and s.last_inbound_at == before
        assert f.status == 'sent' and f.accepted_at and f.attempted_at
        assert not f.delivered_at  # HTTP acceptance is not customer delivery.
        assert len(list(await db.scalars(select(Followup).where(Followup.session_id==sid)))) == 1
    assert await pilot.claim() is None


@pytest.mark.parametrize('decision,reason', [('skip','no_useful_next_step'), ('defer','customer_will_return')])
async def test_model_can_end_optional_outreach_without_a_customer_message(pilot, decision, reason):
    _,sid,_,_,fid=await plan(pilot); await due(fid)
    job=await pilot.claim()
    outcome=await finish(job,checkin(decision=decision,reply='',reason=reason,
        defer_minutes=180 if decision=='defer' else None))
    assert outcome == {'status':'no_reply'} and not pilot.sent
    async with async_session_maker() as db:
        f=await db.get(Followup,fid);s=await db.get(Session,sid)
        assert f.status == ('deferred' if decision=='defer' else 'skipped') and f.terminal_reason==reason
        assert s.owner=='pilot' and s.status=='active'
        assert not await db.scalar(select(Task.id).where(Task.session_id==sid))
        if decision=='defer': assert s.outreach_state['reason']=='customer_will_return'


async def test_exhausted_optional_model_failure_does_not_pause_or_notify_customer(pilot):
    _,sid,_,_,fid=await plan(pilot);await due(fid)
    job=await pilot.claim()
    for attempt in range(2):
        async with async_session_maker() as db:
            result=await live.fail_run(db,UUID(job['id']),job['lease_token'],'model_timeout')
            if attempt==0:
                assert result['status']=='retry_queued'
                r=await db.get(Run,UUID(job['id']))
                r.proposal={**r.proposal,'_retry_due_at':(live.now()-timedelta(seconds=1)).isoformat()}
                await db.commit()
        if attempt==0: job=await pilot.claim()
    assert not pilot.sent
    async with async_session_maker() as db:
        s=await db.get(Session,sid);f=await db.get(Followup,fid)
        assert s.owner=='pilot' and s.status=='active' and f.status=='failed'
        assert not await db.scalar(select(Task.id).where(Task.session_id==sid))


@pytest.mark.parametrize('change',['takeover','new_inbound','revoked','expired'])
async def test_owner_exception_is_rechecked_after_inference(pilot,change):
    cid,sid,_,_,fid=await grant(pilot)
    job=await pilot.claim()
    if change=='new_inbound': await pilot.incoming(cid,'I have another question')
    elif change=='revoked': pilot.cfg['followups_v2_one_time']['enabled']=False
    else:
        async with async_session_maker() as db:
            conv,s=await live.lock_session(db,sid)
            if change=='takeover': await live.human_takeover(db,cid)
            else: s.last_inbound_at=live.now()-timedelta(hours=24)
            await db.commit()
    try:
        result=await finish(job,checkin())
        assert result['status']=='cancelled'
    except Exception as exc:
        from fastapi import HTTPException
        assert isinstance(exc,HTTPException) and exc.status_code==409
    assert not pilot.sent


async def test_optional_contract_rejects_money_or_business_actions(pilot):
    _,_,_,_,fid=await plan(pilot);await due(fid)
    job=await pilot.claim()
    result=await finish(job,checkin(reply='Pay ₹1000 to book now',quote={'anything':'unsafe'}))
    assert result['status']=='retry_queued' and not pilot.sent


async def test_model_usage_limit_does_not_replay_legacy_flow_for_a_nudge(pilot):
    _,sid,_,_,fid=await plan(pilot);await due(fid)
    job=await pilot.claim()
    async with async_session_maker() as db:
        result=await live.fail_run(db,UUID(job['id']),job['lease_token'],'model_usage_limit')
        s=await db.get(Session,sid)
        assert result['status']=='no_reply' and s.owner=='pilot' and s.status=='active'
    assert not pilot.sent


async def test_abandoned_optional_inference_lease_ends_without_human_takeover(pilot):
    _,sid,_,_,fid=await plan(pilot);await due(fid)
    job=await pilot.claim()
    async with async_session_maker() as db:
        r=await db.get(Run,UUID(job['id']));r.leased_until=live.now()-timedelta(seconds=1)
        await db.commit()
    assert await pilot.claim() is None
    async with async_session_maker() as db:
        s=await db.get(Session,sid);f=await db.get(Followup,fid)
        assert s.owner=='pilot' and f.status=='failed' and f.terminal_reason=='worker_lease_expired'
    assert not pilot.sent


async def test_worker_heartbeat_keeps_only_the_authorized_human_owned_attempt_active(pilot):
    from app.services.customer_pilot_usage import issue_attempt, attempt_active
    _,sid,_,_,_=await grant(pilot)
    job=await pilot.claim()
    async with async_session_maker() as db:
        tracked=await issue_attempt(db,job)
        aid=UUID(tracked['attempt_id']);token=tracked['attempt_token']
        assert await attempt_active(db,aid,token)=={'active':True}
        pilot.cfg['followups_v2_one_time']['enabled']=False
        assert await attempt_active(db,aid,token)=={'active':False}
    assert not pilot.sent
