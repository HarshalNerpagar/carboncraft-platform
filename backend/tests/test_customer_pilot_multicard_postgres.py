"""Several cards in one order against real PostgreSQL: one QR for the summed advance, the order and the staff see every card.

Synthetic data and a disposable *_customer_pilot_test database only; nothing real is sent.
"""
from datetime import datetime, timezone
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from app.core.database import async_session_maker
from app.models import Conversation, Message, MessageType, Order, Payment, SenderType
from app.models.customer_pilot import PilotRun as Run, PilotTask as Task
from app.models.order import CardType, ServiceType
from app.models.payment import TransactionStatus
from app.services import customer_pilot_payments as payments
from app.services.customer_pilot_policy import QuoteSpec, compute_quote
from test_customer_pilot_postgres import pilot, proposal, _ISOLATED  # noqa: F401
from test_customer_pilot_owner_brain import SPEC, arrange, close, context_of, orders_and_payments, refused

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')]

GOLD_PLUS_CUSTOM = SPEC | {'mx_variant': 'amex-gold', 'extra_cards': [
    {'tier': 'classic', 'service': 'full', 'custom': True, 'mx_variant': None}]}
TWO_PLAIN = SPEC | {'extra_cards': [{'tier': 'classic', 'service': 'self', 'custom': False, 'mx_variant': None}]}
CLASSIC_PLUS_TAPNPAY = SPEC | {'service': 'full', 'extra_cards': [
    {'tier': 'tapnpay', 'service': 'full', 'custom': False, 'mx_variant': None}]}
TERMS = '{{quote_lines}}\nTotal {{quote_total}}, abhi {{quote_upfront}} aur baaki {{quote_balance}}. Ok likh dijiye, QR aa jayega.'


async def offer(pilot, cid, spec, words='Do cards chahiye'):
    await pilot.incoming(cid, words)
    job = await pilot.claim()
    assert (await pilot.complete(job, proposal(reply=TERMS, quote=spec, payment_offer=True)))['status'] == 'sent'
    return job


async def accept(pilot, cid, spec, **changes):
    await pilot.incoming(cid, 'ok')
    job = await pilot.claim()
    checkout = context_of(job)['checkout_context']
    decision = {'kind': 'accept_offer', 'quote_run_id': checkout['quote']['quote_run_id'],
        'message_ids': [m['id'] for m in checkout['customer_messages']], 'payment_question_message_id': None}
    return await pilot.complete(job, proposal(reply='Done.', quote=spec, payment_offer=True, payment_decision=decision, **changes))


async def customer_picture(pilot, cid, spec):
    mid = uuid4()
    async with async_session_maker() as db:
        db.add(Message(id=mid, conversation_id=cid, sender_type=SenderType.CUSTOMER, message_type=MessageType.IMAGE,
            content='', media_url='local:chip.jpg', whatsapp_message_id='in.' + uuid4().hex, created_at=datetime.now(timezone.utc)))
        await db.commit()
    await pilot.incoming(cid, message_id=mid)
    job = await pilot.claim()
    assert (await pilot.complete(job, proposal(reply='Chip dekh li ji. Ok likhiye, QR bhej deti hoon.',
        quote=spec, payment_offer=True)))['status'] == 'sent'


