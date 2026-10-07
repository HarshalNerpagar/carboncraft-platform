"""Native receipt accounting against disposable PostgreSQL; all HTTP is mocked.

DATABASE_URL must end in _customer_pilot_test. Run with --noconftest.
"""
import asyncio
from decimal import Decimal
from types import SimpleNamespace as NS
from uuid import uuid4
from unittest.mock import AsyncMock

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import select, text

from app.core.database import Base, engine, async_session_maker
from app.models import Brand, Channel, Customer, Conversation, Message
from app.models.conversation import ConversationChannel
from app.models.order import Order, OrderStatus, PaymentStatus, CardType
from app.models.payment import Payment, PaymentType, TransactionStatus
from app.services import whatsapp_payment_service as native

_ISOLATED = bool(engine.url.database and engine.url.database.endswith('_customer_pilot_test'))
pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')]


@pytest_asyncio.fixture
async def receipts(monkeypatch):
    assert _ISOLATED
    async with engine.begin() as conn:
        await conn.execute(text('CREATE EXTENSION IF NOT EXISTS vector'))
        await conn.run_sync(Base.metadata.create_all)
    state = NS(sent=[], timeout=False, durable_at_send=[])

    class HTTP:
        def __init__(self, **kwargs):
            pass
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            pass
        async def post(self, url, *, headers, json):
            assert url.startswith('https://native.invalid/v21.0/')
            state.sent.append(json)
            async with async_session_maker() as db:
                payment = await db.get(Payment, state.payment_id)
                state.durable_at_send.append(payment.status == TransactionStatus.SUCCESS)
            if state.timeout:
                raise httpx.ReadTimeout('synthetic ambiguous timeout')
            await asyncio.sleep(.015)
            return httpx.Response(200, json={'messages': [{'id': 'wamid.synthetic.' + uuid4().hex}]})

    monkeypatch.setattr(native.httpx, 'AsyncClient', HTTP)
    monkeypatch.setattr(native, 'whatsapp_client_for', lambda channel: NS(
        base_url='https://native.invalid/v18.0/' + channel.phone_number_id, _get_headers=lambda: {}))
    monkeypatch.setattr(native.WhatsAppPaymentService, '_save_outbound_message', AsyncMock())

    async def make(*, amount='1000', total='3499', advance='0', balance='0',
                   purpose=PaymentType.ADVANCE, pilot=False, status=OrderStatus.PENDING):
        async with async_session_maker() as db:
            brand = Brand(id=uuid4(), slug='receipt-' + uuid4().hex, name='Synthetic receipt brand')
            customer = Customer(id=uuid4(), phone='+919' + str(uuid4().int)[:9], name='Synthetic founder')
            db.add_all([brand, customer]); await db.flush()
            channel = Channel(id=uuid4(), brand_id=brand.id, phone_number_id='receipt-' + uuid4().hex,
                              is_active=True, channel_type=ConversationChannel.WHATSAPP)
            db.add(channel); await db.flush()
            conversation = Conversation(id=uuid4(), customer_id=customer.id, brand_id=brand.id,
                                        channel_id=channel.id, channel=ConversationChannel.WHATSAPP)
            db.add(conversation); await db.flush()
            order = Order(id=uuid4(), order_number='T-' + uuid4().hex[:15], customer_id=customer.id,
                          conversation_id=conversation.id, brand_id=brand.id, card_type=CardType.MATTE_BLACK,
                          amount=Decimal(total), advance_paid=Decimal(advance), balance_paid=Decimal(balance),
                          status=status, flagged_for_review=pilot, flag_reason='Founder fulfilment hold' if pilot else None)
            db.add(order); await db.flush()
            meta = {'dispatch_state': 'accepted', 'quote': {'total': total}}
            if pilot:
                meta['pilot'] = dict(session_id=str(uuid4()), conversation_id=str(conversation.id),
                                    customer_id=str(customer.id), channel_id=str(channel.id), fulfilment_hold=True)
            payment = Payment(id=uuid4(), order_id=order.id, brand_id=brand.id, amount=Decimal(amount),
                              currency='INR', payment_type=purpose, bank_reference='REF-' + uuid4().hex,
                              status=TransactionStatus.PENDING, gateway_response=meta)
            db.add(payment); await db.commit()
            state.payment_id = payment.id
            return NS(payment_id=payment.id, order_id=order.id, ref=payment.bank_reference,
                      phone_id=channel.phone_number_id, amount=int(Decimal(amount)*100),
                      transaction_id='txn-' + uuid4().hex, conversation_id=conversation.id, customer_id=customer.id)

    async def apply(case, **changes):
        args = dict(reference_id=case.ref, transaction_id=case.transaction_id, status='success',
                    amount_paise=case.amount, currency='INR', phone_number_id=case.phone_id)
        args.update(changes)
        async with async_session_maker() as db:
            return await native.WhatsAppPaymentService(db).process_payment_webhook(**args)

    async def read(case):
        async with async_session_maker() as db:
            return await db.get(Order, case.order_id), await db.get(Payment, case.payment_id)
    state.make, state.apply, state.read = make, apply, read
    yield state
    await engine.dispose()


