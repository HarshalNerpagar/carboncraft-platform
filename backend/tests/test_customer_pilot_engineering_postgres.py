"""Engineering authority, leases and recovery against disposable PostgreSQL."""
from datetime import timedelta
import asyncio
import hashlib
from uuid import UUID, uuid4
import pytest
import pytest_asyncio
from fastapi import HTTPException
from sqlalchemy import select, update
from app.core.database import async_session_maker
from app.models import AgentRole, Conversation
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.models.customer_pilot import PilotSession
from app.services import customer_pilot as pilot_service, customer_pilot_collaboration as staff
from app.services import customer_pilot_engineering as eng
from test_customer_pilot_postgres import pilot, _ISOLATED
from test_customer_pilot_collaboration_postgres import prepare_chat

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable database required')]


@pytest_asyncio.fixture(autouse=True)
async def clean_engineering_jobs(pilot):
    assert _ISOLATED
    async with async_session_maker() as db:
        await db.execute(update(Entry).where(Entry.status.in_(eng.ACTIVE)).values(status='eng_cancelled'))
        await db.commit()
    yield


async def missing(pilot, enabled=True):
    pilot.cfg['engineering_enabled'] = enabled
    pilot.cfg['engineering_daily_limit'] = 10000
    cid, actor = await prepare_chat(pilot)
    async with async_session_maker() as db:
        request = await staff.create(db, cid, actor, 'draft', 'Add a missing ordinary support capability.', uuid4().hex)
        job = await staff.claim(db)
        reply = {'answer': 'Capability missing.', 'draft': '', 'next_actions': [],
            'operation_issue': {'kind': 'capability_missing', 'summary': 'The requested support capability has no handler.'}}
        result = await staff.complete(db, UUID(job['id']), job['lease_token'], reply)
        return cid, actor, UUID(request['id']), result


async def test_missing_capability_is_durable_and_does_not_take_over_or_send(pilot):
    cid, actor, identifier, result = await missing(pilot)
    assert result['status'] == 'eng_queued'
    async with async_session_maker() as db:
        row = await db.get(Entry, identifier)
        assert row.result['engineering']['requested_by'] == str(actor.id)
        session = await db.get(PilotSession, row.session_id)
        assert session.owner == 'pilot'
        assert (await db.get(Conversation, cid)).assigned_to_id is None
        job = await eng.claim(db)
        assert job['id'] == str(identifier) and job['mode'] == 'build'
        assert set(job) == {'id', 'lease_token', 'mode', 'instruction', 'issue', 'package_id', 'model'}
        assert await eng.claim(db) is None
    assert not pilot.sent


async def test_disabled_or_non_admin_does_not_commission_code(pilot):
    _, actor, identifier, result = await missing(pilot, enabled=False)
    assert result['status'] == 'capability_missing'
    async with async_session_maker() as db:
        row = await db.get(Entry, identifier)
        actor.role = AgentRole.AGENT
        assert not await eng.enqueue(db, row, actor, {'engineering_enabled': True})
        assert not row.result.get('engineering')


async def test_only_current_lease_can_change_engineering_progress(pilot):
    _, _, identifier, _ = await missing(pilot)
    async with async_session_maker() as db:
        job = await eng.claim(db)
        with pytest.raises(HTTPException) as error:
            await eng.progress(db, identifier, 'x'*32, {'phase': 'deployed', 'summary': 'fake'})
        assert error.value.status_code == 409
        await db.rollback()
        assert (await eng.progress(db, identifier, job['lease_token'], {'phase': 'testing', 'summary': 'Tests running'}))['status'] == 'eng_working'


async def test_review_bound_to_exact_patch_and_admin_and_idempotent(pilot):
    cid, actor, identifier, _ = await missing(pilot)
    patch = '--- a/example.py\n+++ b/example.py\n@@ -1 +1 @@\n-old\n+new\n'
    package = hashlib.sha256(patch.encode()).hexdigest()
    async with async_session_maker() as db:
        job = await eng.claim(db)
        result = await eng.progress(db, identifier, job['lease_token'], {'phase': 'release_review', 'summary': 'Review this tested change', 'patch': patch, 'package_id': package})
        assert result['status'] == 'eng_review'
        state = await staff.overview(db, cid, actor)
        entry = next(r for r in state['entries'] if r['id'] == identifier)
        assert entry['result']['engineering_patch'] == patch
        assert '_engineering_patch' not in entry['result']
        with pytest.raises(HTTPException):
            await eng.decision(db, cid, actor, identifier, 'release', 'a'*64)
        await db.rollback()
        assert (await eng.decision(db, cid, actor, identifier, 'release', package))['status'] == 'eng_release'
        assert (await eng.decision(db, cid, actor, identifier, 'release', package))['status'] == 'eng_release'
        claimed = await eng.claim(db)
        assert claimed['mode'] == 'release' and claimed['package_id'] == package
    assert not pilot.sent


