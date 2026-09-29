"""Synthetic provider + isolated PostgreSQL; no real payable requests."""
from types import SimpleNamespace as NS
from uuid import UUID

import pytest
from sqlalchemy import select

from tests.test_customer_pilot_postgres import pilot, proposal, _PAYMENT_SPEC, _ISOLATED
from app.core.database import async_session_maker
from app.models import Order, Payment
from app.models.customer_pilot import PilotRun as Run
from app.models.payment import TransactionStatus
from app.models.order import CardType
from app.services import customer_pilot as live
from app.services import customer_pilot_hosted_payment as hosted

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable pilot DB required')]


async def start(pilot, monkeypatch, *, fail=False, spec=None):
    pilot.cfg.update(real_payments=True, payment_mechanism='hosted_link', hosted_payment={'ready': True})
    cid = await pilot.conversation()
    calls = []
    async def provider(method, path, data=None):
        calls.append((method, path, data))
        # Verify durable attempt is visible through ANOTHER session before create.
        if method == 'POST':
            async with async_session_maker() as db:
                payment = await db.get(Payment, UUID(data['notes']['pilot_payment_id']))
                assert payment.gateway_response['dispatch_state'] == 'attempting'
                assert payment.gateway_response['hosted']['creation_state'] == 'attempting'
            if fail:
                raise TimeoutError('Unknown provider create')
            return dict(data, id='plink_synthetic_' + cid.hex, short_url='https://rzp.io/i/synthetic')
        raise AssertionError('Unexpected provider call')
    monkeypatch.setattr(hosted, 'provider', provider)
    await pilot.incoming(cid, 'Please send the advance link')
    offer = await pilot.claim()
    await pilot.complete(offer, proposal(payment_offer=True, quote=spec or _PAYMENT_SPEC))
    assert 'delivery address' not in pilot.sent[-1]['text']['body']
    _, mid = await pilot.incoming(cid, 'Confirm payment')
    assert await pilot.claim() is None
    async with async_session_maker() as db:
        run = await db.scalar(select(Run).where(Run.message_id == mid))
        job = {'id': str(run.id)}
    return cid, calls, job


async def test_hosted_advance_without_address_no_provider_notifications(pilot, monkeypatch):
    cid, calls, job = await start(pilot, monkeypatch)
    assert len(calls) == 1
    request = calls[0][2]
    assert request['amount'] == 140000
    assert request['notify'] == {'sms': False, 'email': False}
    assert request['reminder_enable'] is False and request['accept_partial'] is False
    assert 'customer' not in request  # address/identity never invented
    assert 'https://rzp.io/i/synthetic' in pilot.sent[-1]['text']['body']
    assert '_hosted_payment' not in pilot.sent[-1]
    async with async_session_maker() as db:
        order = await db.scalar(select(Order).where(Order.conversation_id == cid))
        payment = await db.scalar(select(Payment).where(Payment.order_id == order.id))
        assert order.shipping_address is None and order.advance_paid == 0
        assert payment.payment_link_id.startswith('plink_')
        assert payment.gateway_response['dispatch_state'] == 'sent'
        await live.dispatch(db, UUID(job['id']))
    assert len(calls) == 1
    await pilot.incoming(cid, 'Another payment link please')
    await pilot.complete(await pilot.claim(), proposal(payment_offer=True, quote=_PAYMENT_SPEC))
    assert len(calls) == 1 and 'already exists' in pilot.sent[-1]['text']['body']


async def test_unknown_creation_never_retries_or_claims_sent(pilot, monkeypatch):
    cid, calls, job = await start(pilot, monkeypatch, fail=True)
    assert len(calls) == 1
    async with async_session_maker() as db:
        payment = await db.scalar(select(Payment).join(Order).where(Order.conversation_id == cid))
        assert not payment.payment_link_id
        assert payment.gateway_response['dispatch_state'] == 'unknown'
        assert (await db.get(Run, UUID(job['id']))).status == 'unknown'
        await live.dispatch(db, UUID(job['id']))
    assert len(calls) == 1
    assert not any('https://rzp.io' in p.get('text', {}).get('body', '') for p in pilot.sent)


