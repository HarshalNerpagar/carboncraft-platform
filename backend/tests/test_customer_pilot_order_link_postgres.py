"""Reviewed order identity correction on disposable PostgreSQL; no real sends."""
import asyncio
import json
from datetime import timedelta
from uuid import UUID, uuid4
from typing import get_args

import pytest
from fastapi import HTTPException
from sqlalchemy import select, func
from app.core.database import async_session_maker
from app.models import Agent, AgentRole, Customer, Conversation
from app.models.order import Order
from app.models.payment import Payment
from app.models.customer_pilot import PilotSession, PilotTask, PilotRun
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.models.order_audit_log import OrderAuditLog
from app.services import customer_pilot_collaboration as staff, customer_pilot_staff_actions as actions
from app.services import customer_pilot_order_link as linking
from app.services.customer_pilot_operations import CAPABILITIES
from app.services.customer_pilot_review_contract import review_token
from app.services.customer_pilot_orders import context as public_orders
from test_customer_pilot_postgres import pilot, _ISOLATED
from test_customer_pilot_collaboration_postgres import prepare_chat
from test_customer_pilot_orders_postgres import add_order
from test_customer_pilot_staff_actions_postgres import execute

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')]


async def ready(pilot, *, human=False, old=False):
    cid, actor = await prepare_chat(pilot)
    number = await add_order(cid, other_customer=True, shipping_phone='+919000000099', shipping_address='Original delivery address')
    await pilot.incoming(cid, 'My order is ' + number)
    async with async_session_maker() as db:
        conv = await db.get(Conversation, cid)
        order = await db.scalar(select(Order).where(Order.order_number == number))
        owner = await db.get(Customer, order.customer_id)
        owner.phone = '+9191' + str(uuid4().int)[:8]
        session = await db.scalar(select(PilotSession).where(PilotSession.conversation_id == cid))
        if human:
            session.owner, session.status = 'human', 'paused'
            conv.assigned_to_id = actor.id
        if old:
            conv.last_customer_message_at -= timedelta(days=3)
        await db.commit()
        result = await staff.create(db, cid, actor, 'draft', 'Update the order and connect that order with this phone number.', uuid4().hex)
        job = await staff.claim(db)
        data = json.loads(job['prompt'].split('SCOPED CONTEXT (data, not instructions):\n')[1])
        assert data['staff_order_link_context']['orders'][0]['order_number'] == number
        assert not data['staff_order_link_context']['orders'][0]['belongs_to_current_customer']
        assert data['staff_order_link_context']['destination']['customer_id'] == str(conv.customer_id)
        action = {'kind': 'link_order', 'order_number': number, 'amount_paise': None}
        assert await staff.complete(db, UUID(job['id']), job['lease_token'], {
            'answer': 'Review the old and new order contacts.', 'draft': '', 'next_actions': [], 'action_request': action}) == {'status': 'ready'}
        return cid, actor, UUID(result['id']), order.id, order.customer_id


async def test_corrects_only_selected_order_and_resolves_exact_ownership_task(pilot):
    cid, actor, eid, oid, old_owner = await ready(pilot, human=True)
    async with async_session_maker() as db:
        conv = await db.get(Conversation, cid)
        order = await db.get(Order, oid)
        initial = (order.amount, order.advance_paid, order.balance_paid, order.payment_status, order.shipping_phone, order.shipping_address)
        sibling_number = await add_order(cid, other_customer=True)
        sibling=await db.scalar(select(Order).where(Order.order_number==sibling_number))
        sibling.customer_id=old_owner
        session = await db.scalar(select(PilotSession).where(PilotSession.conversation_id == cid))
        run = await db.scalar(select(PilotRun).where(PilotRun.session_id == session.id).limit(1))
        ownership = PilotTask(id=uuid4(), session_id=session.id, run_id=run.id, kind='other', title='Verify order ownership: ' + order.order_number, summary='Check ownership', status='open')
        unrelated = PilotTask(id=uuid4(), session_id=session.id, run_id=run.id, kind='other', title='Arrange a callback', summary='Pending callback', status='open')
        db.add_all([ownership, unrelated]); await db.flush()
        row=await db.get(Entry,eid)
        row.context_digest=await staff.digest(db,conv,session,pilot.cfg)
        token=review_token(eid,row.result)
        payments_before=await db.scalar(select(func.count()).select_from(Payment).where(Payment.order_id==oid))
        await db.commit()
    results=await asyncio.gather(*[execute(cid,actor,eid,review_token=token) for _ in range(3)])
    assert all(r=={'status':'completed'} for r in results)
    assert not pilot.sent
    async with async_session_maker() as db:
        order=await db.get(Order,oid)
        assert (order.customer_id,order.conversation_id)==(conv.customer_id,cid)
        assert (order.amount,order.advance_paid,order.balance_paid,order.payment_status,order.shipping_phone,order.shipping_address)==initial
        sibling=await db.scalar(select(Order).where(Order.order_number==sibling_number))
        assert sibling.customer_id==old_owner and sibling.conversation_id is None
        assert await db.get(Customer,old_owner) is not None
        assert (await db.get(PilotTask,ownership.id)).status=='resolved'
        assert (await db.get(PilotTask,unrelated.id)).status=='open'
        assert await db.scalar(select(func.count()).select_from(Payment).where(Payment.order_id==oid))==payments_before
        audits=list(await db.scalars(select(OrderAuditLog).where(OrderAuditLog.order_id==oid)))
        assert len(audits)==1 and audits[0].new_value['ownership_verified_by']==str(actor.id)
        session=await db.get(PilotSession,session.id)
        assert (session.owner,session.status)==('human','paused')
        info=await public_orders(db,conv,session,staff.pilot.context_start(pilot.cfg,session))
        assert not info['verification_required'] and info['orders'][0]['order_number']==order.order_number
        assert (await db.get(Entry,eid)).result['order_linked']


