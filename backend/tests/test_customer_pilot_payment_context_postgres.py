"""Real delayed private-task timeline and state freshness, no live sends."""
from datetime import timedelta
from uuid import uuid4, UUID
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select
from fastapi import HTTPException
from app.core.database import async_session_maker
from app.models import Conversation, Message, MessageType, SenderType
from app.models.customer_pilot import PilotRun as Run, PilotSession as Session
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.services import customer_pilot as live, customer_pilot_collaboration as staff
from app.services import customer_pilot_staff_payments as payments
from app.services.customer_pilot_payments import request_delivery_context
from test_customer_pilot_postgres import pilot, _ISOLATED, proposal
from test_customer_pilot_staff_payments_postgres import chat, prepare, execute
from test_customer_pilot_payment_intent_postgres import source_quote, draft, native_requests

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')]


@pytest.mark.parametrize('delay', [61, 120])
async def test_real_delayed_staff_request_keeps_original_consent_and_deadline(pilot, monkeypatch, delay):
    cid, actor, source, mid = await chat(pilot, monkeypatch, words='Okk', formal=True, pickup=True)
    async with async_session_maker() as db:
        quote_message = await db.scalar(select(Message).where(Message.conversation_id == cid,
            Message.sender_type == SenderType.AI).order_by(Message.created_at.desc()))
        (await db.get(Message, mid)).reply_to_message_id = quote_message.id
        db.add(Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.AI, message_type=MessageType.TEXT,
            content='Shall I send the WhatsApp payment request?', created_at=live.now()))
        db.add(Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.AGENT, message_type=MessageType.TEXT,
            content='Did you get the request?', agent_id=actor.id, created_at=live.now()))
        await db.commit()
        original_deadline = (await db.get(Conversation,cid)).last_customer_message_at + timedelta(hours=23)
    later = live.now() + timedelta(minutes=delay)
    monkeypatch.setattr(live, 'now', lambda: later)
    eid = await prepare(pilot, cid, actor, kind='accept_offer')
    async with async_session_maker() as db:
        row = await db.get(Entry,eid)
        review = row.result['action_preview']
        assert (review['amount_inr'],review['total_inr'],review['balance_after_inr']) == ('1400','4899','3499')
        assert review['authorization_expires_at'] == original_deadline.isoformat()
        assert review['quote_run_id'] == str(source)
        assert len(review['evidence']['review_message_ids']) == 4
        assert await request_delivery_context(db,await db.get(Conversation,cid)) == {
            'state':'not_created','request_sent':False,'delivery_confirmed':False}
    assert await execute(cid,actor,eid) == {'status':'completed'}
    assert len(pilot.sent) == 1
    async with async_session_maker() as db:
        sent = await request_delivery_context(db,await db.get(Conversation,cid))
        assert sent['request_sent'] and not sent['delivery_confirmed']


@pytest.mark.parametrize('words', ['Send QR now, I will pay later', 'But yes, send the same payment request',
    'No change in the design, send payment', 'Kal pay karunga, QR abhi bhejo'])
async def test_semantic_send_now_is_not_vetoed_by_isolated_words(pilot,words):
    cid,_,_ = await source_quote(pilot)
    await pilot.incoming(cid,words)
    job = await pilot.claim()
    assert (await pilot.complete(job,await draft(pilot,job)))['status'] == 'sent'
    assert len(native_requests(pilot)) == 1


async def test_autonomous_unchanged_quote_after_two_hours(pilot, monkeypatch):
    cid,_,_ = await source_quote(pilot)
    later = live.now() + timedelta(hours=2)
    monkeypatch.setattr(live,'now',lambda:later)
    await pilot.incoming(cid,'QR bhej do')
    job = await pilot.claim()
    assert (await pilot.complete(job,await draft(pilot,job)))['status'] == 'sent'
    assert len(native_requests(pilot)) == 1


async def test_provider_second_precision_is_not_a_delayed_acceptance(pilot):
    cid,_,qid = await source_quote(pilot,formal=True)
    _,mid = await pilot.incoming(cid,'Okk')
    async with async_session_maker() as db:
        quote = await db.get(Message,qid)
        message = await db.get(Message,mid)
        message.provider_sent_at = quote.created_at.replace(microsecond=0)
        message.reply_to_message_id = qid
        await db.commit()
    job=await pilot.claim()
    assert (await pilot.complete(job,await draft(pilot,job,kind='accept_offer')))['status']=='sent'
    assert len(native_requests(pilot))==1


