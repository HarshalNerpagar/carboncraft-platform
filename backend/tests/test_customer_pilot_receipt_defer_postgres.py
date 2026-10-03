"""Verified receipts wait for private sends without consuming their one attempt."""
from datetime import timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_session_maker
from app.models import Agent, Conversation, Order, Payment
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotOutbound as Outbound
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.services import customer_pilot as live, customer_pilot_receipt_notification as receipt
from test_customer_pilot_postgres import pilot, _ISOLATED
from test_customer_pilot_staff_payment_receipt_postgres import setup_request, pay

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')]


async def autonomous_request(pilot, monkeypatch, *, busy=True):
    cid, sid, eid, pid, aid = await setup_request(pilot, monkeypatch)
    async with async_session_maker() as db:
        session, payment = await db.get(Session, sid), await db.get(Payment, pid)
        session.owner, session.status = 'pilot', 'active'
        payment.gateway_response = {k: v for k, v in payment.gateway_response.items() if k != 'staff_request'}
        blocker = Entry(id=uuid4(), session_id=sid, actor_id=aid, request_key=uuid4().hex,
                        kind='draft', content='Another reviewed customer action',
                        status='executing' if busy else 'ready', result={})
        db.add(blocker)
        await db.commit()
        return cid, sid, pid, blocker.id


async def clear_and_resume(pid, blocker_id, pilot):
    async with async_session_maker() as db:
        (await db.get(Entry, blocker_id)).status = 'completed'
        payment = await db.get(Payment, pid)
        meta = dict(payment.gateway_response)
        meta['receipt_notification'] = {**meta['receipt_notification'], 'retry_after': (live.now() - timedelta(seconds=1)).isoformat()}
        payment.gateway_response = meta
        await db.commit()
        return await receipt.resume_deferred(db, pilot.cfg)


async def test_private_busy_receipt_has_no_run_or_template_claim_until_clear(pilot, monkeypatch):
    cid, sid, pid, blocker = await autonomous_request(pilot, monkeypatch)
    before = len(pilot.sent)
    assert (await pay(pid, pilot))['success']
    assert len(pilot.sent) == before
    receipt.claim_details_template.assert_not_awaited()
    async with async_session_maker() as db:
        payment = await db.get(Payment, pid)
        assert payment.gateway_response['receipt_notification']['status'] == 'deferred'
        assert 'run_id' not in payment.gateway_response['receipt_notification']
        assert await db.scalar(select(func.count()).select_from(Run).where(
            Run.proposal['_payment_receipt_id'].astext == str(pid))) == 0
    assert await clear_and_resume(pid, blocker, pilot) == 1
    assert len(pilot.sent) == before + 2
    receipt.claim_details_template.assert_awaited_once()
    async with async_session_maker() as db:
        assert await receipt.resume_deferred(db, pilot.cfg) == 0
        await receipt.notify_verified_payment(db, pid)
        payment = await db.get(Payment, pid)
        assert payment.gateway_response['receipt_notification']['status'] == 'sent'
    assert len(pilot.sent) == before + 2


@pytest.mark.parametrize('change', ['takeover', 'stop', 'window', 'assignment', 'disabled'])
async def test_deferred_receipt_respects_new_control_and_window(pilot, monkeypatch, change):
    cid, sid, pid, blocker = await autonomous_request(pilot, monkeypatch)
    await pay(pid, pilot)
    before = len(pilot.sent)
    async with async_session_maker() as db:
        conv, session = await live.lock_session(db, sid)
        if change == 'takeover':
            await live.human_takeover(db, cid)
        elif change == 'stop':
            session.status = 'stopped'
        elif change == 'window':
            session.last_inbound_at = live.now() - timedelta(hours=24)
        elif change == 'assignment':
            conv.assigned_to_id = (await db.get(Entry, blocker)).actor_id
        else:
            pilot.cfg['enabled'] = False
        await db.commit()
    await clear_and_resume(pid, blocker, pilot)
    assert len(pilot.sent) == before
    async with async_session_maker() as db:
        assert (await db.get(Payment, pid)).gateway_response['receipt_notification']['status'] == 'skipped'
    receipt.claim_details_template.assert_not_awaited()


