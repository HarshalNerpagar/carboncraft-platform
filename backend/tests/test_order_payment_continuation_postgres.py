"""Real receipt transaction/outbox; provider and Redis operations are synthetic."""
from datetime import timedelta
from decimal import Decimal
from types import SimpleNamespace as NS
from uuid import uuid4
from unittest.mock import AsyncMock
import pytest
from sqlalchemy import select
from app.core.database import async_session_maker
from app.models import Agent, AgentRole, Conversation, Message, SenderType
from app.models.customer_pilot import PilotSession
from app.models.order import Order, OrderStatus, PaymentStatus, CardType, ServiceType
from app.models.payment import Payment, PaymentType, PaymentMethod, TransactionStatus
from app.services import order_payment_continuation as flow
from app.services.payment_service import PaymentService
from test_customer_pilot_postgres import pilot, _ISOLATED

pytestmark=[pytest.mark.asyncio,pytest.mark.skipif(not _ISOLATED,reason='Disposable PostgreSQL required')]


async def make_case(pilot,monkeypatch,*,advance=500,details=False,pickup=False,temporary=False,brand='carboncraft'):
    from app.services import customer_pilot_receipt_notification as receipt
    from app.services import order_confirmation_delivery as delivery
    import importlib
    whatsapp_client = importlib.import_module("app.integrations.whatsapp_client")
    from app.websocket.manager import connection_manager
    monkeypatch.setattr(receipt,'claim_details_template',AsyncMock(return_value='synthetic-form-claim'))
    monkeypatch.setattr(receipt,'release_details_claim',AsyncMock())
    monkeypatch.setattr(delivery,'register_card_details_message',AsyncMock())
    monkeypatch.setattr(connection_manager,'send_to_conversation_subscribers',AsyncMock())
    monkeypatch.setattr(connection_manager,'broadcast_to_all',AsyncMock())
    async def handle_response(response):
        if response.status_code!=200:
            from app.integrations.whatsapp_client import WhatsAppAPIError
            raise WhatsAppAPIError('Synthetic provider rejection',error_code=131000)
        return response.json()
    monkeypatch.setattr(whatsapp_client,'whatsapp_client_for',lambda ch:NS(
        base_url='https://invalid.test',_get_headers=lambda:{},_handle_response=handle_response))
    cid=await pilot.conversation()
    await pilot.incoming(cid,'Payment sent')
    async with async_session_maker() as db:
        conv=await db.get(Conversation,cid)
        sid=await db.scalar(select(PilotSession.id).where(PilotSession.conversation_id==cid))
        if temporary:
            session=await db.get(PilotSession,sid)
            session.owner,session.status='human','paused'
            session.handback_state={'version':1,'mode':'temporary','reason':'agent_reply'}
        actor=Agent(id=uuid4(),email=uuid4().hex+'@invalid.test',password_hash='unused',name='Synthetic',role=AgentRole.ADMIN)
        order=Order(id=uuid4(),order_number='FLOW-'+uuid4().hex[:8],customer_id=conv.customer_id,
            conversation_id=cid,brand_id=conv.brand_id,card_type=CardType.GOLD,
            service_type=ServiceType.FULL_SERVICE,amount=Decimal(4999),subtotal=Decimal(4999),
            advance_amount=Decimal(advance),advance_paid=0,balance_paid=0,status=OrderStatus.PENDING,
            payment_status=PaymentStatus.PENDING,awaiting_payment_verification=True,pickup_requested=pickup,
            card_details_submitted_at=flow.now() if details else None)
        payment=Payment(id=uuid4(),order_id=order.id,brand_id=order.brand_id,amount=Decimal(advance),
            payment_type=PaymentType.ADVANCE,method=PaymentMethod.UPI,status=TransactionStatus.PENDING,currency='INR')
        db.add_all([actor,order,payment]);await db.commit()
        return NS(cid=cid,sid=sid,oid=order.id,pid=payment.id,actor=actor.id)


async def verify(case):
    async with async_session_maker() as db:
        await PaymentService(db).verify_payment(case.pid,case.actor)


async def run(case):
    async with async_session_maker() as db:
        await flow.process(db,case.pid)


