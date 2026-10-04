"""Actual claim, completion and delivery with synthetic recipients and transport."""
from datetime import timedelta
from uuid import UUID, uuid4
from types import SimpleNamespace
import pytest
from sqlalchemy import select
from test_customer_pilot_postgres import pilot, _ISOLATED
from test_customer_pilot_followups_v2_postgres import plan, due
from test_customer_pilot_followup_gateway_postgres import checkin
from app.core.database import async_session_maker
from app.models import Conversation, Message, SenderType, MessageType
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotOutbound as Outbound, PilotFollowup as Followup
from app.services import customer_pilot as live, customer_pilot_followups as followups
from app.services.customer_pilot_asset_context import history
from app.services.customer_pilot_catalogue_document import metadata

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable database required')]


async def test_followup_schema_is_strict_provider_compatible_and_legacy_text_still_valid():
    from app.services.customer_pilot_followup_prompt import FollowupProposal
    schema = FollowupProposal.model_json_schema()
    assert set(schema['required']) == set(schema['properties'])
    assert schema['additionalProperties'] is False
    assert all('default' not in value for value in schema['properties'].values())
    old = FollowupProposal.model_validate({'decision': 'send', 'reply': 'How can I help?',
        'reason': 'useful_next_step', 'defer_minutes': None})
    assert old.resource_id is None and old.design_ids == []


def enable(pilot, monkeypatch):
    pilot.cfg.update(followups_v2_assets=True, followups_v2_accelerated=True)
    # Mock only media upload; the real dispatch state machine persists messages.
    from app.services import customer_pilot_media as media
    async def materialize(p, client):
        kind = p.get('type')
        if kind in {'document', 'video', 'image'}:
            return {**p, '_media_log': p[kind].get('link'), kind: {
                'id': 'synthetic-upload', **{k:v for k,v in p[kind].items() if k != 'link'}}}
        return p
    monkeypatch.setattr(media, 'materialize', materialize)


async def add_manual(cid, *, failed=False, customer=False, ref=None):
    async with async_session_maker() as db:
        m = Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.CUSTOMER if customer else SenderType.AGENT,
            message_type=MessageType.DOCUMENT, content='Design catalogue', media_url=ref or metadata()['url'],
            whatsapp_message_id='synthetic.manual.' + uuid4().hex,
            failed_at=live.now() if failed else None, delivered_at=None if failed else live.now())
        db.add(m); await db.commit(); return m.id


async def test_silent_followup_sends_pdf_and_caption_as_one_message(pilot, monkeypatch):
    enable(pilot, monkeypatch)
    cid,sid,_,_,fid = await plan(pilot); await due(fid)
    job = await pilot.claim()
    assert 'design_catalogue' in job['prompt']
    assert (await pilot.complete(job, checkin(resource_id='design_catalogue', reply='Here are our designs. Would you prefer a premade design or something unique?')))['status'] == 'sent'
    assert len(pilot.sent) == 1 and pilot.sent[0]['type'] == 'document'
    assert 'something unique?' in pilot.sent[0]['document']['caption']
    async with async_session_maker() as db:
        f = await db.get(Followup, fid)
        assert f.attempted_at
        conv = await db.get(Conversation,cid)
        h = await history(db,conv)
        assert h['design_catalogue']['status'] == 'sent'
        s = await db.get(Session,sid)
        assert s.owner == 'pilot' and s.status == 'active'


@pytest.mark.parametrize('kind', ['same_chat','other_chat','private_equivalent'])
async def test_manual_catalogue_prevents_duplicate(pilot, monkeypatch, kind):
    enable(pilot,monkeypatch)
    cid,sid,_,_,fid=await plan(pilot)
    target = await pilot.conversation() if kind=='other_chat' else cid
    await add_manual(target, ref=('local:' + metadata()['filename']) if kind=='private_equivalent' else None)
    await due(fid); job=await pilot.claim()
    assert (await pilot.complete(job,checkin(resource_id='design_catalogue')))['status']=='retry_queued'
    assert not pilot.sent