async def test_new_customer_context_does_not_lose_verified_receipt(pilot, monkeypatch):
    cid, sid, pid, blocker = await autonomous_request(pilot, monkeypatch)
    await pay(pid, pilot)
    before = len(pilot.sent)
    await pilot.incoming(cid, 'Thank you')
    await clear_and_resume(pid, blocker, pilot)
    assert len(pilot.sent) == before + 2


async def test_unknown_private_action_keeps_receipt_deferred_without_resend(pilot, monkeypatch):
    cid, sid, pid, blocker = await autonomous_request(pilot, monkeypatch)
    await pay(pid, pilot)
    before = len(pilot.sent)
    async with async_session_maker() as db:
        (await db.get(Entry, blocker)).status = 'unknown'
        await db.commit()
        await receipt.notify_verified_payment(db, pid)
        await receipt.notify_verified_payment(db, pid)
        assert (await db.get(Payment, pid)).gateway_response['receipt_notification']['status'] == 'deferred'
    assert len(pilot.sent) == before


async def test_defer_after_creation_reuses_outbox_and_refreshes_unsent_balance(pilot, monkeypatch):
    cid, sid, pid, blocker = await autonomous_request(pilot, monkeypatch, busy=False)
    original_dispatch = live.dispatch
    intercepted = []
    async def defer_before_http(db, rid):
        if not intercepted:
            conv, session = await live.lock_session(db, sid)
            run = await db.get(Run, rid)
            assert await receipt.defer_run(db, conv, session, run)
            intercepted.append(rid)
            await db.commit()
        else:
            await original_dispatch(db, rid)
    monkeypatch.setattr(live, 'dispatch', defer_before_http)
    before = len(pilot.sent)
    await pay(pid, pilot)
    assert len(pilot.sent) == before
    receipt.claim_details_template.assert_awaited_once()
    async with async_session_maker() as db:
        payment = await db.get(Payment, pid)
        assert payment.gateway_response['receipt_notification']['status'] == 'deferred'
        order = await db.get(Order, payment.order_id)
        order.amount += Decimal('400')
        expected_balance = int(order.balance_due)
        await db.commit()
    await clear_and_resume(pid, blocker, pilot)
    assert len(pilot.sent) == before + 2
    assert f'₹{expected_balance:,}' in pilot.sent[-2]['text']['body']
    receipt.claim_details_template.assert_awaited_once()
    async with async_session_maker() as db:
        notification = (await db.get(Payment, pid)).gateway_response['receipt_notification']
        assert notification['run_id'] == str(intercepted[0]) and notification['status'] == 'sent'


@pytest.mark.parametrize('attempt_state', ['attempting', 'unknown'])
async def test_defer_refuses_to_replay_uncertain_provider_attempt(pilot, monkeypatch, attempt_state):
    cid, sid, pid, blocker = await autonomous_request(pilot, monkeypatch, busy=False)
    before = len(pilot.sent)
    async def inspect_attempt(db, rid):
        conv, session = await live.lock_session(db, sid)
        run = await db.get(Run, rid)
        outbound = await db.scalar(select(Outbound).where(Outbound.run_id == rid, Outbound.ordinal == 0))
        outbound.status = attempt_state
        await db.flush()
        assert not await receipt.defer_run(db, conv, session, run)
        await db.rollback()
    monkeypatch.setattr(live, 'dispatch', inspect_attempt)
    await pay(pid, pilot)
    assert len(pilot.sent) == before


