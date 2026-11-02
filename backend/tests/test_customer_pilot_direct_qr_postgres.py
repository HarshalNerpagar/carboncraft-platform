"""QR-first checkout against disposable PostgreSQL and synthetic WhatsApp only."""
from uuid import UUID, uuid4
from decimal import Decimal
from unittest.mock import AsyncMock
import pytest
from sqlalchemy import select, func
from app.core.database import async_session_maker
from app.models import Agent, AgentRole, Conversation, Order, Payment, Message, SenderType
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.models.upi_request import UpiProfile
from app.models.payment import TransactionStatus
from app.services import customer_pilot as live
from test_customer_pilot_postgres import pilot, proposal, _ISOLATED
from test_customer_pilot_payment_intent_postgres import source_quote, draft, SPEC
from test_customer_pilot_staff_payments_postgres import chat, prepare, execute

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')]


async def enable_qr(pilot, monkeypatch):
    from app.services import customer_pilot_media as media
    from tempfile import TemporaryDirectory
    from pathlib import Path
    temp = TemporaryDirectory()
    monkeypatch.setattr(media, 'UPLOADS', Path(temp.name))
    pilot.qr_temp = temp
    pilot.cfg.update(payment_mechanism='direct_upi_qr', direct_qr={'ready': True})
    async with async_session_maker() as db:
        actor = Agent(id=uuid4(), email=uuid4().hex+'@invalid.test', password_hash='unused', name='QR fixture', role=AgentRole.ADMIN, is_active=True)
        db.add(actor);await db.flush()
        profile = await db.get(UpiProfile, pilot.brand_id)
        if not profile:
            profile = UpiProfile(brand_id=pilot.brand_id)
            db.add(profile)
        profile.upi_id, profile.recipient_name = 'synthetic.receiver@bank', 'Synthetic Receiver'
        profile.account_type, profile.whatsapp_number = 'savings', pilot.cfg['recipient']
        profile.enabled, profile.updated_by = True, actor.id
        await db.commit()


async def qr_checkout(pilot, monkeypatch):
    cid, source, _ = await source_quote(pilot)
    await enable_qr(pilot, monkeypatch)
    await pilot.incoming(cid, 'Thik hai QR dalo')
    job = await pilot.claim()
    value = await draft(pilot, job)
    result = await pilot.complete(job, value)
    return cid, job, result


async def ledger(cid):
    async with async_session_maker() as db:
        order = await db.scalar(select(Order).where(Order.conversation_id == cid))
        payments = list(await db.scalars(select(Payment).where(Payment.order_id == order.id)))
        return order, payments


async def test_qr_image_has_no_caption_then_separate_text_and_no_receipt(pilot, monkeypatch):
    cid, job, result = await qr_checkout(pilot, monkeypatch)
    assert result['status'] == 'sent'
    image, text = pilot.sent[-2:]
    assert image['type'] == 'image' and image['image'] == {'id': 'synthetic-media-id'}
    assert text['type'] == 'text' and '₹1,400' in text['text']['body'] and '₹3,499' in text['text']['body']
    assert 'screenshot' in text['text']['body'] and 'team confirms' in text['text']['body']
    assert not any(p.get('interactive') for p in pilot.sent)
    order, rows = await ledger(cid)
    assert len(rows) == 1 and rows[0].status == TransactionStatus.PENDING
    assert not rows[0].verified_at and order.total_paid == 0
    assert rows[0].gateway_response['direct_qr']['image_state'] == 'sent'
    assert rows[0].gateway_response['direct_qr']['text_state'] == 'sent'
    async with async_session_maker() as db:
        await live.dispatch(db, UUID(job['id']))
        messages = list(await db.scalars(select(Message).where(Message.conversation_id == cid, Message.sender_type == SenderType.AI).order_by(Message.created_at)))
        assert messages[-2].content == '' and messages[-2].media_url.startswith('local:pilot-qr-')
    assert len([p for p in pilot.sent if p['type'] == 'image']) == 1


async def test_explicit_resend_reuses_order_and_payment(pilot, monkeypatch):
    cid, _, _ = await qr_checkout(pilot, monkeypatch)
    first, payments = await ledger(cid)
    await pilot.incoming(cid, 'Send that QR again please')
    job = await pilot.claim()
    assert (await pilot.complete(job, await draft(pilot, job)))['status'] == 'sent'
    current, repeated = await ledger(cid)
    assert first.id == current.id and [p.id for p in payments] == [p.id for p in repeated]
    assert len([p for p in pilot.sent if p['type'] == 'image']) == 2
    assert len(repeated[0].gateway_response['qr_history']) == 1