@pytest.mark.parametrize('variant', ['failed','customer','old_edition'])
async def test_failed_inbound_and_old_catalogues_do_not_suppress_new_catalogue(pilot,monkeypatch,variant):
    enable(pilot,monkeypatch)
    cid,_,_,_,fid=await plan(pilot)
    await add_manual(cid,failed=variant=='failed',customer=variant=='customer',
        ref='https://api-dashboard.carboncraft.in/uploads/old-catalogue.pdf' if variant=='old_edition' else None)
    await due(fid)
    assert (await pilot.complete(await pilot.claim(),checkin(resource_id='design_catalogue')))['status']=='sent'


@pytest.mark.parametrize('change', ['customer_reply','human_takeover','flag_off','manual_catalogue'])
async def test_state_change_after_claim_cannot_send_stale_media(pilot,monkeypatch,change):
    enable(pilot,monkeypatch)
    cid,_,_,_,fid=await plan(pilot);await due(fid); job=await pilot.claim()
    if change=='customer_reply': await pilot.incoming(cid,'I selected the gold design')
    elif change=='human_takeover':
        async with async_session_maker() as db:
            await live.human_takeover(db,cid); await db.commit()
    elif change=='flag_off': pilot.cfg['followups_v2_assets']=False
    else: await add_manual(cid)
    try: result=await pilot.complete(job,checkin(resource_id='design_catalogue'))
    except Exception as e:
        from fastapi import HTTPException
        assert isinstance(e,HTTPException) and e.status_code==409
    else: assert result['status'] in {'cancelled','retry_queued'}
    assert not pilot.sent


async def test_media_upload_failure_sends_no_dangling_caption_and_keeps_mira_active(pilot,monkeypatch):
    enable(pilot,monkeypatch)
    from app.services import customer_pilot_media as media
    async def fail(*args): raise ValueError('synthetic upload failure')
    monkeypatch.setattr(media,'materialize',fail)
    _,sid,_,_,fid=await plan(pilot);await due(fid)
    assert (await pilot.complete(await pilot.claim(),checkin(resource_id='design_catalogue')))['status']=='failed'
    assert not pilot.sent
    async with async_session_maker() as db:
        s=await db.get(Session,sid)
        assert s.owner=='pilot' and s.status=='active'
        await followups.reconcile(db,pilot.cfg)
        f=await db.get(Followup,fid)
        assert f.status=='failed' and not f.delivered_at


async def test_unknown_send_does_not_retry_or_assume_delivery(pilot,monkeypatch):
    enable(pilot,monkeypatch);pilot.fail=True
    _,sid,_,_,fid=await plan(pilot);await due(fid)
    assert (await pilot.complete(await pilot.claim(),checkin(resource_id='design_catalogue')))['status']=='unknown'
    assert len(pilot.sent)==1
    async with async_session_maker() as db:
        await followups.reconcile(db,pilot.cfg)
        assert (await db.get(Followup,fid)).delivered_at is None
    assert await pilot.claim() is None
    assert len(pilot.sent)==1


async def test_relevant_shortlist_is_actual_media_and_waits_for_all_delivery(pilot,monkeypatch):
    enable(pilot,monkeypatch)
    cid,sid,_,_,fid=await plan(pilot,lead={'heat':'warm','intent':'browsing'})
    async with async_session_maker() as db:
        m=await db.scalar(select(Message).where(Message.conversation_id==cid,Message.sender_type==SenderType.CUSTOMER))
        m.content='Please show black gold designs';await db.commit()
    await due(fid)
    assert (await pilot.complete(await pilot.claim(),checkin(design_ids=['approved-one'])))['status']=='sent'
    assert [p['type'] for p in pilot.sent]==['image','text']
    async with async_session_maker() as db:
        f=await db.get(Followup,fid)
        outputs=list(await db.scalars(select(Outbound).where(Outbound.run_id==f.delivered_run_id).order_by(Outbound.ordinal)))
        messages=[await db.scalar(select(Message).where(Message.whatsapp_message_id==o.provider_id)) for o in outputs]
        messages[-1].delivered_at=live.now();await db.commit()
        await followups._sync_delivery(db,f)
        assert f.delivered_at is None
        await followups._plan_second(db,pilot.cfg,await db.get(Conversation,cid),await db.get(Session,sid),await db.get(Run,f.delivered_run_id))
        assert len(list(await db.scalars(select(Followup).where(Followup.session_id==sid))))==1
        messages[0].delivered_at=live.now();await db.commit()
        await followups._sync_delivery(db,f)
        assert f.delivered_at==max(m.delivered_at for m in messages)


