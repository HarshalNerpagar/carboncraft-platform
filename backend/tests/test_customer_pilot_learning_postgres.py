"""Learning audits modify only review settings; disposable PostgreSQL only."""
import asyncio
import json
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import func, select

from app.core.database import async_session_maker
from app.models import Conversation, Customer, Message, MessageType, SenderType, SystemSettings
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotOutbound as Outbound
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.models.order import Order, OrderStatus, PaymentStatus, CardType, ServiceType
from app.models.payment import Payment, PaymentType, TransactionStatus
from app.services import customer_pilot as live, customer_pilot_learning as learning
from test_customer_pilot_postgres import pilot, _ISOLATED
from test_customer_pilot_collaboration_postgres import prepare_chat

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable database required')]


async def prepare_review(pilot):
    cid, actor = await prepare_chat(pilot)
    at = live.now() + timedelta(seconds=1)
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        run = await db.scalar(select(Run).where(Run.session_id == session.id))
        run.status = 'sent'
        sid, rid = session.id, run.id
        settings = await db.get(SystemSettings, 1)
        if not settings:
            settings = SystemSettings(id=1)
            db.add(settings)
        settings.customer_pilot = {**pilot.cfg, 'recipient': None, 'runtime_health': {'state': 'ready'},
                                   'learning_review': {'enabled': True}}
        settings.qualification_flow_live = {}
        cfg = dict(settings.customer_pilot)
        provider = 'learning.synthetic.' + uuid4().hex
        db.add(Message(conversation_id=cid, sender_type=SenderType.AI, message_type=MessageType.TEXT,
                       content='PRIVATE_CUSTOMER_BODY', whatsapp_message_id=provider, created_at=at - timedelta(seconds=10)))
        db.add(Outbound(run_id=rid, ordinal=0, status='sent', provider_id=provider, payload={'type': 'text'}))
        await db.commit()
    return cid, actor, sid, rid, cfg, at


async def test_due_review_is_idempotent_preserves_settings_and_has_no_customer_effects(pilot):
    cid, actor, sid, rid, cfg, at = await prepare_review(pilot)
    async with async_session_maker() as db:
        before = (await db.get(Session, sid)).revision
        count = await db.scalar(select(func.count()).select_from(Message).where(Message.conversation_id == cid))
        first = await learning.run_due(db, at=at)
        assert first['counts']['sessions_sampled'] == 1
        assert first['counts']['mira_runs'] == 1
        assert 'PRIVATE_CUSTOMER_BODY' not in json.dumps(first)
        assert await learning.run_due(db, at=at + timedelta(hours=1)) is None
        settings = await db.get(SystemSettings, 1)
        assert settings.customer_pilot['runtime_health'] == {'state': 'ready'}
        assert settings.customer_pilot['learning_review']['next_due_at'] == (at + timedelta(days=3)).isoformat()
        assert (await db.get(Session, sid)).revision == before
        assert await db.scalar(select(func.count()).select_from(Message).where(Message.conversation_id == cid)) == count
    assert not pilot.sent


async def test_concurrent_review_only_produces_one_report(pilot):
    *_, at = await prepare_review(pilot)
    async def attempt():
        async with async_session_maker() as db:
            value = await learning.run_due(db, at=at)
            await db.commit()
            return value
    results = await asyncio.gather(attempt(), attempt())
    assert sum(value is not None for value in results) == 1


@pytest.mark.parametrize('mode', ['direct', 'reviewed_draft', 'reviewed_task', 'automated', 'before_mira'])
async def test_human_continuation_uses_actual_authorship_and_send_time(pilot, mode):
    cid, actor, sid, rid, cfg, at = await prepare_review(pilot)
    async with async_session_maker() as db:
        mid = uuid4()
        db.add(Message(id=mid, conversation_id=cid, sender_type=SenderType.AGENT,
            agent_id=None if mode == 'automated' else actor.id, message_type=MessageType.TEXT,
            content='PRIVATE_HUMAN_TEXT', created_at=at - timedelta(seconds=20 if mode == 'before_mira' else 1)))
        await db.flush()
        if mode in {'reviewed_draft', 'reviewed_task'}:
            db.add(Entry(session_id=sid, actor_id=actor.id, request_key=uuid4().hex, kind='draft', status='completed',
                content='PRIVATE_STAFF_TEXT', sent_message_id=mid if mode == 'reviewed_draft' else None,
                result={'notifications': [{'message_id': str(mid), 'status': 'sent'}]} if mode == 'reviewed_task' else {},
                created_at=at - timedelta(seconds=5), updated_at=at - timedelta(seconds=1)))
        await db.commit()
        result = await learning.collect_review(db, cfg, at - timedelta(days=3), at)
        assert result['counts']['human_continuations'] == (1 if mode == 'direct' else 0)
        assert 'PRIVATE_' not in json.dumps(result)


