"""Real PostgreSQL outreach lifecycle. Synthetic messages and no provider calls."""
import asyncio
from datetime import timedelta
from uuid import uuid4

import pytest
from sqlalchemy import select

from test_customer_pilot_postgres import pilot, _ISOLATED
from app.core.database import async_session_maker
from app.models import Conversation, Customer, Message, SenderType, MessageType
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotFollowup as Followup, PilotOutbound as Outbound, PilotTask as Task
from app.services import customer_pilot as live, customer_pilot_followups as followups

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable database required')]


async def opening(pilot, *, words='Hi', human=False, delivered=True, lead=None):
    pilot.cfg.update(mode='production', production_enabled=True, followups_enabled=True,
        followups_v2_enabled=True, followups_v2_since=(live.now()-timedelta(minutes=10)).isoformat())
    cid = await pilot.conversation()
    _, mid = await pilot.incoming(cid, words)
    async with async_session_maker() as db:
        s = await db.scalar(select(Session).where(Session.conversation_id == cid))
        guide = await db.scalar(select(Run).where(Run.message_id == mid))
        guide.status, guide.proposal = 'sent', {'_source':'onboarding_guide'}
        at = live.now()
        gm = Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.AI,
            message_type=MessageType.IMAGE, content='Order guide', whatsapp_message_id='guide.'+uuid4().hex,
            created_at=at, delivered_at=at if delivered else None)
        db.add(gm)
        db.add(Outbound(id=uuid4(), run_id=guide.id, ordinal=0, status='sent', provider_id=gm.whatsapp_message_id,
            payload={'type':'image','_resource':'order_guide'}))
        await db.flush()
        source = Run(id=uuid4(), session_id=s.id, message_id=gm.id, revision=s.revision,
            status='sent', created_at=at, proposal={'reply':'Namaste, how can I help?'})
        db.add(source)
        await db.flush()
        reply = Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.AI,
            message_type=MessageType.TEXT, content='Namaste, how can I help?', created_at=at,
            whatsapp_message_id='greeting.'+uuid4().hex, delivered_at=at if delivered else None)
        db.add(reply)
        db.add(Outbound(id=uuid4(), run_id=source.id, ordinal=0, status='sent', provider_id=reply.whatsapp_message_id,
            payload={'type':'text','text':{'body':reply.content}}))
        s.last_reply_at, s.lead = at, lead
        if human:
            s.owner, s.status = 'human', 'paused'
        await db.commit()
        return cid, s.id, source.id, reply.id


async def plan(pilot, **kwargs):
    cid, sid, rid, mid = await opening(pilot, **kwargs)
    async with async_session_maker() as db:
        conv, s = await live.lock_session(db, sid)
        f = await followups.plan_after_sent(db, pilot.cfg, conv, s, await db.get(Run, rid))
        await db.commit()
        return cid, sid, rid, mid, f.id if f else None


async def due(fid):
    async with async_session_maker() as db:
        f = await db.get(Followup, fid)
        f.due_at = live.now()-timedelta(seconds=1)
        await db.commit()


async def test_unknown_opening_gets_two_hour_plan_once_without_heat(pilot):
    cid,sid,rid,mid,fid = await plan(pilot)
    assert fid
    async with async_session_maker() as db:
        f = await db.get(Followup,fid)
        m = await db.get(Message,mid)
        assert f.purpose == 'silent_welcome' and f.step == 1
        assert f.due_at == m.created_at+timedelta(hours=2)
        conv,s = await live.lock_session(db,sid)
        assert await followups.plan_after_sent(db,pilot.cfg,conv,s,await db.get(Run,rid)) is None
        assert len(list(await db.scalars(select(Followup).where(Followup.session_id==sid)))) == 1
    assert not pilot.sent


async def test_stock_carboncraft_prefill_is_unknown_opening(pilot):
    *_,fid = await plan(pilot,words='Hi! I have a question about a CarbonCraft metal card. [ad:web-creative]')
    assert fid


@pytest.mark.parametrize('words', ['What is the price?', 'Do these work in ATMs?', 'I will update you', 'not interested'])
async def test_specific_questions_or_deferred_openers_are_not_silent_hi(pilot,words):
    *_,fid = await plan(pilot,words=words)
    assert fid is None


