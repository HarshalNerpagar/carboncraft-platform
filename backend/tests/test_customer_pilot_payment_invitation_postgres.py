from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.core.database import async_session_maker
from app.models import Conversation, Message, MessageType, Order, Payment, SenderType
from app.models.customer_pilot import PilotOutbound as Outbound, PilotRun as Run, PilotSession as Session
from app.services import customer_pilot as live
from app.services.customer_pilot_payment_intent import invitation_context
from app.services.customer_pilot_prompt import private_base_policy
from test_customer_pilot_owner_brain import arrange, context_of
from test_customer_pilot_postgres import pilot, proposal, _ISOLATED


pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')]
SPEC = dict(tier='classic', custom=False, service='self', pickup=False, discount=0,
    payment_plan='advance', mx_variant='amex-gold')
TERMS = 'Total {{quote_total}}, booking {{quote_upfront}}, balance {{quote_balance}} before dispatch.'


async def first_invitation(pilot, monkeypatch, owner):
    conversation_id = await arrange(pilot, monkeypatch, owner=owner)
    await pilot.incoming(conversation_id, 'Amex gold self transfer price please')
    job = await pilot.claim()
    assert context_of(job)['payment_invitation_context'] == {'already_invited': False}
    result = await pilot.complete(job, proposal(reply=TERMS + ' Shall I send the payment QR?',
        quote=SPEC, payment_offer=True, payment_decision=None))
    assert result['status'] == 'sent'
    assert not any(payload.get('type') == 'image' for payload in pilot.sent)
    return conversation_id, job


async def claim_retry(pilot, job):
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        run.proposal = {**run.proposal, '_retry_due_at': (live.now() - timedelta(seconds=1)).isoformat()}
        await db.commit()
    return await pilot.claim()


@pytest.mark.parametrize('owner', [False, True])
@pytest.mark.parametrize('changes', [{}, {'service': 'full'}, {'service': 'full', 'pickup': True}])
async def test_followup_cannot_restart_the_payment_invitation(pilot, monkeypatch, owner, changes):
    conversation_id, first = await first_invitation(pilot, monkeypatch, owner)
    await pilot.incoming(conversation_id, 'Please explain the pickup and delivery option')
    job = await pilot.claim()
    invitation = context_of(job)['payment_invitation_context']
    assert invitation['already_invited'] and invitation['quote_run_id'] == first['id']
    assert invitation['quote_spec']['pickup'] is False
    sent_before = len(pilot.sent)
    result = await pilot.complete(job, proposal(reply=TERMS + ' Shall I send the payment QR?',
        quote=SPEC | changes, payment_offer=True, payment_decision=None))
    assert result['status'] == 'retry_queued' and len(pilot.sent) == sent_before
    retry = await claim_retry(pilot, job)
    assert retry['id'] == job['id']
    assert 'A new customer message is not necessarily consent' in retry['prompt']
    assert (await pilot.complete(retry, proposal(reply=TERMS,
        quote=SPEC | changes, payment_offer=False, payment_decision=None)))['status'] == 'sent'
    assert pilot.sent[-1]['type'] == 'text'
    assert 'Shall I' not in pilot.sent[-1]['text']['body']
    async with async_session_maker() as db:
        assert await db.scalar(select(Order).where(Order.conversation_id == conversation_id)) is None


@pytest.mark.parametrize('owner', [False, True])
async def test_revised_terms_still_allow_an_explicit_qr_request(pilot, monkeypatch, owner):
    conversation_id, first = await first_invitation(pilot, monkeypatch, owner)
    updated = SPEC | {'service': 'full', 'pickup': True}
    await pilot.incoming(conversation_id, 'Please include pickup and full service')
    revised_job = await pilot.claim()
    assert (await pilot.complete(revised_job, proposal(reply=TERMS, quote=updated,
        payment_offer=False, payment_decision=None)))['status'] == 'sent'
    await pilot.incoming(conversation_id, 'Please send the QR for that booking amount')
    job = await pilot.claim()
    context = context_of(job)['checkout_context']
    assert context['decision_allowed'] and context['quote']['quote_run_id'] == revised_job['id']
    assert not context['quote']['payment_question']
    decision = {'kind': 'explicit_request', 'quote_run_id': context['quote']['quote_run_id'],
        'message_ids': [message['id'] for message in context['customer_messages']]}
    result = await pilot.complete(job, proposal(reply='QR for the agreed booking amount.',
        quote=updated, payment_offer=True, payment_decision=decision))
    assert result['status'] == 'sent'
    assert sum(payload.get('type') == 'image' for payload in pilot.sent) == 1
    async with async_session_maker() as db:
        order = await db.scalar(select(Order).where(Order.conversation_id == conversation_id))
        payment = await db.scalar(select(Payment).where(Payment.order_id == order.id))
        assert int(payment.amount) == 1400 and payment.verified_at is None
        assert int(order.advance_paid) == 0


