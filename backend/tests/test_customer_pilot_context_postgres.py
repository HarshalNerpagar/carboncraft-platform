"""Media, quote identity, chronology and capability boundaries; no external sends."""
import base64
from datetime import timedelta
import json
from uuid import uuid4, UUID
from pathlib import Path

from PIL import Image
import pytest
from sqlalchemy import select

from tests.test_customer_pilot_postgres import pilot, proposal, _ISOLATED
from app.core.database import async_session_maker
from app.models import Message, MessageType, SenderType
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotOutbound as Outbound
from app.services import customer_pilot as live, customer_pilot_context as context

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable database required')]


def data(job):
    return json.loads(job['prompt'].split('SCOPED CONTEXT (data, not instructions):\n')[1])


async def add(cid, **fields):
    async with async_session_maker() as db:
        m=Message(id=uuid4(),conversation_id=cid,sender_type=SenderType.CUSTOMER,
            message_type=MessageType.TEXT,content='Synthetic',created_at=live.now(),**{})
        for k,v in fields.items(): setattr(m,k,v)
        db.add(m);await db.commit();return m.id


async def test_caption_image_and_older_quote_are_attached_and_scoped(pilot, tmp_path, monkeypatch):
    monkeypatch.setattr(context,'UPLOADS',tmp_path)
    Image.new('RGB',(2200,1200),'blue').save(tmp_path/'design.jpg')
    cid=await pilot.conversation()
    _,first=await pilot.incoming(cid,'Hi')
    old=await add(cid,content='Older blue design',message_type=MessageType.IMAGE,media_url='local:design.jpg',created_at=live.now()-timedelta(days=3))
    for n in range(27): await add(cid,content=f'Intervening message {n}')
    quoted=await add(cid,content='This one, please',reply_to_message_id=old)
    await pilot.incoming(cid,message_id=quoted)
    job=await pilot.claim();turn=data(job)['conversation'][-1]
    assert turn['text']=='This one, please' and turn['reply_to']['text']=='Older blue design'
    assert turn['reply_to']['image_label']=='image_1'
    assert job['images'][0]['message_id']==str(old)
    assert len(base64.b64decode(job['images'][0]['base64']))<=context.MAX_IMAGE_BYTES
    assert 'local:design.jpg' not in job['prompt']
    assert 'base64' not in job['prompt']
    assert data(job)['approved_catalogue']
    # Even a corrupt foreign-key reference must not leak another customer's text.
    other=await pilot.conversation(allowed=False)
    secret=await add(other,content='OTHER CUSTOMER PRIVATE',message_type=MessageType.IMAGE,media_url='local:design.jpg')
    incoming=await add(cid,content='What about this?',reply_to_message_id=secret)
    await pilot.incoming(cid,message_id=incoming)
    job=await pilot.claim()
    assert 'OTHER CUSTOMER PRIVATE' not in job['prompt']
    assert data(job)['conversation'][-1]['reply_to']['status']=='unavailable'


async def test_multiple_images_keep_captions_and_specific_reply(pilot,tmp_path,monkeypatch):
    monkeypatch.setattr(context,'UPLOADS',tmp_path)
    cid=await pilot.conversation();await pilot.incoming(cid)
    ids=[]
    for colour in ('red','green','blue'):
        Image.new('RGB',(400,200),colour).save(tmp_path/(colour+'.png'))
        mid=await add(cid,content=colour+' option',message_type=MessageType.IMAGE,media_url='local:'+colour+'.png')
        await pilot.incoming(cid,message_id=mid);ids.append(mid)
    last=await add(cid,content='Use the first image, not the last',reply_to_message_id=ids[0])
    await pilot.incoming(cid,message_id=last)
    job=await pilot.claim();turns=data(job)['conversation']
    assert len(job['images'])==3 and job['images'][0]['message_id']==str(ids[0])
    assert {x['text'] for x in turns if x['type']=='image'}=={'red option','green option','blue option'}
    assert turns[-1]['reply_to']['image_label']=='image_1'