async def test_deployed_repair_reprepares_original_without_executing(pilot):
    cid, actor, identifier, _ = await missing(pilot)
    async with async_session_maker() as db:
        job = await eng.claim(db)
        await eng.progress(db, identifier, job['lease_token'], {'phase': 'deployed', 'summary': 'New helper installed', 'release_commit': 'a'*40})
        row = await db.get(Entry, identifier, populate_existing=True)
        assert row.status == 'queued' and row.context_digest is None and row.kind == 'draft'
        fresh = await staff.claim(db)
        assert fresh['id'] == str(identifier)
        assert 'engineering_recovery' in fresh['prompt']
        assert 'Add a missing ordinary support capability.' in fresh['prompt']
        assert not pilot.sent
        await staff.complete(db, identifier, fresh['lease_token'], {'answer': 'Prepared.', 'draft': 'Here is the requested support information.', 'next_actions': []})
        row = await db.get(Entry, identifier, populate_existing=True)
        assert row.status == 'ready' and row.result['engineering']['phase'] == 'deployed'


async def test_cancellation_stops_old_worker_and_preserves_customer_handler(pilot):
    cid, actor, identifier, _ = await missing(pilot)
    async with async_session_maker() as db:
        job = await eng.claim(db)
        await eng.decision(db, cid, actor, identifier, 'cancel')
        with pytest.raises(HTTPException):
            await eng.progress(db, identifier, job['lease_token'], {'phase': 'deploying', 'summary': 'stale'})
        await db.rollback()
        assert (await db.get(Entry, identifier)).status == 'eng_cancelled'


async def test_uncertain_deployment_is_not_claimed_again(pilot):
    _, _, identifier, _ = await missing(pilot)
    async with async_session_maker() as db:
        job = await eng.claim(db)
        await eng.progress(db, identifier, job['lease_token'], {'phase': 'deploying', 'summary': 'Deploying'})
        row = await db.get(Entry, identifier)
        row.leased_until = pilot_service.now() - timedelta(seconds=1)
        await db.commit()
        assert await eng.claim(db) is None
        assert (await db.get(Entry, identifier, populate_existing=True)).status == 'eng_failed'


async def test_expired_build_retries_once_and_then_stops(pilot):
    _, _, identifier, _ = await missing(pilot)
    async with async_session_maker() as db:
        first = await eng.claim(db)
        row = await db.get(Entry, identifier)
        row.leased_until = pilot_service.now() - timedelta(seconds=1)
        await db.commit()
        second = await eng.claim(db)
        assert second['lease_token'] != first['lease_token']
        row.leased_until = pilot_service.now() - timedelta(seconds=1)
        await db.commit()
        assert await eng.claim(db) is None
        assert (await db.get(Entry, identifier, populate_existing=True)).status == 'eng_failed'


async def test_same_instruction_cannot_trigger_infinite_engineering(pilot):
    _, actor, identifier, _ = await missing(pilot)
    async with async_session_maker() as db:
        row = await db.get(Entry, identifier)
        assert not await eng.enqueue(db, row, actor, pilot.cfg)


async def test_daily_budget_leaves_next_request_queued(pilot):
    _, _, identifier, _ = await missing(pilot)
    pilot.cfg['engineering_daily_limit'] = 0
    async with async_session_maker() as db:
        assert await eng.claim(db) is None
        assert (await db.get(Entry, identifier)).status == 'eng_queued'


async def test_repeated_structural_failure_queues_but_single_failure_does_not(pilot):
    cid, actor = await prepare_chat(pilot)
    pilot.cfg['engineering_enabled'] = True
    async with async_session_maker() as db:
        first = await staff.create(db, cid, actor, 'draft', 'Prepare the missing attachment.', uuid4().hex)
        row = await db.get(Entry, UUID(first['id']))
        row.status, row.result = 'failed', {'error': 'invalid_private_reply', 'failure_stage': 'attachment'}
        assert not await eng.enqueue(db, row, actor, pilot.cfg)
        await db.commit()
        second = await staff.create(db, cid, actor, 'draft', 'Try the attachment again.', uuid4().hex)
        other = await db.get(Entry, UUID(second['id']))
        other.status, other.result = 'failed', {'error': 'invalid_private_reply', 'failure_stage': 'attachment'}
        assert await eng.enqueue(db, other, actor, pilot.cfg)
        assert other.status == 'eng_queued'


async def test_simultaneous_claims_dispatch_one_engineering_job(pilot):
    await missing(pilot)
    async def take():
        async with async_session_maker() as db:
            return await eng.claim(db)
    jobs = await asyncio.gather(take(), take())
    assert sum(bool(job) for job in jobs) == 1
