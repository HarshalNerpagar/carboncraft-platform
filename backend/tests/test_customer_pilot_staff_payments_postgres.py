"""Reviewed staff-native checkout: real PostgreSQL, synthetic provider only."""
import asyncio
from dataclasses import asdict
from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4
from unittest.mock import AsyncMock

import pytest
from fastapi import HTTPException
from sqlalchemy import select, func

from app.core.database import async_session_maker
from app.models import Agent, Channel, Conversation, Customer, Message, MessageType, SenderType
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotOutbound as Outbound
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.models.order import Order, OrderStatus, PaymentStatus, CardType, ServiceType
from app.models.payment import Payment, TransactionStatus
from app.services import customer_pilot as live, customer_pilot_collaboration as staff
from app.services import customer_pilot_staff_actions as actions, customer_pilot_staff_payments as payments
from app.services.customer_pilot_policy import QuoteSpec, compute_quote
from test_customer_pilot_postgres import pilot, _ISOLATED, enable_test_payments
from test_customer_pilot_collaboration_postgres import prepare_chat

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')]
SPEC = dict(tier='classic', custom=True, service='full', pickup=False, discount=0, payment_plan='advance')


async def chat(pilot, monkeypatch, *, words='qr dalo', formal=False, trust_reply=False, pickup=False):
    cid, actor = await prepare_chat(pilot)
    enable_test_payments(pilot)
    pilot.cfg['production_orders'] = True
    pilot.cfg['native_payment']['deferred_address_ready'] = True
    from app.services import customer_pilot_receipt_notification
    monkeypatch.setattr(customer_pilot_receipt_notification, 'notify_verified_payment', AsyncMock())
    spec = QuoteSpec.model_validate(SPEC | {'pickup': pickup})
    quote = compute_quote(spec)
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        run = await db.scalar(select(Run).where(Run.session_id == session.id))
        run.status, run.quote, run.proposal = 'sent', asdict(quote) | {'spec': spec.model_dump()}, {}
        source_id = run.id
        pilot.cfg['native_payment']['phone_number_id'] = (await db.get(Channel, pilot.channel_id)).phone_number_id
        provider = 'synthetic.sent.' + uuid4().hex
        text = f'Total ₹{quote.total_paise / 100:,.0f}. Pay ₹{quote.pay_now_paise / 100:,.0f} advance. Shall I send the payment request?'
        seller = Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.AI,
            message_type=MessageType.TEXT, content=text, whatsapp_message_id=provider, created_at=live.now())
        db.add(seller)
        db.add(Outbound(id=uuid4(), run_id=run.id, ordinal=0, status='sent', provider_id=provider,
            payload={'type': 'text', 'text': {'body': text}, **({'_payment_offer': str(run.id)} if formal else {})}))
        session.owner, session.status, session.last_reply_at = 'human', 'paused', seller.created_at
        conv = await db.get(Conversation, cid)
        conv.assigned_to_id = actor.id
        await db.commit()
        target_id = seller.id
        if trust_reply:
            trust = Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.AGENT, agent_id=actor.id,
                message_type=MessageType.TEXT, content='You can see our previous work in the guide.',
                whatsapp_message_id='synthetic.trust.'+uuid4().hex, created_at=live.now())
            db.add(trust)
            await db.commit()
            target_id = trust.id
    _, mid = await pilot.incoming(cid, words)
    if trust_reply:
        async with async_session_maker() as db:
            message = await db.get(Message, mid)
            message.reply_to_message_id = target_id
            await db.commit()
    return cid, actor, source_id, mid


async def prepare(pilot, cid, actor, *, kind='explicit_request', order_number=None, override=None, expected_status="ready"):
    async with async_session_maker() as db:
        entry = await staff.create(db, cid, actor, 'draft', 'Send the customer the advance request. They already asked for the QR.', uuid4().hex)
        job = await staff.claim(db)
        assert 'staff_payment_context' in job['prompt']
        conv = await db.get(Conversation, cid)
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        ctx = await payments.context(db, conv, session)
        decision = {'kind': kind, 'quote_run_id': ctx['quote']['quote_run_id'],
            'message_ids': [m['id'] for m in ctx['customer_messages']]} if ctx and ctx.get('quote') else None
        reply = {'answer': 'Preparing the requested advance.', 'draft': '', 'next_actions': [],
            'action_request': {'kind': 'send_advance_request', 'order_number': order_number, 'amount_paise': None},
            'payment_decision': decision}
        if override:
            override(reply)
        outcome = await staff.complete(db, UUID(job['id']), job['lease_token'], reply)
        if outcome['status'] == 'queued' and expected_status == 'needs_information':
            retry = await staff.claim(db)
            assert retry['id'] == job['id'] and 'preparation_recovery' in retry['prompt']
            outcome = await staff.complete(db, UUID(retry['id']), retry['lease_token'], reply)
        assert outcome == {'status': expected_status}
        return UUID(entry['id'])