async def test_two_cards_get_one_qr_for_the_sum_of_their_advances_and_the_order_names_both(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    await pilot.incoming(cid, 'Amex gold self transfer aur ek customised full service')
    await pilot.incoming(cid, 'Order karna hai')
    job = await pilot.claim()
    offered = context_of(job)['direct_close_context']
    assert (await pilot.complete(job, close(job, offered['message_ids']) | {'quote': GOLD_PLUS_CUSTOM}))['status'] == 'sent'
    image, text = pilot.sent[-2:]
    assert image['type'] == 'image' and text['type'] == 'text'
    body = text['text']['body']
    for expected in ('Advance: ₹2,000', '2 cards in one order:', '1. AMEX Gold, self-transfer: ₹2,999',
                     '2. Your customised design, full service: ₹4,499', 'Total: ₹7,498', 'Remaining ₹5,498'):
        assert expected in body, expected
    computed = compute_quote(QuoteSpec.model_validate(GOLD_PLUS_CUSTOM))
    orders, rows = await orders_and_payments(cid)
    assert len(orders) == 1 and len(rows) == 1
    order, payment = orders[0], rows[0]
    # The QR amount, the payment, the order's advance and the computed advance are one number.
    qr = payment.gateway_response['direct_qr']
    assert qr['amount_paise'] == int(payment.amount * 100) == int(order.advance_amount * 100) == computed.pay_now_paise == 200000
    assert int(order.amount) == 7498 and int(order.subtotal) == 7498 and payment.status == TransactionStatus.PENDING
    assert payment.gateway_response['quote']['quantity'] == 2
    assert payment.gateway_response['quote']['spec']['extra_cards'][0]['custom'] is True
    # The order says "2 cards" wherever staff look.
    assert order.card_design == '2 cards: AMEX Gold + Customised design'
    assert order.card_type == CardType.CUSTOM and order.service_type == ServiceType.FULL_SERVICE
    assert order.card_quantity == 1  # originals coming in: the receipt check counts full-service cards
    assert '2 CARDS in this order' in order.internal_notes and '2 CARDS in this order' in order.customization_notes
    assert 'ONE card' in order.internal_notes


async def test_three_cards_offer_then_ok_sends_a_qr_for_three_advances(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    spec = TWO_PLAIN | {'extra_cards': TWO_PLAIN['extra_cards'] * 2}
    await offer(pilot, cid, spec, 'Teen cards ka total batao')
    offer_text = pilot.sent[-1]['text']['body']
    assert offer_text.startswith('1. Our design with your details, self-transfer: ₹2,999\n2. Our design')
    assert '3. Our design with your details, self-transfer: ₹2,999\nTotal ₹8,997, abhi ₹3,000 aur baaki ₹5,997.' in offer_text
    assert (await accept(pilot, cid, spec))['status'] == 'sent'
    assert [m['type'] for m in pilot.sent[-2:]] == ['image', 'text']
    orders, rows = await orders_and_payments(cid)
    assert int(orders[0].amount) == 8997 and int(rows[0].amount) == 3000
    assert rows[0].gateway_response['direct_qr']['amount_paise'] == 300000
    assert orders[0].card_quantity == 3 and orders[0].service_type == ServiceType.DIY
    assert 'Advance: ₹3,000' in pilot.sent[-1]['text']['body'] and '3 cards in one order:' in pilot.sent[-1]['text']['body']


async def test_a_repeat_qr_request_reuses_the_same_order_and_payment(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    await offer(pilot, cid, TWO_PLAIN)
    assert (await accept(pilot, cid, TWO_PLAIN))['status'] == 'sent'
    first_orders, first_rows = await orders_and_payments(cid)
    await pilot.incoming(cid, 'Send that QR again please')
    job = await pilot.claim()
    checkout = context_of(job)['checkout_context']
    decision = {'kind': 'explicit_request', 'quote_run_id': checkout['quote']['quote_run_id'],
        'message_ids': [m['id'] for m in checkout['customer_messages']], 'payment_question_message_id': None}
    assert (await pilot.complete(job, proposal(reply='Done.', quote=TWO_PLAIN, payment_offer=True, payment_decision=decision)))['status'] == 'sent'
    orders, rows = await orders_and_payments(cid)
    assert [o.id for o in orders] == [o.id for o in first_orders] and [p.id for p in rows] == [p.id for p in first_rows]
    assert len([m for m in pilot.sent if m['type'] == 'image']) == 2
    assert int(rows[0].amount) == 2000 and rows[0].gateway_response['direct_qr']['amount_paise'] == 200000


async def test_a_model_typed_amount_in_a_multi_card_reply_is_refused_and_nothing_is_created(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    await pilot.incoming(cid, 'Do cards ka total')
    job = await pilot.claim()
    before = len(pilot.sent)
    result = await pilot.complete(job, proposal(reply='Dono cards ₹5998, abhi ₹2000.', quote=TWO_PLAIN, payment_offer=True))
    assert result['status'] == 'retry_queued' and len(pilot.sent) == before
    assert not (await orders_and_payments(cid))[0]


async def test_four_cards_are_refused_at_the_gateway_and_nothing_is_created(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    await pilot.incoming(cid, 'Chaar cards chahiye')
    job = await pilot.claim()
    before = len(pilot.sent)
    spec = TWO_PLAIN | {'extra_cards': TWO_PLAIN['extra_cards'] * 3}
    result = await pilot.complete(job, proposal(reply=TERMS, quote=spec, payment_offer=True))
    assert result['status'] == 'retry_queued' and len(pilot.sent) == before
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        failure = run.proposal['_recovery']['failures'][0]['metrics']
        assert failure['validation_errors'][0]['type'] == 'too_long' and 'extra_cards' in failure['validation_errors'][0]['field']
    assert not (await orders_and_payments(cid))[0]


async def test_a_direct_close_never_carries_a_tapnpay_card_in_any_position(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    await pilot.incoming(cid, 'Classic aur tapnpay dono')
    await pilot.incoming(cid, 'Order karna hai')
    job = await pilot.claim()
    ids = context_of(job)['direct_close_context']['message_ids']
    await refused(pilot, cid, job, close(job, ids) | {'quote': CLASSIC_PLUS_TAPNPAY}, 'tapnpay_chip_check_first')


@pytest.mark.parametrize('picture,stated', [(False, False), (True, False), (False, True)])
async def test_a_tapnpay_second_card_needs_both_the_chip_picture_and_the_models_statement(pilot, monkeypatch, picture, stated):
    cid = await arrange(pilot, monkeypatch)
    await offer(pilot, cid, CLASSIC_PLUS_TAPNPAY, 'Classic aur tapnpay dono chahiye')
    if picture:
        await customer_picture(pilot, cid, CLASSIC_PLUS_TAPNPAY)
    before = len(pilot.sent)
    assert (await accept(pilot, cid, CLASSIC_PLUS_TAPNPAY, **({'chip_cleared': True} if stated else {})))['status'] == 'sent'
    assert [m['type'] for m in pilot.sent[before:]] == ['text'] and 'photo of the chip' in pilot.sent[-1]['text']['body']
    assert not (await orders_and_payments(cid))[0]  # no order, no payment, nothing charged


async def test_a_tapnpay_second_card_goes_with_the_picture_and_the_statement(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    await offer(pilot, cid, CLASSIC_PLUS_TAPNPAY, 'Classic aur tapnpay dono chahiye')
    await customer_picture(pilot, cid, CLASSIC_PLUS_TAPNPAY)
    before = len(pilot.sent)
    assert (await accept(pilot, cid, CLASSIC_PLUS_TAPNPAY, chip_cleared=True))['status'] == 'sent'
    assert [m['type'] for m in pilot.sent[before:]] == ['image', 'text']
    orders, rows = await orders_and_payments(cid)
    # A Classic card (1,000) and a TapNpay card (2,000) each bring their own normal advance.
    assert len(orders) == 1 and int(rows[0].amount) == 3000 and rows[0].gateway_response['direct_qr']['amount_paise'] == 300000
    assert orders[0].card_type == CardType.NFC and orders[0].card_design == '2 cards: Our design + TapNpay metal card'
    assert int(orders[0].amount) == 3499 + 6999


async def test_the_team_is_told_how_many_cards_when_the_advance_is_verified(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    await offer(pilot, cid, GOLD_PLUS_CUSTOM)
    assert (await accept(pilot, cid, GOLD_PLUS_CUSTOM))['status'] == 'sent'
    async with async_session_maker() as db:
        order = await db.scalar(select(Order).where(Order.conversation_id == cid))
        payment = await db.scalar(select(Payment).where(Payment.order_id == order.id))
        conversation = await db.get(Conversation, cid)
        payment.status, payment.verified_at = TransactionStatus.SUCCESS, datetime.now(timezone.utc)
        await payments.apply_verified_order_workflow(db, payment, order, conversation)
        await db.commit()
        task = await db.scalar(select(Task).where(Task.kind == 'order_ready', Task.title.like('%' + order.order_number + '%')))
        assert task.title == f'Paid order: {order.order_number} (2 CARDS)'
        assert task.summary.startswith('Advance verified for 2 CARDS.')
        assert '1. AMEX Gold, self-transfer' in task.summary and '2. Your customised design, full service' in task.summary
        assert 'ONE card' in task.summary
        notice = payments.verified_payment_notice(payment, order)
        assert 'your first card' in notice and 'other card(s)' in notice
        context = await payments.payment_context(db, await db.get(Conversation, cid))
        assert context['cards_in_order'] == 2 and context['details_form_covers'] == 'first card only'


async def test_a_single_card_order_is_exactly_as_it_was(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    await offer(pilot, cid, SPEC, 'Self transfer ka total batao')
    assert pilot.sent[-1]['text']['body'] == 'Our design with your details, self-transfer: ₹2,999\nTotal ₹2,999, abhi ₹1,000 aur baaki ₹1,999. Ok likh dijiye, QR aa jayega.'
    assert (await accept(pilot, cid, SPEC))['status'] == 'sent'
    orders, rows = await orders_and_payments(cid)
    order, payment = orders[0], rows[0]
    assert (order.card_quantity, order.card_design, order.card_type, order.service_type) == (
        1, 'Metal card', CardType.WEBSITE_DESIGN, ServiceType.DIY)
    assert 'CARDS' not in order.internal_notes and 'extra_cards' not in payment.gateway_response['quote']['spec']
    assert payment.gateway_response['quote']['quantity'] == 1
    body = pilot.sent[-1]['text']['body']
    assert body.startswith('*Advance: ₹1,000*\nOrder: ' + order.order_number + ' · Total: ₹2,999\nRemaining ₹1,999 once your card is ready')
    assert 'cards in one order' not in body
    assert payments.payment_card_count(payment) == 1