async def read(case):
    async with async_session_maker() as db:
        p=await db.get(Payment,case.pid);o=await db.get(Order,case.oid);s=await db.get(PilotSession,case.sid)
        return p,o,s


@pytest.mark.parametrize('advance',[500,1000,1400])
async def test_verification_durably_queues_then_sends_receipt_and_form_once(pilot,monkeypatch,advance):
    case=await make_case(pilot,monkeypatch,advance=advance)
    await verify(case)
    p,o,_=await read(case)
    assert p.status==TransactionStatus.SUCCESS and p.verified_amount==advance
    assert p.gateway_response[flow.KEY]['status']=='queued'
    assert o.advance_paid==advance and o.advance_amount==advance and o.status==OrderStatus.ADVANCE_RECEIVED
    assert pilot.sent==[]
    await run(case)
    assert len(pilot.sent)==2
    assert pilot.sent[0]['type']=='text' and f'₹{advance:,}' in pilot.sent[0]['text']['body']
    assert pilot.sent[1]['type']=='template'
    p,o,_=await read(case)
    assert p.gateway_response[flow.KEY]['status']=='complete'
    await verify(case);await run(case)
    assert len(pilot.sent)==2 and o.advance_paid==advance
    from app.websocket.manager import connection_manager
    assert connection_manager.send_to_conversation_subscribers.await_count==2
    assert connection_manager.broadcast_to_all.await_count==2


async def test_already_submitted_details_are_not_requested_again(pilot,monkeypatch):
    case=await make_case(pilot,monkeypatch,details=True)
    await verify(case);await run(case)
    assert len(pilot.sent)==1
    assert (await read(case))[1].status==OrderStatus.CONFIRMED
    assert (await read(case))[0].gateway_response[flow.KEY]['steps'][1]['status']=='skipped'


async def test_ordinary_human_assignment_preserved_during_transactional_flow(pilot,monkeypatch):
    case=await make_case(pilot,monkeypatch,temporary=True)
    await verify(case);await run(case)
    assert len(pilot.sent)==2
    _,_,session=await read(case)
    assert (session.owner,session.status)==('human','paused')


@pytest.mark.parametrize('kind',['stop','human_only','closed','wrong_customer','unverified','underpaid'])
async def test_current_receipt_and_control_rechecks_block_unsafe_send(pilot,monkeypatch,kind):
    case=await make_case(pilot,monkeypatch)
    await verify(case)
    async with async_session_maker() as db:
        session=await db.get(PilotSession,case.sid);conv=await db.get(Conversation,case.cid)
        payment=await db.get(Payment,case.pid);order=await db.get(Order,case.oid)
        if kind=='stop':session.status='stopped'
        if kind=='human_only':session.handback_state={'mode':'human_only','reason':'customer_person_only'}
        if kind=='closed':
            from app.models.conversation import ConversationStatus
            conv.status=ConversationStatus.CLOSED
        if kind=='wrong_customer':
            state=dict(payment.gateway_response[flow.KEY]);state['customer_id']=str(uuid4());flow.save(payment,state)
        if kind=='unverified':payment.status=TransactionStatus.REFUNDED
        if kind=='underpaid':order.advance_paid=Decimal(100)
        await db.commit()
    await run(case)
    assert pilot.sent==[]
    assert (await read(case))[0].gateway_response[flow.KEY]['status']=='blocked'


async def test_pickup_intake_queued_but_not_booked_or_labelled(pilot,monkeypatch):
    from app.models.order_pickup import OrderPickupTask
    from app.models.shiprocket_pickup import ShiprocketPickupIntent
    from app.services import shiprocket_pickup_service as pickup
    monkeypatch.setattr(pickup,'order_enabled',lambda *a:True)
    case=await make_case(pilot,monkeypatch,pickup=True,advance=1400)
    await verify(case)
    async with async_session_maker() as db:
        task=await db.scalar(select(OrderPickupTask).where(OrderPickupTask.order_id==case.oid))
        intent=await db.scalar(select(ShiprocketPickupIntent).where(ShiprocketPickupIntent.order_id==case.oid))
        assert task.status=='awaiting_address' and intent.state=='awaiting_confirmation'
        assert not intent.confirmed_at and not intent.provider_order_id and not intent.label_url
    await run(case)
    assert 'pickup' in pilot.sent[0]['text']['body'].lower()
    assert 'once collection is scheduled' in pilot.sent[0]['text']['body']
    assert all(p['type']!='document' for p in pilot.sent)


