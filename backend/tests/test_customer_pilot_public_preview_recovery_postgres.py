"""Reference transport and durable recovery of the customer's actual preview."""
import base64
from datetime import timedelta
from io import BytesIO
from uuid import UUID,uuid4
import pytest
from PIL import Image
from sqlalchemy import select
from fastapi import HTTPException
from tests.test_customer_pilot_postgres import pilot, proposal, _ISOLATED
from tests.test_customer_pilot_designs_postgres import queued, png, REQUEST
from app.core.database import async_session_maker
from app.models import Message,MessageType,SenderType
from app.models.customer_pilot import PilotDesignJob as Job,PilotRun as Run,PilotSession as Session,PilotTask as Task
from app.services import customer_pilot as live,customer_pilot_designs as designs,customer_pilot_media as media

pytestmark=[pytest.mark.asyncio,pytest.mark.skipif(not _ISOLATED,reason='Disposable database required')]

async def image_message(cid,tmp_path,monkeypatch,color='red',sender=SenderType.CUSTOMER):
    from app.services import customer_pilot_context as visual
    monkeypatch.setattr(visual,'UPLOADS',tmp_path)
    p=tmp_path/(uuid4().hex+'.png');Image.new('RGB',(640,800),color).save(p)
    async with async_session_maker() as db:
        m=Message(id=uuid4(),conversation_id=cid,sender_type=sender,message_type=MessageType.IMAGE,
            content='[Image]',media_url='local:'+p.name,whatsapp_message_id='synthetic.'+uuid4().hex)
        db.add(m);await db.commit();return m.id

async def test_reference_contract_is_strict_but_old_briefs_still_parse():
    from app.services.customer_pilot_policy import PilotProposal,DesignRequest
    schema=PilotProposal.model_json_schema()['$defs']['DesignRequest']
    assert set(schema['required'])==set(schema['properties'])
    assert DesignRequest.model_validate(REQUEST).reference_message_ids==[]

async def test_multiconcept_brief_can_retain_complete_requirements():
    from app.services.customer_pilot_policy import DesignRequest
    brief = ('Option A: preserve the hammer/saw logo and its corrected text. '
        'Option B: preserve the ivory UV printed logo separately. ' * 10) + 'Both options need their own approved back.'
    parsed = DesignRequest.model_validate({**REQUEST, 'brief': brief})
    assert parsed.brief == brief and len(brief) > 900

async def test_actual_selected_photo_and_same_chat_style_reach_worker(pilot,tmp_path,monkeypatch):
    pilot.cfg['design_generation_enabled']=True
    cid=await pilot.conversation()
    old=await image_message(cid,tmp_path,monkeypatch,'blue')
    new=await image_message(cid,tmp_path,monkeypatch,'red')
    style=await image_message(cid,tmp_path,monkeypatch,'green',SenderType.AGENT)
    await pilot.incoming(cid,'Use the second photo and that earlier style')
    source=await pilot.claim()
    result=await pilot.complete(source,proposal(design_request={**REQUEST,'reference_message_ids':[str(new),str(style)],'mockup_layout':'front_only'}))
    assert result['status']=='sent'
    async with async_session_maker() as db:
        job=await designs.claim(db)
        assert [r['source_id'] for r in job['references']]==[str(new),str(style)]
        assert str(old) not in str(job['references'])
        assert job['mockup_layout']=='front_only'
        assert Image.open(BytesIO(base64.b64decode(job['references'][0]['base64']))).getpixel((0,0))==(255,0,0)
        saved=await db.get(Run,UUID(source['id']))
        assert saved.proposal['_design_execution']['references'][0]['sha256']==job['references'][0]['sha256']

@pytest.mark.parametrize('foreign',['other_chat','not_image','missing'])
async def test_invalid_source_cannot_acknowledge_preparing(pilot,tmp_path,monkeypatch,foreign):
    pilot.cfg['design_generation_enabled']=True
    cid=await pilot.conversation();other=await pilot.conversation()
    if foreign=='other_chat':mid=await image_message(other,tmp_path,monkeypatch)
    elif foreign=='not_image':_,mid=await pilot.incoming(cid,'some text')
    else:mid=uuid4()
    await pilot.incoming(cid,'Make a photo preview')
    run=await pilot.claim()
    result=await pilot.complete(run,proposal(design_request={**REQUEST,'reference_message_ids':[str(mid)]}))
    assert result['status']=='retry_queued'
    assert not pilot.sent
    async with async_session_maker() as db:
        assert await db.scalar(select(Job).where(Job.run_id==UUID(run['id']))) is None

async def test_old_exact_uuid_brief_binds_source(pilot,tmp_path,monkeypatch):
    pilot.cfg['design_generation_enabled']=True
    cid=await pilot.conversation();mid=await image_message(cid,tmp_path,monkeypatch)
    await pilot.incoming(cid,'Use this photo')
    await pilot.complete(await pilot.claim(),proposal(design_request={**REQUEST,'brief':'Use image_1, message '+str(mid)+' as the portrait source.'}))
    async with async_session_maker() as db:
        job=await designs.claim(db);assert job['references'][0]['source_id']==str(mid)

async def test_acknowledgement_does_not_force_another_preparing_reply(pilot):
    cid,job=await queued(pilot)
    await pilot.incoming(cid,'Ok')
    r=await pilot.claim()
    assert (await pilot.complete(r,proposal(reply='')))['status']=='no_reply'
    assert len(pilot.sent)==1
    async with async_session_maker() as db:assert (await db.get(Job,UUID(job['id']))).status=='running'