@pytest.mark.parametrize('timing', ['before_dispatch', 'after_attempt_intent'])
async def test_real_staff_action_races_receipt_before_provider_call(pilot, monkeypatch, timing):
    cid, sid, pid, blocker = await autonomous_request(pilot, monkeypatch, busy=False)
    original_commit = AsyncSession.commit
    injected = []
    async def intercept_commit(db):
        await original_commit(db)
        if injected:
            return
        async with async_session_maker() as race_db:
            run = await race_db.scalar(select(Run).where(Run.session_id == sid,
                Run.proposal['_payment_receipt_id'].astext == str(pid), Run.status == 'sending'))
            if not run:
                return
            row = await race_db.scalar(select(Outbound).where(Outbound.run_id == run.id, Outbound.ordinal == 0))
            required = 'pending' if timing == 'before_dispatch' else 'attempting'
            if not row or row.status != required:
                return
            injected.append(run.id)
            from app.services.customer_pilot_staff_control import begin_action
            conv, session = await live.lock_session(race_db, sid)
            entry = await race_db.get(Entry, blocker)
            await begin_action(race_db, conv, session, entry)
            entry.status = 'executing'
            await original_commit(race_db)
    monkeypatch.setattr(AsyncSession, 'commit', intercept_commit)
    before = len(pilot.sent)
    await pay(pid, pilot)
    assert injected and len(pilot.sent) == before
    async with async_session_maker() as db:
        payment = await db.get(Payment, pid)
        assert payment.gateway_response['receipt_notification']['status'] == 'deferred'
        rows = (await db.scalars(select(Outbound).where(Outbound.run_id == injected[0]))).all()
        assert len(rows) == 2 and all(row.status == 'pending' for row in rows)
    await clear_and_resume(pid, blocker, pilot)
    assert len(pilot.sent) == before + 2
    receipt.claim_details_template.assert_awaited_once()


async def test_staff_action_between_receipt_and_form_never_repeats_receipt(pilot, monkeypatch):
    cid, sid, pid, blocker = await autonomous_request(pilot, monkeypatch, busy=False)
    async def after_receipt(message, conversation):
        if 'Payment received' not in message.content:
            return
        from app.services.customer_pilot_staff_control import begin_action
        async with async_session_maker() as db:
            conv, session = await live.lock_session(db, sid)
            entry = await db.get(Entry, blocker)
            await begin_action(db, conv, session, entry)
            entry.status = 'executing'
            await db.commit()
    monkeypatch.setattr(live, 'broadcast', after_receipt)
    before = len(pilot.sent)
    await pay(pid, pilot)
    assert len(pilot.sent) == before + 1
    assert pilot.sent[-1]['type'] == 'text'
    await clear_and_resume(pid, blocker, pilot)
    assert len(pilot.sent) == before + 2
    assert pilot.sent[-1]['type'] == 'template'
    receipt.claim_details_template.assert_awaited_once()


async def test_takeover_cancels_existing_waiting_receipt_metadata(pilot, monkeypatch):
    cid, sid, pid, blocker = await autonomous_request(pilot, monkeypatch, busy=False)
    async def wait_in_dispatch(db, rid):
        conv, session = await live.lock_session(db, sid)
        assert await receipt.defer_run(db, conv, session, await db.get(Run, rid))
        await db.commit()
    monkeypatch.setattr(live, 'dispatch', wait_in_dispatch)
    await pay(pid, pilot)
    before = len(pilot.sent)
    async with async_session_maker() as db:
        conv, session = await live.lock_session(db, sid)
        await live.human_takeover(db, cid)
        await db.commit()
    await clear_and_resume(pid, blocker, pilot)
    assert len(pilot.sent) == before
    async with async_session_maker() as db:
        assert (await db.get(Payment, pid)).gateway_response['receipt_notification']['status'] == 'cancelled'


async def test_expired_unattempted_receipt_lease_is_deferred_not_consumed(pilot, monkeypatch):
    cid, sid, pid, blocker = await autonomous_request(pilot, monkeypatch, busy=False)
    original_dispatch = live.dispatch
    async def process_stopped_before_http(db, rid):
        return
    monkeypatch.setattr(live, 'dispatch', process_stopped_before_http)
    before = len(pilot.sent)
    await pay(pid, pilot)
    monkeypatch.setattr(live, 'dispatch', original_dispatch)
    async with async_session_maker() as db:
        payment = await db.get(Payment, pid)
        run = await db.get(Run, UUID(payment.gateway_response['receipt_notification']['run_id']))
        run.leased_until = live.now() - timedelta(seconds=1)
        (await db.get(Entry, blocker)).status = 'executing'
        await db.commit()
    assert await pilot.claim() is None
    async with async_session_maker() as db:
        payment = await db.get(Payment, pid)
        assert payment.gateway_response['receipt_notification']['status'] == 'deferred'
    assert len(pilot.sent) == before
    await clear_and_resume(pid, blocker, pilot)
    assert len(pilot.sent) == before + 2
    receipt.claim_details_template.assert_awaited_once()