async def test_human_owned_is_not_automatic_candidate(pilot):
    *_,fid = await plan(pilot,human=True)
    assert fid is None


async def test_any_time_due_dispatch_does_not_shift_to_morning(pilot,monkeypatch):
    cid,sid,rid,mid,fid = await plan(pilot)
    async with async_session_maker() as db:
        f = await db.get(Followup,fid)
        target = f.due_at.astimezone(followups.IST).replace(hour=2)
        # Keep source and expiry consistent while exercising the actual 02:00 IST decision.
        s = await db.get(Session,sid)
        s.last_inbound_at = target-timedelta(hours=3)
        f.expires_at, f.due_at = target+timedelta(hours=20), target
        await db.commit()
    monkeypatch.setattr(live,'now',lambda:target)
    async with async_session_maker() as db:
        await followups.enqueue_due(db,pilot.cfg)
        f = await db.get(Followup,fid,populate_existing=True)
        assert f.status == 'queued' and f.delivered_run_id


async def test_source_unconfirmed_waits_then_expires_without_inference(pilot,monkeypatch):
    cid,sid,rid,mid,fid = await plan(pilot,delivered=False)
    await due(fid)
    async with async_session_maker() as db:
        await followups.enqueue_due(db,pilot.cfg)
        f = await db.get(Followup,fid,populate_existing=True)
        assert f.status == 'scheduled' and f.delivered_run_id is None
        expiry=f.expires_at
    monkeypatch.setattr(live,'now',lambda:expiry)
    async with async_session_maker() as db:
        await followups.enqueue_due(db,pilot.cfg)
        f=await db.get(Followup,fid,populate_existing=True)
        assert f.status == 'expired' and f.terminal_reason == 'window_expired'


@pytest.mark.parametrize('change',['stop','new_inbound','human','task','source_failed','payment','defer'])
async def test_live_changes_suppress_due_work(pilot,monkeypatch,change):
    cid,sid,rid,mid,fid=await plan(pilot)
    await due(fid)
    if change=='new_inbound':
        await pilot.incoming(cid,'I want a black card')
    else:
        async with async_session_maker() as db:
            s=await db.get(Session,sid)
            if change=='stop':s.status='stopped'
            elif change=='human':s.owner='human'
            elif change=='task':db.add(Task(id=uuid4(),session_id=sid,run_id=rid,kind='other',title='A real question',summary='Team owes answer',status='open'))
            elif change=='source_failed':
                m=await db.get(Message,mid);m.delivered_at=None;m.failed_at=live.now()
            elif change=='defer':await followups.record_turn_completion(db,s,'customer_will_return')
            await db.commit()
        if change=='payment':
            from app.services import customer_pilot_payments
            async def payment(*args):return {'verified':True}
            monkeypatch.setattr(customer_pilot_payments,'payment_context',payment)
    async with async_session_maker() as db:
        await followups.enqueue_due(db,pilot.cfg)
        f=await db.get(Followup,fid,populate_existing=True)
        assert f.status in {'skipped','cancelled'} and not f.delivered_run_id
    assert not pilot.sent


async def test_crash_reconcile_plans_prospective_reply_without_duplication(pilot):
    cid,sid,rid,mid=await opening(pilot)
    async with async_session_maker() as db:
        await followups.reconcile(db,pilot.cfg)
        await followups.reconcile(db,pilot.cfg)
        fs=list(await db.scalars(select(Followup).where(Followup.source_run_id==rid)))
        assert len(fs)==1


async def test_before_cutover_reply_is_not_backfilled(pilot):
    cid,sid,rid,mid=await opening(pilot)
    pilot.cfg['followups_v2_since']=(live.now()+timedelta(seconds=1)).isoformat()
    async with async_session_maker() as db:
        await followups.reconcile(db,pilot.cfg)
        assert not await db.scalar(select(Followup.id).where(Followup.source_run_id==rid))


