"""Independent usage survives cancellation without granting any side effects."""
from datetime import timedelta
from uuid import UUID, uuid4
from types import SimpleNamespace as NS
import pytest
from fastapi import HTTPException
from sqlalchemy import select, delete
from tests.test_customer_pilot_postgres import pilot, _ISOLATED
from app.core.database import async_session_maker
from app.models.customer_pilot import PilotRun as Run, PilotSession as Session, PilotDesignJob as Design
from app.models.customer_pilot_usage import PilotInferenceAttempt as Attempt, PilotQuotaSnapshot as Snapshot
from app.services import customer_pilot as live, customer_pilot_usage as usage

isolated = pytest.mark.skipif(not _ISOLATED, reason='Disposable database required')


def test_numeric_only_metrics_and_nonadditive_cached_tokens():
    assert usage.clean_metrics({'input_tokens':100,'cached_input_tokens':90,'output_tokens':3,
        'image_count':4,'policy_bytes':120,'context_bytes':200,'schema_bytes':80,'customer_text':'private','input_bytes':True,'elapsed_ms':-1,'reasoning_output_tokens':1.5}) == {
            'input_tokens':100,'cached_input_tokens':90,'output_tokens':3,'image_count':4,'policy_bytes':120,'context_bytes':200,'schema_bytes':80}
    assert usage.clean_metrics({'input_tokens':100,'cached_input_tokens':101,'image_count':5}) == {'input_tokens':100}
    assert usage.clean_metrics(None) == {}
    result = usage.summarize([NS(metrics={'input_tokens':100,'cached_input_tokens':90},outcome='completed',workload='chat',model='gpt-6-astra'),
        NS(metrics=None,outcome='issued',workload='design',model='gpt-6-astra')])
    assert result['input_tokens']==100 and result['cached_input_tokens']==90
    assert result['unreported_attempts']==1 and result['measured_attempts']==1


def test_quota_sanitization_removes_identifiers_and_nonfinite_values():
    assert usage.clean_quota({'plan_type':'pro','account':'secret','primary':{'used_percent':float('nan'),'window_minutes':10080,'resets_at':1}}) == {}
    assert usage.clean_quota({'plan_type':'pro','account':'secret','primary':{'used_percent':2,'window_minutes':10080,'resets_at':10,'account':'secret'}}) == {
        'plan_type':'pro','primary':{'used_percent':2,'window_minutes':10080,'resets_at':10}}


@isolated
@pytest.mark.asyncio
async def test_usage_survives_cancel_and_cannot_revive_or_repeat(pilot):
    cid = await pilot.conversation(); await pilot.incoming(cid)
    job = await pilot.claim()
    async with async_session_maker() as db:
        job = await usage.issue_attempt(db,job)
        row = await db.get(Attempt,UUID(job['attempt_id']))
        assert row.workload=='founder' and job['attempt_token'] not in row.token_sha256
        assert (await usage.attempt_active(db,row.id,job['attempt_token']))['active'] is True
    await pilot.incoming(cid,'Newer message cancels prior run')
    async with async_session_maker() as db:
        assert (await usage.attempt_active(db,UUID(job['attempt_id']),job['attempt_token']))['active'] is False
        await usage.record_attempt(db,UUID(job['attempt_id']),job['attempt_token'],'completed',{'input_tokens':321,'cached_input_tokens':123,'output_tokens':4,'private_text':'discard'})
        row = await db.get(Attempt,UUID(job['attempt_id']),populate_existing=True)
        assert row.metrics=={'input_tokens':321,'cached_input_tokens':123,'output_tokens':4}
        assert (await db.get(Run,UUID(job['id']))).status=='cancelled'
        await usage.record_attempt(db,UUID(job['attempt_id']),job['attempt_token'],'failed',{'input_tokens':999})
        assert (await db.get(Attempt,row.id,populate_existing=True)).metrics['input_tokens']==321
        with pytest.raises(HTTPException) as exc:
            await usage.record_attempt(db,row.id,'x'*64,'completed',{})
        assert exc.value.status_code==404
    assert pilot.sent == []


@isolated
@pytest.mark.asyncio
async def test_accounting_route_and_design_issuance(pilot):
    from app.api.customer_pilot import claim, record_usage, AttemptUsage
    cid = await pilot.conversation();await pilot.incoming(cid)
    async with async_session_maker() as db:
        job=(await claim(db))['job']
        assert job['attempt_id'] and job['attempt_token']
        await record_usage(UUID(job['attempt_id']),AttemptUsage(attempt_token=job['attempt_token'],outcome='failed',metrics={'elapsed_ms':45000}),db)
        run=await db.get(Run,UUID(job['id']))
        design=Design(id=uuid4(),session_id=run.session_id,run_id=run.id,status='running',brief='Synthetic',finish_id='black',lease_token=uuid4().hex)
        db.add(design);await db.commit()
        design_job=await usage.issue_attempt(db,{'id':str(design.id),'lease_token':design.lease_token,'model':'gpt-6-astra'},kind='design')
        row=await db.get(Attempt,UUID(design_job['attempt_id']))
        assert row.workload=='design' and row.design_job_id==design.id
        assert usage.summarize([row])['measured_attempts']==0


@isolated
@pytest.mark.asyncio
async def test_quota_history_is_bounded_and_heartbeat_deduplicated(pilot,monkeypatch):
    monkeypatch.setattr(usage,'MAX_SNAPSHOTS',3)
    async with async_session_maker() as db:
        await db.execute(delete(Snapshot));await db.commit()
        for i in range(5):
            await usage.record_quota(db,{'plan_type':'pro','primary':{'used_percent':i,'window_minutes':10080,'resets_at':123}})
            await db.commit()
        await usage.record_quota(db,{'plan_type':'pro','primary':{'used_percent':4,'window_minutes':10080,'resets_at':123}})
        await db.commit()
        rows=(await db.scalars(select(Snapshot).order_by(Snapshot.created_at))).all()
        assert len(rows)==3
        assert [r.quota['primary']['used_percent'] for r in rows]==[2,3,4]