async def receipt_fixture(pilot, monkeypatch, *, spec=None):
    cid, calls, _ = await start(pilot, monkeypatch, spec=spec)
    data = calls[0][2]
    async with async_session_maker() as db:
        order = await db.scalar(select(Order).where(Order.conversation_id == cid))
        payment = await db.scalar(select(Payment).where(Payment.order_id == order.id))
        ids = NS(order=order.id, payment=payment.id, link=payment.payment_link_id, reference=payment.bank_reference)
    transaction = 'pay_synthetic_' + cid.hex
    receipt = dict(id=transaction, status='captured', amount=data['amount'], currency='INR')
    link = dict(data, id=ids.link, status='paid', amount_paid=data['amount'], payments=[{'payment_id': transaction}])
    async def provider(method, path, data=None):
        assert method == 'GET'
        return receipt if path.startswith('payments/') else link
    monkeypatch.setattr(hosted, 'provider', provider)
    return ids, transaction, receipt, link


async def test_receipt_credits_advance_once_and_holds_fulfilment(pilot, monkeypatch):
    import asyncio
    ids, transaction, receipt, link = await receipt_fixture(pilot, monkeypatch)
    async def reconcile():
        async with async_session_maker() as db:
            return await hosted.reconcile_hosted_receipt(db, transaction, ids.link, ids.reference, link['notes'])
    assert all(await asyncio.gather(reconcile(), reconcile()))
    async with async_session_maker() as db:
        order, payment = await db.get(Order, ids.order), await db.get(Payment, ids.payment)
        assert order.advance_paid == 1400 and order.balance_paid == 0
        assert order.flagged_for_review and order.status.value == 'pending'
        assert payment.status == TransactionStatus.SUCCESS and payment.verified_amount == 1400
        assert payment.gateway_response['address_collection'] == 'pending'


@pytest.mark.parametrize('mutation', ['amount', 'currency', 'reference', 'identity', 'link_membership', 'purpose'])
async def test_mismatched_receipt_never_credits_or_falls_into_balance(pilot, monkeypatch, mutation):
    ids, transaction, receipt, link = await receipt_fixture(pilot, monkeypatch)
    if mutation == 'amount': receipt['amount'] = 100000
    if mutation == 'currency': receipt['currency'] = 'USD'
    if mutation == 'reference': link['reference_id'] = 'wrong'
    if mutation == 'identity': receipt['id'] = 'pay_wrong'
    if mutation == 'link_membership': link['payments'] = []
    if mutation == 'purpose': link['notes']['purpose'] = 'balance'
    async with async_session_maker() as db:
        assert await hosted.reconcile_hosted_receipt(db, transaction, ids.link, ids.reference, link['notes'])
        payment, order = await db.get(Payment, ids.payment), await db.get(Order, ids.order)
        assert payment.status == TransactionStatus.PENDING and payment.verified_at is None
        assert order.advance_paid == order.balance_paid == 0
        assert payment.error_code == 'receipt_reconciliation'


async def test_received_address_saved_only_after_verified_payment(pilot, monkeypatch):
    from app.services.customer_pilot_payments import record_verified_address, payment_context
    from app.services.customer_pilot_payment_payload import ShippingAddress
    from tests.test_customer_pilot_postgres import _PAYMENT_ADDRESS
    from app.models import Conversation
    ids, transaction, receipt, link = await receipt_fixture(pilot, monkeypatch)
    address = ShippingAddress.model_validate(_PAYMENT_ADDRESS)
    async with async_session_maker() as db:
        order = await db.get(Order, ids.order)
        conv = await db.get(Conversation, order.conversation_id)
        assert not await record_verified_address(db, conv, address)
        assert order.shipping_address is None
        await hosted.reconcile_hosted_receipt(db, transaction, ids.link, ids.reference, link['notes'])
        assert (await payment_context(db, conv))['address_required']
        assert await record_verified_address(db, conv, address)
        await db.commit()
        assert not (await payment_context(db, conv))['address_required']
        assert order.shipping_pincode == address.postal_code and order.flagged_for_review