async def execute(cid, actor, eid):
    async with async_session_maker() as db:
        return await actions.execute(db, cid, await db.get(Agent, actor.id), eid)


@pytest.mark.parametrize('words', ['qr dalo', 'Apka qr bejo do', 'scanner send karo', 'yes send'])
async def test_prepare_then_approve_one_native_request_preserves_human_owner(pilot, monkeypatch, words):
    cid, actor, source, _ = await chat(pilot, monkeypatch, words=words)
    eid = await prepare(pilot, cid, actor)
    async with async_session_maker() as db:
        row = await db.get(Entry, eid)
        assert row.result['action_preview']['amount_inr'] == '1000'
        assert row.result['action_preview']['total_inr'] == '4499'
        assert row.result['action_preview']['balance_after_inr'] == '3499'
        assert not await db.scalar(select(Order).where(Order.conversation_id == cid))
        before = (await db.get(Run, source)).proposal.copy()
    assert not pilot.sent
    assert await execute(cid, actor, eid) == {'status': 'completed'}
    assert len(pilot.sent) == 1
    payload = pilot.sent[0]
    assert payload['type'] == 'interactive' and payload['interactive']['action']['name'] == 'review_and_pay'
    assert payload['interactive']['action']['parameters']['total_amount']['value'] == 100000
    assert not any(key.startswith('_') for key in payload)
    async with async_session_maker() as db:
        order = await db.scalar(select(Order).where(Order.conversation_id == cid))
        payment = await db.scalar(select(Payment).where(Payment.order_id == order.id))
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        assert (order.status, order.total_paid, payment.status) == (OrderStatus.PENDING, 0, TransactionStatus.PENDING)
        assert (session.owner, session.status) == ('human', 'paused')
        assert (await db.get(Conversation, cid)).assigned_to_id == actor.id
        assert payment.gateway_response['pilot']['quote_run_id'] == str(source)
        assert payment.gateway_response['staff_request']['entry_id'] == str(eid)
        assert (await db.get(Run, source)).proposal == before
        row = await db.get(Entry, eid)
        assert row.result['notifications'][0]['provider_id']
        state = await staff.overview(db, cid, actor)
        assert '_payment_payload' not in next(e for e in state['entries'] if str(e['id']) == str(eid))['result']
    assert await execute(cid, actor, eid) == {'status': 'completed'}
    assert len(pilot.sent) == 1


@pytest.mark.parametrize('formal,trust', [(True,False), (False,True)])
async def test_accept_offer_or_explicit_request_quoting_trust_answer(pilot, monkeypatch, formal, trust):
    cid, actor, _, _ = await chat(pilot, monkeypatch, words='yes' if formal else 'qr dalo', formal=formal, trust_reply=trust)
    eid = await prepare(pilot, cid, actor, kind='accept_offer' if formal else 'explicit_request')
    assert await execute(cid, actor, eid) == {'status': 'completed'}


async def test_redundant_mira_reply_does_not_erase_requested_payment(pilot, monkeypatch):
    cid, actor, _, _ = await chat(pilot, monkeypatch)
    async with async_session_maker() as db:
        db.add(Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.AI, message_type=MessageType.TEXT,
            content='Should I send the payment request?', created_at=live.now()))
        (await db.scalar(select(Session).where(Session.conversation_id == cid))).last_reply_at = live.now()
        await db.commit()
    eid = await prepare(pilot, cid, actor)
    assert await execute(cid, actor, eid) == {'status': 'completed'}


