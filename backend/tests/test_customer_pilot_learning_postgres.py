"""Learning audits modify only review settings; disposable PostgreSQL only."""
import asyncio
import json
from datetime import timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import delete, func, select, update

from app.core.database import async_session_maker
from app.models import Brand, Conversation, Customer, Message, MessageType, SenderType, SystemSettings
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotOutbound as Outbound
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.models.order import Order, OrderStatus, PaymentStatus, CardType, ServiceType
from app.models.payment import Payment, PaymentType, TransactionStatus
from app.services import customer_pilot as live, customer_pilot_learning as learning, customer_pilot_review_store as store
from test_customer_pilot_postgres import pilot, _ISOLATED
from test_customer_pilot_collaboration_postgres import prepare_chat

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable database required')]


async def review_of(db):
    """learning_review as the backend reads it: the cold row, or the hot row until the cold row has it."""
    return await store.review_state(db)


async def set_review(db, state):
    row = await store.cold_row(db, lock=True)
    store.save_review(row, state)
    await db.commit()


async def prepare_review(pilot):
    cid, actor = await prepare_chat(pilot)
    at = live.now() + timedelta(seconds=1)
    async with async_session_maker() as db:
        # Each test starts from the hot row's state: no cold copy left by an earlier test.
        await db.execute(delete(SystemSettings).where(SystemSettings.id == store.COLD_ID))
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
        # The report lands in the cold row; the hot row keeps only what it had.
        assert settings.customer_pilot['learning_review'] == {'enabled': True}
        assert (await review_of(db))['next_due_at'] == (at + timedelta(days=3)).isoformat()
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


async def add_verified_order(db, pilot, customer_id, conversation_id, at, *, brand_id=None):
    brand_id = brand_id or pilot.brand_id
    order = Order(id=uuid4(), brand_id=brand_id, customer_id=customer_id, conversation_id=conversation_id,
        order_number='LEARN-'+uuid4().hex[:12], status=OrderStatus.CONFIRMED, amount=Decimal('2999'),
        advance_paid=Decimal('1000'), balance_paid=Decimal('0'), payment_status=PaymentStatus.ADVANCE_PAID,
        card_type=CardType.MATTE_BLACK, service_type=ServiceType.DIY)
    db.add(order)
    await db.flush()
    db.add(Payment(order_id=order.id, brand_id=brand_id, amount=Decimal('1000'),
        status=TransactionStatus.SUCCESS, payment_type=PaymentType.ADVANCE,
        verified_at=at - timedelta(seconds=1), gateway_response={}))
    await db.flush()
    return order.id


@pytest.mark.parametrize('link', ['unlinked', 'explicit_older_chat', 'equal_activity'])
async def test_website_orders_count_once_across_customer_chats_with_scoped_evidence(pilot, link):
    cid, actor, sid, rid, cfg, at = await prepare_review(pilot)
    other_cid = await pilot.conversation()
    async with async_session_maker() as db:
        conv = await db.get(Conversation, cid)
        assert (await db.get(Conversation, other_cid)).customer_id == conv.customer_id
        other_sid = uuid4()
        db.add(Session(id=other_sid, conversation_id=other_cid))
        await db.execute(update(Run).where(Run.id == rid).values(created_at=at - timedelta(days=4)))
        first_at = at - timedelta(hours=2)
        await db.execute(update(Message).where(Message.conversation_id == cid).values(created_at=first_at))
        db.add(Message(conversation_id=other_cid, sender_type=SenderType.AGENT, agent_id=actor.id,
            message_type=MessageType.TEXT, content='PRIVATE_HUMAN_FOLLOWUP',
            created_at=first_at if link == 'equal_activity' else at - timedelta(hours=1)))
        oid = await add_verified_order(db, pilot, conv.customer_id, cid if link == 'explicit_older_chat' else None, at)
        # More than one verified receipt must not multiply the order either.
        db.add(Payment(order_id=oid, brand_id=pilot.brand_id, amount=Decimal('1999'),
            status=TransactionStatus.SUCCESS, payment_type=PaymentType.ADVANCE,
            verified_at=at - timedelta(milliseconds=500), gateway_response={}))
        await db.commit()
        report = await learning.collect_review(db, cfg, at - timedelta(days=3), at)
        assert report['counts']['sessions_sampled'] == 2
        assert report['counts']['successful_orders'] == 1
        expected_sid = sid if link == 'explicit_older_chat' else min([sid, other_sid], key=str) if link == 'equal_activity' else other_sid
        expected_cid = cid if expected_sid == sid else other_cid
        orders = next(c for c in report['candidates'] if c['kind'] == 'successful_order')
        assert orders['count'] == 1
        assert orders['evidence'] == [{'session_id': str(expected_sid), 'conversation_id': str(expected_cid), 'order_id': str(oid)}]
        assert 'PRIVATE_' not in json.dumps(report)
    assert not pilot.sent


@pytest.mark.parametrize('mismatch', ['foreign_customer', 'other_brand'])
async def test_order_matching_requires_exact_customer_and_brand_even_with_conversation_link(pilot, mismatch):
    cid, actor, sid, rid, cfg, at = await prepare_review(pilot)
    other_cid = await pilot.conversation(allowed=False)
    async with async_session_maker() as db:
        conv = await db.get(Conversation, cid)
        customer_id, brand_id = conv.customer_id, pilot.brand_id
        if mismatch == 'foreign_customer':
            customer_id = (await db.get(Conversation, other_cid)).customer_id
        else:
            brand = Brand(id=uuid4(), slug='learning-'+uuid4().hex[:12], name='Other synthetic brand')
            db.add(brand)
            await db.flush()
            brand_id = brand.id
        await add_verified_order(db, pilot, customer_id, cid, at, brand_id=brand_id)
        await db.commit()
        report = await learning.collect_review(db, cfg, at - timedelta(days=3), at)
        assert report['counts']['sessions_sampled'] == 1
        assert report['counts']['successful_orders'] == 0
        assert not any(c['kind'] == 'successful_order' for c in report['candidates'])


@pytest.mark.parametrize('recent_activity', ['human_message', 'unlinked_payment'])
async def test_enrolled_chat_included_without_recent_mira_run_or_private_entry(pilot, recent_activity):
    cid, actor, sid, rid, cfg, at = await prepare_review(pilot)
    async with async_session_maker() as db:
        await db.execute(update(Run).where(Run.id == rid).values(created_at=at - timedelta(days=4)))
        await db.execute(update(Message).where(Message.conversation_id == cid).values(created_at=at - timedelta(days=4)))
        if recent_activity == 'human_message':
            db.add(Message(conversation_id=cid, sender_type=SenderType.AGENT, agent_id=actor.id,
                message_type=MessageType.TEXT, content='PRIVATE_RECENT_SUPPORT', created_at=at - timedelta(seconds=1)))
        else:
            conv = await db.get(Conversation, cid)
            await add_verified_order(db, pilot, conv.customer_id, None, at)
        await db.commit()
        report = await learning.collect_review(db, cfg, at - timedelta(days=3), at)
        assert report['counts']['sessions_sampled'] == 1
        assert report['counts']['mira_runs'] == 0
        assert report['counts']['staff_entries'] == 0
        assert report['counts']['human_continuations'] == 0
        assert report['counts']['successful_orders'] == (1 if recent_activity == 'unlinked_payment' else 0)
        assert 'PRIVATE_' not in json.dumps(report)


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
        state = await review_of(db)
        assert len(state['history']) <= learning.REPORT_HISTORY - 1
        assert state['next_due_at'] == (at + timedelta(days=7)).isoformat()
