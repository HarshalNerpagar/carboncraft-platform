"""Run only against an explicitly isolated qualification runtime test database.

Actual PostgreSQL transactions/advisory locks; every provider operation mocked.
"""
from contextlib import asynccontextmanager
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4
from unittest.mock import AsyncMock
import pytest
from sqlalchemy import select
from app.core.database import engine, async_session_maker
from app.models import Brand, Channel, Conversation, Customer, Message, MessageType, SenderType
from app.models.conversation import ConversationChannel, ConversationStatus
from app.models.qualification import QualificationSession as Session, QualificationEvent as Event, QualificationOutbox as Outbox
from app.services import qualification_live as live

pytestmark = [pytest.mark.asyncio,
    pytest.mark.skipif(not engine.url.database.endswith('_qualification_runtime_test_20260921'),
                      reason='Requires isolated qualification runtime PostgreSQL database')]


async def test_durable_production_lifecycle(monkeypatch):
    import importlib
    http_pool = importlib.import_module("app.integrations.http_pool")
    whatsapp_client = importlib.import_module("app.integrations.whatsapp_client")
    sent = []
    failure = False
    class HTTP:
        async def post(self, url, *, headers, json):
            sent.append(json)
            if failure:
                raise TimeoutError('simulated transport ambiguity')
            return NS(status_code=200, json=lambda: {'messages':[{'id':f'wamid.synthetic.{len(sent)}'}]})
    @asynccontextmanager
    async def pool(**kwargs):
        yield HTTP()
    monkeypatch.setattr(http_pool, 'pooled_client', pool)
    monkeypatch.setattr(whatsapp_client, 'whatsapp_client_for', lambda _: NS(base_url='https://invalid.test', _get_headers=lambda: {}))
    monkeypatch.setattr(live, '_broadcast', AsyncMock())
    cfg = {}
    async def config(_): return cfg
    monkeypatch.setattr(live, 'live_config', config)
    async with async_session_maker() as db:
        brand = (await db.execute(select(Brand).where(Brand.slug=='carboncraft'))).scalar_one_or_none()
        if not brand:
            brand=Brand(id=uuid4(), slug='carboncraft',name='Synthetic test')
            db.add(brand); await db.flush()
        channel=Channel(id=uuid4(),brand_id=brand.id,phone_number_id='synthetic-'+uuid4().hex,channel_type=ConversationChannel.WHATSAPP,is_active=True)
        db.add(channel); await db.commit()
        cfg.update(enabled=True,channel_id=str(channel.id),cutover_at=(live.utcnow()-timedelta(seconds=10)).isoformat(),
            excluded_phones=[],media_assets={'price_en':'123456','price_hi':'123457','faq_cover':'123458','transfer_options':'123459'})
        brand_id, channel_id=brand.id, channel.id

    async def conversation():
        async with async_session_maker() as db:
            customer=Customer(id=uuid4(),phone='+19'+str(uuid4().int)[:10],name='Synthetic lifecycle fixture')
            db.add(customer);await db.flush()
            conv=Conversation(id=uuid4(),customer_id=customer.id,channel_id=channel_id,brand_id=brand_id,
                channel=ConversationChannel.WHATSAPP,started_at=live.utcnow(),last_customer_message_at=live.utcnow())
            db.add(conv);await db.commit()
            return conv.id

    async def incoming(cid, content, *, wamid=None, reply=None, context=None):
        async with async_session_maker() as db:
            conv=(await db.execute(select(Conversation).where(Conversation.id==cid).with_for_update())).scalar_one()
            conv.last_customer_message_at=live.utcnow()
            message=(await db.execute(select(Message).where(Message.conversation_id==cid, Message.whatsapp_message_id==wamid))).scalar_one_or_none() if wamid else None
            if message is None:
                message=Message(id=uuid4(),conversation_id=cid,sender_type=SenderType.CUSTOMER,
                    message_type=MessageType.TEXT,content=content,whatsapp_message_id=wamid or 'in.'+uuid4().hex)
                db.add(message);await db.flush()
            sid=await live.record_inbound(db,conv,await db.get(Channel,channel_id),await db.get(Brand,brand_id),
                await db.get(Customer,conv.customer_id),message,reply_id=reply,context_id=context)
            await db.commit()
            return sid

    # Durable inbound dedupe uses provider identity even if generic ingestion
    # reprocesses a saved Message for a repeated webhook job.
    cid=await conversation()
    sid=await incoming(cid,'hi',wamid='in.same-provider-id')
    assert sid==await incoming(cid,'hi',wamid='in.same-provider-id')
    async with async_session_maker() as db:
        events=(await db.execute(select(Event).where(Event.session_id==sid,Event.kind=='inbound'))).scalars().all()
        assert len(events)==1
    await live.process_qualification_session_task({},str(sid))
    assert len(sent)==1
    assert len(sent[-1]['interactive']['action']['buttons'])==2
    assert 'footer' not in sent[-1]['interactive']
    async with async_session_maker() as db:
        rows=(await db.execute(select(Outbox).where(Outbox.session_id==sid))).scalars().all()
        assert len(rows)==1 and rows[0].status=='sent'
        assert rows[0].message['card_id']=='language_choice'
        language=rows[0]
        assert (await db.execute(select(Message).where(Message.whatsapp_message_id==language.provider_message_id, Message.conversation_id==cid))).scalar_one()
    # An enrolled legacy session retains its reviewed sequence on upgrade.
    async with async_session_maker() as db:
        existing = await db.get(Session, sid)
        existing.state = {**existing.state, 'welcome_version': 'classic-v1'}
        await db.commit()
    # English choice produces the reviewed media sequence plus tracked URLs.
    english=language.message['buttons'][0]
    await incoming(cid,english['title'],reply=english['id'],context=language.provider_message_id)
    await live.process_qualification_session_task({},str(sid))
    async with async_session_maker() as db:
        session=await db.get(Session,sid)
        assert session.status=='active'
        rows=(await db.execute(select(Outbox).where(Outbox.session_id==sid,Outbox.status=='sent').order_by(Outbox.created_at,Outbox.ordinal))).scalars().all()
        assert len(rows)==6
        main=rows[-1]
    assert any('/flow-links/v1.' in p.get('interactive',{}).get('action',{}).get('parameters',{}).get('url','') for p in sent)
    # Older menus retain provenance and the click is attributed to SENT stage.
    options=next(b for b in main.message['buttons'] if b['id'].endswith(':options'))
    await incoming(cid,options['title'],reply=options['id'],context=main.provider_message_id)
    await live.process_qualification_session_task({},str(sid))
    async with async_session_maker() as db:
        menu=(await db.execute(select(Outbox).where(Outbox.session_id==sid,Outbox.status=='sent').order_by(Outbox.created_at.desc()).limit(1))).scalar_one()
    design=next(b for b in menu.message['buttons'] if b['id'].endswith(':design'))
    price=next(b for b in menu.message['buttons'] if b['id'].endswith(':price'))
    await incoming(cid,design['title'],reply=design['id'],context=menu.provider_message_id)
    await live.process_qualification_session_task({},str(sid))
    await incoming(cid,price['title'],reply=price['id'],context=menu.provider_message_id)
    await live.process_qualification_session_task({},str(sid))
    async with async_session_maker() as db:
        session=await db.get(Session,sid)
        assert session.state['stage']=='service_choice'
        selected=(await db.execute(select(Event).where(Event.session_id==sid,Event.kind=='button_selected',Event.action=='price'))).scalar_one()
        assert selected.details['source_stage']==menu.message['flow_stage']
        assert selected.details['source_card_id']=='explore_menu'

    # Multiple queued events: STOP invalidates even unflushed earlier drafts.
    cid2=await conversation();sid2=await incoming(cid2,'hi')
    await incoming(cid2,'STOP')
    before=len(sent)
    await live.process_qualification_session_task({},str(sid2))
    assert len(sent)==before+1 and sent[-1]['type']=='text'
    assert 'Sales follow-ups' in sent[-1]['text']['body']
    async with async_session_maker() as db:
        rows=(await db.execute(select(Outbox).where(Outbox.session_id==sid2))).scalars().all()
        assert sorted(r.status for r in rows)==['cancelled','sent']
    await incoming(cid2,'RESTART')
    await live.process_qualification_session_task({},str(sid2))
    assert len(sent)==before+1

    # Human takeover between attempt marker and HTTP prevents that HTTP.
    cid3=await conversation();sid3=await incoming(cid3,'hi')
    async with async_session_maker() as db:
        conv,session=await live.locked_session(db,cid3)
        await live._reduce_pending(db,conv,session)
        row=(await db.execute(select(Outbox).where(Outbox.session_id==sid3))).scalar_one()
        row.status='attempting';row.attempted_at=live.utcnow();oid=row.id
        await db.commit()
        await live.human_takeover(db,cid3);await db.commit()
    before=len(sent)
    assert await live._send_one(sid3,oid) is False
    assert len(sent)==before

    # Interrupted claim cannot be retried automatically after worker restart.
    cid4=await conversation();sid4=await incoming(cid4,'hi')
    async with async_session_maker() as db:
        conv,session=await live.locked_session(db,cid4)
        await live._reduce_pending(db,conv,session)
        row=(await db.execute(select(Outbox).where(Outbox.session_id==sid4))).scalar_one()
        row.status='attempting';await db.commit()
    await live.process_qualification_session_task({},str(sid4))
    assert len(sent)==before
    async with async_session_maker() as db:
        assert (await db.get(Session,sid4)).status=='error'
        assert (await db.get(Conversation,cid4)).needs_attention is True

    # Timeout counts as one uncertain attempt; retries do not duplicate sends.
    cid5=await conversation();sid5=await incoming(cid5,'hi');failure=True
    await live.process_qualification_session_task({},str(sid5))
    await live.process_qualification_session_task({},str(sid5))
    failure=False
    assert len(sent)==before+1
    async with async_session_maker() as db:
        row=(await db.execute(select(Outbox).where(Outbox.session_id==sid5))).scalar_one()
        assert row.status=='unknown'

    # Resolved customer returning reopens HUMAN queue, never sales automation.
    async with async_session_maker() as db:
        session=await db.get(Session,sid3);session.status='resolved'
        conv=await db.get(Conversation,cid3);conv.status=ConversationStatus.CLOSED
        await db.commit()
    await incoming(cid3,'I need an agent')
    before=len(sent)
    await live.process_qualification_session_task({},str(sid3))
    assert len(sent)==before
    async with async_session_maker() as db:
        session=await db.get(Session,sid3)
        assert session.status=='handoff' and session.state['_agent_takeover']
        assert (await db.get(Conversation,cid3)).needs_attention

    # Independent attempts for the same session serialize through PG advisory lock.
    import asyncio
    cid6=await conversation();sid6=await incoming(cid6,'hi');before=len(sent)
    await asyncio.gather(live.process_qualification_session_task({},str(sid6)),live.process_qualification_session_task({},str(sid6)))
    assert len(sent)==before+1
    # Standard inbox loads eager relationships before the takeover hook. They
    # must remain usable after its populate_existing lock and explicit commit.
    from sqlalchemy.orm import selectinload
    async with async_session_maker() as db:
        conv=(await db.execute(select(Conversation).where(Conversation.id==cid6).options(
            selectinload(Conversation.customer), selectinload(Conversation.channel_account)))).scalar_one()
        await live.human_takeover(db,cid6,reason='agent_assigned');await db.commit()
        assert conv.customer.phone and conv.channel_account.id==channel_id
        conv.assigned_to_id=None
        await db.commit()
        assert (await db.get(Session,sid6)).state['_agent_takeover'] is True
    # Error-blocked selections still count as received, without restarting sends.
    async with async_session_maker() as db:
        session = await db.get(Session, sid)
        session.status = 'error'
        session.state = {**session.state, 'owner':'human', 'suppression':True}
        await db.commit()
    before = len(sent)
    await incoming(cid, price['title'], reply=price['id'], context=menu.provider_message_id)
    await live.process_qualification_session_task({}, str(sid))
    assert len(sent) == before
    async with async_session_maker() as db:
        selected = (await db.execute(select(Event).where(Event.session_id==sid, Event.kind=='button_selected', Event.action=='price'))).scalars().all()
        assert len(selected) == 2
        assert selected[-1].details['source_outbox_id'] == str(menu.id)
        outcome = (await db.execute(select(Event).where(Event.session_id==sid, Event.kind=='interaction_outcome', Event.action=='blocked'))).scalars().all()
        assert len(outcome) == 1
    await incoming(cid, 'STOP')
    await live.process_qualification_session_task({}, str(sid))
    async with async_session_maker() as db:
        assert (await db.get(Session,sid)).status == 'stopped'
    assert len(sent) == before
    # New production admissions use language, tracked video, then native FAQ.
    # Older sessions above kept their saved classic sequence throughout.
    cid7=await conversation();sid7=await incoming(cid7,'What is the price?')
    before=len(sent)
    await live.process_qualification_session_task({},str(sid7))
    async with async_session_maker() as db:
        session=await db.get(Session,sid7)
        assert session.flow_version=='live-v3'
        assert session.state['welcome_version']=='video-faq-v3'
        language=(await db.scalars(select(Outbox).where(Outbox.session_id==sid7))).one()
    english=language.message['buttons'][0]
    await incoming(cid7,english['title'],reply=english['id'],context=language.provider_message_id)
    await live.process_qualification_session_task({},str(sid7))
    assert len(sent)==before+3
    video,faq=sent[-2:]
    assert video['interactive']['type']=='cta_url'
    assert '/flow-links/v1.' in video['interactive']['action']['parameters']['url']
    assert video['interactive']['header']['type']=='image'
    assert faq['interactive']['type']=='list'
    assert faq['interactive']['action']['button']=='Common questions'
    assert '/flow-links/v1.' in faq['interactive']['body']['text']
    assert all('footer' not in payload['interactive'] for payload in sent[before:])
    async with async_session_maker() as db:
        existing=await db.get(Session,sid)
        assert existing.state['welcome_version']=='classic-v1'
    await engine.dispose()