@pytest.mark.parametrize('guard', ['media','wrong_quote','missing_burst','amount','named_order','unbound_yes','failed_quote'])
async def test_invalid_evidence_cannot_prepare_or_create_commercial_records(pilot, monkeypatch, guard):
    cid, actor, source, mid = await chat(pilot, monkeypatch)
    async with async_session_maker() as db:
        m = await db.get(Message, mid)
        if guard == 'media': m.message_type = MessageType.IMAGE
        seller = await db.scalar(select(Message).where(Message.conversation_id == cid, Message.sender_type == SenderType.AI))
        if guard == 'failed_quote': seller.failed_at = live.now()
        await db.commit()
    def override(reply):
        if guard == 'wrong_quote': reply['payment_decision']['quote_run_id'] = str(uuid4())
        if guard == 'missing_burst': reply['payment_decision']['message_ids'] = [str(uuid4())]
        if guard == 'amount': reply['action_request']['amount_paise'] = 100
    eid = await prepare(pilot, cid, actor, expected_status='needs_information', kind='accept_offer' if guard == 'unbound_yes' else 'explicit_request',
        order_number='OTHER-001' if guard == 'named_order' else None, override=override)
    async with async_session_maker() as db:
        row = await db.get(Entry, eid)
        assert not row.result.get('action_preview')
        assert not await db.scalar(select(Order).where(Order.conversation_id == cid))
    assert not pilot.sent


async def test_concurrent_review_approval_sends_once(pilot, monkeypatch):
    cid, actor, _, _ = await chat(pilot, monkeypatch)
    eid = await prepare(pilot, cid, actor)
    results = await asyncio.gather(*[execute(cid, actor, eid) for _ in range(3)])
    assert all(v['status'] in {'executing','completed'} for v in results)
    assert len(pilot.sent) == 1
    async with async_session_maker() as db:
        assert await db.scalar(select(func.count()).select_from(Order).where(Order.conversation_id == cid)) == 1


@pytest.mark.parametrize('rejection', [False,True])
async def test_uncertain_or_rejected_provider_result_never_retries(pilot, monkeypatch, rejection):
    cid, actor, _, _ = await chat(pilot, monkeypatch)
    eid = await prepare(pilot, cid, actor)
    if rejection: pilot.rejection = {'error': {'code': 1}}
    else: pilot.fail = True
    assert await execute(cid, actor, eid) == {'status': 'action_review_needed'}
    assert await execute(cid, actor, eid) == {'status': 'action_review_needed'}
    assert len(pilot.sent) == 1
    async with async_session_maker() as db:
        row = await db.get(Entry, eid)
        assert row.result['notifications'][0]['status'] == ('rejected' if rejection else 'unknown')
        assert (await db.get(Conversation, cid)).needs_attention


@pytest.mark.parametrize('change', ['inbound','phone','price','paid'])
async def test_changes_after_review_are_blocked_before_any_send(pilot, monkeypatch, change):
    cid, actor, _, _ = await chat(pilot, monkeypatch)
    eid = await prepare(pilot, cid, actor)
    if change == 'inbound':
        await pilot.incoming(cid, 'Wait, I paid already')
    else:
        async with async_session_maker() as db:
            conv = await db.get(Conversation, cid)
            if change == 'phone': (await db.get(Customer, conv.customer_id)).phone = '+917' + str(uuid4().int)[:9]
            elif change == 'price':
                run = await db.scalar(select(Run).where(Run.session_id == (await db.scalar(select(Session).where(Session.conversation_id == cid))).id))
                run.quote = dict(run.quote) | {'spec': SPEC | {'custom': False}}
            else:
                order = Order(id=uuid4(), order_number='PAID-'+uuid4().hex[:8], customer_id=conv.customer_id,
                    brand_id=conv.brand_id, conversation_id=cid, amount=4499, subtotal=4499, advance_amount=1000,
                    advance_paid=1000, balance_paid=0, discount=0, payment_status=PaymentStatus.ADVANCE_PAID,
                    status=OrderStatus.CONFIRMED, currency='INR', market='IN', shipping_country='IN', card_type=CardType.CUSTOM)
                db.add(order)
            await db.commit()
    with pytest.raises(HTTPException): await execute(cid, actor, eid)
    assert not pilot.sent