async def test_switch_existing_native_to_qr_preserves_provider_and_order(pilot, monkeypatch):
    cid, _, _ = await source_quote(pilot)
    await pilot.incoming(cid, 'Send payment request')
    job = await pilot.claim();await pilot.complete(job, await draft(pilot, job))
    first, payments = await ledger(cid)
    await enable_qr(pilot, monkeypatch)
    await pilot.incoming(cid, 'QR code please')
    job = await pilot.claim();await pilot.complete(job, await draft(pilot, job))
    current, repeated = await ledger(cid)
    assert first.id == current.id and payments[0].id == repeated[0].id
    assert repeated[0].gateway_response['mechanism'] == 'native'
    assert repeated[0].bank_reference == payments[0].bank_reference
    assert pilot.sent[-2]['type'] == 'image' and 'caption' not in pilot.sent[-2]['image']


@pytest.mark.parametrize('change', ['disabled_profile', 'changed_profile', 'paid', 'amount_changed', 'claimed_payment'])
async def test_resend_checks_current_receiving_and_ledger_state(pilot, monkeypatch, change):
    cid, _, _ = await qr_checkout(pilot, monkeypatch)
    async with async_session_maker() as db:
        profile = await db.get(UpiProfile, pilot.brand_id)
        order = await db.scalar(select(Order).where(Order.conversation_id == cid))
        if change == 'disabled_profile': profile.enabled = False
        if change == 'changed_profile': profile.upi_id = 'different.receiver@bank'
        if change == 'paid': order.advance_paid = Decimal('1400')
        if change == 'amount_changed': order.amount += Decimal('400')
        if change == 'claimed_payment': order.awaiting_payment_verification = True
        await db.commit()
    await pilot.incoming(cid, 'Send QR again')
    job = await pilot.claim()
    if job: await pilot.complete(job, await draft(pilot, job))
    assert len([p for p in pilot.sent if p['type'] == 'image']) == 1


async def test_upload_or_unknown_send_never_sends_following_text_or_retries(pilot, monkeypatch):
    pilot.fail = True
    # Price explanation must be sent first with a working synthetic provider.
    pilot.fail = False
    cid, _, _ = await source_quote(pilot)
    await enable_qr(pilot, monkeypatch)
    await pilot.incoming(cid, 'QR please')
    job = await pilot.claim();value = await draft(pilot, job)
    pilot.fail = True
    assert (await pilot.complete(job, value))['status'] == 'unknown'
    assert pilot.sent[-1]['type'] == 'image'
    count = len(pilot.sent)
    async with async_session_maker() as db: await live.dispatch(db, UUID(job['id']))
    assert len(pilot.sent) == count
    _, rows = await ledger(cid)
    assert rows[0].gateway_response['direct_qr']['text_state'] == 'cancelled'  # never attempted, and now says so on the payment


async def test_reviewed_private_qr_sends_two_steps_preserves_human_owner(pilot, monkeypatch):
    cid, actor, _, _ = await chat(pilot, monkeypatch)
    await enable_qr(pilot, monkeypatch)
    eid = await prepare(pilot, cid, actor)
    assert await execute(cid, actor, eid) == {'status': 'completed'}
    assert [p['type'] for p in pilot.sent] == ['image', 'text']
    assert 'caption' not in pilot.sent[0]['image']
    async with async_session_maker() as db:
        entry = await db.get(Entry, eid)
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        assert entry.result['action_preview']['method'] == 'UPI QR'
        assert all(s['status'] == 'sent' for s in entry.result['notifications'])
        assert session.owner == 'human'


async def test_explicit_native_alternative_reuses_qr_advance(pilot, monkeypatch):
    cid, _, _ = await qr_checkout(pilot, monkeypatch)
    first, rows = await ledger(cid)
    await pilot.incoming(cid, 'Please send WhatsApp Review and Pay instead')
    job = await pilot.claim();value = await draft(pilot, job)
    value['payment_method'] = 'native'
    assert (await pilot.complete(job, value))['status'] == 'sent'
    current, attempts = await ledger(cid)
    assert current.id == first.id and len(attempts) == 1 and attempts[0].id == rows[0].id
    assert pilot.sent[-1]['type'] == 'interactive'
    assert attempts[0].gateway_response['direct_qr']['recipient'] == 'Synthetic Receiver'
    async with async_session_maker() as db:
        from app.services.customer_pilot_payments import payment_context, request_delivery_context
        conv = await db.get(Conversation, cid)
        assert (await payment_context(db, conv))['mechanism'] == 'native'
        delivery = await request_delivery_context(db, conv)
        sent = await db.get(Message, UUID(delivery['message_id']))
        assert sent.whatsapp_message_id == attempts[0].gateway_response['whatsapp_message_id']