async def test_skip_is_terminal_without_pausing_or_charging_budget(pilot):
    cid,sid,rid,mid,fid=await plan(pilot)
    await due(fid)
    async with async_session_maker() as db:
        await followups.enqueue_due(db,pilot.cfg)
        f=await db.get(Followup,fid,populate_existing=True)
        run=await db.get(Run,f.delivered_run_id)
        assert await followups.finish_without_send(db,run,'no_useful_next_step')
        await db.commit()
        s=await db.get(Session,sid)
        assert f.status=='skipped' and run.status=='no_reply' and s.owner=='pilot' and s.status=='active'
        assert not await db.scalar(select(Task.id).where(Task.session_id==sid))


async def test_skip_cannot_relabel_an_attempted_send(pilot):
    cid,sid,rid,mid,fid=await plan(pilot)
    await due(fid)
    async with async_session_maker() as db:
        await followups.enqueue_due(db,pilot.cfg)
        f=await db.get(Followup,fid,populate_existing=True)
        run=await db.get(Run,f.delivered_run_id)
        db.add(Outbound(id=uuid4(),run_id=run.id,ordinal=0,status='attempting',payload={'type':'text'}))
        await followups.mark_attempt(db,run)
        assert not await followups.finish_without_send(db,run,'skip')
        assert f.attempted_at


async def test_recipient_cap_survives_multiple_conversations_and_concurrency(pilot):
    plans=[await plan(pilot) for _ in range(3)]
    async def reserve(item):
        cid,sid,rid,mid,fid=item
        async with async_session_maker() as db:
            conv,s=await live.lock_session(db,sid)
            f=await db.get(Followup,fid)
            granted=await followups.reserve_budget(db,conv,f)
            if granted:f.status='queued'
            await db.commit()
            return granted
    results=await asyncio.gather(*(reserve(x) for x in plans))
    assert sum(results)==2


async def test_legacy_sends_count_toward_recipient_cap(pilot):
    cid,sid,rid,mid,fid=await plan(pilot)
    async with async_session_maker() as db:
        for _ in range(2):
            m=Message(id=uuid4(),conversation_id=cid,sender_type=SenderType.AI,content='prior check-in',message_type=MessageType.TEXT)
            db.add(m);await db.flush()
            r=Run(id=uuid4(),session_id=sid,message_id=m.id,status='sent',revision=1)
            db.add(r);await db.flush()
            db.add(Followup(id=uuid4(),session_id=sid,source_run_id=r.id,status='sent',due_at=live.now(),reason='legacy'))
        await db.commit()
        f=await db.get(Followup,fid)
        assert not await followups.reserve_budget(db,await db.get(Conversation,cid),f)


async def grant(pilot):
    cid,sid,rid,mid=await opening(pilot,human=True)
    pilot.cfg['followups_v2_one_time']={'id':'audited-cohort','session_ids':[str(sid)],'approved_at':live.now().isoformat(),'enabled':True}
    async with async_session_maker() as db:
        f=await followups.enroll_one_time(db,pilot.cfg,sid,rid)
        await db.commit()
        return cid,sid,rid,mid,f.id


async def test_one_time_grant_allows_exact_human_session_without_resuming_it(pilot):
    cid,sid,rid,mid,fid=await grant(pilot)
    async with async_session_maker() as db:
        await followups.enqueue_due(db,pilot.cfg)
        f=await db.get(Followup,fid,populate_existing=True)
        run=await db.get(Run,f.delivered_run_id)
        s=await db.get(Session,sid);conv=await db.get(Conversation,cid)
        assert s.owner=='human' and s.status=='paused'
        assert await followups.authorization_for_run(db,pilot.cfg,conv,s,run)
        assert await followups.dispatch_allowed(db,pilot.cfg,conv,s,run)
        assert (await followups.enroll_one_time(db,pilot.cfg,sid,rid)).id==fid
        assert not pilot.sent