async def test_concurrent_and_repeated_success_credit_once_and_notify_once(receipts):
    case = await receipts.make(amount='500', total='3499', advance='1000', purpose=PaymentType.BALANCE)
    outcomes = await asyncio.gather(*[receipts.apply(case) for _ in range(5)])
    order, payment = await receipts.read(case)
    assert sum(not item.get('duplicate', False) for item in outcomes) == 1
    assert order.balance_paid == Decimal('500') and order.advance_paid == Decimal('1000')
    assert payment.status == TransactionStatus.SUCCESS and payment.verified_amount == Decimal('500')
    assert payment.gateway_response['quote']['total'] == '3499'
    assert len(receipts.sent) == 1 and receipts.durable_at_send == [True]
    body = receipts.sent[0]['text']['body']
    assert 'Remaining: ₹1,999.00' in body and 'fully paid' not in body and 'ready for shipping' not in body


@pytest.mark.parametrize('changes', [dict(amount_paise=99999), dict(currency='USD'), dict(amount_offset=1),
                                      dict(amount_paise=0), dict(transaction_id=''), dict(phone_number_id='wrong')])
async def test_invalid_receipt_never_credits_or_notifies(receipts, changes):
    case = await receipts.make(pilot=True)
    result = await receipts.apply(case, **changes)
    order, payment = await receipts.read(case)
    assert not result['success'] and result['reconciliation_required']
    assert order.advance_paid == 0 and order.balance_paid == 0 and order.flagged_for_review
    assert order.flag_reason.startswith('Founder fulfilment hold')
    assert payment.verified_at is None and payment.status == TransactionStatus.PENDING
    assert payment.gateway_response['pilot']['fulfilment_hold']
    assert receipts.sent == []


async def test_success_monotonic_and_extra_transaction_flagged(receipts):
    case = await receipts.make()
    await receipts.apply(case)
    for status in ['failed', 'unknown', 'pending']:
        assert (await receipts.apply(case, status=status)).get('ignored')
    assert not (await receipts.apply(case, transaction_id='different-transaction'))['success']
    order, payment = await receipts.read(case)
    assert payment.status == TransactionStatus.SUCCESS and payment.upi_id == case.transaction_id
    assert order.advance_paid == Decimal('1000') and order.flagged_for_review
    assert len(receipts.sent) == 1


async def test_unknown_does_not_mean_failed_and_valid_success_can_follow_failure(receipts):
    case = await receipts.make()
    await receipts.apply(case, status='unknown')
    assert (await receipts.read(case))[1].status == TransactionStatus.PENDING
    await receipts.apply(case, status='failed')
    assert (await receipts.read(case))[1].status == TransactionStatus.FAILED
    await receipts.apply(case)
    assert (await receipts.read(case))[1].status == TransactionStatus.SUCCESS


async def test_pilot_exact_binding_and_fulfilment_hold_survive_verified_payment(receipts):
    case = await receipts.make(pilot=True)
    await receipts.apply(case)
    order, payment = await receipts.read(case)
    assert order.status == OrderStatus.PENDING and order.flag_reason == 'Founder fulfilment hold'
    assert order.payment_status == PaymentStatus.ADVANCE_PAID and order.advance_paid == Decimal('1000')
    assert payment.gateway_response['receipt_notification']['status'] == 'accepted'
    assert 'Fulfilment remains on hold' in receipts.sent[0]['text']['body']
    async with async_session_maker() as db:
        messages = list(await db.scalars(select(Message).where(Message.conversation_id == case.conversation_id)))
        assert len(messages) == 1