async def test_bare_ok_to_revised_price_is_not_payment_consent(pilot, monkeypatch):
    conversation_id, first = await first_invitation(pilot, monkeypatch, True)
    updated = SPEC | {'service': 'full', 'pickup': True}
    await pilot.incoming(conversation_id, 'What is the total including pickup?')
    job = await pilot.claim()
    assert (await pilot.complete(job, proposal(reply=TERMS, quote=updated,
        payment_offer=False, payment_decision=None)))['status'] == 'sent'
    await pilot.incoming(conversation_id, 'Okk')
    job = await pilot.claim()
    context = context_of(job)['checkout_context']
    decision = {'kind': 'explicit_request', 'quote_run_id': context['quote']['quote_run_id'],
        'message_ids': [message['id'] for message in context['customer_messages']]}
    sent_before = len(pilot.sent)
    result = await pilot.complete(job, proposal(reply='Sending.', quote=updated,
        payment_offer=True, payment_decision=decision))
    assert result['status'] == 'retry_queued' and len(pilot.sent) == sent_before
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        assert run.proposal['_payment_consent']['reason'] == 'affirmative_not_bound_to_payment_question'


async def test_invitation_survives_the_visible_history_window(pilot, monkeypatch):
    conversation_id, first = await first_invitation(pilot, monkeypatch, True)
    async with async_session_maker() as db:
        for index in range(45):
            db.add(Message(conversation_id=conversation_id, sender_type=SenderType.AI,
                message_type=MessageType.TEXT, content=f'Additional explanation {index}',
                whatsapp_message_id=f'explanation-{uuid4()}'))
        await db.commit()
    await pilot.incoming(conversation_id, 'Where is the workshop?')
    job = await pilot.claim()
    data = context_of(job)
    assert data['payment_invitation_context']['quote_run_id'] == first['id']
    assert not any('Shall I send' in message.get('text', '') for message in data['conversation'])


@pytest.mark.parametrize('failed', [True, False])
async def test_only_sent_nonfailed_invitation_counts(pilot, monkeypatch, failed):
    conversation_id, first = await first_invitation(pilot, monkeypatch, True)
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(first['id']))
        session = await db.get(Session, run.session_id)
        conversation = await db.get(Conversation, conversation_id)
        outbound = await db.scalar(select(Outbound).where(Outbound.run_id == run.id,
            Outbound.payload['_payment_offer'].astext == str(run.id)))
        message = await db.scalar(select(Message).where(Message.whatsapp_message_id == outbound.provider_id))
        if failed:
            message.failed_at, message.delivered_at, message.read_at = live.now(), None, None
        else:
            outbound.status = 'queued'
        await db.flush()
        assert await invitation_context(db, conversation, session) == {'already_invited': False}


async def test_context_reset_starts_a_new_invitation_scope(pilot, monkeypatch):
    conversation_id, first = await first_invitation(pilot, monkeypatch, True)
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(first['id']))
        session = await db.get(Session, run.session_id)
        conversation = await db.get(Conversation, conversation_id)
        pilot.cfg['context_resets'] = {str(session.id): (live.now() + timedelta(seconds=1)).isoformat()}
        assert await invitation_context(db, conversation, session) == {'already_invited': False}


async def test_both_brains_prioritize_answering_over_repeated_closing():
    for policy in (live.SYSTEM_PROMPT, live.OWNER_POLICY):
        assert 'PAYMENT INVITATIONS:' in policy
        assert 'A useful answer may end without a question.' in policy
        assert 'service/pickup/price changes' in policy
    assert 'A limit or a doubt goes in the same message; it never replaces the close.' not in live.OWNER_POLICY
    assert 'this reply is the close: payment_offer=true' not in live.OWNER_POLICY
    assert 'PAYMENT INVITATIONS:' not in private_base_policy(live.SYSTEM_PROMPT)