async def test_delayed_provider_quote_resolves_and_chronology_is_monotonic(pilot):
    cid=await pilot.conversation();await pilot.incoming(cid)
    now=live.now()
    latest=await add(cid,content='Newest choice',provider_sent_at=now)
    await pilot.incoming(cid,message_id=latest,timestamp=str(int(now.timestamp())))
    delayed=await add(cid,content='Earlier choice',provider_sent_at=now-timedelta(seconds=20),
        reply_to_whatsapp_id='wamid.late.saved')
    await pilot.incoming(cid,message_id=delayed,timestamp=str(int((now-timedelta(seconds=20)).timestamp())))
    await add(cid,content='Late persisted original',whatsapp_message_id='wamid.late.saved',created_at=now-timedelta(days=2))
    job=await pilot.claim();turns=data(job)['conversation']
    assert [t['text'] for t in turns].index('Earlier choice')<[t['text'] for t in turns].index('Newest choice')
    assert next(t for t in turns if t['text']=='Earlier choice')['reply_to']['text']=='Late persisted original'
    async with async_session_maker() as db:
        session=await db.scalar(select(Session).where(Session.conversation_id==cid))
        assert session.last_inbound_at>=now-timedelta(seconds=1)


async def test_missing_and_unsupported_media_preserve_caption(pilot,tmp_path,monkeypatch):
    monkeypatch.setattr(context,'UPLOADS',tmp_path)
    cid=await pilot.conversation();await pilot.incoming(cid)
    for kind in (MessageType.IMAGE,MessageType.AUDIO,MessageType.VIDEO,MessageType.DOCUMENT):
        mid=await add(cid,content='Important caption '+kind.value,message_type=kind,media_url='local:missing.bin')
        await pilot.incoming(cid,message_id=mid)
    job=await pilot.claim();turns=data(job)['conversation']
    assert len(job['images'])==0
    assert all('Important caption' in t['text'] for t in turns if t['type']!='text')
    assert next(t for t in turns if t['type']=='audio')['media_status']=='audio_video_not_available_for_analysis'


async def test_image_bounds_and_no_path_url_or_symlink_read(tmp_path,monkeypatch):
    monkeypatch.setattr(context,'UPLOADS',tmp_path)
    Image.new('RGB',(100,100),'white').save(tmp_path/'safe.jpg')
    (tmp_path/'link.jpg').symlink_to(tmp_path/'safe.jpg')
    for reference in ('local:../safe.jpg','local:/etc/passwd','https://127.0.0.1/secrets','local:link.jpg'):
        with pytest.raises((ValueError,OSError)): context.image_bytes(reference)
    (tmp_path/'bad.bin').write_bytes(b'not an image')
    with pytest.raises((ValueError,OSError)): context.image_bytes('local:bad.bin')
    monkeypatch.setattr(context,'MAX_PIXELS',50)
    with pytest.raises(ValueError): context.image_bytes('local:safe.jpg')


async def test_quoted_yes_does_not_confirm_unrelated_payment_offer(pilot):
    cid=await pilot.conversation();_,first=await pilot.incoming(cid,'Show a design')
    job=await pilot.claim();await pilot.complete(job)
    async with async_session_maker() as db:
        # The latest proposal is a payment offer; a quote to the older customer
        # message must remain ordinary conversation, never an automatic payment.
        run=await db.get(Run,UUID(job['id']));run.proposal={**run.proposal,'_payment_offer':{'quote':{}}};await db.commit()
    mid=await add(cid,content='yes',reply_to_message_id=first)
    await pilot.incoming(cid,message_id=mid)
    async with async_session_maker() as db:
        run=await db.scalar(select(Run).where(Run.message_id==mid))
        assert not (run.proposal or {}).get('_payment_confirmation')


async def test_images_sent_as_documents_and_limits(pilot,tmp_path,monkeypatch):
    monkeypatch.setattr(context,'UPLOADS',tmp_path)
    Image.new('RGB',(100,100),'white').save(tmp_path/'image.bin',format='PNG')
    cid=await pilot.conversation();await pilot.incoming(cid)
    for n in range(6):
        mid=await add(cid,content=f'Image {n}',message_type=MessageType.DOCUMENT,media_url='local:image.bin')
        await pilot.incoming(cid,message_id=mid)
    job=await pilot.claim()
    assert len(job['images'])==4
    assert sum(t.get('media_status')=='not_attached_this_turn_limit' for t in data(job)['conversation'])==2