async def test_pilot_missing_channel_and_foreign_conversation_fail_closed(receipts):
    case = await receipts.make(pilot=True)
    assert not (await receipts.apply(case, phone_number_id=None))['success']
    async with async_session_maker() as db:
        payment = await db.get(Payment, case.payment_id)
        payment.gateway_response = dict(payment.gateway_response, pilot=dict(payment.gateway_response['pilot'], conversation_id=str(uuid4())))
        await db.commit()
    assert not (await receipts.apply(case))['success']
    assert (await receipts.read(case))[0].advance_paid == 0


async def test_same_transaction_cannot_credit_two_references_concurrently(receipts):
    first, second = await receipts.make(), await receipts.make()
    shared = 'txn-shared-' + uuid4().hex
    outcomes = await asyncio.gather(receipts.apply(first, transaction_id=shared), receipts.apply(second, transaction_id=shared))
    assert sum(item['success'] for item in outcomes) == 1
    orders = [(await receipts.read(case))[0] for case in (first, second)]
    assert sum(order.advance_paid for order in orders) == Decimal('1000')
    assert len(receipts.sent) == 1


async def test_ambiguous_confirmation_is_not_retried_and_money_stays_recorded(receipts):
    receipts.timeout = True
    case = await receipts.make()
    await receipts.apply(case)
    await receipts.apply(case)
    order, payment = await receipts.read(case)
    assert order.advance_paid == Decimal('1000') and payment.status == TransactionStatus.SUCCESS
    assert payment.gateway_response['receipt_notification']['status'] == 'unknown'
    assert order.flagged_for_review and 'Review before resend' in order.flag_reason
    assert len(receipts.sent) == 1


async def test_additive_advance_and_later_fulfilment_status_are_preserved(receipts):
    case = await receipts.make(advance='500', status=OrderStatus.IN_PRODUCTION)
    await receipts.apply(case)
    order, _ = await receipts.read(case)
    assert order.advance_paid == Decimal('1500') and order.status == OrderStatus.IN_PRODUCTION


async def test_overpayment_and_cancelled_order_require_review(receipts):
    case = await receipts.make(total='1499', advance='1000')
    assert not (await receipts.apply(case))['success']
    cancelled = await receipts.make(status=OrderStatus.CANCELLED)
    assert not (await receipts.apply(cancelled))['success']
    assert receipts.sent == []


async def test_full_receipt_does_not_announce_shipping_readiness(receipts):
    case = await receipts.make(total='1000', purpose=PaymentType.FULL)
    await receipts.apply(case)
    assert (await receipts.read(case))[0].payment_status == PaymentStatus.FULLY_PAID
    assert 'Dispatch updates will follow when your order is ready' in receipts.sent[0]['text']['body']


async def test_receipt_wrapper_preserves_currency_offset_sender_and_unknown(monkeypatch):
    from app.api.webhooks import whatsapp
    calls = []
    class DB:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            pass
    class Service:
        def __init__(self, db):
            pass
        async def process_payment_webhook(self, **kwargs):
            calls.append(kwargs)
            return {'success': True}
    monkeypatch.setattr(whatsapp, 'async_session_maker', DB)
    monkeypatch.setattr(whatsapp, 'WhatsAppPaymentService', Service)
    await whatsapp.process_payment_status_update(dict(reference_id='synthetic', currency='USD',
        transaction={'id': 'txn-synthetic', 'status': 'pending'}, amount={'value': 1000, 'offset': 1}), 'sender-A')
    assert calls == [dict(reference_id='synthetic', transaction_id='txn-synthetic', status='unknown',
                          amount_paise=1000, currency='USD', amount_offset=1, phone_number_id='sender-A')]
    await whatsapp.process_payment_status_update(dict(reference_id='synthetic', transaction=None, amount=None), 'sender-A')
    assert calls[-1]['status'] == 'unknown'


