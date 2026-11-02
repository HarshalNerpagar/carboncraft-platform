"""Private resources and MX checkout with synthetic WhatsApp, no real sends."""
from uuid import UUID, uuid4
import pytest
from sqlalchemy import select
from fastapi import HTTPException
from app.core.database import async_session_maker
from app.models import Channel, Message, MessageType, Order, Payment
from app.models.order import CardType
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.services import customer_pilot_collaboration as staff
from test_customer_pilot_postgres import pilot, proposal, _ISOLATED, enable_test_payments
from test_customer_pilot_collaboration_postgres import prepare_chat

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')]

async def resource_draft(pilot, resource='self_transfer', *, repeat_rejection=False, **overrides):
    cid, actor = await prepare_chat(pilot)
    async with async_session_maker() as db:
        created = await staff.create(db, cid, actor, 'draft', 'Send the self-transfer video to the customer.', uuid4().hex)
        job = await staff.claim(db)
        assert 'APPROVED VIDEO/GUIDE CAPABILITY' in job['developer_instructions']
        reply = {'answer':'The guide is attached for your review. Nothing has been sent.',
            'draft':'Here is the step-by-step guide.', 'next_actions':[],
            'design_request':None, 'resource_id':resource, **overrides}
        await staff.complete(db, UUID(job['id']), job['lease_token'], reply)
        if repeat_rejection:
            # A rejected reply is queued once so Mira can correct it herself; only the second rejection fails the entry.
            assert (await db.get(Entry, UUID(created['id']), populate_existing=True)).status == 'queued'
            job = await staff.claim(db)
            await staff.complete(db, UUID(job['id']), job['lease_token'], reply)
        return cid, actor, UUID(created['id'])

@pytest.mark.parametrize('resource,kind', [('self_transfer','video'), ('order_guide','image'), ('design_catalogue','document')])
async def test_resource_previews_privately_then_sends_actual_media_once(pilot, resource, kind, monkeypatch):
    if kind == 'document':
        from app.services import customer_pilot_catalogue_document as document
        monkeypatch.setattr(document, 'read_document', lambda uploads, reference: ('catalogue.pdf', b'%PDF-synthetic'))
    cid, actor, identifier = await resource_draft(pilot, resource)
    assert pilot.sent == []
    async with async_session_maker() as db:
        state = await staff.overview(db, cid, actor)
        result = state['entries'][0]['result']
        assert result['resource']['type'] == kind and result['resource']['url'].startswith('https://')
        if resource == 'order_guide': assert 'youtube.com/watch' in result['draft']
        assert state['owner'] == 'pilot'
        assert (await staff.send(db, cid, actor, identifier, result['draft']))['status'] == 'sent'
        assert (await staff.send(db, cid, actor, identifier, 'Duplicate attempt'))['status'] == 'sent'
        row = await db.get(Entry, identifier)
        message = await db.get(Message, row.sent_message_id)
        assert message.message_type == MessageType(kind)
        assert message.media_url == result['resource']['url'] and message.agent_id == actor.id
        from app.models.customer_pilot import PilotSession
        from app.services.customer_pilot_staff_control import sent_resources
        from app.services.customer_pilot import context_start
        session = await db.get(PilotSession, row.session_id)
        assert resource in await sent_resources(db, session, context_start(pilot.cfg, session))
    assert len(pilot.sent) == 1
    assert pilot.sent[0]['type'] == kind
    expected = {'id':'synthetic-media-id', 'filename':'catalogue.pdf'} if kind == 'document' else {'link':result['resource']['url']}
    assert pilot.sent[0][kind] == {**expected, 'caption':result['draft']}
    assert '_resource' not in pilot.sent[0] and 'text' not in pilot.sent[0]

async def test_catalogue_autonomous_reply_saves_document_and_deduplicates(pilot, monkeypatch):
    from app.services import customer_pilot_catalogue_document as document
    monkeypatch.setattr(document, 'read_document', lambda uploads, reference: ('catalogue.pdf', b'%PDF-synthetic'))
    cid = await pilot.conversation()
    await pilot.incoming(cid, 'Please send your full catalogue')
    job = await pilot.claim()
    value = proposal(reply='Here are our designs.', resource_ids=['design_catalogue'])
    await pilot.complete(job, value)
    with pytest.raises(HTTPException) as duplicate:
        await pilot.complete(job, value)
    assert duplicate.value.status_code == 409
    assert len(pilot.sent) == 2 and pilot.sent[-1]['type'] == 'document'
    assert pilot.sent[-1]['document']['id'] == 'synthetic-media-id'
    async with async_session_maker() as db:
        message = await db.scalar(select(Message).where(Message.conversation_id == cid, Message.message_type == MessageType.DOCUMENT))
        assert message and message.media_url == document.metadata()['url']