async def test_unknown_provider_result_waits_for_correlated_receipt(pilot,monkeypatch):
    case=await make_case(pilot,monkeypatch)
    await verify(case)
    pilot.fail=True
    await run(case)
    p,_,_=await read(case)
    assert p.gateway_response[flow.KEY]['status']=='unknown'
    before=len(pilot.sent)
    await run(case);assert len(pilot.sent)==before
    opaque=pilot.sent[-1]['biz_opaque_callback_data']
    async with async_session_maker() as db:
        from app.models import Channel
        channel=(await db.get(Conversation,case.cid)).channel_id
        assert not await flow.record_receipt(db,'wamid.synthetic.delivered','delivered',opaque=opaque,channel_id=uuid4())
        assert await flow.record_receipt(db,'wamid.synthetic.delivered','delivered',opaque=opaque,channel_id=channel)
    pilot.fail=False
    await run(case)
    assert len(pilot.sent)==before+1
    assert (await read(case))[0].gateway_response[flow.KEY]['status']=='complete'


async def test_early_receipt_and_duplicate_callback_do_not_duplicate_message(pilot,monkeypatch):
    case=await make_case(pilot,monkeypatch,details=True)
    await verify(case);await run(case)
    opaque=pilot.sent[0]['biz_opaque_callback_data']
    async with async_session_maker() as db:
        p=await db.get(Payment,case.pid);state=p.gateway_response[flow.KEY]
        provider=state['steps'][0]['provider_id'];channel=(await db.get(Conversation,case.cid)).channel_id
        assert await flow.record_receipt(db,provider,'read',opaque=opaque,channel_id=channel)
        assert await flow.record_receipt(db,provider,'failed',opaque=opaque,channel_id=channel)
        assert (await db.get(Payment,case.pid)).gateway_response[flow.KEY]['steps'][0]['delivery_status']=='read'
        rows=list(await db.scalars(select(Message).where(Message.whatsapp_message_id==provider)))
        assert len(rows)==1


async def test_concurrent_worker_and_double_verification_are_once_only(pilot,monkeypatch):
    import asyncio
    case=await make_case(pilot,monkeypatch)
    await asyncio.gather(verify(case),verify(case))
    await asyncio.gather(run(case),run(case))
    assert len(pilot.sent)==2
    assert (await read(case))[1].advance_paid==500


async def test_closed_window_reuses_approved_combined_template(pilot,monkeypatch):
    case=await make_case(pilot,monkeypatch)
    await verify(case)
    async with async_session_maker() as db:
        session=await db.get(PilotSession,case.sid);session.last_inbound_at=flow.now()-timedelta(days=2)
        messages=list(await db.scalars(select(Message).where(Message.conversation_id==case.cid)))
        for message in messages:message.provider_sent_at=flow.now()-timedelta(days=2)
        await db.commit()
    await run(case)
    from app.services.order_message_templates import ORDER_CONFIRM_DETAILS_TEMPLATE_NAME
    assert len(pilot.sent)==1 and pilot.sent[0]['template']['name']==ORDER_CONFIRM_DETAILS_TEMPLATE_NAME
    assert (await read(case))[0].gateway_response[flow.KEY]['status']=='complete'


