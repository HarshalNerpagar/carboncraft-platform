"""Website replies and safe continuation; disposable DB and fake providers only."""
from uuid import UUID, uuid4
from datetime import timedelta
import json
import pytest
from sqlalchemy import select
from app.core.database import async_session_maker
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotOutbound as Outbound, PilotTask as Task
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.services import customer_pilot as live, customer_pilot_collaboration as staff, customer_pilot_handback as hb
from test_customer_pilot_postgres import pilot, proposal, _ISOLATED
from test_customer_pilot_collaboration_postgres import prepare_chat
from test_customer_pilot_recovery_postgres import retry_due
pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable DB only')]

async def legacy_failure(pilot):
    cid, actor = await prepare_chat(pilot)
    pilot.cfg['auto_handback_enabled'] = True
    job = await pilot.claim()
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        conv, session = await live.lock_session(db, run.session_id)
        from app.services.customer_pilot_recovery import handoff
        run.proposal = {'_runtime': {'validation_reason': 'proposal_schema'}}
        await handoff(db, conv, session, run, 'invalid_proposal')
        await db.commit()
        return cid, actor, session.id, run.id

async def test_actual_website_reply_and_shared_prompt_registry(pilot):
    cid = await pilot.conversation(); await pilot.incoming(cid, 'Sar aapki website kahan per milegi')
    job = await pilot.claim()
    assert '"website":"https://carboncraft.in"' in job['developer_instructions']
    assert (await pilot.complete(job, proposal(reply='Ji, hamari website: carboncraft.in')))['status'] == 'sent'
    assert pilot.sent[0]['text']['body'].split('\n\n')[0] == 'Ji, hamari website: https://carboncraft.in'
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        assert session.owner == 'pilot' and session.last_error is None
        assert not await db.scalar(select(Task.id).where(Task.session_id == session.id))

async def test_rejected_preparation_does_not_disable_future_customer_turns(pilot):
    cid = await pilot.conversation(); await pilot.incoming(cid, 'Website?'); job = await pilot.claim()
    assert (await pilot.complete(job, proposal(reply='Visit https://unapproved.test')))['status'] == 'retry_queued'
    await retry_due(job); again = await pilot.claim()
    assert 'unapproved_reply_link' in again['prompt']
    # The second refusal ends in the one fixed recovery line, never silence.
    assert (await pilot.complete(again, proposal(reply='Visit https://unapproved.test')))['status'] == 'sent'
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        assert (session.owner, session.status, session.last_error) == ('pilot', 'active', None)
        assert await db.scalar(select(Task.id).where(Task.session_id == session.id, Task.status == 'open'))
    from app.services.customer_pilot_recovery import RECOVERY_NOTICE
    assert [m['text']['body'] for m in pilot.sent] == [RECOVERY_NOTICE['hinglish']]
    await pilot.incoming(cid, 'Please tell me'); fresh = await pilot.claim()
    assert (await pilot.complete(fresh, proposal(reply='Hamari website: {{website}}')))['status'] == 'sent'
    assert len(pilot.sent) == 2

async def test_continue_retries_only_unsent_preparation(pilot):
    cid, actor, sid, rid = await legacy_failure(pilot)
    async with async_session_maker() as db:
        assert (await staff.overview(db, cid, actor))['reply_recovery_available']
        await staff.control(db, cid, actor, 'continue', uuid4().hex)
        r = await db.get(Run, rid)
        assert r.status == 'queued' and r.proposal == {'_handback': True, '_operator_retry_count': 1}
        assert not await db.scalar(select(Task.id).where(Task.run_id == rid, Task.status == 'open'))
    fresh = await pilot.claim()
    assert fresh['id'] == str(rid)
    await pilot.complete(fresh, proposal(reply='Our website is https://carboncraft.in.'))
    assert len(pilot.sent) == 1

async def test_already_answered_failure_resumes_without_duplicate(pilot):
    cid, actor, sid, rid = await legacy_failure(pilot)
    async with async_session_maker() as db:
        session = await db.get(Session, sid); r = await db.get(Run, rid)
        session.handback_state = {**session.handback_state, 'answered_message_id': str(r.message_id)}
        await db.commit()
        await staff.control(db, cid, actor, 'continue', uuid4().hex)
        assert (await db.get(Session, sid)).owner == 'pilot'
        assert (await db.get(Run, rid)).status == 'failed'
        assert not await db.scalar(select(Task.id).where(Task.run_id == rid, Task.status == 'open'))
    assert await pilot.claim() is None
    assert not pilot.sent

@pytest.mark.parametrize('blocker', ['provider_unknown', 'outbound', 'payment', 'hold', 'opt_out', 'business_task'])
async def test_continue_recovery_never_overrides_uncertain_effects_or_holds(pilot, blocker):
    cid, actor, sid, rid = await legacy_failure(pilot)
    async with async_session_maker() as db:
        session = await db.get(Session, sid); r = await db.get(Run, rid)
        if blocker == 'provider_unknown':
            session.handback_state = {**session.handback_state, 'manual_send': {'status': 'unknown'}}
        elif blocker == 'outbound': db.add(Outbound(id=uuid4(),run_id=rid,ordinal=0,payload={},status='unknown'))
        elif blocker == 'payment': r.proposal = {'_payment_confirmation': True}
        elif blocker == 'hold': session.handback_state = {**session.handback_state, 'mode': 'human_only'}
        elif blocker == 'opt_out': session.status = 'stopped'
        else: db.add(Task(id=uuid4(),session_id=sid,run_id=rid,kind='payment_review',title='Receipt needs verification',summary='Verify actual funds',status='open'))
        await db.commit()
        assert not (await staff.overview(db,cid,actor))['reply_recovery_available']
    assert not pilot.sent

async def test_private_homepage_draft_and_advice_only_history(pilot):
    cid, actor = await prepare_chat(pilot)
    async with async_session_maker() as db:
        created = await staff.create(db,cid,actor,'draft','Continue chat and share our official website',uuid4().hex)
        job = await staff.claim(db)
        assert '"website":"https://carboncraft.in"' in job['developer_instructions']
        await staff.complete(db, UUID(job['id']), job['lease_token'], {'answer':'Ready for review','draft':'Ji, hamari website: carboncraft.in','next_actions':[]})
        result = (await staff.overview(db,cid,actor))['entries'][0]
        assert result['status'] == 'ready' and result['result']['draft'].endswith('https://carboncraft.in')
        row = await db.get(Entry, UUID(created['id'])); row.context_digest = 'changed'
        result = (await staff.overview(db,cid,actor))['entries'][0]
        assert result['status'] == 'stale'  # an actual unsent draft still needs review
        row.result = {'answer':'The team already answered this question.','draft':'','next_actions':[]}
        result = (await staff.overview(db,cid,actor))['entries'][0]
        assert result['status'] == 'ready' and 'review_context_token' not in result['result']
    assert not pilot.sent
