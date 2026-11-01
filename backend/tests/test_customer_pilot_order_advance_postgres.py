"""Saved order advances: actual ledger/QR states, no external effects."""
from decimal import Decimal
from uuid import uuid4,UUID
from unittest.mock import AsyncMock
import pytest
from fastapi import HTTPException
from sqlalchemy import select,func
from app.core.database import async_session_maker
from app.models import Conversation
from app.models.order import Order,OrderStatus,PaymentStatus,CardType,ServiceType
from app.models.payment import Payment,TransactionStatus
from app.models.customer_pilot import PilotSession as Session
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.services import customer_pilot as live,customer_pilot_collaboration as staff
from app.services import customer_pilot_staff_payments as payments,customer_pilot_direct_qr as qr
from app.services import customer_pilot_order_advance as stored
from app.services.customer_pilot_staff_actions import StaffAction
from test_customer_pilot_postgres import pilot,_ISOLATED
from test_customer_pilot_collaboration_postgres import prepare_chat
pytestmark=[pytest.mark.asyncio,pytest.mark.skipif(not _ISOLATED,reason='Disposable PostgreSQL required')]

async def make_order(pilot,monkeypatch,advance='2000',total='7999'):
 cid,actor=await prepare_chat(pilot)
 pilot.cfg.update(real_payments=True,payment_mechanism='direct_upi_qr',direct_qr={'ready':True})
 monkeypatch.setattr(qr,'profile_for',AsyncMock(return_value={'upi_id':'synthetic@upi','recipient':'Synthetic recipient'}))
 async with async_session_maker() as db:
  conv=await db.get(Conversation,cid)
  order=Order(id=uuid4(),order_number='CC-TEST-'+uuid4().hex[:8],customer_id=conv.customer_id,
   conversation_id=cid,brand_id=conv.brand_id,created_by_agent_id=actor.id,
   amount=Decimal(total),subtotal=Decimal(total),original_price=Decimal(total),discount=0,
   advance_amount=Decimal(advance),advance_paid=0,balance_paid=0,
   card_type=CardType.NFC,service_type=ServiceType.FULL_SERVICE,card_design='Staff approved custom TapNpay',
   status=OrderStatus.PENDING,payment_status=PaymentStatus.PENDING,currency='INR',market='IN',shipping_country='IN')
  db.add(order);await db.commit();return cid,actor,order.id

@pytest.mark.parametrize('advance,total',[('2000','7999'),('500','2999')])
async def test_saved_advance_context_and_single_qr_reservation(pilot,monkeypatch,advance,total):
 cid,actor,oid=await make_order(pilot,monkeypatch,advance,total)
 async with async_session_maker() as db:
  conv,session=await live.lock_session(db,(await db.scalar(select(Session).where(Session.conversation_id==cid))).id)
  order=await db.get(Order,oid)
  c=await payments.context(db,conv,session)
  assert c['quote'] is None and c['existing_order_advance']['advance_inr']==advance+'.00'
  action=StaffAction(kind='send_advance_request',order_number=order.order_number,amount_paise=None)
  view=await payments.preview(db,conv,action)
  assert Decimal(view['amount_inr'])==Decimal(advance) and view['source']=='saved_order_terms'
  row=Entry(id=uuid4(),session_id=session.id,actor_id=actor.id,kind='draft',status='ready',content='Send the QR.',
   result={'action_preview':view},request_key=uuid4().hex)
  db.add(row);await db.flush()
  payload=await stored.reserve(db,conv,session,pilot.cfg,row)
  p=await db.get(Payment,UUID(payload['_payment_id']))
  row.status='executing';row.result={**row.result,'payment_id':str(p.id)}
  assert p.amount==Decimal(advance) and order.amount==Decimal(total)
  await db.flush()
  assert (await stored.dispatch_blocker(db,conv,session,p,order)) is None
  from app.services.customer_pilot_payments import payment_dispatch_blocker
  assert await payment_dispatch_blocker(db,conv,session,None,payload,expected_state='prepared') is None
  assert len(qr.expand(payload))==2 and not payload['image'].get('caption')
  with pytest.raises(HTTPException): await stored.order_for(db,conv,order.order_number)
  assert await db.scalar(select(func.count()).select_from(Payment).where(Payment.order_id==oid))==1
  order.advance_amount+=1
  assert await stored.dispatch_blocker(db,conv,session,p,order)=='order_advance_terms_changed'

@pytest.mark.parametrize('change',['paid','review','flagged','zero','closed_order','wrong_chat'])
async def test_ineligible_order_never_becomes_payment_authority(pilot,monkeypatch,change):
 cid,actor,oid=await make_order(pilot,monkeypatch)
 async with async_session_maker() as db:
  conv=await db.get(Conversation,cid);order=await db.get(Order,oid)
  if change=='paid':order.advance_paid=1
  if change=='review':order.awaiting_payment_verification=True
  if change=='flagged':order.flagged_for_review=True
  if change=='zero':order.advance_amount=0
  if change=='closed_order':order.status=OrderStatus.CANCELLED
  if change=='wrong_chat':order.conversation_id=await pilot.conversation()
  await db.flush()
  assert await stored.context(db,conv) is None