@pytest.mark.parametrize('change',['revoked','new_human','revision','owner','new_inbound','expired'])
async def test_one_time_exception_vetoes_new_activity_or_expiry(pilot,change):
    cid,sid,rid,mid,fid=await grant(pilot)
    async with async_session_maker() as db:
        await followups.enqueue_due(db,pilot.cfg)
        f=await db.get(Followup,fid,populate_existing=True)
        run=await db.get(Run,f.delivered_run_id)
        s=await db.get(Session,sid);conv=await db.get(Conversation,cid)
        if change=='revoked':pilot.cfg['followups_v2_one_time']['enabled']=False
        elif change=='new_human':conv.last_agent_reply_at=live.now()
        elif change=='revision':s.revision+=1
        elif change=='owner':s.owner='pilot'
        elif change=='new_inbound':s.last_inbound_at=live.now()
        else:f.expires_at=live.now()-timedelta(seconds=1)
        await db.flush()
        assert not await followups.authorization_for_run(db,pilot.cfg,conv,s,run)
        assert not await followups.dispatch_allowed(db,pilot.cfg,conv,s,run)


async def test_one_time_grant_rejects_unlisted_session(pilot):
    cid,sid,rid,mid=await opening(pilot,human=True)
    pilot.cfg['followups_v2_one_time']={'id':'audited-cohort','session_ids':[],'approved_at':live.now().isoformat(),'enabled':True}
    async with async_session_maker() as db:
        with pytest.raises(ValueError,match='one_time_grant_required'):
            await followups.enroll_one_time(db,pilot.cfg,sid,rid)


async def test_context_contains_only_bounded_chat_data(pilot):
    cid,sid,rid,mid,fid=await plan(pilot)
    await due(fid)
    async with async_session_maker() as db:
        await followups.enqueue_due(db,pilot.cfg)
        f=await db.get(Followup,fid,populate_existing=True)
        context=await followups.composition_context(db,await db.get(Run,f.delivered_run_id))
        assert context['purpose']=='silent_welcome' and len(context['messages'])<=12
        assert 'authorization' not in context and 'recipient_key' not in context


def checkin(decision='send', reason='useful_next_step'):
    return {'decision':decision, 'reply':'Would you like help with designs or the transfer process?' if decision=='send' else '',
        'reason':reason, 'defer_minutes':60 if decision=='defer' else None}


async def test_real_claim_and_completion_use_small_contract(pilot):
    cid,sid,rid,mid,fid=await plan(pilot)
    await due(fid)
    job=await pilot.claim()
    assert job and 'decision' in job['schema']['properties'] and 'quote' not in job['schema']['properties']
    assert 'Do not reintroduce yourself' in job['developer_instructions']
    result=await pilot.complete(job,checkin())
    assert result['status']=='sent' and len(pilot.sent)==1
    async with async_session_maker() as db:
        await followups.reconcile(db,pilot.cfg)
        f=await db.get(Followup,fid,populate_existing=True)
        assert f.status=='sent' and f.accepted_at and f.attempted_at and not f.delivered_at
        assert len(list(await db.scalars(select(Followup).where(Followup.session_id==sid))))==1


@pytest.mark.parametrize('decision,reason',[('skip','no_useful_next_step'),('defer','customer_will_return')])
async def test_actual_model_skip_or_defer_ends_optional_work(pilot,decision,reason):
    cid,sid,rid,mid,fid=await plan(pilot)
    await due(fid)
    result=await pilot.complete(await pilot.claim(),checkin(decision,reason))
    assert result['status']=='no_reply' and not pilot.sent
    async with async_session_maker() as db:
        s=await db.get(Session,sid);f=await db.get(Followup,fid)
        assert s.owner=='pilot' and s.status=='active'
        assert f.status in {'skipped','deferred'}
        if decision=='defer':assert s.outreach_state['reason']=='customer_will_return'


async def test_actual_one_time_human_owned_send_preserves_control(pilot):
    cid,sid,rid,mid,fid=await grant(pilot)
    job=await pilot.claim()
    assert job
    assert (await pilot.complete(job,checkin()))['status']=='sent'
    assert len(pilot.sent)==1
    async with async_session_maker() as db:
        s=await db.get(Session,sid)
        assert s.owner=='human' and s.status=='paused'
    assert await pilot.claim() is None


