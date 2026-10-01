"""Explicit checkout intent and real ownership projection. Synthetic providers only."""
from datetime import timedelta
from uuid import UUID, uuid4
import pytest
from sqlalchemy import select
from fastapi import HTTPException
from app.core.database import async_session_maker
from app.models import Agent, AgentRole, Channel, Conversation, Message, SenderType, Order, Payment
from app.models.customer_pilot import PilotRun as Run, PilotSession as Session
from app.services import customer_pilot as live
from app.services.customer_pilot_handler import handler
from test_customer_pilot_postgres import pilot, proposal, _ISOLATED, enable_test_payments, payment_offer

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')]
SPEC = dict(tier='classic', custom=True, service='full', pickup=False, discount=0, payment_plan='advance')
QUOTE = 'Your customised metal card with full service costs *₹4,499*.\nPay *₹1,000* advance to confirm. The remaining amount is due when your card is ready.'

async def checkout_chat(pilot, *, human=True, quote=QUOTE):
    enable_test_payments(pilot)
    pilot.cfg['native_payment']['deferred_address_ready'] = True
    cid = await pilot.conversation()
    await pilot.incoming(cid, 'How much for my custom design with full service?')
    job = await pilot.claim()
    result = await pilot.complete(job, proposal(reply='Full service. {{quote_total}}', quote=SPEC))
    assert result['status'] == 'sent'
    async with async_session_maker() as db:
        pilot.cfg['native_payment']['phone_number_id'] = (await db.get(Channel, pilot.channel_id)).phone_number_id
        actor = Agent(id=uuid4(),email=uuid4().hex+'@invalid.test',password_hash='unused',name='Test teammate',role=AgentRole.ADMIN,is_active=True)
        db.add(actor)
        row = await db.scalar(select(Message).where(Message.conversation_id==cid, Message.sender_type==SenderType.AI).order_by(Message.created_at.desc()).limit(1))
        if human:
            row = Message(id=uuid4(),conversation_id=cid,content=quote,sender_type=SenderType.AGENT,agent_id=actor.id,
                whatsapp_message_id='wamid.staff.'+uuid4().hex,created_at=live.now())
            db.add(row)
        else:
            row.content = quote
        await db.commit()
        return cid, actor, row.id

async def requests(pilot):
    return [p for p in pilot.sent if p.get('interactive', {}).get('type') == 'order_details']

@pytest.mark.parametrize('human', [True, False])
@pytest.mark.parametrize('words', ['Ok send me the payment interface', 'Could you please send me the WhatsApp payment request?', 'Payment link bhej do'])
async def test_explicit_request_uses_sent_quote_without_another_confirmation(pilot,human,words):
    cid,_,mid = await checkout_chat(pilot,human=human)
    await pilot.incoming(cid,words)
    job = await pilot.claim()
    await pilot.complete(job,proposal(reply='I can help with your advance.',quote=SPEC,payment_offer=True))
    assert len(await requests(pilot))==1
    assert 'Shall I' not in pilot.sent[-1]['interactive']['body']['text']
    assert pilot.sent[-1]['interactive']['action']['parameters']['total_amount']['value']==100000
    async with async_session_maker() as db:
        run=await db.get(Run,UUID(job['id']))
        assert run.proposal['_payment_consent']['quote_message_id']==str(mid)
        order=await db.scalar(select(Order).where(Order.conversation_id==cid))
        assert int(order.amount)==4499 and int(order.advance_paid)==0
        payment=await db.scalar(select(Payment).where(Payment.order_id==order.id))
        assert payment.gateway_response['dispatch_state']=='sent'
    await pilot.incoming(cid,'Please send the payment link')
    assert await pilot.claim() is None  # Existing-request notice also avoids inference.
    assert len(await requests(pilot))==1

@pytest.mark.parametrize('guard', ['changed_quote','changed_terms','unquoted_yes','failed_quote','old_quote','wrong_reply','late_inbound','burst_change','no_staff_author','reversed_amounts','missing_advance'])
async def test_unagreed_or_undelivered_terms_keep_review(pilot,guard):
    cid,_,mid=await checkout_chat(pilot)
    words='Ok send me the payment interface';spec=SPEC.copy()
    if guard=='changed_quote':spec['custom']=False
    if guard=='changed_terms':words='Send payment link but change to self-transfer'
    if guard=='unquoted_yes':words='yes'
    async with async_session_maker() as db:
        seller=await db.get(Message,mid)
        if guard=='failed_quote':seller.failed_at=live.now()
        if guard=='old_quote':seller.created_at=live.now()-timedelta(hours=2)
        if guard=='no_staff_author':seller.agent_id=None
        if guard=='reversed_amounts':seller.content='Full service costs ₹1,000. Pay ₹4,499 advance.'
        if guard=='missing_advance':seller.content='Full service costs ₹4,499.'
        await db.commit()
    if guard=='burst_change':await pilot.incoming(cid,'Change to self-transfer first')
    _,incoming=await pilot.incoming(cid,words)
    async with async_session_maker() as db:
        m=await db.get(Message,incoming)
        if guard=='wrong_reply':m.reply_to_whatsapp_id='wamid.some.other.message'
        if guard=='late_inbound':m.provider_sent_at=live.now()-timedelta(minutes=5)
        await db.commit()
    await pilot.complete(await pilot.claim(),proposal(reply='Please review.',quote=spec,payment_offer=True))
    assert not await requests(pilot)
    async with async_session_maker() as db:
        assert not await db.scalar(select(Order).where(Order.conversation_id==cid))