async def test_visual_reject_retries_once_with_feedback_and_late_callback_cannot_win(pilot,monkeypatch,tmp_path):
    monkeypatch.setattr(designs,'UPLOADS',tmp_path);monkeypatch.setattr(media,'UPLOADS',tmp_path)
    cid,first=await queued(pilot)
    review={'severity':'reject','issues':['Requested Sultan lettering is missing.']}
    async with async_session_maker() as db:
        assert (await designs.complete(db,UUID(first['id']),first['lease_token'],png(),visual_review=review))['status']=='retry_queued'
        assert await designs.claim(db) is None
    clock=live.now()+timedelta(seconds=20);monkeypatch.setattr(live,'now',lambda:clock)
    async with async_session_maker() as db:
        retry=await designs.claim(db)
        assert retry['id']==first['id'] and retry['lease_token']!=first['lease_token']
        assert retry['repair_feedback']==review['issues']
        session = await db.get(Session,
            (await db.get(Job, UUID(first['id']))).session_id)
        visible = await designs.context(db, session, pilot.cfg)
        assert visible[0]['correction_issues'] == review['issues']
        assert visible[0]['attempts'] == 2
        with pytest.raises(HTTPException):await designs.complete(db,UUID(first['id']),first['lease_token'],png())
        await designs.complete(db,UUID(retry['id']),retry['lease_token'],png(),visual_review={'severity':'none','issues':[]})
        recovered = await db.get(Job, UUID(first['id']), populate_existing=True)
        assert recovered.error is None
        assert (await designs.context(db, session, pilot.cfg))[0]['correction_issues'] == []
        source = await db.get(Run, recovered.run_id)
        assert designs.execution(source)['failures'][-1]['review'] == review
        await designs.claim(db);await designs.claim(db)
        assert (await db.get(Job,UUID(first['id']),populate_existing=True)).status=='sent'
    assert len([x for x in pilot.sent if x['type']=='image'])==1

async def test_exhaustion_sends_one_truthful_notice_and_does_not_pause_mira(pilot,monkeypatch):
    cid,first=await queued(pilot)
    async with async_session_maker() as db:await designs.fail(db,UUID(first['id']),first['lease_token'],'design_timeout')
    clock=live.now()+timedelta(seconds=20);monkeypatch.setattr(live,'now',lambda:clock)
    async with async_session_maker() as db:
        retry=await designs.claim(db)
        assert (await designs.fail(db,UUID(retry['id']),retry['lease_token'],'design_timeout'))['status']=='failed'
        await designs.claim(db);await designs.claim(db);await designs.claim(db)
        saved=await db.get(Job,UUID(first['id']),populate_existing=True)
        session=await db.get(Session,saved.session_id)
        assert saved.status=='failed' and session.owner=='pilot' and session.status=='active'
        assert (await db.scalar(select(Task).where(Task.run_id==saved.run_id))).status=='open'
    assert len(pilot.sent)==2 and 'needs a correction' in pilot.sent[-1]['text']['body']
    assert not pilot.uploads

async def test_same_brief_new_selected_photo_replaces_old_job(pilot,tmp_path,monkeypatch):
    pilot.cfg['design_generation_enabled']=True
    cid=await pilot.conversation();ids=[await image_message(cid,tmp_path,monkeypatch,c) for c in ['red','blue']]
    jobs=[]
    for mid in ids:
        await pilot.incoming(cid,'Use this photo instead')
        await pilot.complete(await pilot.claim(),proposal(design_request={**REQUEST,'reference_message_ids':[str(mid)]}))
        async with async_session_maker() as db:jobs.append(await designs.claim(db))
    assert jobs[0]['id']!=jobs[1]['id']
    async with async_session_maker() as db:
        with pytest.raises(HTTPException):await designs.complete(db,UUID(jobs[0]['id']),jobs[0]['lease_token'],png())

async def test_uncertain_delivery_never_regenerates_or_resends(pilot,monkeypatch,tmp_path):
    monkeypatch.setattr(designs,'UPLOADS',tmp_path);monkeypatch.setattr(media,'UPLOADS',tmp_path)
    _,job=await queued(pilot);pilot.fail=True
    async with async_session_maker() as db:
        await designs.complete(db,UUID(job['id']),job['lease_token'],png())
        await designs.claim(db);await designs.claim(db);assert await designs.claim(db) is None
        assert (await db.get(Job,UUID(job['id']),populate_existing=True)).status=='unknown'
    assert len([x for x in pilot.sent if x['type']=='image'])==1

async def test_reference_fetch_failure_finishes_as_actionable_failure_not_polling_loop(pilot,tmp_path,monkeypatch):
    import httpx
    from app.services import customer_pilot_design_context as refs
    pilot.cfg['design_generation_enabled']=True
    cid=await pilot.conversation();mid=await image_message(cid,tmp_path,monkeypatch)
    await pilot.incoming(cid,'Use this photo')
    source=await pilot.claim()
    await pilot.complete(source,proposal(design_request={**REQUEST,'reference_message_ids':[str(mid)]}))
    async def unavailable(*a):raise httpx.ReadTimeout('synthetic timeout')
    monkeypatch.setattr(refs,'resolve_references',unavailable)
    async with async_session_maker() as db:
        assert await designs.claim(db) is None
        job=await db.scalar(select(Job).where(Job.run_id==UUID(source['id'])))
        assert job.status=='failure_notice_pending' and job.error=='design_reference_unavailable'
        await designs.claim(db);await designs.claim(db)
        assert (await db.get(Job,job.id,populate_existing=True)).status=='failed'
    assert len(pilot.sent)==2