async def test_reviewed_order_action_sends_image_then_text_once(pilot,monkeypatch):
 cid,actor,oid=await make_order(pilot,monkeypatch)
 async def materialize(db,payload,client):
  return {**payload,'image':{'id':'synthetic-qr-image'}}
 monkeypatch.setattr(qr,'materialize',materialize)
 async with async_session_maker() as db:
  entry=await staff.create(db,cid,actor,'draft','Send the saved order advance QR.',uuid4().hex)
  job=await staff.claim(db)
  order=await db.get(Order,oid)
  action={'kind':'send_advance_request','order_number':order.order_number,'amount_paise':None,'order_terms':None,'payment_method':None}
  assert await staff.complete(db,UUID(job['id']),job['lease_token'],{
   'answer':'Prepare the existing order advance.','draft':'','next_actions':[],
   'action_request':action,'payment_decision':None})=={'status':'ready'}
  from app.services.customer_pilot_staff_actions import execute
  result=await execute(db,cid,actor,UUID(entry['id']))
  assert result['status']=='completed'
  assert [p['type'] for p in pilot.sent]==['image','text']
  assert 'caption' not in pilot.sent[0]['image']
  assert '2,000' in pilot.sent[1]['text']['body'] and '5,999' in pilot.sent[1]['text']['body']
  await execute(db,cid,actor,UUID(entry['id']))
  assert len(pilot.sent)==2
  assert await db.scalar(select(func.count()).select_from(Payment).where(Payment.order_id==oid))==1


async def test_staff_advance_without_quote_run_gets_confirmation_and_order_task(pilot,monkeypatch):
 """Staff-path payment binding has no quote_run_id: verification must still send the confirmation and open the task."""
 from types import SimpleNamespace as NS
 import importlib
 from app.models.customer_pilot import PilotRun,PilotTask
 from app.services import order_payment_continuation as flow
 from app.services.payment_service import PaymentService
 from app.services import customer_pilot_receipt_notification as receipt,order_confirmation_delivery as delivery
 from app.websocket.manager import connection_manager
 cid,actor,oid=await make_order(pilot,monkeypatch)
 async def materialize(db,payload,client):
  return {**payload,'image':{'id':'synthetic-qr-image'}}
 monkeypatch.setattr(qr,'materialize',materialize)
 monkeypatch.setattr(receipt,'claim_details_template',AsyncMock(return_value='synthetic-form-claim'))
 monkeypatch.setattr(delivery,'register_card_details_message',AsyncMock())
 monkeypatch.setattr(connection_manager,'send_to_conversation_subscribers',AsyncMock())
 monkeypatch.setattr(connection_manager,'broadcast_to_all',AsyncMock())
 async def handle_response(response): return response.json()
 monkeypatch.setattr(importlib.import_module('app.integrations.whatsapp_client'),'whatsapp_client_for',
  lambda ch:NS(base_url='https://invalid.test',_get_headers=lambda:{},_handle_response=handle_response))
 async with async_session_maker() as db:
  entry=await staff.create(db,cid,actor,'draft','Send the saved order advance QR.',uuid4().hex)
  job=await staff.claim(db)
  order=await db.get(Order,oid)
  action={'kind':'send_advance_request','order_number':order.order_number,'amount_paise':None,'order_terms':None,'payment_method':None}
  assert await staff.complete(db,UUID(job['id']),job['lease_token'],{
   'answer':'Prepare the existing order advance.','draft':'','next_actions':[],
   'action_request':action,'payment_decision':None})=={'status':'ready'}
  from app.services.customer_pilot_staff_actions import execute
  assert (await execute(db,cid,actor,UUID(entry['id'])))['status']=='completed'
 await pilot.incoming(cid,'Payment sent')
 async with async_session_maker() as db:
  payment=await db.scalar(select(Payment).where(Payment.order_id==oid))
  pid,sid=payment.id,payment.gateway_response['pilot']['session_id']
  assert 'quote_run_id' not in payment.gateway_response['pilot']
  runs=list(await db.scalars(select(PilotRun).where(PilotRun.session_id==UUID(sid)).order_by(PilotRun.created_at.desc())))
  assert len(runs)>=2 and runs[0].created_at>runs[-1].created_at
  newest=runs[0].id
 sent_before=len(pilot.sent)
 async with async_session_maker() as db: await PaymentService(db).verify_payment(pid,actor.id)
 async with async_session_maker() as db: await flow.process(db,pid)
 assert [p['type'] for p in pilot.sent[sent_before:]]==['text','template']
 assert 'Payment verified' in pilot.sent[sent_before]['text']['body']
 async with async_session_maker() as db:
  payment=await db.get(Payment,pid)
  assert payment.gateway_response[flow.KEY]['status']=='complete' and payment.gateway_response[flow.KEY]['workflow_prepared'] is True
  tasks=list(await db.scalars(select(PilotTask).where(PilotTask.session_id==UUID(sid),PilotTask.kind=='order_ready')))
  assert [(t.status,t.run_id) for t in tasks]==[('open',newest)]
  assert (await db.get(Conversation,cid)).needs_attention is True