@pytest.mark.parametrize('mode', ['founder', 'excluded', 'other_channel', 'disabled'])
async def test_audit_scope_and_founder_exclusions(pilot, mode):
    cid, actor, sid, rid, cfg, at = await prepare_review(pilot)
    async with async_session_maker() as db:
        conv = await db.get(Conversation, cid)
        customer = await db.get(Customer, conv.customer_id)
        settings = await db.get(SystemSettings, 1)
        if mode == 'founder':
            settings.customer_pilot = {**settings.customer_pilot, 'recipient': customer.phone}
        elif mode == 'excluded':
            settings.qualification_flow_live = {'excluded_phones': [customer.phone]}
        elif mode == 'other_channel':
            settings.customer_pilot = {**settings.customer_pilot, 'channel_id': str(uuid4())}
        else:
            settings.customer_pilot = {**settings.customer_pilot, 'learning_review': {'enabled': False}}
        await db.commit()
        result = await learning.run_due(db, at=at)
        assert result is None if mode == 'disabled' else result['counts']['sessions_sampled'] == 0


@pytest.mark.parametrize('mode', ['verified_now', 'unverified', 'verified_old', 'probe', 'refund'])
async def test_order_success_requires_current_verified_receipt_not_updated_order(pilot, mode):
    cid, actor, sid, rid, cfg, at = await prepare_review(pilot)
    async with async_session_maker() as db:
        conv = await db.get(Conversation, cid)
        order = Order(id=uuid4(), brand_id=pilot.brand_id, customer_id=conv.customer_id, conversation_id=cid,
            order_number='LEARN-'+uuid4().hex[:12], status=OrderStatus.CONFIRMED, amount=Decimal('2999'),
            advance_paid=Decimal('1000'), balance_paid=Decimal('0'), payment_status=PaymentStatus.ADVANCE_PAID,
            card_type=CardType.MATTE_BLACK, service_type=ServiceType.DIY)
        db.add(order)
        await db.flush()
        db.add(Payment(order_id=order.id, brand_id=pilot.brand_id, amount=Decimal('1000'), status=TransactionStatus.SUCCESS,
            payment_type=PaymentType.REFUND if mode == 'refund' else PaymentType.ADVANCE,
            verified_at=None if mode == 'unverified' else at - timedelta(days=4) if mode == 'verified_old' else at - timedelta(seconds=1),
            gateway_response={'pilot': {'receipt_probe': True}} if mode == 'probe' else {}))
        await db.commit()
        result = await learning.collect_review(db, cfg, at - timedelta(days=3), at)
        assert result['counts']['successful_orders'] == (1 if mode == 'verified_now' else 0)


async def test_failure_priority_survives_recent_session_cap(pilot, monkeypatch):
    cid, actor, sid, rid, cfg, at = await prepare_review(pilot)
    other = await pilot.conversation(allowed=False)
    async with async_session_maker() as db:
        other_session = Session(id=uuid4(), conversation_id=other)
        db.add(other_session)
        message = Message(id=uuid4(), conversation_id=other, sender_type=SenderType.CUSTOMER,
                          message_type=MessageType.TEXT, content='another recent hello')
        db.add(message)
        await db.flush()
        db.add(Run(session_id=other_session.id, message_id=message.id, status='sent', revision=0, created_at=at - timedelta(seconds=1)))
        original = await db.get(Run, rid)
        original.status, original.created_at = 'failed', at - timedelta(days=2)
        await db.commit()
        monkeypatch.setattr(learning, 'MAX_SESSIONS', 1)
        result = await learning.collect_review(db, cfg, at - timedelta(days=3), at)
        assert result['coverage']['session_sample_capped'] is True
        assert result['counts']['failed_runs'] == 1


async def test_downtime_catchup_records_omitted_history_and_bounds_report_history(pilot):
    *_, at = await prepare_review(pilot)
    async with async_session_maker() as db:
        settings = await db.get(SystemSettings, 1)
        settings.customer_pilot = {**settings.customer_pilot, 'learning_review': {'enabled': True,
            'started_at': (at - timedelta(days=30)).isoformat(), 'cursor_at': (at - timedelta(days=30)).isoformat(),
            'history': [{'id': str(i)} for i in range(10)]}}
        await db.commit()
        result = await learning.run_due(db, at=at)
        assert result['coverage']['older_history_omitted'] is True
        settings = await db.get(SystemSettings, 1)
        assert len(settings.customer_pilot['learning_review']['history']) <= learning.REPORT_HISTORY - 1
        assert settings.customer_pilot['learning_review']['next_due_at'] == (at + timedelta(days=7)).isoformat()