async def test_webhook_signature_precedes_pilot_and_pilot_skips_balance(pilot, monkeypatch):
    import json
    from unittest.mock import AsyncMock
    from fastapi import HTTPException
    from app.api.webhooks import razorpay as ingress
    from app.services.payment_service import PaymentService
    raw = json.dumps({'event': 'payment_link.paid', 'payload': {
        'payment': {'entity': {'id': 'pay_fixture'}},
        'payment_link': {'entity': {'id': 'plink_fixture', 'reference_id': 'CCPfixture',
            'notes': {'kind': 'carboncraft_pilot', 'pilot_payment_id': 'bad-uuid'}}}}}).encode()
    request = NS(body=AsyncMock(return_value=raw), headers={})
    handler = AsyncMock(return_value=True)
    balance = AsyncMock()
    monkeypatch.setattr(hosted, 'reconcile_hosted_receipt', handler)
    monkeypatch.setattr(PaymentService, 'record_payment_link_paid', balance)
    monkeypatch.setattr(ingress, '_verify_signature', lambda *_: False)
    async with async_session_maker() as db:
        with pytest.raises(HTTPException) as exc:
            await ingress.razorpay_webhook(request, db)
        assert exc.value.status_code == 401 and not handler.await_count
        monkeypatch.setattr(ingress, '_verify_signature', lambda *_: True)
        assert await ingress.razorpay_webhook(request, db) == {'status': 'ok'}
        assert handler.await_count == 1 and not balance.await_count


async def test_verified_receipt_sends_address_prompt_once_and_cancels_stale_sales(pilot, monkeypatch):
    from app.models.customer_pilot import PilotSession as Session, PilotOutbound as Outbound
    ids, transaction, receipt, link = await receipt_fixture(pilot, monkeypatch)
    async with async_session_maker() as db:
        order = await db.get(Order, ids.order)
        cid = order.conversation_id
    await pilot.incoming(cid, 'I have paid')
    stale = await pilot.claim()
    sent_before = len(pilot.sent)
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        inbound_before = session.last_inbound_at
        assert await hosted.reconcile_hosted_receipt(db, transaction, ids.link, ids.reference, link['notes'])
        payment = await db.get(Payment, ids.payment, populate_existing=True)
        notice = payment.gateway_response['receipt_notification']
        assert notice['status'] == 'sent'
        assert (await db.get(Run, UUID(stale['id']), populate_existing=True)).status == 'cancelled'
        assert (await db.get(Session, session.id, populate_existing=True)).last_inbound_at == inbound_before
        rows = list(await db.scalars(select(Outbound).where(Outbound.run_id == UUID(notice['run_id']))))
        assert len(rows) == 1 and rows[0].status == 'sent'
        await hosted.reconcile_hosted_receipt(db, transaction, ids.link, ids.reference, link['notes'])
    assert len(pilot.sent) == sent_before + 1
    assert 'Payment received: ₹1,400' in pilot.sent[-1]['text']['body']
    assert 'delivery address' in pilot.sent[-1]['text']['body']
    assert pilot.sent[-1]['to'] == pilot.cfg['recipient']


