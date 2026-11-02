"""Mira sales control, durable background work and visual-review boundaries."""
from uuid import UUID, uuid4
import pytest
from sqlalchemy import select
from app.core.database import async_session_maker
from app.models.customer_pilot import PilotTask as Task, PilotRun as Run, PilotSession as Session, PilotDesignJob as Job
from app.services import customer_pilot as live, customer_pilot_designs as designs, customer_pilot_media as media
from app.services.customer_pilot_tasks import record_task, blocking_tasks, background_tasks, sales_effect
from test_customer_pilot_postgres import pilot, proposal, _ISOLATED
from test_customer_pilot_designs_postgres import queued, png

pytestmark=[pytest.mark.asyncio,pytest.mark.skipif(not _ISOLATED,reason='Disposable database required')]


async def test_callback_records_team_work_but_mira_keeps_next_customer_turn(pilot):
    cid=await pilot.conversation()
    await pilot.incoming(cid,'Please call me about my design')
    first=await pilot.claim()
    await pilot.complete(first,proposal(reply="I'll pass your call request to our team. I can help with the design here too.",
        tasks=[dict(kind='callback',title='Call about custom design',summary='Customer asks for a call about the design.')]))
    async with async_session_maker() as db:
        s=await db.scalar(select(Session).where(Session.conversation_id==cid))
        assert s.owner=='pilot' and s.status=='active'
        assert len(await background_tasks(db,s.id))==1
        assert not await blocking_tasks(db,s.id)
    await pilot.incoming(cid,'Can I use my photo?')
    second=await pilot.claim()
    assert second
    await pilot.complete(second,proposal(reply='Yes, we can customise your metal card with your photo using colour printing.'))
    assert len(pilot.sent)==2


async def test_explicit_human_only_keeps_hold(pilot):
    cid=await pilot.conversation()
    await pilot.incoming(cid,'Only a human please. Stop the automated chat.')
    await pilot.complete(await pilot.claim(),proposal(reply="I'll pass this to our team.",request_human=True))
    async with async_session_maker() as db:
        s=await db.scalar(select(Session).where(Session.conversation_id==cid))
        assert s.owner=='human' and s.status=='paused'
    await pilot.incoming(cid,'Hello')
    assert await pilot.claim() is None


async def test_repeated_background_requests_merge_without_losing_origin_or_other_chat(pilot):
    cid=await pilot.conversation();await pilot.incoming(cid)
    job=await pilot.claim()
    async with async_session_maker() as db:
        run=await db.get(Run,UUID(job['id']));s=await db.get(Session,run.session_id)
        first=await record_task(db,s,run,kind='callback',title='Please call',summary='Call about self transfer.')
        later=await record_task(db,s,run,kind='callback',title='Requested call again',summary='After lunch, please.')
        assert first.id==later.id and 'self transfer' in later.summary and 'After lunch' in later.summary
        await record_task(db,s,run,kind='design_review',title='Prepare final layout',summary='Keep photo on front.')
        await record_task(db,s,run,kind='other',title='Bulk quote',summary='Two cards need agreed total.')
        assert len(await background_tasks(db,s.id))==2
        assert [t.kind for t in await blocking_tasks(db,s.id)]==['other']
        assert await background_tasks(db,uuid4())==[]
        first.status='resolved';await db.flush()
        renewed=await record_task(db,s,run,kind='callback',title='New callback',summary='New request next day.')
        assert renewed.id!=first.id and first.status=='resolved'
        await db.rollback()


@pytest.mark.parametrize('kind',['payment_review','compatibility_review','urgent_delivery','damage_loss','other'])
async def test_real_missing_decisions_stay_blocking(pilot,kind):
    cid=await pilot.conversation();await pilot.incoming(cid);job=await pilot.claim()
    async with async_session_maker() as db:
        run=await db.get(Run,UUID(job['id']));s=await db.get(Session,run.session_id)
        await record_task(db,s,run,kind=kind,title='Specific missing decision',summary='Needs an actual business answer.')
        assert len(await blocking_tasks(db,s.id))==1
        assert sales_effect(kind)=='decision_required'
        await db.rollback()


async def test_preview_cleanup_is_audited_and_delivered_once(pilot,monkeypatch,tmp_path):
    monkeypatch.setattr(designs,'UPLOADS',tmp_path);monkeypatch.setattr(media,'UPLOADS',tmp_path)
    cid,job=await queued(pilot)
    review={'severity':'review','issues':['Minor decorative border cleanup before production.']}
    async with async_session_maker() as db:
        assert (await designs.complete(db,UUID(job['id']),job['lease_token'],png(),visual_review=review))['status']=='ready'
        saved=await db.get(Job,UUID(job['id']));source=await db.get(Run,saved.run_id)
        assert source.proposal['_design_visual_review']==review
        await designs.claim(db);await designs.claim(db)
        assert len(pilot.uploads)==1
        image=[s for s in pilot.sent if s['type']=='image'][0]
        assert 'final layout' in image['image']['caption']
        assert not await blocking_tasks(db,saved.session_id)


async def test_wrong_design_is_not_uploaded_or_certified(pilot,monkeypatch,tmp_path):
    monkeypatch.setattr(designs,'UPLOADS',tmp_path)
    cid,job=await queued(pilot)
    reject={'severity':'reject','issues':['Wrong requested wording.']}
    async with async_session_maker() as db:
        # The first rejection is retried once (RETRYABLE ladder); nothing is uploaded either time.
        assert (await designs.complete(db,UUID(job['id']),job['lease_token'],png(),visual_review=reject))['status']=='retry_queued'
        source=await db.get(Run,(await db.get(Job,UUID(job['id']))).run_id)
        designs.save_execution(source,{**designs.execution(source),'retry_at':None});await db.commit()
        again=await designs.claim(db)
        assert (await designs.complete(db,UUID(again['id']),again['lease_token'],png(),visual_review=reject))['status']=='failed'
        saved=await db.get(Job,UUID(job['id']),populate_existing=True)
        tasks=await background_tasks(db,saved.session_id)
        assert len(tasks)==1 and 'not a finding' in tasks[0].summary
        assert saved.filename is None and not pilot.uploads


async def test_repeated_preview_failure_reuses_recovery_obligation(pilot):
    cid,job=await queued(pilot)
    async with async_session_maker() as db:
        await designs.fail(db,UUID(job['id']),job['lease_token'],'design_tool_unavailable')
        saved=await db.get(Job,UUID(job['id']));s=await db.get(Session,saved.session_id)
        from app.models import Conversation
        source=await db.get(Run,saved.run_id)   # the lease expires on the last attempt, so it is terminal and merges into the open task
        designs.save_execution(source,{**designs.execution(source),'attempts':2})
        await designs.fail_locked(db,await db.get(Conversation,cid),s,saved,'design_lease_expired')
        await db.flush()
        tasks=await background_tasks(db,s.id)
        assert len(tasks)==1 and 'design_lease_expired' in tasks[0].summary
        assert s.owner=='pilot' and not await blocking_tasks(db,s.id)