async def test_legacy_fastpath_does_not_reject_unchanged_terms_after_one_hour(pilot,monkeypatch):
    cid,_,_ = await source_quote(pilot,formal=True)
    later=live.now()+timedelta(hours=2)
    monkeypatch.setattr(live,'now',lambda:later)
    await pilot.incoming(cid,'yes')
    assert await pilot.claim() is None
    assert len(native_requests(pilot))==1


@pytest.mark.parametrize('reason', ['closed_window','stopped','reset','failed_quote'])
async def test_structural_unavailability_is_specific_and_never_requests_internal_ids(pilot, monkeypatch, reason):
    cid,actor,_,_ = await chat(pilot,monkeypatch)
    async with async_session_maker() as db:
        conv = await db.get(Conversation,cid)
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        if reason == 'closed_window': conv.last_customer_message_at = live.now()-timedelta(hours=24)
        if reason == 'stopped': session.status='stopped'
        if reason == 'reset': pilot.cfg['context_resets']={str(session.id):live.now().isoformat()}
        if reason == 'failed_quote':
            message = await db.scalar(select(Message).where(Message.conversation_id == cid,Message.sender_type == SenderType.AI))
            message.failed_at=live.now()
        await db.commit()
        ctx = await payments.context(db,conv,session)
        assert ctx and not ctx['decision_allowed'] and ctx['blocker_message'] and ctx['reason']
        assert 'run_id' not in ctx['blocker_message'] and 'message_ids' not in ctx['blocker_message']
    assert not pilot.sent


async def test_staff_review_includes_intervening_human_change(pilot,monkeypatch):
    cid,actor,_,_ = await chat(pilot,monkeypatch)
    async with async_session_maker() as db:
        db.add(Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.AGENT, agent_id=actor.id,
            message_type=MessageType.TEXT, content='We have changed the order to self-transfer.',created_at=live.now()))
        await db.commit()
        c=await db.get(Conversation,cid); s=await db.scalar(select(Session).where(Session.conversation_id==cid))
        ctx=await payments.context(db,c,s)
        assert ctx['review_messages'][-1]['text']=='We have changed the order to self-transfer.'
        # The complete evidence reaches the model; the model must decline the
        # unchanged-price action. New human input after review invalidates it.
    eid=await prepare(pilot,cid,actor)
    async with async_session_maker() as db:
        db.add(Message(id=uuid4(), conversation_id=cid,sender_type=SenderType.AGENT,agent_id=actor.id,
            message_type=MessageType.TEXT,content='Actually the customer cancelled.',created_at=live.now()))
        await db.commit()
    with pytest.raises(HTTPException): await execute(cid,actor,eid)
    assert not pilot.sent


@pytest.mark.parametrize('words',['Send payment tomorrow','Nahi abhi mat bhejo','Can I use UPI?'])
async def test_nonacceptance_model_decision_has_no_payment_effect(pilot,words):
    cid,_,_ = await source_quote(pilot)
    await pilot.incoming(cid,words)
    job=await pilot.claim()
    assert (await pilot.complete(job,proposal(reply='Let me help with that.',payment_decision=None)))['status']=='sent'
    assert not native_requests(pilot)


async def test_old_inflight_payment_review_blocks_cleanly_after_upgrade(pilot,monkeypatch):
    cid,actor,_,_ = await chat(pilot,monkeypatch)
    eid=await prepare(pilot,cid,actor)
    dispatch=payments.dispatch
    monkeypatch.setattr(payments,'dispatch',AsyncMock(return_value={'status':'executing'}))
    assert await execute(cid,actor,eid)=={'status':'executing'}
    async with async_session_maker() as db:
        row=await db.get(Entry,eid)
        review=dict(row.result['action_preview'])
        review['quote_expires_at']=review.pop('authorization_expires_at')
        row.result={**row.result,'action_preview':review}
        await db.commit()
        assert (await dispatch(db,cid,actor.id,eid))['status']=='action_review_needed'
    assert not pilot.sent
