"""Receipt indexing uses synthetic images/providers and a disposable database only."""
from datetime import timedelta
from decimal import Decimal
from pathlib import Path
from uuid import UUID, uuid4
from unittest.mock import AsyncMock

import pytest
from PIL import Image, ImageDraw
from fastapi import HTTPException
from sqlalchemy import select
from app.core.database import async_session_maker
from app.models import Conversation, Message, MessageType, SenderType
from app.models.customer_pilot import PilotSession, PilotOutbound
from app.models.order import Order, OrderStatus, PaymentStatus, CardType
from app.models.order_attachment import OrderAttachment
from app.models.payment_proof_capture import PaymentProofCapture as Capture
from app.services import order_payment_proofs as proofs, customer_pilot_context as visual
from app.services.customer_order_context import batch_order_context
from test_customer_pilot_postgres import pilot, _ISOLATED

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable database required')]


async def fixture(pilot, monkeypatch, tmp_path, *, paid=0, human=False):
    pilot.cfg.update(mode='production', production_enabled=True)
    cid=await pilot.conversation()
    await pilot.incoming(cid)
    monkeypatch.setattr(visual,'UPLOADS',tmp_path)
    monkeypatch.setattr(proofs,'PROOFS',tmp_path/'private')
    monkeypatch.setattr(proofs,'publish_update',AsyncMock())
    path=tmp_path/(uuid4().hex+'.png')
    frame=Image.new('RGB',(720,1280),'white')
    ImageDraw.Draw(frame).text((10,10),'Synthetic transaction receipt',fill='black')
    frame.save(path)
    async with async_session_maker() as db:
        conv=await db.get(Conversation,cid)
        session=await db.scalar(select(PilotSession).where(PilotSession.conversation_id==cid))
        if human:session.owner,session.status='human','paused'
        order=Order(id=uuid4(),order_number='SYN-'+uuid4().hex[:8], customer_id=conv.customer_id,
            brand_id=conv.brand_id,conversation_id=cid, card_type=CardType.GOLD,
            amount=Decimal(3999),subtotal=Decimal(3999),advance_amount=Decimal(500),advance_paid=Decimal(paid),
            balance_paid=Decimal(0),status=OrderStatus.CONFIRMED if paid else OrderStatus.PENDING,
            payment_status=PaymentStatus.ADVANCE_PAID if paid else PaymentStatus.PENDING)
        message=Message(id=uuid4(),conversation_id=cid,sender_type=SenderType.CUSTOMER,
            message_type=MessageType.IMAGE,media_url='local:'+path.name,content='',created_at=proofs.pilot.now(),
            whatsapp_message_id='synthetic-'+uuid4().hex)
        db.add_all([order,message]);await db.flush()
        assert await proofs.enqueue(db,conv,session,message,pilot.cfg)
        await db.commit()
        return cid,order.id,message.id,path


async def capture(mid, *, status='receipt', state='success'):
    async with async_session_maker() as db:
        job=await proofs.claim(db)
        assert job['images'][0]['message_id']==str(mid)
        assert len(job['developer_instructions'])<1500 and len(job['images'])==1
        result=await proofs.complete(db,UUID(job['id']),job['lease_token'],
            {'status':status,'source_message_id':str(mid),'payment_state':state},job['model'])
        return job,result


