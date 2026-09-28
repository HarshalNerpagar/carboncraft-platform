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
from app.services import customer_pilot as live
from app.services import customer_pilot_hosted_payment as hosted

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable pilot DB required')]


async def start(pilot, monkeypatch, *, fail=False):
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
    await pilot.complete(offer, proposal(payment_offer=True, quote=_PAYMENT_SPEC))
    assert 'delivery address' not in pilot.sent[-1]['text']['body']
    await pilot.incoming(cid, 'Confirm payment')
    job = await pilot.claim()
    await pilot.complete(job)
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


async def receipt_fixture(pilot, monkeypatch):
    cid, calls, _ = await start(pilot, monkeypatch)
    data = calls[0][2]
    async with async_session_maker() as db:
        order = await db.scalar(select(Order).where(Order.conversation_id == cid))
        payment = await db.scalar(select(Payment).where(Payment.order_id == order.id))
        ids = NS(order=order.id, payment=payment.id, link=payment.payment_link_id, reference=payment.bank_reference)
    transaction = 'pay_synthetic_' + cid.hex
    receipt = dict(id=transaction, status='captured', amount=140000, currency='INR')
    link = dict(data, id=ids.link, status='paid', amount_paid=140000, payments=[{'payment_id': transaction}])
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