async def test_manual_receipt_enables_metalexpress_pickup_with_exact_evidence(pilot,monkeypatch):
    from app.models import Brand,Channel
    from app.models.shiprocket_pickup import ShiprocketPickupIntent
    from app.services import shiprocket_pickup_service as pickup
    from app.services.shiprocket_pickup_payment_evidence import verified_pickup_payment
    monkeypatch.setattr(pickup,'order_enabled',lambda *a:True)
    case=await make_case(pilot,monkeypatch,pickup=True,advance=1400)
    async with async_session_maker() as db:
        brand=await db.scalar(select(Brand).where(Brand.slug=='metalexpress'))
        if not brand:
            brand=Brand(id=uuid4(),slug='metalexpress',name='Synthetic MetalExpress');db.add(brand);await db.flush()
        order=await db.get(Order,case.oid);payment=await db.get(Payment,case.pid);conv=await db.get(Conversation,case.cid)
        channel=await db.get(Channel,conv.channel_id)
        order.brand_id=payment.brand_id=conv.brand_id=channel.brand_id=brand.id
        await db.commit()
    await verify(case)
    async with async_session_maker() as db:
        assert await verified_pickup_payment(db,await db.get(Order,case.oid),'metalexpress')
        assert await db.scalar(select(ShiprocketPickupIntent.id).where(ShiprocketPickupIntent.order_id==case.oid))
        payment=await db.get(Payment,case.pid)
        payment.verified_amount=Decimal(100)
        await db.commit()
        assert not await verified_pickup_payment(db,await db.get(Order,case.oid),'metalexpress')


async def test_paid_transaction_grant_keeps_human_owner_but_allows_pickup_notifications(pilot,monkeypatch):
    case=await make_case(pilot,monkeypatch,temporary=True)
    await verify(case);await run(case)
    async with async_session_maker() as db:
        conv=await db.get(Conversation,case.cid);session=await db.get(PilotSession,case.sid);order=await db.get(Order,case.oid)
        assert await flow.pickup_transaction_authorized(db,order,conv,session)
        session.handback_state={'mode':'human_only','reason':'customer_requested_person'}
        await db.commit()
        assert not await flow.pickup_transaction_authorized(db,order,conv,session)


async def test_real_proof_is_answered_without_cancelling_a_later_question(pilot,monkeypatch):
    from app.models.order_attachment import OrderAttachment
    from app.models.customer_pilot import PilotRun
    case=await make_case(pilot,monkeypatch)
    async with async_session_maker() as db:
        proof_message=await db.scalar(select(Message).where(Message.conversation_id==case.cid,
            Message.sender_type==SenderType.CUSTOMER)
            .order_by(Message.created_at.desc()).limit(1))
        attachment=OrderAttachment(id=uuid4(),order_id=case.oid,file_name='synthetic-receipt.png',
            file_path='/synthetic/receipt.png',file_type='image',mime_type='image/png',file_size=100,
            is_payment_proof=True,source_message_id=proof_message.id)
        db.add(attachment);await db.commit();proof_id=attachment.id;source_id=proof_message.id
    await pilot.incoming(case.cid,'A new, unrelated design question')
    async with async_session_maker() as db:
        latest=await db.scalar(select(Message).where(Message.conversation_id==case.cid).order_by(Message.created_at.desc()).limit(1))
        later_id=latest.id
        await PaymentService(db).verify_payment(case.pid,case.actor,proof_attachment_id=proof_id)
    await run(case)
    async with async_session_maker() as db:
        original=await db.scalar(select(PilotRun).where(PilotRun.message_id==source_id))
        later=await db.scalar(select(PilotRun).where(PilotRun.message_id==later_id))
        assert original.status=='cancelled'
        assert later.status=='queued'
        # Keep the intentionally unanswered synthetic turn out of later modules' global claim scans.
        later.status='cancelled';await db.commit()


async def test_other_sends_wait_for_post_payment_attempt_and_unknown_state(pilot,monkeypatch):
    from app.services import customer_pilot_staff_control,customer_pilot_handback
    case=await make_case(pilot,monkeypatch);await verify(case)
    async with async_session_maker() as db:
        payment=await db.get(Payment,case.pid);state=dict(payment.gateway_response[flow.KEY])
        state['status']='sending';flow.save(payment,state);await db.commit()
        session=await db.get(PilotSession,case.sid)
        assert await customer_pilot_staff_control.dispatch_pending(db,session)
        assert await customer_pilot_handback._dispatch_state(db,session)=='busy'
        state['status']='unknown';flow.save(payment,state);await db.commit()
        assert await customer_pilot_handback._dispatch_state(db,session)=='unknown'


