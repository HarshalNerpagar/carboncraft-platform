from uuid import UUID
from sqlalchemy import select
import pytest
from app.core.database import async_session_maker
from app.models import Message
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotTask as Task
from app.services import customer_pilot as live
from app.services import customer_pilot_followups as followups
from test_customer_pilot_postgres import pilot, proposal, _ISOLATED

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable DB only')]

async def finish(pilot, job, data):
    async with async_session_maker() as db:
        return await live.complete(db, UUID(job['id']), job['lease_token'], data, 'gpt-6-astra', 1)

async def test_closing_ack_silent_without_changing_last_reply_or_sending(pilot):
    cid = await pilot.conversation()
    await pilot.incoming(cid, 'How does it work?')
    await finish(pilot, await pilot.claim(), proposal(reply='Your original card stays with you.'))
    count = len(pilot.sent)
    async with async_session_maker() as db:
        before = (await db.scalar(select(Session).where(Session.conversation_id == cid))).last_reply_at
    await pilot.incoming(cid, 'Oky thank you so much')
    result = await finish(pilot, await pilot.claim(), proposal(reply=''))
    assert result['status'] == 'no_reply' and len(pilot.sent) == count
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        assert session.last_reply_at == before and session.owner == 'pilot'
    await pilot.incoming(cid, 'What is the price?')
    assert await pilot.claim() is not None

@pytest.mark.parametrize('first, incoming', [('Which service do you want?', ['yes']),
    ('The card is ready.', ['What is the price?', 'okay']), ('The card is ready.', ['yes change service'])])
async def test_silence_rejected_for_question_answer_and_unanswered_burst(pilot, first, incoming):
    cid = await pilot.conversation()
    await pilot.incoming(cid, 'Hi')
    await finish(pilot, await pilot.claim(), proposal(reply=first))
    for text in incoming: await pilot.incoming(cid, text)
    result = await finish(pilot, await pilot.claim(), proposal(reply=''))
    assert result['status'] != 'no_reply'

async def test_delivery_failure_is_in_model_context(pilot):
    cid = await pilot.conversation()
    await pilot.incoming(cid, 'Hi')
    await finish(pilot, await pilot.claim(), proposal(reply='Here is your guide.'))
    async with async_session_maker() as db:
        message = await db.scalar(select(Message).where(Message.conversation_id == cid, Message.sender_type == 'ai'))
        message.failed_at = live.now()
        await db.commit()
    await pilot.incoming(cid, 'Nothing arrived')
    job = await pilot.claim()
    assert '"delivery_status": "failed"' in job['prompt'] or '"delivery_status":"failed"' in job['prompt']

async def test_open_staff_review_blocks_sales_followup(pilot):
    from test_customer_pilot_production_postgres import production
    production(pilot)
    cid = await pilot.conversation()
    await pilot.incoming(cid, 'I want 300 visiting cards')
    await finish(pilot, await pilot.claim(), proposal(reply='Our team will check the bulk quote.',
        lead=dict(heat='warm',intent='buying',goal='300 cards',reason='Bulk request',next_action='Staff quote'),
        tasks=[dict(kind='other',title='Bulk quote',summary='300 cards, three variants of 100')]))
    async with async_session_maker() as db:
        s = await db.scalar(select(Session).where(Session.conversation_id == cid))
        from app.models import Conversation
        assert not await followups.qualifies(db, pilot.cfg, await db.get(Conversation,cid),s)

async def test_full_service_change_preserves_payment_and_logs_once(pilot):
    from test_customer_pilot_production_postgres import production
    production(pilot)
    pilot.cfg['production_orders'] = True
    from test_customer_pilot_orders_postgres import add_order
    from app.models.order import Order, ServiceType
    from app.models.order_audit_log import OrderAuditLog
    cid = await pilot.conversation()
    ref = await add_order(cid, service_type=ServiceType.DIY, subtotal=2999, amount=2999, advance_paid=1000)
    data = proposal(reply='I will check this change.', order_change={'order_number':ref, 'service':'full_service'})
    await pilot.incoming(cid, "I don't want self transfer. I will pay remaining amount also")
    assert (await finish(pilot, await pilot.claim(), data))['status'] == 'sent'
    async with async_session_maker() as db:
        order = await db.scalar(select(Order).where(Order.order_number==ref))
        assert order.service_type == ServiceType.FULL_SERVICE and order.amount == 3499
        assert order.total_paid == 1000 and order.balance_due == 2499
        assert len(list(await db.scalars(select(OrderAuditLog).where(OrderAuditLog.order_id==order.id)))) == 1
        assert await db.scalar(select(Task).where(Task.kind=='order_change_notice', Task.session_id==
            (select(Session.id).where(Session.conversation_id==cid).scalar_subquery())))
    await pilot.incoming(cid, 'Please switch to full service')
    await finish(pilot, await pilot.claim(), data)
    async with async_session_maker() as db:
        order = await db.scalar(select(Order).where(Order.order_number==ref))
        assert order.amount == 3499
        assert len(list(await db.scalars(select(OrderAuditLog).where(OrderAuditLog.order_id==order.id)))) == 1