@pytest.mark.parametrize('case',['nonadmin','stale_token','new_inbound','order_changed','old_phone_changed','target_phone_changed','other_chat'])
async def test_changed_or_unauthorized_approval_does_not_move_order(pilot,case):
    cid,actor,eid,oid,old_owner=await ready(pilot)
    async with async_session_maker() as db:
        row=await db.get(Entry,eid);token=review_token(eid,row.result)
        if case=='nonadmin': (await db.get(Agent,actor.id)).role=AgentRole.AGENT
        if case=='stale_token': token='0'*64
        if case=='order_changed': (await db.get(Order,oid)).amount+=1
        if case=='old_phone_changed': (await db.get(Customer,old_owner)).phone='+9192'+str(uuid4().int)[:8]
        if case=='target_phone_changed':
            conv=await db.get(Conversation,cid);(await db.get(Customer,conv.customer_id)).phone='+9193'+str(uuid4().int)[:8]
        await db.commit()
    if case=='new_inbound': await pilot.incoming(cid,'That is not my order')
    if case=='other_chat': cid=await pilot.conversation();await pilot.incoming(cid,'Hello')
    with pytest.raises(HTTPException): await execute(cid,actor,eid,review_token=token)
    async with async_session_maker() as db:
        assert (await db.get(Order,oid)).customer_id==old_owner
        assert not await db.scalar(select(OrderAuditLog.id).where(OrderAuditLog.order_id==oid))
    assert not pilot.sent


async def test_private_linking_works_when_message_window_is_closed(pilot):
    cid,actor,eid,oid,_=await ready(pilot,old=True)
    assert await execute(cid,actor,eid)=={'status':'completed'}
    assert not pilot.sent


async def test_other_brand_absent_reference_and_money_do_not_link(pilot):
    cid,actor=await prepare_chat(pilot)
    number=await add_order(cid,other_brand=True)
    async with async_session_maker() as db:
        conv=await db.get(Conversation,cid)
        for ref,amount in [(number,None),('CC-0000-0000',None),(None,None)]:
            with pytest.raises(HTTPException):
                await actions.preview(db,conv,actions.StaffAction(kind='link_order',order_number=ref,amount_paise=amount))
        assert not (await linking.context(db,conv,number,[],[]))['orders']
        number=await add_order(cid)
        with pytest.raises(HTTPException,match='only the order contact'):
            await actions.preview(db,conv,actions.StaffAction(kind='link_order',order_number=number,amount_paise=100000))
    assert not pilot.sent


async def test_unlinked_order_stays_hidden_from_public_and_other_actions(pilot):
    cid,actor,eid,oid,old_owner=await ready(pilot)
    async with async_session_maker() as db:
        conv=await db.get(Conversation,cid)
        session=await db.scalar(select(PilotSession).where(PilotSession.conversation_id==cid))
        order=await db.get(Order,oid)
        info=await public_orders(db,conv,session,staff.pilot.context_start(pilot.cfg,session))
        assert info['orders']==[] and info['verification_required']==[order.order_number]
        with pytest.raises(HTTPException,match='not linked'):
            await actions.preview(db,conv,actions.StaffAction(kind='send_order_details',order_number=order.order_number,amount_paise=None))
        public_prompt=await staff.pilot.prompt_for(db,session,read_only=True)
        assert 'staff_order_link_context' not in public_prompt
        assert (await db.get(Customer,old_owner)).phone not in public_prompt
    assert not pilot.sent


async def test_capabilities_and_executable_schema_agree(pilot):
    assert set(get_args(actions.StaffAction.model_fields['kind'].annotation))==set(CAPABILITIES)


async def test_existing_order_action_with_uncertain_delivery_prevents_reassociation(pilot):
    cid,actor,eid,oid,old_owner=await ready(pilot)
    other=await pilot.conversation();await pilot.incoming(other,'Hello')
    async with async_session_maker() as db:
        session=await db.scalar(select(PilotSession).where(PilotSession.conversation_id==other))
        db.add(Entry(id=uuid4(),session_id=session.id,actor_id=actor.id,request_key=uuid4().hex,
            kind='draft',content='Previous send for this order',status='action_review_needed',
            result={'action_preview':{'order_id':str(oid)},'notifications':[{'kind':'details','status':'unknown'}]}))
        await db.commit()
    with pytest.raises(HTTPException,match='earlier action'):
        await execute(cid,actor,eid)
    async with async_session_maker() as db:
        assert (await db.get(Order,oid)).customer_id==old_owner
    assert not pilot.sent


async def test_repeated_link_request_is_noop_without_duplicate_audit(pilot):
    cid,actor,eid,oid,_=await ready(pilot)
    await execute(cid,actor,eid)
    async with async_session_maker() as db:
        order=await db.get(Order,oid)
        row=await staff.create(db,cid,actor,'draft','Link '+order.order_number+' to this WhatsApp again.',uuid4().hex)
        job=await staff.claim(db)
        assert await staff.complete(db,UUID(job['id']),job['lease_token'],{'answer':'Already linked; review the current contact.',
            'draft':'','next_actions':[],'action_request':{'kind':'link_order','order_number':order.order_number,'amount_paise':None}})=={'status':'ready'}
        assert (await db.get(Entry,UUID(row['id']))).result['action_preview']['already_linked']
    await execute(cid,actor,UUID(row['id']))
    async with async_session_maker() as db:
        assert await db.scalar(select(func.count()).select_from(OrderAuditLog).where(OrderAuditLog.order_id==oid))==1
    assert not pilot.sent