async def test_explicit_card_alternative_creates_one_hosted_link_same_order(pilot, monkeypatch):
    from app.services import customer_pilot_hosted_payment as hosted
    cid, _, _ = await qr_checkout(pilot, monkeypatch)
    order, rows = await ledger(cid)
    pilot.cfg['hosted_payment'] = {'ready': True}
    calls = []
    async def provider(method, path, data=None):
        calls.append((method, path))
        assert method == 'POST' and path == 'payment_links'
        return {**data, 'id': 'plink_qr_alternative', 'short_url': 'https://rzp.io/i/qr-alternative'}
    monkeypatch.setattr(hosted, 'provider', provider)
    await pilot.incoming(cid, 'I want to pay by credit card; send Razorpay link')
    job = await pilot.claim();value = await draft(pilot, job);value['payment_method'] = 'hosted_link'
    assert (await pilot.complete(job, value))['status'] == 'sent'
    current, repeated = await ledger(cid)
    assert current.id == order.id and len(repeated) == 1 and repeated[0].id == rows[0].id
    assert repeated[0].payment_link_id == 'plink_qr_alternative'
    assert calls == [('POST', 'payment_links')]
    assert 'https://rzp.io/i/qr-alternative' in pilot.sent[-1]['text']['body']
    async with async_session_maker() as db:
        from app.services.customer_pilot_payments import payment_context, request_delivery_context
        conv = await db.get(Conversation, cid)
        assert (await payment_context(db, conv))['mechanism'] == 'hosted_link'
        message = await db.get(Message, UUID((await request_delivery_context(db, conv))['message_id']))
        assert 'https://rzp.io/i/qr-alternative' in message.content
    await pilot.incoming(cid, 'Actually QR please')
    job = await pilot.claim()
    await pilot.complete(job, await draft(pilot, job))
    assert pilot.sent[-2]['type'] == 'image'
    await pilot.incoming(cid, 'I will use my credit card after all; send that link again')
    job = await pilot.claim();value = await draft(pilot, job);value['payment_method'] = 'hosted_link'
    await pilot.complete(job, value)
    assert 'https://rzp.io/i/qr-alternative' in pilot.sent[-1]['text']['body']
    assert len(calls) == 1
    _, repeated = await ledger(cid)
    assert len(repeated) == 1 and repeated[0].id == rows[0].id


async def test_yes_preserves_explicit_card_method_on_sent_offer(pilot, monkeypatch):
    from app.services import customer_pilot_hosted_payment as hosted
    cid, _, _ = await source_quote(pilot)
    await enable_qr(pilot, monkeypatch)
    pilot.cfg['hosted_payment'] = {'ready': True}
    provider = AsyncMock(side_effect=lambda method, path, data=None: {**data, 'id': 'plink_card_yes', 'short_url': 'https://rzp.io/i/card-yes'})
    monkeypatch.setattr(hosted, 'provider', provider)
    await pilot.incoming(cid, 'I prefer card, remind me of the amount first')
    job = await pilot.claim()
    await pilot.complete(job, proposal(reply='Payment details.', quote=SPEC, payment_offer=True, payment_method='hosted_link'))
    assert 'Shall I send the payment link?' in pilot.sent[-1]['text']['body']
    await pilot.incoming(cid, 'Yes')
    job = await pilot.claim()
    assert job
    await pilot.complete(job, await draft(pilot, job, kind='accept_offer'))
    assert 'https://rzp.io/i/card-yes' in pilot.sent[-1]['text']['body']
    assert not any(p['type'] == 'image' for p in pilot.sent)
    assert provider.call_count == 1


async def test_old_generic_native_offer_uses_new_qr_default(pilot, monkeypatch):
    cid, _, _ = await source_quote(pilot, formal=True)
    assert 'WhatsApp payment request' in pilot.sent[-1]['text']['body']
    await enable_qr(pilot, monkeypatch)
    await pilot.incoming(cid, 'Yes')
    job = await pilot.claim()
    await pilot.complete(job, await draft(pilot, job, kind='accept_offer'))
    assert [p['type'] for p in pilot.sent[-2:]] == ['image', 'text']