@pytest.mark.parametrize('human,paid', [(False,0),(True,0),(True,500)])
async def test_original_attached_without_credit_send_or_ownership_change(pilot,monkeypatch,tmp_path,human,paid):
    cid,oid,mid,path=await fixture(pilot,monkeypatch,tmp_path,paid=paid,human=human)
    original=path.read_bytes()
    job,result=await capture(mid)
    assert result['status']=='captured'
    async with async_session_maker() as db:
        order=await db.get(Order,oid)
        assert order.advance_paid==paid and order.balance_paid==0 and order.advance_amount==500
        assert order.payment_screenshot_verification_needed and order.has_payment_proof
        assert order.awaiting_payment_verification is (paid==0)
        att=await db.scalar(select(OrderAttachment).where(OrderAttachment.order_id==oid))
        assert att.source_message_id==mid and att.is_payment_proof and att.public_url is None
        assert Path(att.file_path).read_bytes()==original and path.read_bytes()==original
        assert att.file_size==len(original) and att.uploaded_at==(await db.get(Message,mid)).created_at
        ctx=(await batch_order_context(db,[(order.customer_id,order.brand_id)]))[(order.customer_id,order.brand_id)]
        assert ctx['primary_order']['payment_screenshot_verification_needed']
        assert ctx['purchased_orders']==int(bool(paid))
        session=await db.scalar(select(PilotSession).where(PilotSession.conversation_id==cid))
        assert session.owner==('human' if human else 'pilot')
        assert not await db.scalar(select(PilotOutbound.id).join(__import__('app.models.customer_pilot',fromlist=['PilotRun']).PilotRun).where(__import__('app.models.customer_pilot',fromlist=['PilotRun']).PilotRun.session_id==session.id))
    assert not pilot.sent
    proofs.publish_update.assert_awaited_once()


@pytest.mark.parametrize('status,state,files,flag',[('not_receipt','unknown',0,False),('receipt','failed',1,False),('uncertain','unknown',1,True)])
async def test_qr_design_failed_and_unclear_images(pilot,monkeypatch,tmp_path,status,state,files,flag):
    _,oid,mid,_=await fixture(pilot,monkeypatch,tmp_path)
    await capture(mid,status=status,state=state)
    async with async_session_maker() as db:
        order=await db.get(Order,oid)
        assert len(list(await db.scalars(select(OrderAttachment).where(OrderAttachment.order_id==oid))))==files
        assert order.payment_screenshot_verification_needed==flag
        assert not order.total_paid
    assert not pilot.sent


async def test_duplicate_ingestion_and_stale_completion_are_idempotent(pilot,monkeypatch,tmp_path):
    cid,oid,mid,_=await fixture(pilot,monkeypatch,tmp_path)
    async with async_session_maker() as db:
        conv=await db.get(Conversation,cid);session=await db.scalar(select(PilotSession).where(PilotSession.conversation_id==cid))
        for _ in range(2):assert await proofs.enqueue(db,conv,session,await db.get(Message,mid),pilot.cfg)
        await db.commit()
        assert len(list(await db.scalars(select(Capture).where(Capture.message_id==mid))))==1
    job,_=await capture(mid)
    async with async_session_maker() as db:
        with pytest.raises(HTTPException):await proofs.complete(db,UUID(job['id']),job['lease_token'],{},job['model'])
        assert len(list(await db.scalars(select(OrderAttachment).where(OrderAttachment.order_id==oid))))==1


@pytest.mark.parametrize('reason',['changed_image','wrong_source','bad_output','failed_worker','expired_lease'])
async def test_failure_retries_without_filing_or_payment(pilot,monkeypatch,tmp_path,reason):
    _,oid,mid,path=await fixture(pilot,monkeypatch,tmp_path)
    async with async_session_maker() as db:
        job=await proofs.claim(db);ident=UUID(job['id'])
        if reason=='changed_image':Image.new('RGB',(100,100),'red').save(path)
        if reason=='failed_worker':await proofs.fail(db,ident,job['lease_token'],'synthetic_failure')
        elif reason=='expired_lease':
            row=await db.get(Capture,ident);row.leased_until-=timedelta(minutes=10);await db.commit()
            assert await proofs.claim(db) is None
        else:
            value={'status':'receipt','source_message_id':str(uuid4() if reason=='wrong_source' else mid),'payment_state':'success'}
            if reason=='bad_output':value={}
            assert (await proofs.complete(db,ident,job['lease_token'],value,job['model']))['status']=='queued'
        row=await db.get(Capture,ident,populate_existing=True)
        assert row.status=='queued' and row.error and row.next_attempt_at
        assert not await db.scalar(select(OrderAttachment.id).where(OrderAttachment.order_id==oid))
        assert not (await db.get(Order,oid)).total_paid
        # Retry after the narrow retry delay; complete successfully with current image.
        row.next_attempt_at=proofs.pilot.now()-timedelta(seconds=1);await db.commit()
    _,result=await capture(mid)
    assert result['status']=='captured'
    assert not pilot.sent