async def test_failed_asset_context_and_quoted_target_are_visible(pilot,monkeypatch):
    enable(pilot,monkeypatch)
    cid,_,_,_,fid=await plan(pilot)
    mid=await add_manual(cid,failed=True)
    async with async_session_maker() as db:
        m=await db.scalar(select(Message).where(Message.conversation_id==cid,Message.sender_type==SenderType.CUSTOMER))
        m.reply_to_message_id=mid;await db.commit()
    await due(fid);job=await pilot.claim()
    assert '"delivery_status":"failed"' in job['prompt'] and '"reply_to"' in job['prompt']


async def test_followup_cannot_choose_unknown_design_or_arbitrary_resource(pilot,monkeypatch):
    enable(pilot,monkeypatch)
    _,_,_,_,fid=await plan(pilot);await due(fid)
    assert (await pilot.complete(await pilot.claim(),checkin(design_ids=['not-approved'])))['status']=='retry_queued'
    assert not pilot.sent


async def test_process_followup_can_send_the_actual_transfer_video(pilot,monkeypatch):
    enable(pilot,monkeypatch)
    _,_,_,_,fid=await plan(pilot);await due(fid)
    assert (await pilot.complete(await pilot.claim(),checkin(resource_id='self_transfer',reply='Here is the self-transfer demonstration. Would this process suit you?')))['status']=='sent'
    assert len(pilot.sent)==1 and pilot.sent[0]['type']=='video'


async def test_catalogue_only_delivery_can_schedule_and_run_next_step(pilot,monkeypatch):
    enable(pilot,monkeypatch)
    _,sid,_,_,fid=await plan(pilot);await due(fid)
    assert (await pilot.complete(await pilot.claim(),checkin(resource_id='design_catalogue')))['status']=='sent'
    async with async_session_maker() as db:
        first=await db.get(Followup,fid)
        message=await db.scalar(select(Message).join(Outbound,Outbound.provider_id==Message.whatsapp_message_id).where(Outbound.run_id==first.delivered_run_id))
        message.delivered_at=live.now();await db.commit()
        await followups.reconcile(db,pilot.cfg)
        second=await db.scalar(select(Followup).where(Followup.session_id==sid,Followup.step==2))
        assert second
        next_time=second.due_at+timedelta(seconds=1)
    monkeypatch.setattr(live,'now',lambda:next_time)
    job=await pilot.claim()
    assert job
    assert (await pilot.complete(job,checkin(reply='Do you have a theme in mind for your card?')))['status']=='sent'
    assert len(pilot.sent)==2


@pytest.mark.parametrize('status', ['sending','unknown','ready'])
async def test_private_unsure_send_suppresses_catalogue_but_draft_does_not(pilot,monkeypatch,status):
    enable(pilot,monkeypatch)
    cid,sid,_,_,fid=await plan(pilot)
    from app.models import Agent,AgentRole
    from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
    async with async_session_maker() as db:
        actor=Agent(id=uuid4(),email=uuid4().hex+'@invalid.test',password_hash='unused',name='Synthetic',role=AgentRole.ADMIN,is_active=True)
        db.add(actor);await db.flush()
        db.add(Entry(id=uuid4(),session_id=sid,actor_id=actor.id,request_key=uuid4().hex,kind='draft',status=status,content='Send catalogue',result={'resource_id':'design_catalogue'}))
        await db.commit()
        h=await history(db,await db.get(Conversation,cid))
        assert ('design_catalogue' in h)==(status!='ready')


async def test_assets_never_enabled_for_payment_help(pilot,monkeypatch):
    enable(pilot,monkeypatch)
    from app.services.customer_pilot_asset_context import followup_assets
    cid,sid,_,_,fid=await plan(pilot)
    async with async_session_maker() as db:
        assert (await followup_assets(db,await db.get(Conversation,cid),None,[], 'payment_help',pilot.cfg))['resources']==[]
