"""Approved derived prices through the complete private draft/send lifecycle."""
from uuid import UUID, uuid4
import pytest
from sqlalchemy import select, func
from app.core.database import async_session_maker
from app.models import Conversation
from app.models.order import Order
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.models.customer_pilot import PilotSession
from app.services import customer_pilot_collaboration as staff
from app.services.customer_pilot_staff_prices import StaffPrice, resolve, PriceResolutionError
from test_customer_pilot_collaboration_postgres import prepare_chat
from test_customer_pilot_postgres import pilot, _ISOLATED

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')]
INSTRUCTION = 'You can give a ₹1,000 discount if they want to order two cards. For full service, our single card price is ₹3,499, so do the maths and quote them accordingly.'


def term(eid, **changes):
    return {'slot':'staff_price_a', 'amount_inr':'5998', 'source_entry_id':str(eid),
        'calculation':{'expression':'3499 * 2 - 1000', 'source_entry_ids':[str(eid)]}, **changes}


async def test_computed_quote_preserves_ownership_and_sends_only_once_when_reviewed(pilot):
    cid, actor = await prepare_chat(pilot)
    async with async_session_maker() as db:
        request = await staff.create(db, cid, actor, 'draft', INSTRUCTION, uuid4().hex)
        owner = (await db.scalar(select(PilotSession).where(PilotSession.conversation_id==cid))).owner
        job = await staff.claim(db)
        from app.services.customer_pilot_prompt import DEVELOPER_BYTE_BUDGET
        assert len(job['developer_instructions'].encode()) <= DEVELOPER_BYTE_BUDGET
        assert 'expression' in job['prompt'] or 'expression' in job['developer_instructions']
        result = await staff.complete(db, UUID(job['id']), job['lease_token'], {
            'answer':'3499 × 2 − 1000 = 5998. Ready to review.',
            'draft':'Dono cards full service ke saath ₹{{staff_price_a}} total hain.', 'next_actions':[],
            'staff_prices':[term(request['id'])]})
        assert result == {'status':'ready'}
        row = await db.get(Entry, UUID(request['id']))
        assert row.result['draft']=='Dono cards full service ke saath ₹5,998 total hain.'
        assert row.result['price_evidence'][0]['calculation']['result_inr']=='5998'
        assert not pilot.sent
        assert (await db.scalar(select(PilotSession).where(PilotSession.conversation_id==cid))).owner == owner
        assert not await db.scalar(select(Order.id).where(Order.conversation_id==cid))
        for _ in range(2):await staff.send(db, cid, actor, row.id, row.result['draft'])
        assert len(pilot.sent)==1


@pytest.mark.parametrize('case', ['wrong_result','missing_calculation','foreign_source','revoked_source','ai_only_operand','bad_expression'])
async def test_invalid_quote_preserves_specific_diagnosis_and_cannot_send(pilot, case):
    cid, actor = await prepare_chat(pilot)
    async with async_session_maker() as db:
        request = await staff.create(db,cid,actor,'draft',INSTRUCTION,uuid4().hex)
        t = term(request['id'])
        if case=='wrong_result': t['amount_inr']='4998'
        elif case=='missing_calculation': t['calculation']=None
        elif case=='foreign_source':t['calculation']['source_entry_ids']=[str(uuid4())]
        elif case=='revoked_source':
            source=Entry(id=uuid4(),session_id=(await db.get(Entry,UUID(request['id']))).session_id,actor_id=actor.id,kind='guidance',status='revoked',content=INSTRUCTION,request_key=uuid4().hex)
            db.add(source);await db.commit();t=term(source.id)
        elif case=='ai_only_operand':
            t['calculation']['expression']='3499 * 2 - 1500';t['amount_inr']='5498'
        else:t['calculation']['expression']='3499 ** 2'
        job=await staff.claim(db)
        result=await staff.complete(db,UUID(job['id']),job['lease_token'],{'answer':'Draft','draft':'Total {{staff_price_a}}','next_actions':[],'staff_prices':[t]})
        assert result=={'status':'failed'}
        row=await db.get(Entry,UUID(request['id']))
        assert row.result['failure_stage']=='staff_prices'
        assert row.result['error'].startswith('price_') and row.result['answer']
        assert not row.result.get('draft') and not pilot.sent
        assert not await db.scalar(select(Order.id).where(Order.conversation_id==cid))


async def test_multiple_staff_sources_support_total_and_changed_discount(pilot):
    cid,actor=await prepare_chat(pilot)
    async with async_session_maker() as db:
        price=await staff.create(db,cid,actor,'guidance','Two full-service cards at ₹3,499 each.',uuid4().hex)
        old=await staff.create(db,cid,actor,'guidance','Discount ₹600.',uuid4().hex)
        request=await staff.create(db,cid,actor,'draft','Use ₹1,000 discount instead of the earlier offer. Draft the total.',uuid4().hex)
        job=await staff.claim(db)
        t=term(request['id']);t['calculation']['source_entry_ids']=[str(price['id']),str(request['id'])]
        result=await staff.complete(db,UUID(job['id']),job['lease_token'],{'answer':'Updated total.','draft':'Total {{staff_price_a}}','next_actions':[],'staff_prices':[t]})
        assert result=={'status':'ready'}
        row=await db.get(Entry,UUID(request['id']))
        assert row.result['draft']=='Total ₹5,998'
        assert str(old['id']) not in str(row.result['price_evidence'])
        assert not pilot.sent