@pytest.mark.parametrize('explicit', [False,True])
async def test_multiple_orders_bind_only_explicit_owned_number(pilot,monkeypatch,tmp_path,explicit):
    cid,oid,mid,_=await fixture(pilot,monkeypatch,tmp_path)
    async with async_session_maker() as db:
        first=await db.get(Order,oid)
        other=Order(id=uuid4(),order_number=first.order_number+'-other',customer_id=first.customer_id,brand_id=first.brand_id,
            amount=3999,subtotal=3999,card_type=CardType.GOLD,status=OrderStatus.PENDING)
        db.add(other)
        if explicit:(await db.get(Message,mid)).content='Receipt for '+first.order_number
        await db.commit()
    _,result=await capture(mid)
    assert result['status']==('captured' if explicit else 'needs_link')
    async with async_session_maker() as db:
        assert not await db.scalar(select(OrderAttachment.id).where(OrderAttachment.order_id==other.id))
    assert not pilot.sent


async def test_review_marks_only_selected_receipt(pilot,monkeypatch,tmp_path):
    _,oid,mid,_=await fixture(pilot,monkeypatch,tmp_path,paid=500)
    await capture(mid)
    async with async_session_maker() as db:
        att=await db.scalar(select(OrderAttachment).where(OrderAttachment.order_id==oid))
        await proofs.mark_reviewed(db,oid,attachment_id=att.id);await db.commit()
        order=await db.get(Order,oid,populate_existing=True)
        assert not order.payment_screenshot_verification_needed and order.has_payment_proof
        assert order.advance_paid==500 and order.payment_status==PaymentStatus.ADVANCE_PAID


async def test_independent_attempt_accounting_survives_human_hold(pilot,monkeypatch,tmp_path):
    from app.services.customer_pilot_usage import issue_attempt,attempt_active
    _,_,mid,_=await fixture(pilot,monkeypatch,tmp_path,human=True)
    async with async_session_maker() as db:
        job=await issue_attempt(db,await proofs.claim(db),kind='payment_proof')
        assert (await attempt_active(db,UUID(job['attempt_id']),job['attempt_token']))['active']
        assert job['job_kind']=='payment_proof'
        await proofs.complete(db,UUID(job['id']),job['lease_token'],{'status':'receipt','source_message_id':str(mid),'payment_state':'success'},job['model'])
        assert not (await attempt_active(db,UUID(job['attempt_id']),job['attempt_token']))['active']


async def test_real_inbound_hook_queues_while_human_paused(pilot,monkeypatch,tmp_path):
    cid,oid,mid,_=await fixture(pilot,monkeypatch,tmp_path,human=True)
    async with async_session_maker() as db:
        row=await db.scalar(select(Capture).where(Capture.message_id==mid))
        await db.delete(row);await db.commit()
    await pilot.incoming(cid,message_id=mid)
    async with async_session_maker() as db:
        assert await db.scalar(select(Capture.id).where(Capture.message_id==mid))
    await capture(mid)
    assert not pilot.sent


async def test_private_download_and_bank_verification_contract(pilot,monkeypatch,tmp_path):
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient
    from app.api.admin.files import router as files_router
    from app.api.admin.orders import router as orders_router
    from app.api.deps import get_current_agent
    from app.models.agent import Agent, AgentRole
    from app.models.payment import Payment, PaymentType, TransactionStatus
    cid,oid,mid,path=await fixture(pilot,monkeypatch,tmp_path)
    await capture(mid)
    async with async_session_maker() as db:
        actor=Agent(id=uuid4(),name='Synthetic supervisor',email=uuid4().hex+'@invalid.test',password_hash='synthetic-only',role=AgentRole.ADMIN,is_active=True)
        db.add(actor)
        db.add(Payment(id=uuid4(),order_id=oid,brand_id=pilot.brand_id,amount=500,payment_type=PaymentType.ADVANCE,status=TransactionStatus.PENDING))
        att=await db.scalar(select(OrderAttachment).where(OrderAttachment.order_id==oid))
        aid=att.id;await db.commit()
    app=FastAPI();app.include_router(files_router,prefix='/files');app.include_router(orders_router,prefix='/orders')
    async with AsyncClient(transport=ASGITransport(app=app),base_url='http://isolated.test') as client:
        assert (await client.get(f'/files/{aid}/download')).status_code==401
        app.dependency_overrides[get_current_agent]=lambda:actor
        download=await client.get(f'/files/{aid}/download')
        assert download.status_code==200 and download.content==path.read_bytes()
        assert download.headers['cache-control']=='private, no-store'
        bad=await client.post(f'/orders/{oid}/verify-payment',json={'proof_attachment_id':str(uuid4())})
        assert bad.status_code==409
        before=await client.get(f'/orders/{oid}')
        assert before.json()['payment_screenshot_verification_needed']
        result=await client.post(f'/orders/{oid}/verify-payment',json={'proof_attachment_id':str(aid)})
        assert result.status_code==200,result.text
        assert result.json()['advance_paid']=='500.00'
        assert not result.json()['needs_payment_verification']
        assert not result.json()['payment_screenshot_verification_needed']
        assert result.json()['has_payment_proof']
    assert not pilot.sent