@pytest.mark.parametrize('gate', ['human', 'stopped', 'window', 'disabled'])
async def test_receipt_does_not_notify_without_customer_scope(pilot, monkeypatch, gate):
    from datetime import timedelta
    from app.models.customer_pilot import PilotSession as Session
    ids, transaction, receipt, link = await receipt_fixture(pilot, monkeypatch)
    before = len(pilot.sent)
    async with async_session_maker() as db:
        order = await db.get(Order, ids.order)
        session = await db.scalar(select(Session).where(Session.conversation_id == order.conversation_id))
        if gate == 'human': session.owner = 'human'
        if gate == 'stopped': session.status = 'stopped'
        if gate == 'window': session.last_inbound_at = live.now() - timedelta(hours=24)
        if gate == 'disabled': pilot.cfg['enabled'] = False
        await db.commit()
        await hosted.reconcile_hosted_receipt(db, transaction, ids.link, ids.reference, link['notes'])
        payment = await db.get(Payment, ids.payment, populate_existing=True)
        assert payment.status == TransactionStatus.SUCCESS
        assert payment.gateway_response['receipt_notification']['status'] == 'skipped'
        await hosted.reconcile_hosted_receipt(db, transaction, ids.link, ids.reference, link['notes'])
    assert len(pilot.sent) == before


async def test_ambiguous_receipt_notification_does_not_retry(pilot, monkeypatch):
    ids, transaction, receipt, link = await receipt_fixture(pilot, monkeypatch)
    pilot.fail = True
    async with async_session_maker() as db:
        await hosted.reconcile_hosted_receipt(db, transaction, ids.link, ids.reference, link['notes'])
        payment = await db.get(Payment, ids.payment, populate_existing=True)
        assert payment.status == TransactionStatus.SUCCESS
        assert payment.gateway_response['receipt_notification']['status'] == 'unknown'
        count = len(pilot.sent)
        await hosted.reconcile_hosted_receipt(db, transaction, ids.link, ids.reference, link['notes'])
        assert len(pilot.sent) == count


@pytest.mark.parametrize('plan', ['advance', 'cod'])
async def test_production_receipt_creates_operational_order_and_secure_details_once(pilot, monkeypatch, plan):
    from app.api.website.orders import _resolve_card_link_token, card_link_info, submit_card_details, CardDetailsSubmit
    from app.models import Brand
    from app.models.customer_pilot import PilotTask
    from app.models.order import OrderStatus, PaymentStatus
    from app.services import customer_pilot_receipt_notification as notification
    from unittest.mock import AsyncMock
    monkeypatch.setattr(notification, 'claim_details_template', AsyncMock(return_value=True))
    pilot.cfg['production_orders'] = True
    ids, transaction, receipt, link = await receipt_fixture(pilot, monkeypatch,
        spec={**_PAYMENT_SPEC, 'payment_plan': plan})
    before = len(pilot.sent)
    async with async_session_maker() as db:
        await hosted.reconcile_hosted_receipt(db, transaction, ids.link, ids.reference, link['notes'])
        order, payment = await db.get(Order, ids.order), await db.get(Payment, ids.payment)
        assert order.order_number.startswith('CC-') and not order.flagged_for_review
        assert order.advance_paid == 1400 and order.status == OrderStatus.PENDING
        assert order.payment_status == (PaymentStatus.COD if plan == 'cod' else PaymentStatus.ADVANCE_PAID)
        assert not payment.gateway_response['pilot']['fulfilment_hold']
        template = pilot.sent[-1]['template']
        assert template['name'] == 'card_details_request_v3' and template['language']['code'] == 'en'
        assert template['components'][0]['parameters'][1]['text'] == order.order_number
        token = template['components'][1]['parameters'][0]['text']
        assert _resolve_card_link_token(token) == str(order.id)
        brand = await db.get(Brand, order.brand_id)
        info = await card_link_info(token, db, brand)
        assert info['order_number'] == order.order_number and info['advance_paid'] == 1400
        assert not any(key in info for key in ('cvv', 'card_number', 'card_number_enc'))
        await hosted.reconcile_hosted_receipt(db, transaction, ids.link, ids.reference, link['notes'])
        assert len(pilot.sent) == before + 2
        tasks = list(await db.scalars(select(PilotTask).where(PilotTask.kind == 'order_ready',
            PilotTask.session_id == UUID(payment.gateway_response['pilot']['session_id']))))
        assert len(tasks) == 1 and '₹400 pickup' in tasks[0].summary
        await submit_card_details(CardDetailsSubmit(token=token, nameOnCard='SAMPLE',
            shippingName='Synthetic fixture', shippingAddress='Synthetic Road', shippingCity='Nashik',
            shippingState='Maharashtra', shippingPincode='422003'), db, brand)
        await db.refresh(order)
        assert order.status == OrderStatus.CONFIRMED and order.card_details_submitted_at
        assert order.payment_status == (PaymentStatus.COD if plan == 'cod' else PaymentStatus.ADVANCE_PAID)