async def test_catalogue_missing_file_never_sends_text_substitute(pilot, monkeypatch):
    from app.services import customer_pilot_catalogue_document as document
    def missing(*args): raise FileNotFoundError('Synthetic missing catalogue')
    monkeypatch.setattr(document, 'read_document', missing)
    cid, actor, identifier = await resource_draft(pilot, 'design_catalogue')
    async with async_session_maker() as db:
        assert (await staff.send(db, cid, actor, identifier, 'Our designs'))['status'] == 'upload_failed'
        assert (await db.get(Entry, identifier)).status == 'ready'
    assert not pilot.sent


@pytest.mark.parametrize('resource', ['amex_gold_sample', 'amex_centurion_sample', 'amex_forest_sample', 'amex_platinum_sample', 'amex_satellite_sample'])
async def test_original_sample_review_sends_native_image_not_preview_url(pilot, resource, monkeypatch, tmp_path):
    from app.services import customer_pilot_media as media
    monkeypatch.setattr(media, 'UPLOADS', tmp_path)
    cid, actor, identifier = await resource_draft(pilot, resource)
    assert not pilot.sent
    async with async_session_maker() as db:
        row = await db.get(Entry, identifier)
        assert row.status == 'ready'
        assert 'front & back' in row.result['resource']['title']
        result = await staff.send(db, cid, actor, identifier, 'Here are the front and back of your selected AMEX design.')
        assert result['status'] == 'sent'
        assert (await staff.send(db, cid, actor, identifier, 'Second click'))['status'] == 'sent'
        message = await db.get(Message, row.sent_message_id)
        assert message.message_type == MessageType.IMAGE
        assert message.media_url.startswith('local:pilot-sample-')
        assert (tmp_path / message.media_url[6:]).is_file()
    assert len(pilot.sent) == 1
    assert pilot.sent[0]['image']['id'] == 'synthetic-media-id'
    assert 'link' not in pilot.sent[0]['image']
    assert not any(k.startswith('_') for k in pilot.sent[0])


async def test_autonomous_original_pair_uses_same_native_transport(pilot, monkeypatch, tmp_path):
    from app.services import customer_pilot_media as media
    monkeypatch.setattr(media, 'UPLOADS', tmp_path)
    cid = await pilot.conversation()
    await pilot.incoming(cid, 'Show the front and back of AMEX Forest')
    await pilot.complete(await pilot.claim(), proposal(reply='Here is the Forest sample, front and back.', resource_ids=['amex_forest_sample']))
    assert len(pilot.sent) == 2
    assert pilot.sent[-1]['type'] == 'image'
    assert pilot.sent[-1]['image']['id'] == 'synthetic-media-id'
    assert 'link' not in pilot.sent[-1]['image']
    assert not any(k.startswith('_') for k in pilot.sent[-1])


@pytest.mark.parametrize('resource', ['amex_gold_video', 'amex_platinum_video'])
@pytest.mark.parametrize('autonomous', [False, True])
async def test_showcase_video_native_delivery_and_once_only(pilot, monkeypatch, autonomous, resource):
    from app.services import customer_pilot_amex_resources as resources
    monkeypatch.setattr(resources, 'read_video', lambda *args: ('showcase.mp4', b'synthetic-video'))
    if autonomous:
        cid = await pilot.conversation()
        await pilot.incoming(cid, 'Please send the real AMEX Gold video')
        job = await pilot.claim()
        value = proposal(reply='Here is the Gold card in the video.', resource_ids=[resource])
        await pilot.complete(job, value)
        with pytest.raises(HTTPException): await pilot.complete(job, value)
    else:
        cid, actor, identifier = await resource_draft(pilot, resource)
        async with async_session_maker() as db:
            row = await db.get(Entry, identifier)
            assert row.result['resource']['type'] == 'video'
            assert 'AMEX' in row.result['resource']['title']
            assert (await staff.send(db, cid, actor, identifier, row.result['draft']))['status'] == 'sent'
            assert (await staff.send(db, cid, actor, identifier, 'Repeated click'))['status'] == 'sent'
    videos = [p for p in pilot.sent if p['type'] == 'video']
    assert len(videos) == 1
    assert videos[0]['video']['id'] == 'synthetic-media-id'
    assert 'link' not in videos[0]['video']
    assert not any(k.startswith('_') for k in videos[0])
    async with async_session_maker() as db:
        message = await db.scalar(select(Message).where(Message.conversation_id == cid, Message.message_type == MessageType.VIDEO))
        assert message.media_url == 'local:showcase.mp4'