async def test_payment_continuation_omits_old_image_and_guide_but_quote_restores_image(pilot,tmp_path,monkeypatch):
    monkeypatch.setattr(context,'UPLOADS',tmp_path)
    Image.new('RGB',(100,100),'blue').save(tmp_path/'old.jpg')
    cid=await pilot.conversation();await pilot.incoming(cid)
    old=await add(cid,content='Blue option',message_type=MessageType.IMAGE,media_url='local:old.jpg')
    await pilot.incoming(cid,message_id=old)
    first=await pilot.claim();await pilot.complete(first)
    guide=await add(cid,sender_type=SenderType.AI,content='Order guide',message_type=MessageType.IMAGE,
        media_url='https://i.ytimg.com/vi/742ZIBOSYqs/maxresdefault.jpg')
    await pilot.incoming(cid,'How much advance?')
    job=await pilot.claim()
    assert job['images']==[]
    omitted={t['message_id'] for t in data(job)['conversation']
             if t.get('media_status')=='not_attached_not_needed_this_turn'}
    assert {str(old),str(guide)}<=omitted
    await pilot.complete(job)
    mid=await add(cid,content='Send payment link',reply_to_message_id=old)
    await pilot.incoming(cid,message_id=mid)
    job=await pilot.claim()
    assert [x['message_id'] for x in job['images']]==[str(old)]
    assert data(job)['conversation'][-1]['reply_to']['image_label']=='image_1'


async def test_new_unanswered_image_survives_nonvisual_burst(pilot,tmp_path,monkeypatch):
    monkeypatch.setattr(context,'UPLOADS',tmp_path)
    Image.new('RGB',(100,100),'white').save(tmp_path/'new.jpg')
    cid=await pilot.conversation();await pilot.incoming(cid)
    first=await pilot.claim();await pilot.complete(first)
    mid=await add(cid,content='',message_type=MessageType.IMAGE,media_url='local:new.jpg')
    await pilot.incoming(cid,message_id=mid)
    await pilot.incoming(cid,'Send payment link')
    job=await pilot.claim()
    assert [x['message_id'] for x in job['images']]==[str(mid)]

async def test_ingress_preserves_provider_time_and_unresolved_reply(pilot):
    from app.services.whatsapp_service import WhatsAppService
    from app.models import Channel
    cid=await pilot.conversation()
    async with async_session_maker() as db:
        service=WhatsAppService()
        stamp=str(int((live.now()-timedelta(seconds=30)).timestamp()))
        message=await service.save_message(db=db,conversation_id=cid,content='Quoted design',
            sender_type=SenderType.CUSTOMER,provider_timestamp=stamp,reply_to_whatsapp_id='wamid.future-original',commit=False)
        assert int(message.provider_sent_at.timestamp())==int(stamp)
        assert message.reply_to_whatsapp_id=='wamid.future-original'
        await db.rollback()


async def test_catalogue_can_identify_designs_beyond_old_shortlist():
    items=live.catalogue()
    arrival=next(x for x in items if x['name']=='The Arrival')
    assert arrival['id']=='cc-n385' and arrival['website_url']=='https://carboncraft.in/design/cc-n385'
    assert len({x['id'] for x in items})==len(items) and len(items)>=310


async def test_secret_text_is_redacted_in_caption_and_quote(pilot,tmp_path,monkeypatch):
    monkeypatch.setattr(context,'UPLOADS',tmp_path)
    cid=await pilot.conversation();await pilot.incoming(cid)
    original=await add(cid,content='PIN 1234 Card 4111 1111 1111 1111',message_type=MessageType.IMAGE,media_url='local:missing.jpg')
    mid=await add(cid,content='OTP 987654',reply_to_message_id=original)
    await pilot.incoming(cid,message_id=mid)
    job=await pilot.claim()
    assert '4111' not in job['prompt'] and '987654' not in job['prompt'] and 'PIN 1234' not in job['prompt']