async def test_second_step_requires_enable_delivery_and_same_episode(pilot):
    cid,sid,rid,mid,fid=await plan(pilot)
    await due(fid)
    await pilot.complete(await pilot.claim(),checkin())
    pilot.cfg['followups_v2_second_step']=True
    async with async_session_maker() as db:
        await followups.reconcile(db,pilot.cfg)
        assert len(list(await db.scalars(select(Followup).where(Followup.session_id==sid))))==1
        f=await db.get(Followup,fid)
        outbound=await db.scalar(select(Outbound).where(Outbound.run_id==f.delivered_run_id))
        sent=await db.scalar(select(Message).where(Message.whatsapp_message_id==outbound.provider_id))
        sent.delivered_at=live.now();await db.commit()
        await followups.reconcile(db,pilot.cfg)
        rows=list(await db.scalars(select(Followup).where(Followup.session_id==sid).order_by(Followup.step)))
        assert len(rows)==2 and rows[0].episode_id==rows[1].episode_id
        assert rows[1].source_run_id==rows[0].delivered_run_id and rows[1].step==2
        await followups.reconcile(db,pilot.cfg)
        assert len(list(await db.scalars(select(Followup).where(Followup.session_id==sid))))==2


async def test_only_new_explicit_buying_clears_discretionary_deferral(pilot):
    cid,sid,rid,mid,fid=await plan(pilot)
    async with async_session_maker() as db:
        s=await db.get(Session,sid)
        await followups.record_turn_completion(db,s,'declined')
        await followups.record_sales_intent(db,s,{'heat':'hot','intent':'buying'})
        assert s.outreach_state['reason']=='declined'
        s.last_inbound_at+=timedelta(seconds=1)
        await followups.record_sales_intent(db,s,{'heat':'warm','intent':'browsing'})
        assert s.outreach_state['reason']=='declined'
        await followups.record_sales_intent(db,s,{'heat':'hot','intent':'buying'})
        assert s.outreach_state['reason']=='fresh_buying_intent'


async def test_prequeued_legacy_job_cannot_bypass_v2_or_survive_retirement(pilot):
    cid,sid,rid,mid,fid=await plan(pilot)
    async with async_session_maker() as db:
        f=await db.get(Followup,fid)
        f.policy_version,f.status=None,'queued'
        run=Run(id=uuid4(),session_id=sid,message_id=mid,revision=1,status='queued',
            proposal={'_followup_id':str(fid)})
        db.add(run);await db.flush()
        f.delivered_run_id=run.id
        out=Outbound(id=uuid4(),run_id=run.id,ordinal=0,status='pending',payload={'type':'text'})
        db.add(out);await db.commit()
        assert not await followups.dispatch_allowed(db,pilot.cfg,await db.get(Conversation,cid),await db.get(Session,sid),run)
        await followups.enqueue_due(db,pilot.cfg)
        await db.refresh(f);await db.refresh(run);await db.refresh(out)
        assert f.status=='cancelled' and f.terminal_reason=='policy_replaced'
        assert run.status=='cancelled' and out.status=='cancelled'
        assert not pilot.sent


async def test_legacy_retirement_keeps_uncertain_attempt_spent(pilot):
    cid,sid,rid,mid,fid=await plan(pilot)
    async with async_session_maker() as db:
        f=await db.get(Followup,fid)
        f.policy_version,f.status=None,'queued'
        run=Run(id=uuid4(),session_id=sid,message_id=mid,revision=1,status='sending',proposal={'_followup_id':str(fid)})
        db.add(run);await db.flush()
        f.delivered_run_id=run.id
        out=Outbound(id=uuid4(),run_id=run.id,ordinal=0,status='attempting',payload={'type':'text'})
        db.add(out);await db.commit()
        await followups.enqueue_due(db,pilot.cfg)
        await db.refresh(f);await db.refresh(run);await db.refresh(out)
        assert f.status=='unknown' and f.attempted_at
        assert run.status=='sending' and out.status=='attempting'
        assert not pilot.sent