@pytest.mark.parametrize('case', ['other_customer','other_brand','production','cod','price','not_request','pending_payment'])
async def test_order_change_rejects_unowned_or_unsafe_orders(pilot, case):
    from test_customer_pilot_production_postgres import production
    production(pilot)
    pilot.cfg['production_orders'] = True
    from test_customer_pilot_orders_postgres import add_order
    from app.models.order import Order, ServiceType, OrderStatus, PaymentStatus
    from app.models.payment import Payment, PaymentType, TransactionStatus
    from uuid import uuid4
    from decimal import Decimal
    cid = await pilot.conversation()
    changes = dict(service_type=ServiceType.DIY, subtotal=2999, amount=2999, advance_paid=1000)
    if case in {'other_customer','other_brand'}: changes[case] = True
    if case=='production': changes['status']=OrderStatus.IN_PRODUCTION
    if case=='cod': changes['payment_status']=PaymentStatus.COD
    if case=='price': changes['amount']=3200
    ref = await add_order(cid, **changes)
    if case=='pending_payment':
        async with async_session_maker() as db:
            o = await db.scalar(select(Order).where(Order.order_number==ref))
            db.add(Payment(id=uuid4(),order_id=o.id,payment_type=PaymentType.ADVANCE,
                amount=Decimal('1000'),status=TransactionStatus.PENDING))
            await db.commit()
    await pilot.incoming(cid, 'I want full service' if case!='not_request' else 'What does full service cost?')
    await finish(pilot, await pilot.claim(), proposal(reply='I will check.', order_change={'order_number':ref,'service':'full_service'}))
    async with async_session_maker() as db:
        order = await db.scalar(select(Order).where(Order.order_number==ref))
        assert order.service_type == ServiceType.DIY and order.amount == changes['amount']

async def test_quote_reply_cannot_be_silenced(pilot):
    cid = await pilot.conversation()
    await pilot.incoming(cid, 'Show designs')
    await finish(pilot,await pilot.claim(),proposal(reply='Here is one design.'))
    async with async_session_maker() as db:
        previous = await db.scalar(select(Message).where(Message.conversation_id==cid, Message.sender_type=='ai'))
        mid=previous.id
    _, incoming = await pilot.incoming(cid,'yes')
    async with async_session_maker() as db:
        m=await db.get(Message,incoming);m.reply_to_message_id=mid;await db.commit()
    await finish(pilot,await pilot.claim(),proposal(reply=''))
    async with async_session_maker() as db:
        run=await db.scalar(select(Run).where(Run.message_id==incoming))
        assert run.status != 'no_reply'

@pytest.mark.parametrize('words', ['Bhej dijiye main baad main karta huu','Yes please send the payment request'])
async def test_natural_payment_confirmation_creates_native_request_without_model(pilot, words):
    from test_customer_pilot_postgres import enable_test_payments, payment_offer
    from app.models import Channel
    enable_test_payments(pilot)
    async with async_session_maker() as db:
        pilot.cfg['native_payment']['phone_number_id'] = (await db.get(Channel,pilot.channel_id)).phone_number_id
    cid=await pilot.conversation()
    await payment_offer(pilot,cid)
    await pilot.incoming(cid,words)
    assert await pilot.claim() is None
    assert len([p for p in pilot.sent if p.get('interactive',{}).get('type')=='order_details']) == 1


async def test_variant_previews_selected_and_bound_to_reviewed_bytes():
    from app.services.customer_pilot_media import samples, SAMPLES, design_payload
    import hashlib
    ids = {x['id'] for x in live.context_catalogue([{'speaker':'customer','text':'Show gold MX silver MX and Centurion Black'}])}
    for asset in samples():
        if asset['id'].startswith('preview-mx-'):
            assert asset['id'] in ids
            assert hashlib.sha256((SAMPLES/asset['filename']).read_bytes()).hexdigest()==asset['sha256']
            payload = design_payload(asset)
            assert payload['_sample_id']==asset['id'] and 'design preview' in payload['image']['caption']