async def test_native_production_receipt_uses_scoped_template_and_preserves_cod(pilot, monkeypatch):
    from app.models import Channel
    from app.models.order import PaymentStatus, OrderStatus
    from app.services import customer_pilot_receipt_notification as notification
    from app.services.whatsapp_payment_service import WhatsAppPaymentService
    from unittest.mock import AsyncMock
    monkeypatch.setattr(notification, 'claim_details_template', AsyncMock(return_value=True))
    pilot.cfg['production_orders'] = True
    ids, _, _, _ = await receipt_fixture(pilot, monkeypatch, spec={**_PAYMENT_SPEC, 'payment_plan': 'cod'})
    async with async_session_maker() as db:
        payment = await db.get(Payment, ids.payment)
        payment.gateway_response = {**payment.gateway_response, 'mechanism': 'native'}
        await db.commit()
        channel = await db.get(Channel, pilot.channel_id)
        before = len(pilot.sent)
        args = dict(reference_id=payment.bank_reference, transaction_id='native_test_' + str(payment.id),
            status='success', amount_paise=140000, currency='INR', phone_number_id=channel.phone_number_id)
        service = WhatsAppPaymentService(db)
        assert (await service.process_payment_webhook(**args))['success']
        order = await db.get(Order, ids.order, populate_existing=True)
        assert order.advance_paid == 1400 and order.payment_status == PaymentStatus.COD
        assert order.status == OrderStatus.PENDING
        assert len(pilot.sent) == before + 2 and pilot.sent[-1]['type'] == 'template'
        assert pilot.sent[-1]['template']['name'] == 'card_details_request_v3'
        assert (await service.process_payment_webhook(**args))['duplicate']
        assert len(pilot.sent) == before + 2


async def test_production_existing_legacy_order_blocks_new_deposit(pilot, monkeypatch):
    from uuid import uuid4
    from app.models import Conversation
    pilot.cfg.update(production_orders=True, real_payments=True, payment_mechanism='hosted_link', hosted_payment={'ready': True})
    cid = await pilot.conversation()
    async with async_session_maker() as db:
        conv = await db.get(Conversation, cid)
        db.add(Order(id=uuid4(), order_number='LEGACY-' + uuid4().hex[:12], customer_id=conv.customer_id,
            brand_id=conv.brand_id, card_type=CardType.WEBSITE_DESIGN, amount=2999, advance_paid=1000, advance_amount=1000))
        await db.commit()
    await pilot.incoming(cid, 'Send payment link')
    await pilot.complete(await pilot.claim(), proposal(payment_offer=True, quote=_PAYMENT_SPEC))
    assert 'already have an order' in pilot.sent[-1]['text']['body']
    async with async_session_maker() as db:
        assert not await db.scalar(select(Payment.id).join(Order).where(Order.conversation_id == cid))


async def test_order_number_allocation_serializes_concurrent_creates(pilot):
    import asyncio
    from uuid import uuid4
    from app.models import Conversation
    from app.services.order_service import OrderService
    cid = await pilot.conversation()
    async with async_session_maker() as db:
        conv = await db.get(Conversation, cid)
        customer_id, brand_id = conv.customer_id, conv.brand_id
    prefix = 'T' + uuid4().hex[:5].upper()
    async def create():
        async with async_session_maker() as db:
            number = await OrderService(db).generate_order_number(prefix)
            await asyncio.sleep(0.015)
            db.add(Order(order_number=number, customer_id=customer_id, brand_id=brand_id, card_type=CardType.WEBSITE_DESIGN, amount=2999))
            await db.commit()
            return number
    numbers = await asyncio.gather(*(create() for _ in range(5)))
    assert len(set(numbers)) == 5
    assert sorted(int(number.rsplit('-', 1)[1]) for number in numbers) == [1, 2, 3, 4, 5]


