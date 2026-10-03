"""Verified native receipts keep the staff-owned chat under staff control."""
from datetime import timedelta
from uuid import UUID, uuid4
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select

from app.core.database import async_session_maker
from app.models import Agent, AgentRole, Channel, Conversation, Message, Order, Payment, SenderType
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.services import customer_pilot as pilot_service, customer_pilot_receipt_notification as receipt
from app.services.whatsapp_payment_service import WhatsAppPaymentService
from test_customer_pilot_postgres import pilot, _ISOLATED, enable_test_payments, payment_offer

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')]


async def setup_request(pilot, monkeypatch):
    enable_test_payments(pilot)
    pilot.cfg['production_orders'] = True
    monkeypatch.setattr(receipt, 'claim_details_template', AsyncMock(return_value=True))
    cid = await pilot.conversation()
    async with async_session_maker() as db:
        channel = await db.get(Channel, pilot.channel_id)
        pilot.cfg['native_payment']['phone_number_id'] = channel.phone_number_id
    await payment_offer(pilot, cid)
    await pilot.incoming(cid, 'Confirm payment')
    assert await pilot.claim() is None
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        order = await db.scalar(select(Order).where(Order.conversation_id == cid))
        payment = await db.scalar(select(Payment).where(Payment.order_id == order.id))
        source = await db.scalar(select(Message).where(Message.conversation_id == cid,
            Message.whatsapp_message_id == payment.gateway_response['whatsapp_message_id']))
        actor = Agent(id=uuid4(), email=uuid4().hex+'@invalid.test', password_hash='unused',
            name='Synthetic admin', role=AgentRole.ADMIN, is_active=True)
        db.add(actor)
        await db.flush()
        source.agent_id, source.sender_type = actor.id, SenderType.AGENT
        session.owner, session.status = 'human', 'paused'
        entry = Entry(id=uuid4(), session_id=session.id, actor_id=actor.id, request_key=uuid4().hex,
            kind='draft', content='Send the agreed advance request.', status='completed', result={
                'action_request': {'kind':'send_advance_request'}, 'payment_id':str(payment.id),
                'executed_by':str(actor.id), 'executed_revision':session.revision,
                'notifications':[{'kind':'payment_request','status':'sent',
                    'provider_id':source.whatsapp_message_id,'message_id':str(source.id)}]})
        db.add(entry)
        payment.gateway_response = {**payment.gateway_response, 'staff_request': {
            'entry_id':str(entry.id),'actor_id':str(actor.id),'revision':session.revision}}
        await db.commit()
        return cid, session.id, entry.id, payment.id, actor.id


async def pay(pid, pilot):
    async with async_session_maker() as db:
        payment = await db.get(Payment, pid)
        channel = await db.get(Channel, pilot.channel_id)
        return await WhatsAppPaymentService(db).process_payment_webhook(
            reference_id=payment.bank_reference, transaction_id='native-test-'+str(pid),
            status='success', amount_paise=int(payment.amount*100), currency='INR',
            phone_number_id=channel.phone_number_id)


async def test_reviewed_native_request_receipt_and_form_once_without_resuming_mira(pilot, monkeypatch):
    cid, sid, eid, pid, _ = await setup_request(pilot, monkeypatch)
    before = len(pilot.sent)
    assert (await pay(pid, pilot))['success']
    assert len(pilot.sent) == before + 2
    assert pilot.sent[-1]['template']['name'] == 'card_details_request_v3'
    assert (await pay(pid, pilot))['duplicate']
    assert len(pilot.sent) == before + 2
    async with async_session_maker() as db:
        session = await db.get(Session, sid)
        assert (session.owner, session.status) == ('human','paused')
        p = await db.get(Payment, pid)
        notification = p.gateway_response['receipt_notification']
        assert notification['status'] == 'sent'
        run = await db.get(Run, UUID(notification['run_id']))
        assert run.proposal['_staff_payment_receipt_entry_id'] == str(eid)