async def test_queue_keeps_payment_receipts_bound_to_each_sender(monkeypatch):
    from app.api.webhooks import whatsapp
    # Exercise the existing payment-routing routine independently of durable receipts.
    from app.queue.tasks import _process_whatsapp_webhook_body as process_whatsapp_webhook_task
    from app.services import message_status_service
    from app.schemas.message import WhatsAppWebhookPayload
    process = AsyncMock()
    monkeypatch.setattr(whatsapp, 'process_payment_status_update', process)
    monkeypatch.setattr(message_status_service, 'process_message_statuses', AsyncMock())
    changes = []
    for label in ('A', 'B'):
        changes.append({'value': {'metadata': {'display_phone_number': 'synthetic', 'phone_number_id': 'sender-' + label},
                                 'statuses': [{'id': 'msg-' + label, 'status': 'sent', 'timestamp': '12345',
                                              'recipient_id': 'synthetic', 'payment': {'reference_id': 'ref-' + label,
                                                                                     'currency': 'INR'}}]}})
    payload = {'entry': [{'id': 'synthetic', 'changes': changes}]}
    assert [pair[1] for pair in WhatsAppWebhookPayload.model_validate(payload).get_statuses_with_phone_number_id()] == ['sender-A', 'sender-B']
    await process_whatsapp_webhook_task({}, payload)
    assert [call.args[1] for call in process.call_args_list] == ['sender-A', 'sender-B']
    assert [call.args[0]['reference_id'] for call in process.call_args_list] == ['ref-A', 'ref-B']


async def test_failed_event_from_wrong_sender_cannot_change_pending_payment(receipts):
    case = await receipts.make(pilot=True)
    assert not (await receipts.apply(case, status='failed', phone_number_id='foreign-sender'))['success']
    assert (await receipts.read(case))[1].status == TransactionStatus.PENDING


async def test_transient_receipt_failure_is_retryable_by_queue(monkeypatch):
    from app.api.webhooks import whatsapp
    class DB:
        async def __aenter__(self):
            return self
        async def __aexit__(self, *args):
            pass
    class Service:
        def __init__(self, db):
            pass
        async def process_payment_webhook(self, **kwargs):
            raise RuntimeError('synthetic database failure')
    monkeypatch.setattr(whatsapp, 'async_session_maker', DB)
    monkeypatch.setattr(whatsapp, 'WhatsAppPaymentService', Service)
    with pytest.raises(RuntimeError, match='synthetic database failure'):
        await whatsapp.process_payment_status_update({'reference_id': 'synthetic'}, 'sender-A')


@pytest.mark.parametrize('attempt', [1, 3])
async def test_queue_payment_retry_is_bounded(monkeypatch, attempt):
    from arq import Retry
    from app.api.webhooks import whatsapp
    # Exercise the existing payment-routing routine independently of durable receipts.
    from app.queue.tasks import _process_whatsapp_webhook_body as process_whatsapp_webhook_task
    from app.services import message_status_service
    monkeypatch.setattr(whatsapp, 'process_payment_status_update', AsyncMock(side_effect=RuntimeError('synthetic failure')))
    monkeypatch.setattr(message_status_service, 'process_message_statuses', AsyncMock())
    payload = {'entry': [{'id': 'test', 'changes': [{'value': {
        'metadata': {'display_phone_number': 'synthetic', 'phone_number_id': 'sender-A'},
        'statuses': [{'id': 'msg', 'status': 'sent', 'timestamp': '1', 'recipient_id': 'synthetic',
                      'payment': {'reference_id': 'ref'}}]}}]}]}
    with pytest.raises(Retry if attempt < 3 else RuntimeError):
        await process_whatsapp_webhook_task({'job_try': attempt}, payload)


async def test_admin_manual_receipt_route_cannot_verify_pilot(receipts):
    from fastapi import HTTPException
    from app.api.admin.whatsapp_payments import payment_status_webhook, PaymentWebhookPayload
    from app.api.deps import require_admin
    import inspect
    assert inspect.signature(payment_status_webhook).parameters['_'].default.dependency is require_admin
    case = await receipts.make(pilot=True)
    async with async_session_maker() as db:
        with pytest.raises(HTTPException) as error:
            await payment_status_webhook(PaymentWebhookPayload(reference_id=case.ref, transaction_id=case.transaction_id,
                status='success', amount_paise=case.amount, currency='INR', phone_number_id=case.phone_id),
                NS(client=None), db, NS())
        assert error.value.status_code == 409
    order, payment = await receipts.read(case)
    assert order.advance_paid == 0 and payment.status == TransactionStatus.PENDING and receipts.sent == []