async def test_founder_one_rupee_probe_preserves_commercial_advance_and_verifies_once(pilot, monkeypatch):
    from app.models import Conversation, Message
    from app.models.customer_pilot import PilotSession, PilotTask
    from app.services.customer_pilot_payments import prepare_founder_receipt_probe, prior_payment
    pilot.cfg['production_orders'] = True
    cid, _, _ = await start(pilot, monkeypatch)
    async with async_session_maker() as db:
        conv = await db.get(Conversation, cid)
        original = await prior_payment(db, conv)
        original_id = original.id
        sid = await db.scalar(select(PilotSession.id).where(PilotSession.conversation_id == cid))
        rid, pid = await prepare_founder_receipt_probe(db, sid)
        probe_run = await db.get(Run, rid)
        source = await db.get(Message, probe_run.message_id)
        assert source.whatsapp_message_id != original.gateway_response['whatsapp_message_id']
        await db.commit()
    request_data = {}
    async def provider(method, path, data=None):
        if method == 'POST':
            request_data.update(data)
            return dict(data, id='plink_probe_' + str(pid), short_url='https://rzp.io/i/probe')
        if path.startswith('payments/'):
            return {'id': 'pay_probe_' + str(pid), 'amount': 100, 'currency': 'INR', 'status': 'captured'}
        return dict(request_data, id='plink_probe_' + str(pid), status='paid', amount_paid=100,
            payments=[{'payment_id': 'pay_probe_' + str(pid)}])
    monkeypatch.setattr(hosted, 'provider', provider)
    async with async_session_maker() as db:
        await live.dispatch(db, rid)
        probe = await db.get(Payment, pid, populate_existing=True)
        assert request_data['amount'] == 100
        assert '₹1 payment test' in pilot.sent[-1]['text']['body']
        assert 'does not book a card' in pilot.sent[-1]['text']['body']
        await hosted.reconcile_hosted_receipt(db, 'pay_probe_' + str(pid), probe.payment_link_id,
            probe.bank_reference, request_data['notes'])
        count = len(pilot.sent)
        assert '₹1 test payment received and verified' in pilot.sent[-1]['text']['body']
        assert 'card-details/' not in pilot.sent[-1]['text']['body']
        await hosted.reconcile_hosted_receipt(db, 'pay_probe_' + str(pid), probe.payment_link_id,
            probe.bank_reference, request_data['notes'])
        assert len(pilot.sent) == count
        original = await db.get(Payment, original_id, populate_existing=True)
        assert original.amount == 1400 and original.status == TransactionStatus.PENDING and original.verified_at is None
        original_order = await db.get(Order, original.order_id, populate_existing=True)
        assert original_order.advance_paid == 0
        probe_order = await db.get(Order, probe.order_id, populate_existing=True)
        assert probe_order.advance_paid == 1 and probe_order.flagged_for_review
        assert 'NEVER manufacture' in probe_order.flag_reason
        conv = await db.get(Conversation, cid)
        assert (await prior_payment(db, conv)).id == original_id
        assert not await db.scalar(select(PilotTask.id).where(PilotTask.session_id == sid, PilotTask.kind == 'order_ready'))
        with pytest.raises(ValueError, match='already exists'):
            await prepare_founder_receipt_probe(db, sid)