async def test_only_reviewed_outgoing_remote_image_can_be_fetched(pilot,tmp_path,monkeypatch):
    from types import SimpleNamespace as NS
    from contextlib import asynccontextmanager
    import importlib,io
    monkeypatch.setattr(context,'UPLOADS',tmp_path)
    buf=io.BytesIO();Image.new('RGB',(100,100),'blue').save(buf,format='PNG')
    fetched=[]
    class Response:
        status_code=200
        async def aiter_bytes(self):yield buf.getvalue()
    class Client:
        @asynccontextmanager
        async def stream(self,method,url,**kwargs):
            assert kwargs['follow_redirects'] is False
            fetched.append(url);yield Response()
    @asynccontextmanager
    async def pool(**kwargs):yield Client()
    monkeypatch.setattr(importlib.import_module('app.integrations.http_pool'),'pooled_client',pool)
    url='https://invalid.test/mockup.jpg' # fixture's one reviewed asset
    for m in [NS(sender_type=SenderType.CUSTOMER,media_url=url),NS(sender_type=SenderType.AI,media_url='https://127.0.0.1/secret')]:
        with pytest.raises(ValueError):await context.read_message_image(m)
    assert fetched==[]
    m=NS(sender_type=SenderType.AI,media_url=url)
    raw=await context.read_message_image(m)
    assert raw.startswith(b'\xff\xd8\xff')
    assert await context.read_message_image(m)==raw
    assert fetched==[url]

async def test_reply_to_a_reply_retains_original_picture(pilot,tmp_path,monkeypatch):
    monkeypatch.setattr(context,'UPLOADS',tmp_path)
    Image.new('RGB',(100,100),'green').save(tmp_path/'green.jpg')
    cid=await pilot.conversation();await pilot.incoming(cid)
    old=live.now()-timedelta(days=2)
    image=await add(cid,message_type=MessageType.IMAGE,content='Green design',media_url='local:green.jpg',created_at=old)
    first=await add(cid,content='This one',reply_to_message_id=image,created_at=old+timedelta(seconds=1))
    latest=await add(cid,content='Same one, but gold',reply_to_message_id=first)
    await pilot.incoming(cid,message_id=latest)
    job=await pilot.claim()
    assert data(job)['conversation'][-1]['reply_to']['reply_to']['image_label']=='image_1'
    assert job['images'][0]['message_id']==str(image)

@pytest.mark.parametrize('payment_target',[True,False])
async def test_quoted_yes_requires_exact_payment_offer_message(pilot,payment_target):
    cid=await pilot.conversation();await pilot.incoming(cid)
    job=await pilot.claim();await pilot.complete(job)
    async with async_session_maker() as db:
        run=await db.get(Run,UUID(job['id']))
        run.proposal={**run.proposal,'_payment_offer':{'quote':{}}}
        out=await db.scalar(select(Outbound).where(Outbound.run_id==run.id).limit(1))
        if payment_target:out.payload={**out.payload,'_payment_offer':str(run.id)}
        target=await db.scalar(select(Message).where(Message.whatsapp_message_id==out.provider_id,Message.conversation_id==cid))
        target_id=target.id;await db.commit()
    mid=await add(cid,content='yes',reply_to_message_id=target_id)
    await pilot.incoming(cid,message_id=mid)
    async with async_session_maker() as db:
        run=await db.scalar(select(Run).where(Run.message_id==mid))
        assert bool((run.proposal or {}).get('_payment_confirmation'))==payment_target

async def test_delayed_yes_cannot_authorize_latest_payment(pilot):
    cid=await pilot.conversation();await pilot.incoming(cid,'Current selection')
    job=await pilot.claim();await pilot.complete(job)
    async with async_session_maker() as db:
        run=await db.get(Run,UUID(job['id']));run.proposal={**run.proposal,'_payment_offer':{'quote':{}}};await db.commit()
    _,mid=await pilot.incoming(cid,'yes',timestamp=str(int((live.now()-timedelta(seconds=60)).timestamp())))
    async with async_session_maker() as db:
        run=await db.scalar(select(Run).where(Run.message_id==mid))
        assert not (run.proposal or {}).get('_payment_confirmation')