@pytest.mark.parametrize('scenario', ['media_fallback', 'rejected_text', 'server_ambiguity', 'fallback_timeout', 'invalid_payload', 'request_timeout'])
async def test_provider_rejection_and_optional_media_fallback(monkeypatch, scenario):
    import importlib
    http_pool = importlib.import_module('app.integrations.http_pool')
    client_module = importlib.import_module('app.integrations.whatsapp_client')
    from app.services.qualification_flow import initial_state
    calls = []
    class HTTP:
        async def post(self, url, *, headers, json):
            calls.append(json)
            if len(calls) == 1:
                return NS(status_code=500 if scenario == 'server_ambiguity' else 408 if scenario == 'request_timeout' else 400,
                    json=lambda: {'error': {'code':131053, 'error_data': {
                        'details':'media upload invalid https://secret.invalid/token 919999999999'}}})
            if scenario == 'fallback_timeout':
                raise TimeoutError('ambiguous')
            return NS(status_code=200, json=lambda:{'messages':[{'id':'synthetic.'+uuid4().hex}]})
    @asynccontextmanager
    async def pool(**kwargs): yield HTTP()
    monkeypatch.setattr(http_pool, 'pooled_client', pool)
    monkeypatch.setattr(client_module, 'whatsapp_client_for', lambda _: NS(base_url='https://invalid.test', _get_headers=lambda:{}))
    monkeypatch.setattr(live, '_broadcast', AsyncMock())
    async with async_session_maker() as db:
        brand = await db.scalar(select(Brand).where(Brand.slug=='carboncraft'))
        channel = Channel(id=uuid4(), brand_id=brand.id, phone_number_id='synthetic-'+uuid4().hex,
            channel_type=ConversationChannel.WHATSAPP, is_active=True)
        customer = Customer(id=uuid4(), phone='+19'+str(uuid4().int)[:10], name='Synthetic rejection fixture')
        db.add_all([channel,customer]); await db.flush()
        conv = Conversation(id=uuid4(),customer_id=customer.id,channel_id=channel.id,brand_id=brand.id,
            channel=ConversationChannel.WHATSAPP,last_customer_message_at=live.utcnow())
        db.add(conv);await db.flush()
        incoming = Message(id=uuid4(),conversation_id=conv.id,sender_type=SenderType.CUSTOMER,message_type=MessageType.TEXT,content='hi')
        session = Session(id=uuid4(),conversation_id=conv.id,brand_id=brand.id,channel_id=channel.id,
            state=initial_state(uuid4().hex[:12]),status='active')
        db.add_all([incoming,session]);await db.flush()
        message = {'body':'Browse designs','buttons':[],'card_id':'design_catalogue','kind':'cta',
            'url':'https://carboncraft.in/designs','button_text':'Browse designs',
            'image_url':'https://carboncraft.in/images/catalogue.jpg'}
        if scenario == 'rejected_text': message={'body':'Hello','buttons':[]}
        if scenario == 'invalid_payload': message['url']='https://unreviewed.invalid'
        row=Outbox(id=uuid4(),session_id=session.id,source_message_id=incoming.id,ordinal=0,message=message,status='pending')
        db.add(row);await db.flush()
        if scenario == 'media_fallback':
            db.add(Outbox(id=uuid4(),session_id=session.id,source_message_id=incoming.id,
                ordinal=1,created_at=row.created_at,message={'body':'Next question','buttons':[]},status='pending'))
        await db.commit()
        sid, oid = session.id, row.id
        cfg={'enabled':True,'channel_id':str(channel.id),'excluded_phones':[]}
    async def config(_): return cfg
    monkeypatch.setattr(live,'live_config',config)
    await live.process_qualification_session_task({},str(sid))
    await live.process_qualification_session_task({},str(sid))
    async with async_session_maker() as db:
        rows=(await db.scalars(select(Outbox).where(Outbox.session_id==sid))).all()
        state=await db.get(Session,sid)
        events=(await db.scalars(select(Event).where(Event.session_id==sid))).all()
        if scenario in {'media_fallback','fallback_timeout'}:
            assert len(calls)==(3 if scenario=='media_fallback' else 2)
            assert len(rows)==(3 if scenario=='media_fallback' else 2)
            assert (await db.get(Outbox,oid)).status=='rejected'
            fallback=next(r for r in rows if r.message.get('fallback_of'))
            assert fallback.message['fallback_of']==str(oid)
            assert fallback.ordinal==-1
            assert 'header' not in calls[1]['interactive']
            if scenario=='media_fallback': assert calls[2]['text']['body']=='Next question'
            assert fallback.status==('sent' if scenario=='media_fallback' else 'unknown')
            assert state.status==('active' if scenario=='media_fallback' else 'error')
        else:
            assert len(calls)==(0 if scenario=='invalid_payload' else 1) and len(rows)==1
            assert rows[0].status==('unknown' if scenario in {'server_ambiguity','request_timeout'} else 'rejected')
            assert state.status=='error'
        diagnostics=str([e.details for e in events])
        assert 'secret.invalid' not in diagnostics and '919999999999' not in diagnostics
    await engine.dispose()