async def test_bank_verification_api_keeps_event_after_queue_outage(pilot,monkeypatch):
    from fastapi import FastAPI
    from httpx import AsyncClient,ASGITransport
    from app.api.admin import orders as api
    from app.api.deps import get_current_agent
    from app.queue import client, tasks
    case=await make_case(pilot,monkeypatch)
    async with async_session_maker() as db: actor=await db.get(Agent,case.actor)
    monkeypatch.setattr(client,'enqueue',AsyncMock(side_effect=RuntimeError('Synthetic queue outage')))
    app=FastAPI();app.include_router(api.router,prefix='/orders')
    async def identity():return actor
    app.dependency_overrides[get_current_agent]=identity
    async with AsyncClient(transport=ASGITransport(app=app),base_url='http://test') as http:
        response=await http.post(f'/orders/{case.oid}/verify-payment',json={})
        assert response.status_code==200,response.text
        assert response.json()['post_payment_followup']['status']=='queued'
        assert response.json()['payment_status']=='advance_paid'
    assert not pilot.sent
    await tasks.continue_verified_payment_task({},str(case.pid))
    assert len(pilot.sent)==2


async def test_definite_rejection_and_unmatched_callbacks_cannot_resend(pilot,monkeypatch):
    from app.integrations.whatsapp_client import WhatsAppAPIError
    case=await make_case(pilot,monkeypatch);await verify(case)
    pilot.rejection={'error':{'message':'Synthetic rejection','code':131000}}
    await run(case)
    assert (await read(case))[0].gateway_response[flow.KEY]['status']=='review_required'
    count=len(pilot.sent);await run(case);assert len(pilot.sent)==count


async def test_manual_send_lock_respects_pending_transactional_message(pilot,monkeypatch):
    from app.services import customer_pilot_handback as handback
    case=await make_case(pilot,monkeypatch);await verify(case)
    async with async_session_maker() as db:
        payment=await db.get(Payment,case.pid);state=dict(payment.gateway_response[flow.KEY])
        state['status']='sending';flow.save(payment,state);await db.commit()
        from app.services.customer_pilot import lock_session
        conv,session=await lock_session(db,case.sid)
        from fastapi import HTTPException
        with pytest.raises(HTTPException):
            await handback.manual_start(db,conv,session,{'auto_handback_enabled':True},'synthetic-token',actor_id=case.actor)


@pytest.mark.parametrize('advance',[500,1000,1400])
async def test_details_submitted_after_verification_confirms_order(pilot,monkeypatch,advance):
    from app.api.website.orders import submit_card_details,CardDetailsSubmit,_make_card_link_token
    from app.models import Brand
    case=await make_case(pilot,monkeypatch,advance=advance)
    await verify(case)
    async with async_session_maker() as db:
        order=await db.get(Order,case.oid);brand=await db.get(Brand,order.brand_id)
        assert order.status==OrderStatus.ADVANCE_RECEIVED
        await submit_card_details(CardDetailsSubmit(token=_make_card_link_token(order.id),nameOnCard='SYNTHETIC',
            shippingName='Synthetic buyer',shippingAddress='12 Synthetic Street',shippingCity='Nashik',
            shippingState='Maharashtra',shippingPincode='422003'),db,brand)
        await db.refresh(order)
        assert order.status==OrderStatus.CONFIRMED and order.confirmed_at and order.card_details_submitted_at
        assert order.advance_amount==advance and order.advance_paid==advance


@pytest.mark.parametrize('scenario',['underpaid','not_verified','already_in_production'])
async def test_details_save_cannot_fabricate_readiness_or_rewind_progress(pilot,monkeypatch,scenario):
    from app.api.website.orders import submit_card_details,CardDetailsSubmit,_make_card_link_token
    from app.models import Brand
    case=await make_case(pilot,monkeypatch)
    if scenario!='not_verified':await verify(case)
    async with async_session_maker() as db:
        order=await db.get(Order,case.oid);brand=await db.get(Brand,order.brand_id)
        if scenario=='underpaid':order.advance_paid=100
        if scenario=='already_in_production':order.status=OrderStatus.IN_PRODUCTION
        expected=order.status;await db.commit()
        await submit_card_details(CardDetailsSubmit(token=_make_card_link_token(order.id),nameOnCard='SYNTHETIC',
            shippingName='Synthetic buyer',shippingAddress='12 Synthetic Street',shippingCity='Nashik',
            shippingState='Maharashtra',shippingPincode='422003'),db,brand)
        await db.refresh(order)
        assert order.status==expected