@pytest.mark.parametrize('interruption', ['human_takeover', 'image_failed', 'profile_changed'])
async def test_interruption_after_image_suppresses_text(pilot, monkeypatch, interruption):
    cid, _, _ = await source_quote(pilot)
    await enable_qr(pilot, monkeypatch)
    async def interrupt(message, conv, **kwargs):
        if not message.media_url or not message.media_url.startswith('local:pilot-qr-'):
            return
        async with async_session_maker() as db:
            if interruption == 'human_takeover':
                session = await db.scalar(select(Session).where(Session.conversation_id == cid))
                session.owner = 'human'
                session.revision += 1
            elif interruption == 'image_failed':
                (await db.get(Message, message.id)).failed_at = live.now()
            else:
                (await db.get(UpiProfile, pilot.brand_id)).upi_id = 'changed.receiver@bank'
            await db.commit()
    monkeypatch.setattr(live, 'broadcast', interrupt)
    await pilot.incoming(cid, 'QR please')
    job = await pilot.claim()
    count = len(pilot.sent)
    await pilot.complete(job, await draft(pilot, job))
    assert [p['type'] for p in pilot.sent[count:]] == ['image']
    _, rows = await ledger(cid)
    assert rows[0].gateway_response['direct_qr']['image_state'] == 'sent'
    assert rows[0].gateway_response['direct_qr']['text_state'] != 'sent'


async def test_manual_receipt_after_qr_credits_existing_order_once(pilot, monkeypatch):
    from app.services import customer_pilot_collaboration as staff, customer_pilot_staff_actions as actions
    from app.services import customer_pilot_receipt_notification as notifications
    cid, _, _ = await qr_checkout(pilot, monkeypatch)
    order, pending = await ledger(cid)
    monkeypatch.setattr(notifications, 'claim_details_template', AsyncMock(return_value=True))
    async with async_session_maker() as db:
        actor = await db.scalar(select(Agent).where(Agent.name == 'QR fixture'))
        entry = await staff.create(db, cid, actor, 'draft', f'I received ₹1,400 via QR for {order.order_number}. Record it, confirm the order and send the details form.', uuid4().hex)
        job = await staff.claim(db)
        assert await staff.complete(db, UUID(job['id']), job['lease_token'], {
            'answer': 'Prepare receipt.', 'draft': '', 'next_actions': [],
            'action_request': {'kind': 'record_qr_advance', 'order_number': order.order_number, 'amount_paise': 140000},
        }) == {'status': 'ready'}
        ref = uuid4().hex
        for _ in range(2):
            assert await actions.execute(db, cid, actor, UUID(entry['id']), receipt_confirmed=True, reference=ref) == {'status': 'completed'}
    current, payments = await ledger(cid)
    assert current.id == order.id and current.advance_paid == Decimal('1400')
    assert len([p for p in payments if p.status == TransactionStatus.SUCCESS]) == 1
    attempt = next(p for p in payments if p.id == pending[0].id)
    assert attempt.gateway_response['manual_receipt_recorded']
    assert pilot.sent[-1]['template']['name'] == 'card_details_request_v3'


async def test_failed_image_receipt_suppresses_the_explanation(pilot, monkeypatch):
    from app.services import customer_pilot_media
    cid, _, _ = await source_quote(pilot)
    await enable_qr(pilot, monkeypatch)
    await pilot.incoming(cid, 'QR please')
    job = await pilot.claim()
    value = await draft(pilot, job)
    monkeypatch.setattr(customer_pilot_media, 'upload_media', AsyncMock(side_effect=ValueError('Upload rejected')))
    count = len(pilot.sent)
    assert (await pilot.complete(job, value))['status'] == 'failed'
    assert len(pilot.sent) == count
    _, rows = await ledger(cid)
    assert rows[0].gateway_response['direct_qr']['image_state'] == 'rejected'
    assert not rows[0].verified_at
    monkeypatch.setattr(customer_pilot_media, 'upload_media', AsyncMock(return_value='synthetic-media-id'))
    await pilot.incoming(cid, 'Please send the QR again')
    job = await pilot.claim()
    assert (await pilot.complete(job, await draft(pilot, job)))['status'] == 'sent'
    assert [p['type'] for p in pilot.sent[count:]] == ['image', 'text']
    _, retry_rows = await ledger(cid)
    assert len(retry_rows) == 1 and retry_rows[0].id == rows[0].id