async def test_concurrent_first_messages_reuse_one_conversation():
    import asyncio
    from app.services.whatsapp_service import WhatsAppService
    async with async_session_maker() as db:
        brand=await db.scalar(select(Brand).where(Brand.slug=='carboncraft'))
        channel=Channel(id=uuid4(),brand_id=brand.id,phone_number_id='synthetic-'+uuid4().hex,
            channel_type=ConversationChannel.WHATSAPP,is_active=True)
        customer=Customer(id=uuid4(),phone='+19'+str(uuid4().int)[:10],name='Synthetic race fixture')
        db.add_all([channel,customer]);await db.commit()
        customer_id,channel_id=customer.id,channel.id
    async def create():
        async with async_session_maker() as db:
            channel=await db.get(Channel,channel_id)
            result=await WhatsAppService().get_or_create_conversation(db,customer_id,channel)
            result_id=result.id
            await db.commit()
            return result_id
    identities=await asyncio.gather(*[create() for _ in range(8)])
    assert len(set(identities))==1
    async with async_session_maker() as db:
        rows=(await db.scalars(select(Conversation).where(Conversation.customer_id==customer_id,Conversation.channel_id==channel_id))).all()
        assert len(rows)==1
    await engine.dispose()


async def test_reply_claim_allows_teammates_without_reassigning():
    from app.models import Agent
    from app.services.qualification_flow import initial_state
    async with async_session_maker() as db:
        brand=await db.scalar(select(Brand).where(Brand.slug=='carboncraft'))
        channel=Channel(id=uuid4(),brand_id=brand.id,phone_number_id='synthetic-'+uuid4().hex,
            channel_type=ConversationChannel.WHATSAPP,is_active=True)
        customer=Customer(id=uuid4(),phone='+19'+str(uuid4().int)[:10],name='Synthetic ownership fixture')
        first=Agent(id=uuid4(),email=uuid4().hex+'@invalid.test',password_hash='unused',name='Synthetic first')
        second=Agent(id=uuid4(),email=uuid4().hex+'@invalid.test',password_hash='unused',name='Synthetic second')
        db.add_all([channel,customer,first,second]);await db.flush()
        conv=Conversation(id=uuid4(),customer_id=customer.id,channel_id=channel.id,brand_id=brand.id,
            channel=ConversationChannel.WHATSAPP,last_customer_message_at=live.utcnow())
        plain=Conversation(id=uuid4(),customer_id=customer.id,channel_id=channel.id,brand_id=brand.id,
            channel=ConversationChannel.WHATSAPP)
        db.add_all([conv,plain]);await db.flush()
        session=Session(id=uuid4(),conversation_id=conv.id,brand_id=brand.id,channel_id=channel.id,
            state=initial_state(uuid4().hex[:12]),status='active')
        db.add(session);await db.commit()
        cid,sid,plain_id,first_id,second_id=conv.id,session.id,plain.id,first.id,second.id
    async with async_session_maker() as db:
        assert await live.human_takeover(db,cid,agent_id=first_id,reason='agent_reply')
        await db.commit()
        conv=await db.get(Conversation,cid)
        assert conv.assigned_to_id==first_id and conv.assigned_at is not None
        assigned_at=conv.assigned_at
        original_events=list(await db.scalars(select(Event.id).where(Event.session_id==sid)))
    async with async_session_maker() as db:
        assert await live.human_takeover(db,cid,agent_id=second_id,reason='agent_reply')
        await db.commit()
        assert (await db.get(Conversation,cid)).assigned_to_id==first_id
        assert (await db.get(Conversation,cid)).assigned_at==assigned_at
        session=await db.get(Session,sid)
        assert session.status=='handoff' and session.state['suppression'] is True
        events=list(await db.scalars(select(Event).where(Event.session_id==sid)))
        new_events=[event for event in events if event.id not in original_events]
        assert len(new_events)==1
        assert new_events[0].details['agent_id']==str(second_id)
        # The same owner may continue; non-flow inbox behavior stays unchanged.
        assert await live.human_takeover(db,cid,agent_id=first_id,reason='agent_reply')
        assert await live.human_takeover(db,plain_id,agent_id=second_id,reason='agent_reply') is False
        await db.commit()
        assert (await db.get(Conversation,plain_id)).assigned_to_id is None
    await engine.dispose()