async def test_v2_budget_uses_persisted_recipient_key_after_customer_identity_change(pilot):
    plans=[await plan(pilot) for _ in range(3)]
    async with async_session_maker() as db:
        for cid,sid,rid,mid,fid in plans[:2]:
            f=await db.get(Followup,fid)
            f.status='cancelled'
            f.reserved_at=live.now()-timedelta(days=8)
            f.attempted_at=live.now()-timedelta(days=1)
            conv=await db.get(Conversation,cid)
            old=Customer(id=uuid4(),phone='+918'+str(uuid4().int)[:9],name='Synthetic')
            db.add(old);await db.flush()
            conv.customer_id=old.id
        await db.commit()
        cid,sid,rid,mid,fid=plans[-1]
        assert not await followups.reserve_budget(db,await db.get(Conversation,cid),await db.get(Followup,fid))


async def test_conversation_change_preserves_uncertain_delivery_record(pilot):
    cid,sid,rid,mid,fid=await plan(pilot)
    await due(fid)
    async with async_session_maker() as db:
        await followups.enqueue_due(db,pilot.cfg)
        f=await db.get(Followup,fid,populate_existing=True)
        run=await db.get(Run,f.delivered_run_id)
        run.status='sending'
        db.add(Outbound(id=uuid4(),run_id=run.id,ordinal=0,status='attempting',payload={'type':'text'}))
        await db.flush()
        await followups.cancel(db,await db.get(Session,sid),'new_customer_message')
        assert f.status=='unknown' and f.attempted_at
        assert run.status=='sending'


async def test_compact_prompt_preserves_bounded_active_staff_guidance(pilot,monkeypatch):
    from app.services import customer_pilot_collaboration as staff
    cid,sid,rid,mid,fid=await plan(pilot)
    await due(fid)
    async def notes(db,session):
        return [{'guidance':f'{index}: '+('Use concise Hindi. '*100)} for index in range(8)]
    monkeypatch.setattr(staff,'guidance',notes)
    async with async_session_maker() as db:
        await followups.enqueue_due(db,pilot.cfg)
        f=await db.get(Followup,fid,populate_existing=True)
        context=await followups.composition_context(db,await db.get(Run,f.delivered_run_id))
        assert len(context['active_chat_guidance'])==4
        assert context['active_chat_guidance'][0].startswith('4:')
        assert all(len(note)<=600 for note in context['active_chat_guidance'])


async def legacy_plan(pilot, *, status='scheduled', reason=None, delivered=True):
    cid,sid,rid,mid=await opening(pilot,delivered=delivered,lead={'heat':'warm','intent':'browsing'})
    async with async_session_maker() as db:
        f=Followup(id=uuid4(),session_id=sid,source_run_id=rid,status=status,
            due_at=live.now()+timedelta(hours=6),reason='Help with their design choice.',terminal_reason=reason)
        db.add(f);await db.commit()
        return cid,sid,rid,mid,f.id


@pytest.mark.parametrize('retired',[False,True])
async def test_adopt_preserves_legacy_plan_id_due_and_original_window(pilot,retired):
    cid,sid,rid,mid,fid=await legacy_plan(pilot,status='cancelled' if retired else 'scheduled',
        reason='policy_replaced' if retired else None)
    async with async_session_maker() as db:
        conv,s=await live.lock_session(db,sid)
        f=await db.get(Followup,fid)
        original_due=f.due_at
        adopted=await followups.adopt_legacy_plan(db,pilot.cfg,conv,s,f)
        assert adopted is f and f.id==fid and f.due_at==original_due
        assert f.policy_version=='v2' and f.purpose=='consideration' and f.status=='scheduled'
        assert f.expires_at==s.last_inbound_at+timedelta(hours=23)
        assert f.authorization is None and f.terminal_reason is None
        await db.flush()
        assert await followups.adopt_legacy_plan(db,pilot.cfg,conv,s,f) is None
        assert len(list(await db.scalars(select(Followup).where(Followup.session_id==sid))))==1
        await db.commit()
    assert not pilot.sent


async def test_scheduler_adopts_future_legacy_plan_without_sending_early(pilot):
    cid,sid,rid,mid,fid=await legacy_plan(pilot)
    async with async_session_maker() as db:
        f=await db.get(Followup,fid);original_due=f.due_at
        await followups.enqueue_due(db,pilot.cfg)
        await db.refresh(f)
        assert f.policy_version=='v2' and f.status=='scheduled' and f.due_at==original_due
        assert f.delivered_run_id is None
    assert await pilot.claim() is None and not pilot.sent


