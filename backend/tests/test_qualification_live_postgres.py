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
        language=rows[0]
        assert (await db.execute(select(Message).where(Message.whatsapp_message_id==language.provider_message_id, Message.conversation_id==cid))).scalar_one()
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
    await engine.dispose()