async def test_existing_exact_unpaid_order_reused_and_pickup_in_advance(pilot, monkeypatch):
    cid, actor, _, _ = await chat(pilot, monkeypatch, pickup=True)
    async with async_session_maker() as db:
        conv = await db.get(Conversation, cid)
        order = Order(id=uuid4(), order_number='REUSE-'+uuid4().hex[:8], customer_id=conv.customer_id,
            brand_id=conv.brand_id, conversation_id=cid, amount=4899, subtotal=4899, advance_amount=1400,
            advance_paid=0, balance_paid=0, discount=0, payment_status=PaymentStatus.PENDING,
            status=OrderStatus.PENDING, currency='INR', market='IN', shipping_country='IN', pickup_requested=True,
            service_type=ServiceType.FULL_SERVICE, card_type=CardType.CUSTOM)
        db.add(order)
        await db.commit()
        oid, number = order.id, order.order_number
    eid = await prepare(pilot, cid, actor, order_number=number)
    assert await execute(cid, actor, eid) == {'status': 'completed'}
    async with async_session_maker() as db:
        assert await db.scalar(select(func.count()).select_from(Order).where(Order.conversation_id == cid)) == 1
        payment = await db.scalar(select(Payment).where(Payment.order_id == oid))
        assert payment.amount == Decimal('1400')
    assert pilot.sent[0]['interactive']['action']['parameters']['total_amount']['value'] == 140000


async def test_private_review_native_payment_and_verified_receipt_form_end_to_end(pilot, monkeypatch):
    """The preparing teammate and approving admin can be different people."""
    from app.models import AgentRole
    from app.services import customer_pilot_receipt_notification as receipt
    from app.services.whatsapp_payment_service import WhatsAppPaymentService
    notify = receipt.notify_verified_payment
    cid, author, source_id, _ = await chat(pilot, monkeypatch, words='Apka qr bejo do')
    monkeypatch.setattr(receipt, 'notify_verified_payment', notify)
    monkeypatch.setattr(receipt, 'claim_details_template', AsyncMock(return_value=True))
    eid = await prepare(pilot, cid, author)
    async with async_session_maker() as db:
        approver = Agent(id=uuid4(), email=uuid4().hex+'@invalid.test', password_hash='unused',
            name='Approving admin', role=AgentRole.ADMIN, is_active=True)
        db.add(approver)
        await db.commit()
    assert not pilot.sent
    assert await execute(cid, approver, eid) == {'status': 'completed'}
    assert len(pilot.sent) == 1 and pilot.sent[0]['type'] == 'interactive'
    async with async_session_maker() as db:
        entry = await db.get(Entry, eid)
        assert entry.actor_id == author.id and entry.result['executed_by'] == str(approver.id)
        payment_id = UUID(entry.result['payment_id'])
        payment = await db.get(Payment, payment_id)
        assert payment.status == TransactionStatus.PENDING and payment.verified_at is None
        assert payment.gateway_response['staff_request']['actor_id'] == str(approver.id)
        assert payment.gateway_response['pilot']['quote_run_id'] == str(source_id)
        reference = payment.bank_reference
        phone_id = (await db.get(Channel, pilot.channel_id)).phone_number_id
    async def pay():
        async with async_session_maker() as db:
            return await WhatsAppPaymentService(db).process_payment_webhook(reference_id=reference,
                transaction_id='synthetic-staff-e2e-'+str(payment_id), status='success', amount_paise=100000,
                currency='INR', phone_number_id=phone_id)
    assert (await pay())['success']
    assert [p['type'] for p in pilot.sent] == ['interactive', 'text', 'template']
    assert pilot.sent[-1]['template']['name'] == 'card_details_request_v3'
    assert (await pay())['duplicate']
    assert len(pilot.sent) == 3
    async with async_session_maker() as db:
        await notify(db, payment_id)
        payment = await db.get(Payment, payment_id, populate_existing=True)
        order = await db.get(Order, payment.order_id)
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        # Secure details submission confirms the order; receipt alone does not start fulfilment.
        assert order.status == OrderStatus.PENDING and order.payment_status == PaymentStatus.ADVANCE_PAID
        assert order.advance_paid == 1000 and order.balance_due == 3499
        assert payment.status == TransactionStatus.SUCCESS and payment.verified_at
        assert payment.gateway_response['receipt_notification']['status'] == 'sent'
        receipt_run = await db.get(Run, UUID(payment.gateway_response['receipt_notification']['run_id']))
        assert receipt_run.proposal['_staff_payment_receipt_entry_id'] == str(eid)
        assert (session.owner, session.status) == ('human', 'paused')
        assert (await db.get(Conversation, cid)).assigned_to_id == author.id
        assert await db.scalar(select(func.count()).select_from(Order).where(Order.conversation_id == cid)) == 1
    assert len(pilot.sent) == 3