@pytest.mark.parametrize('change',['stale_revision','human_takeover','new_inbound','staff_cancelled','stopped',
    'queued','attempted','source_failed','source_missing','cold','support','active_v2_plan'])
async def test_legacy_adoption_vetoes_changed_or_unauthorized_plan(pilot,change):
    cid,sid,rid,mid,fid=await legacy_plan(pilot,status='cancelled',reason='policy_replaced')
    async with async_session_maker() as db:
        conv,s=await live.lock_session(db,sid)
        f=await db.get(Followup,fid);source=await db.get(Run,rid)
        if change=='stale_revision':s.revision+=1
        elif change=='human_takeover':s.owner,s.status='human','paused'
        elif change=='new_inbound':s.last_inbound_at=live.now()+timedelta(seconds=1)
        elif change=='staff_cancelled':f.terminal_reason='staff_cancelled'
        elif change=='stopped':s.status='stopped'
        elif change=='queued':f.status='queued'
        elif change=='attempted':f.attempted_at=live.now()
        elif change=='source_failed':source.error='failed delivery'
        elif change=='source_missing':source.status='failed'
        elif change=='cold':s.lead={'heat':'cold','intent':'browsing'}
        elif change=='support':s.lead={'heat':'warm','intent':'support'}
        elif change=='active_v2_plan':
            other=Run(id=uuid4(),session_id=sid,message_id=mid,status='cancelled',revision=s.revision)
            db.add(other);await db.flush()
            db.add(Followup(id=uuid4(),session_id=sid,source_run_id=other.id,policy_version='v2',
                status='scheduled',due_at=live.now()+timedelta(hours=2),reason='Newer plan'))
        await db.flush()
        assert await followups.adopt_legacy_plan(db,pilot.cfg,conv,s,f) is None
        assert f.policy_version is None and f.authorization is None
        if change in {'cold','support'}:assert f.terminal_reason=='plan_changed'
        assert not pilot.sent


async def test_adopted_plan_still_requires_delivery_and_never_extends_window(pilot):
    cid,sid,rid,mid,fid=await legacy_plan(pilot,delivered=False)
    async with async_session_maker() as db:
        conv,s=await live.lock_session(db,sid);f=await db.get(Followup,fid)
        assert await followups.adopt_legacy_plan(db,pilot.cfg,conv,s,f)
        expiry=f.expires_at
        f.due_at=live.now()-timedelta(seconds=1);await db.commit()
        await followups.enqueue_due(db,pilot.cfg);await db.refresh(f)
        assert f.status=='scheduled' and f.delivered_run_id is None and f.expires_at==expiry
        assert not pilot.sent


async def test_legacy_due_outside_original_window_becomes_expired(pilot):
    cid,sid,rid,mid,fid=await legacy_plan(pilot)
    async with async_session_maker() as db:
        conv,s=await live.lock_session(db,sid);f=await db.get(Followup,fid)
        f.due_at=s.last_inbound_at+timedelta(hours=23)
        assert await followups.adopt_legacy_plan(db,pilot.cfg,conv,s,f)
        assert f.status=='expired' and f.terminal_reason=='window_expired'


async def test_adopted_plan_obeys_recipient_cap_in_real_claim_gateway(pilot):
    cid,sid,rid,mid,fid=await legacy_plan(pilot)
    for _ in range(2):
        c2,s2,r2,m2,f2=await plan(pilot)
        async with async_session_maker() as db:
            past=await db.get(Followup,f2)
            past.status='sent';past.reserved_at=live.now();past.attempted_at=live.now()
            await db.commit()
    await due(fid)
    assert await pilot.claim() is None
    async with async_session_maker() as db:
        f=await db.get(Followup,fid)
        assert f.policy_version=='v2' and f.status=='skipped' and f.terminal_reason=='recipient_cap'
        assert f.delivered_run_id is None
    assert not pilot.sent