async def test_receipt_uses_approving_actor_when_another_teammate_prepared_task(pilot, monkeypatch):
    cid, sid, eid, pid, approving_actor = await setup_request(pilot, monkeypatch)
    async with async_session_maker() as db:
        author = Agent(id=uuid4(), email=uuid4().hex+'@invalid.test', password_hash='unused',
            name='Preparing teammate', role=AgentRole.ADMIN, is_active=True)
        db.add(author)
        await db.flush()
        entry = await db.get(Entry, eid)
        entry.actor_id = author.id
        assert entry.result['executed_by'] == str(approving_actor)
        await db.commit()
    before = len(pilot.sent)
    assert (await pay(pid, pilot))['success']
    assert len(pilot.sent) == before + 2
    assert pilot.sent[-1]['template']['name'] == 'card_details_request_v3'
    async with async_session_maker() as db:
        session = await db.get(Session, sid)
        assert (session.owner, session.status) == ('human', 'paused')


@pytest.mark.parametrize('gate', ['changed_revision','stopped','window','disabled','wrong_actor','wrong_payment','unapproved','wrong_source'])
async def test_reviewed_receipt_authority_is_narrow(pilot, monkeypatch, gate):
    cid, sid, eid, pid, aid = await setup_request(pilot, monkeypatch)
    async with async_session_maker() as db:
        session, entry, payment = await db.get(Session,sid), await db.get(Entry,eid), await db.get(Payment,pid)
        if gate=='changed_revision':session.revision+=1
        if gate=='stopped':session.status='stopped'
        if gate=='window':session.last_inbound_at=pilot_service.now()-timedelta(hours=24)
        if gate=='disabled':pilot.cfg['enabled']=False
        if gate=='wrong_actor':(await db.get(Agent,aid)).is_active=False
        if gate=='wrong_payment':entry.result={**entry.result,'payment_id':str(uuid4())}
        if gate=='unapproved':entry.status='ready'
        if gate=='wrong_source':entry.result={**entry.result,'notifications':[{'kind':'payment_request','status':'sent','message_id':str(uuid4()),'provider_id':'other'}]}
        await db.commit()
    before=len(pilot.sent)
    assert (await pay(pid,pilot))['success']
    assert len(pilot.sent)==before


async def test_early_receipt_waits_for_request_message_persistence(pilot, monkeypatch):
    cid, sid, eid, pid, aid = await setup_request(pilot,monkeypatch)
    async with async_session_maker() as db:
        entry=await db.get(Entry,eid);entry.status='executing';await db.commit()
    before=len(pilot.sent)
    assert (await pay(pid,pilot))['success']
    assert len(pilot.sent)==before
    async with async_session_maker() as db:
        payment=await db.get(Payment,pid)
        assert not payment.gateway_response.get('receipt_notification')
        entry=await db.get(Entry,eid);entry.status='completed';await db.commit()
        await receipt.notify_verified_payment(db,pid)
        await receipt.notify_verified_payment(db,pid)
    assert len(pilot.sent)==before+2


async def test_receipt_unknown_send_never_retries(pilot,monkeypatch):
    cid,sid,eid,pid,aid=await setup_request(pilot,monkeypatch)
    before=len(pilot.sent);pilot.fail=True
    assert (await pay(pid,pilot))['success']
    assert len(pilot.sent)==before+1
    await pay(pid,pilot)
    assert len(pilot.sent)==before+1
    async with async_session_maker() as db:
        payment=await db.get(Payment,pid)
        assert payment.gateway_response['receipt_notification']['status']=='unknown'


async def test_stop_between_receipt_and_form_cancels_only_unsent_step(pilot,monkeypatch):
    cid,sid,eid,pid,aid=await setup_request(pilot,monkeypatch)
    async def stop_after_receipt(message, conversation):
        if 'Payment received' in message.content:
            async with async_session_maker() as db:
                conv,session=await pilot_service.lock_session(db,sid)
                session.status='stopped';session.revision+=1
                await db.commit()
    monkeypatch.setattr(pilot_service,'broadcast',stop_after_receipt)
    before=len(pilot.sent)
    assert (await pay(pid,pilot))['success']
    assert len(pilot.sent)==before+1
    assert pilot.sent[-1]['type']=='text'
    async with async_session_maker() as db:
        session=await db.get(Session,sid)
        assert (session.owner,session.status)==('human','stopped')
        payment=await db.get(Payment,pid)
        assert payment.gateway_response['receipt_notification']['status']=='cancelled'