@pytest.mark.parametrize('words', ['Ok send me the payment interface','Can you send me the payment link?'])
async def test_formal_offer_shortcut_needs_no_model(pilot,words):
    enable_test_payments(pilot);cid=await pilot.conversation()
    async with async_session_maker() as db:
        pilot.cfg['native_payment']['phone_number_id']=(await db.get(Channel,pilot.channel_id)).phone_number_id
    await payment_offer(pilot,cid)
    await pilot.incoming(cid,words)
    assert await pilot.claim() is None
    assert len(await requests(pilot))==1

async def test_handler_tracks_actual_controls_and_read_only(pilot):
    cid,actor,_=await checkout_chat(pilot)
    async with async_session_maker() as db:
        session=await db.scalar(select(Session).where(Session.conversation_id==cid))
        conv=await db.get(Conversation,cid)
        assert (await handler(db,cid,actor))['state']=='mira'
        session.owner,session.status='human','paused';await db.flush()
        assert (await handler(db,cid,actor))['state']=='paused'
        conv.assigned_to_id=actor.id;await db.flush()
        h=await handler(db,cid,actor);assert h['state']=='human' and h['assigned_to']==actor.name
        session.owner,session.status='legacy','fallback';await db.flush()
        assert (await handler(db,cid,actor))['state']=='flow'
        session.owner,session.status='pilot','active';await db.flush()
        pilot.cfg['runtime_health']={'state':'usage_limit','cooldown_until':int(live.now().timestamp())+300}
        assert (await handler(db,cid,actor))['state']=='unavailable'
        pilot.cfg['enabled']=False
        assert (await handler(db,cid,actor))['state']=='paused'
        session.status='stopped';await db.flush()
        assert (await handler(db,cid,actor))['label']=='Mira stopped'
        assert session.owner=='pilot' and session.status=='stopped'
        actor.is_active=False
        with pytest.raises(HTTPException):await handler(db,cid,actor)

async def test_unenrolled_chat_does_not_pretend_to_be_mira(pilot):
    cid,actor,_=await checkout_chat(pilot)
    other=await pilot.conversation(allowed=False)
    async with async_session_maker() as db:
        assert (await handler(db,other,actor))['state']=='unassigned'

async def test_direct_production_advance_defers_address_and_no_second_charge_after_unknown(pilot):
    cid,_,_=await checkout_chat(pilot)
    pilot.cfg.update(mode='production',production_enabled=True,production_orders=True)
    await pilot.incoming(cid,'Ok send me the payment interface')
    pilot.fail=True  # Provider may have accepted it; do not retry automatically.
    assert (await pilot.complete(await pilot.claim(),proposal(reply='Ready for your advance.',quote=SPEC,payment_offer=True)))['status']=='unknown'
    assert len(await requests(pilot))==1
    async with async_session_maker() as db:
        order=await db.scalar(select(Order).where(Order.conversation_id==cid))
        payment=await db.scalar(select(Payment).where(Payment.order_id==order.id))
        session=await db.scalar(select(Session).where(Session.conversation_id==cid))
        assert not order.flagged_for_review and order.shipping_address is None and order.advance_paid==0
        assert payment.gateway_response['pilot']['production_order'] is True
        assert payment.gateway_response['dispatch_state']=='unknown' and session.owner=='human'
    await pilot.incoming(cid,'Send payment link')
    assert await pilot.claim() is None and len(await requests(pilot))==1


async def test_yes_to_teammate_payment_question_is_actionable(pilot):
    cid,_,_=await checkout_chat(pilot,quote=QUOTE+'\nShall I send the WhatsApp payment request?')
    await pilot.incoming(cid,'yes')
    await pilot.complete(await pilot.claim(),proposal(reply='Ready for the advance.',quote=SPEC,payment_offer=True))
    assert len(await requests(pilot))==1