@pytest.mark.parametrize('guard', [None, 'customer', 'other_chat', 'future', 'failed', 'not_latest', 'omitted_question', 'missing_burst'])
async def test_staff_payment_question_binds_full_acceptance_burst(pilot, monkeypatch, guard):
    cid, actor, source, mid = await chat(pilot, monkeypatch, words='How long does it take?', formal=True, pickup=True)
    async with async_session_maker() as db:
        question = Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.AGENT,
            agent_id=actor.id, message_type=MessageType.TEXT, created_at=live.now(),
            content='We estimate 7–10 days. If that works, shall I send the advance QR?')
        db.add(question); await db.commit(); qid = question.id
    await pilot.incoming(cid, 'Yeah')
    await pilot.incoming(cid, "But don't disappoint me with the output")
    await pilot.incoming(cid, 'If it is good I will refer my family')
    async with async_session_maker() as db:
        q = await db.get(Message, qid)
        if guard == 'customer': q.sender_type = SenderType.CUSTOMER
        if guard == 'other_chat':
            other, _ = await prepare_chat(pilot)
            q.conversation_id = other
        if guard == 'future': q.created_at = live.now() + timedelta(seconds=5)
        if guard == 'failed': q.failed_at = live.now()
        if guard == 'not_latest':
            db.add(Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.AGENT,
                agent_id=actor.id, message_type=MessageType.TEXT, created_at=q.created_at+timedelta(microseconds=1),
                content='Is the design correct?'))
        await db.commit()
    def override(reply):
        reply['payment_decision']['payment_question_message_id'] = None if guard == 'omitted_question' else str(qid)
        if guard == 'missing_burst': reply['payment_decision']['message_ids'].pop()
    eid = await prepare(pilot, cid, actor, kind='accept_offer', override=override,
        expected_status='needs_information' if guard else 'ready')
    async with async_session_maker() as db:
        row = await db.get(Entry, eid)
        if not guard:
            assert row.result['action_preview']['amount_inr'] == '1400'
            assert row.result['action_preview']['total_inr'] == '4899'
            assert row.result['action_preview']['evidence']['payment_question_message_id'] == str(qid)
        elif guard in {'omitted_question', 'not_latest', 'failed', 'missing_burst'}:
            assert row.result['preparation_failure']['stage'] == 'payment_evidence'
            assert 'agreed terms and complete' not in row.result['answer']
        assert await db.scalar(select(func.count()).select_from(Payment).join(Order).where(Order.conversation_id == cid)) == 0


async def test_private_binding_repair_reuses_request_and_never_sends(pilot, monkeypatch):
    cid, actor, source, mid = await chat(pilot, monkeypatch, words='Yeah', formal=True)
    async with async_session_maker() as db:
        entry = await staff.create(db, cid, actor, 'draft', 'Send the payment QR', uuid4().hex)
        job = await staff.claim(db)
        value = {'answer': 'Prepare QR', 'draft': '', 'next_actions': [],
            'action_request': {'kind': 'send_advance_request', 'order_number': None, 'amount_paise': None},
            'payment_decision': {'kind': 'accept_offer', 'quote_run_id': str(uuid4()), 'message_ids': [str(mid)]}}
        assert await staff.complete(db, UUID(job['id']), job['lease_token'], value) == {'status': 'queued'}
        retry = await staff.claim(db)
        assert retry['id'] == entry['id']
        assert 'quote_superseded_or_wrong' in retry['prompt']
        value['payment_decision']['quote_run_id'] = str(source)
        assert await staff.complete(db, UUID(retry['id']), retry['lease_token'], value) == {'status': 'ready'}
        row = await db.get(Entry, UUID(entry['id']))
        assert len(row.result['_preparation_recovery']) == 1
        assert row.result['action_preview']['amount_inr'] == '1000'
    assert not pilot.sent