async def test_receipt_probe_rejects_non_founder_recipient(pilot, monkeypatch):
    from app.models.customer_pilot import PilotSession
    from app.services.customer_pilot_payments import prepare_founder_receipt_probe
    cid, _, _ = await start(pilot, monkeypatch)
    pilot.cfg['recipient'] = '919000000000'
    async with async_session_maker() as db:
        sid = await db.scalar(select(PilotSession.id).where(PilotSession.conversation_id == cid))
        with pytest.raises(ValueError, match='scope is unavailable'):
            await prepare_founder_receipt_probe(db, sid)


async def test_cancelled_hosted_probe_replaced_by_native_then_receipt_once(pilot, monkeypatch):
    from app.models import Channel, Conversation
    from app.models.customer_pilot import PilotSession
    from app.services.customer_pilot_payments import prepare_founder_receipt_probe, prepare_founder_native_probe, prior_payment
    from app.services.whatsapp_payment_service import WhatsAppPaymentService
    cid, _, _ = await start(pilot, monkeypatch)
    async with async_session_maker() as db:
        sid = await db.scalar(select(PilotSession.id).where(PilotSession.conversation_id == cid))
        rid, old_id = await prepare_founder_receipt_probe(db, sid)
        await db.commit()
    async def provider(method, path, data=None):
        if method == 'POST':
            return dict(data, id='plink_replace_' + str(old_id), short_url='https://rzp.io/i/replace')
        async with async_session_maker() as check:
            old = await check.get(Payment, old_id)
            return {'id': old.payment_link_id, 'reference_id': old.bank_reference,
                'status': 'cancelled', 'amount_paid': 0, 'payments': [], 'amount': 100, 'currency': 'INR'}
    monkeypatch.setattr(hosted, 'provider', provider)
    async with async_session_maker() as db:
        await live.dispatch(db, rid)
        old = await db.get(Payment, old_id, populate_existing=True)
        old.status = TransactionStatus.FAILED
        old.gateway_response = {**old.gateway_response, 'hosted': {**old.gateway_response['hosted'], 'cancel_state': 'cancelled'}}
        channel = await db.get(Channel, pilot.channel_id)
        pilot.cfg['native_payment'] = {'ready': True, 'phone_number_id': channel.phone_number_id,
            'configuration_name': 'synthetic', 'product': {'catalog_id': '123456', 'retailer_id': 'synthetic'}}
        await db.commit()
    # Preserve a genuine non-payment message as the new operator action anchor.
    await pilot.incoming(cid, 'Please continue with the native test')
    await pilot.complete(await pilot.claim())
    async with async_session_maker() as db:
        rid, pid = await prepare_founder_native_probe(db, sid)
        await db.commit()
        await live.dispatch(db, rid)
        message = pilot.sent[-1]
        assert message['type'] == 'interactive' and message['interactive']['type'] == 'order_details'
        params = message['interactive']['action']['parameters']
        assert params['type'] == 'physical-goods' and 'beneficiaries' not in params
        assert params['total_amount']['value'] == 100
        assert '₹1 WhatsApp payment test' in message['interactive']['body']['text']
        payment = await db.get(Payment, pid, populate_existing=True)
        original = await prior_payment(db, await db.get(Conversation, cid))
        assert original.status == TransactionStatus.PENDING and original.amount == 1400
        assert payment.order_id == (await db.get(Payment, old_id)).order_id
        assert (await db.get(Payment, old_id)).status == TransactionStatus.FAILED
        before = len(pilot.sent)
        args = dict(reference_id=payment.bank_reference, transaction_id='native_probe_' + str(pid),
            status='success', amount_paise=100, currency='INR', phone_number_id=channel.phone_number_id)
        service = WhatsAppPaymentService(db)
        assert (await service.process_payment_webhook(**args))['success']
        assert '₹1 test payment received and verified' in pilot.sent[-1]['text']['body']
        assert len(pilot.sent) == before + 1
        assert (await service.process_payment_webhook(**args))['duplicate']
        assert len(pilot.sent) == before + 1
        assert (await db.get(Order, payment.order_id, populate_existing=True)).advance_paid == 1