async def test_additive_migration_from_prior_schema(pilot):
    import importlib.util
    from sqlalchemy import text
    from app.core.database import engine
    from alembic.migration import MigrationContext
    from alembic.operations import Operations
    spec=importlib.util.spec_from_file_location('proof_upgrade',Path(__file__).resolve().parents[1]/'alembic/versions/20261010_payment_proof_capture.py')
    migration=importlib.util.module_from_spec(spec);spec.loader.exec_module(migration)
    schema='proof_'+uuid4().hex
    async with engine.begin() as conn:
        await conn.execute(text(f'CREATE SCHEMA {schema}'))
        await conn.execute(text(f'SET LOCAL search_path TO {schema}'))
        for table in ('orders','messages','conversations','customer_pilot_sessions','customer_pilot_inference_attempts'):
            await conn.execute(text(f'CREATE TABLE {table} (id UUID PRIMARY KEY)'))
        await conn.execute(text('CREATE TABLE order_attachments (id UUID PRIMARY KEY, order_id UUID)'))
        def upgrade(sync):
            with Operations.context(MigrationContext.configure(sync)):migration.upgrade()
        await conn.run_sync(upgrade)
        assert await conn.scalar(text("SELECT count(*) FROM information_schema.columns WHERE table_schema=:s AND table_name='order_attachments' AND column_name IN ('source_message_id','receipt_metadata','payment_proof_reviewed_at')"),{'s':schema})==3
        await conn.execute(text(f'DROP SCHEMA {schema} CASCADE'))


async def test_fully_paid_receipt_review_cannot_record_money(pilot,monkeypatch,tmp_path):
    from fastapi import FastAPI
    from httpx import ASGITransport, AsyncClient
    from app.api.admin.orders import router
    from app.api.deps import get_current_agent
    from app.models.agent import Agent, AgentRole
    from app.models.payment import Payment
    _,oid,mid,_=await fixture(pilot,monkeypatch,tmp_path,paid=3999)
    async with async_session_maker() as db:
        order=await db.get(Order,oid);order.payment_status=PaymentStatus.FULLY_PAID
        actor=Agent(id=uuid4(),name='Synthetic supervisor',email=uuid4().hex+'@invalid.test',password_hash='synthetic-only',role=AgentRole.ADMIN,is_active=True)
        db.add(actor);await db.commit()
    await capture(mid)
    async with async_session_maker() as db:
        att=await db.scalar(select(OrderAttachment).where(OrderAttachment.order_id==oid));aid=att.id
    app=FastAPI();app.include_router(router,prefix='/orders');app.dependency_overrides[get_current_agent]=lambda:actor
    async with AsyncClient(transport=ASGITransport(app=app),base_url='http://isolated.test') as client:
        for _ in range(2):
            result=await client.post(f'/orders/{oid}/payment-proofs/{aid}/review')
            assert result.status_code==200,result.text
            assert result.json()['payment_status']=='fully_paid'
            assert result.json()['advance_paid']=='3999.00'
            assert not result.json()['payment_screenshot_verification_needed']
    async with async_session_maker() as db:
        assert not await db.scalar(select(Payment.id).where(Payment.order_id==oid))
    assert not pilot.sent