async def test_showcase_preflight_failure_never_sends_caption_alone(pilot, monkeypatch):
    from app.services import customer_pilot_amex_resources as resources
    def corrupt(*args): raise ValueError('Reviewed showcase video changed')
    monkeypatch.setattr(resources, 'read_video', corrupt)
    cid, actor, identifier = await resource_draft(pilot, 'amex_gold_video')
    async with async_session_maker() as db:
        assert (await staff.send(db, cid, actor, identifier, 'See the video'))['status'] == 'upload_failed'
        assert (await db.get(Entry, identifier)).status == 'ready'
    assert not pilot.sent

async def test_resource_staleness_cannot_send_old_caption(pilot):
    cid, actor, identifier = await resource_draft(pilot)
    await pilot.incoming(cid, 'Actually please do not send a video')
    async with async_session_maker() as db:
        with pytest.raises(HTTPException): await staff.send(db, cid, actor, identifier, 'Here is the video')
    assert not pilot.sent

async def test_unknown_video_send_does_not_retry_as_text(pilot):
    cid, actor, identifier = await resource_draft(pilot)
    pilot.fail = True
    async with async_session_maker() as db:
        assert (await staff.send(db,cid,actor,identifier,'Here is the video'))['status'] == 'unknown'
        assert (await staff.send(db,cid,actor,identifier,'Retry'))['status'] == 'unknown'
    assert len(pilot.sent) == 1 and pilot.sent[0]['type'] == 'video'

@pytest.mark.parametrize('resource,overrides', [('https://evil.invalid/video.mp4',{}), ('self_transfer', {'design_request':{'brief':'A new motorcycle card design','finish_id':'CC-BLANK-01'}}), ('self_transfer', {'draft':'a'*1025})])
async def test_arbitrary_or_conflicting_media_is_rejected(pilot, resource, overrides):
    cid,actor,identifier = await resource_draft(pilot,resource,repeat_rejection=True,**overrides)
    async with async_session_maker() as db:
        assert (await db.get(Entry,identifier,populate_existing=True)).status == 'failed'
    assert not pilot.sent

@pytest.mark.parametrize('variant,service,total,name', [
    ('amex-gold','self',2999,'AMEX Gold'),
    ('black-centurion-forest','self',3499,'Black Centurion Forest'),
    ('amex-satellite','full',3999,'AMEX Satellite')])
async def test_mx_native_request_and_order_preserve_price_and_variant(pilot,variant,service,total,name):
    enable_test_payments(pilot)
    pilot.cfg.update(production_orders=True)
    pilot.cfg['native_payment']['deferred_address_ready'] = True
    cid = await pilot.conversation()
    async with async_session_maker() as db:
        pilot.cfg['native_payment']['phone_number_id'] = (await db.get(Channel,pilot.channel_id)).phone_number_id
    spec = dict(tier='classic',service=service,custom=False,pickup=False,discount=0,payment_plan='advance',mx_variant=variant)
    await pilot.incoming(cid, 'I want this design, send the payment request')
    await pilot.complete(await pilot.claim(), proposal(reply='Please review your advance.',quote=spec,payment_offer=True))
    assert name in pilot.sent[-1]['text']['body']
    await pilot.incoming(cid,'Yes')
    assert await pilot.claim() is None
    request = pilot.sent[-1]['interactive']['action']['parameters']
    assert request['total_amount']['value'] == 100000
    assert name in request['order']['items'][0]['name']
    async with async_session_maker() as db:
        order = await db.scalar(select(Order).where(Order.conversation_id==cid))
        assert order.card_type == CardType.AMERICAN_EXPRESS and order.card_design == name
        assert int(order.amount)==total and int(order.advance_paid)==0
        payment=await db.scalar(select(Payment).where(Payment.order_id==order.id))
        assert payment.gateway_response['quote']['spec']['mx_variant']==variant
        assert payment.gateway_response['quote']['balance_paise']==(total-1000)*100
