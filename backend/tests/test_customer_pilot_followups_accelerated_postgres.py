"""Faster purposeful outreach through real PostgreSQL and the real claim gateway.

All provider calls use the isolated synthetic pilot fixture. No customer sends.
"""
from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from sqlalchemy import select

from test_customer_pilot_postgres import pilot, _ISOLATED
from test_customer_pilot_followups_v2_postgres import plan, opening, due, checkin
from app.core.database import async_session_maker
from app.models import Conversation, Message, Order, Payment
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotFollowup as Followup, PilotOutbound as Outbound, PilotTask as Task
from app.services import customer_pilot as live, customer_pilot_followups as followups

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable database required')]


def faster(pilot):
    pilot.cfg.update(followups_v2_accelerated=True)


async def deliver(db, fid):
    f = await db.get(Followup, fid)
    outbound = await db.scalar(select(Outbound).where(Outbound.run_id == f.delivered_run_id))
    message = await db.scalar(select(Message).where(Message.whatsapp_message_id == outbound.provider_id))
    message.delivered_at = live.now()
    await db.commit()
    return f


@pytest.mark.parametrize('lead', [None, {'heat': 'warm', 'intent': 'browsing'}, {'heat': 'hot', 'intent': 'buying'}])
async def test_new_episodes_start_at_one_hour(pilot, lead):
    faster(pilot)
    cid, sid, rid, mid, fid = await plan(pilot, lead=lead)
    async with async_session_maker() as db:
        f, message = await db.get(Followup, fid), await db.get(Message, mid)
        assert f.due_at == message.created_at + timedelta(hours=1)
        assert (await db.get(Run, rid)).proposal['_followup_cadence_v2'] == 'accelerated'


async def test_three_delivered_touches_use_progressive_cadence_and_stop(pilot, monkeypatch):
    faster(pilot)
    cid, sid, rid, mid, fid = await plan(pilot)
    clock = [live.now()]
    monkeypatch.setattr(live, 'now', lambda: clock[0])
    async with async_session_maker() as db:
        first = await db.get(Followup, fid)
        clock[0] = first.due_at + timedelta(seconds=1)
        initial_expiry = first.expires_at
        last_inbound = (await db.get(Session, sid)).last_inbound_at
    for step in range(1, 4):
        job = await pilot.claim()
        assert job and job['schema']['properties']['decision']
        answer = checkin()
        answer['reply'] = [
            'Would you like help choosing a design?',
            'If you have a design in mind, you can share a reference image.',
            'Would you prefer help with self-transfer or full service?',
        ][step - 1]
        assert (await pilot.complete(job, answer))['status'] == 'sent'
        async with async_session_maker() as db:
            current = await db.scalar(select(Followup).where(Followup.session_id == sid, Followup.step == step))
            await deliver(db, current.id)
            await followups.reconcile(db, pilot.cfg)
            rows = list(await db.scalars(select(Followup).where(Followup.session_id == sid).order_by(Followup.step)))
            assert all(row.expires_at == initial_expiry and row.episode_id == rows[0].episode_id for row in rows)
            assert len(rows) == min(step + 1, 3)
            if step == 1:
                assert rows[1].due_at == rows[0].accepted_at + timedelta(hours=3)
            if step == 2:
                assert rows[2].due_at == max(last_inbound + timedelta(hours=20), rows[1].accepted_at + timedelta(hours=6))
            if step < 3:
                clock[0] = rows[-1].due_at + timedelta(seconds=1)
    assert len(pilot.sent) == 3
    assert await pilot.claim() is None


async def test_activation_does_not_upgrade_existing_episode_or_revive_terminal_plans(pilot):
    cid, sid, rid, mid, fid = await plan(pilot)
    async with async_session_maker() as db:
        original = (await db.get(Followup, fid)).due_at
    faster(pilot)
    await due(fid)
    assert (await pilot.complete(await pilot.claim(), checkin()))['status'] == 'sent'
    async with async_session_maker() as db:
        await deliver(db, fid)
        await followups.reconcile(db, pilot.cfg)
        rows = list(await db.scalars(select(Followup).where(Followup.session_id == sid)))
        assert len(rows) == 1
        assert original == (await db.get(Message, mid)).created_at + timedelta(hours=2)
        rows[0].status, rows[0].terminal_reason = 'skipped', 'staff_cancelled'
        await db.commit()
        await followups.reconcile(db, pilot.cfg)
        assert rows[0].status == 'skipped' and len(rows) == 1


async def test_disabling_cadence_stops_already_prepared_additional_touch(pilot):
    faster(pilot)
    cid, sid, rid, mid, fid = await plan(pilot)
    await due(fid)
    await pilot.complete(await pilot.claim(), checkin())
    async with async_session_maker() as db:
        await deliver(db, fid)
        await followups.reconcile(db, pilot.cfg)
        second = await db.scalar(select(Followup).where(Followup.session_id == sid, Followup.step == 2))
        assert second
        pilot.cfg['followups_v2_accelerated'] = False
        conv, session = await live.lock_session(db, sid)
        assert await followups.eligibility_reason(db, pilot.cfg, conv, session, second) == 'cadence_disabled'


async def test_late_receipt_cannot_revive_prior_episode_after_customer_returns(pilot):
    from test_customer_pilot_postgres import proposal
    faster(pilot)
    cid, sid, rid, mid, fid = await plan(pilot)
    await due(fid)
    await pilot.complete(await pilot.claim(), checkin())
    await pilot.incoming(cid, 'I want to choose a gold metal card')
    next_job = await pilot.claim()
    assert (await pilot.complete(next_job, proposal(reply='What theme would you like for your gold metal card?',
        lead={'heat': 'hot', 'intent': 'buying', 'goal': 'Choose a gold design',
            'reason': 'Customer returned with a design preference', 'next_action': 'Help choose a theme'})))['status'] == 'sent'
    async with async_session_maker() as db:
        fresh = await db.scalar(select(Followup).where(Followup.session_id == sid, Followup.status == 'scheduled'))
        assert fresh and fresh.id != fid
        await deliver(db, fid)  # A delayed provider receipt from the old episode.
        await followups.reconcile(db, pilot.cfg)
        await followups.reconcile(db, pilot.cfg)
        old = await db.get(Followup, fid)
        rows = list(await db.scalars(select(Followup).where(Followup.session_id == sid)))
        assert len(rows) == 2
        assert not any(f.episode_id == old.episode_id and f.step > 1 for f in rows)
        assert [f.id for f in rows if f.status == 'scheduled'] == [fresh.id]


@pytest.mark.parametrize('kind', ['design_review', 'callback'])
async def test_background_work_allows_useful_followup_with_pending_context(pilot, kind):
    faster(pilot)
    cid, sid, rid, mid, fid = await plan(pilot)
    async with async_session_maker() as db:
        db.add(Task(id=uuid4(), session_id=sid, run_id=rid, kind=kind, title='Pending team work',
            summary='The requested call or final design work is still pending.', status='open'))
        await db.commit()
    await due(fid)
    job = await pilot.claim()
    assert job
    async with async_session_maker() as db:
        context = await followups.composition_context(db, await db.get(Run, UUID(job['id'])))
        assert context['background_tasks'][0]['kind'] == kind
        assert context['background_tasks'][0]['status'] == 'open'
        assert 'still pending' in context['background_tasks'][0]['summary']
    assert (await pilot.complete(job, checkin()))['status'] == 'sent'


@pytest.mark.parametrize('kind', ['payment_review', 'compatibility_review', 'urgent_delivery', 'bulk_quote', 'other'])
async def test_unresolved_material_obligations_still_block(pilot, kind):
    faster(pilot)
    cid, sid, rid, mid, fid = await plan(pilot)
    async with async_session_maker() as db:
        db.add(Task(id=uuid4(), session_id=sid, run_id=rid, kind=kind, title='Unresolved question', summary='Team must resolve this.', status='open'))
        await db.commit()
    await due(fid)
    assert await pilot.claim() is None
    async with async_session_maker() as db:
        f = await db.get(Followup, fid)
        assert f.status == 'skipped' and f.terminal_reason == 'team_owes_answer'


async def test_recipient_spacing_defers_second_conversation_without_losing_plan(pilot):
    faster(pilot)
    first, second = await plan(pilot), await plan(pilot)
    async with async_session_maker() as db:
        f = await db.get(Followup, first[-1])
        f.status, f.attempted_at, f.reserved_at = 'unknown', live.now(), live.now()
        await db.commit()
    await due(second[-1])
    async with async_session_maker() as db:
        await followups.enqueue_due(db, pilot.cfg)
        first_f, second_f = await db.get(Followup, first[-1]), await db.get(Followup, second[-1])
        assert second_f.status == 'scheduled' and not second_f.delivered_run_id
        assert second_f.due_at == first_f.attempted_at + timedelta(hours=1)


@pytest.mark.parametrize('previous, age_hours', [(3, 3), (6, 48)])
async def test_daily_and_weekly_caps_include_uncertain_attempts(pilot, previous, age_hours):
    faster(pilot)
    plans = [await plan(pilot) for _ in range(previous + 1)]
    async with async_session_maker() as db:
        for index, item in enumerate(plans[:-1]):
            f = await db.get(Followup, item[-1])
            f.status, f.attempted_at = 'unknown', live.now() - timedelta(hours=age_hours + index)
        await db.commit()
        current = plans[-1]
        assert not await followups.reserve_budget(db, await db.get(Conversation, current[0]), await db.get(Followup, current[-1]), pilot.cfg)


async def test_resumption_does_not_extend_expiry_or_send_after_customer_reply(pilot):
    faster(pilot)
    cid, sid, rid, mid, fid = await plan(pilot)
    await pilot.incoming(cid, 'Please wait, I will send the photo tomorrow')
    async with async_session_maker() as db:
        f = await db.get(Followup, fid)
        assert f.status == 'cancelled'
        await followups.reconcile(db, pilot.cfg)
        assert f.status == 'cancelled' and not f.delivered_run_id


async def native_help_plan(pilot):
    from test_customer_pilot_payment_intent_postgres import source_quote, draft
    faster(pilot)
    pilot.cfg.update(followups_v2_payment_help=True, followups_enabled=True, followups_v2_enabled=True,
        followups_v2_since=(live.now() - timedelta(minutes=10)).isoformat())
    cid, _, _ = await source_quote(pilot)
    await pilot.incoming(cid, 'Please send the payment request')
    job = await pilot.claim()
    assert (await pilot.complete(job, await draft(pilot, job)))['status'] == 'sent'
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        session = await db.get(Session, run.session_id)
        plan = await db.scalar(select(Followup).where(Followup.source_run_id == run.id))
        assert plan and plan.purpose == 'payment_help'
        return cid, session.id, run.id, plan.id


async def test_real_unpaid_native_request_gets_help_only_after_delivery(pilot):
    cid, sid, rid, fid = await native_help_plan(pilot)
    before = len(pilot.sent)
    await due(fid)
    assert await pilot.claim() is None
    async with async_session_maker() as db:
        messages = list(await db.scalars(select(Message).join(Outbound, Outbound.provider_id == Message.whatsapp_message_id)
            .where(Outbound.run_id == rid)))
        for message in messages:
            message.delivered_at = live.now()
        await db.commit()
    await due(fid)
    job = await pilot.claim()
    assert job
    async with async_session_maker() as db:
        context = await followups.composition_context(db, await db.get(Run, UUID(job['id'])))
        assert context['purpose'] == 'payment_help'
        assert context['payment_help'] == {'request_delivery_confirmed': True, 'payment_verified': False, 'may_send_payment_request': False}
    answer = checkin()
    answer['reply'] = 'Would you like any help with the payment request?'
    assert (await pilot.complete(job, answer))['status'] == 'sent'
    assert len(pilot.sent) == before + 1 and pilot.sent[-1]['type'] == 'text'


@pytest.mark.parametrize('change', ['paid', 'receipt_claim', 'terms_changed', 'failed_request', 'unknown_request', 'human'])
async def test_payment_help_rechecks_ledger_delivery_and_control(pilot, change):
    cid, sid, rid, fid = await native_help_plan(pilot)
    async with async_session_maker() as db:
        messages = list(await db.scalars(select(Message).join(Outbound, Outbound.provider_id == Message.whatsapp_message_id)
            .where(Outbound.run_id == rid)))
        for message in messages:
            message.delivered_at = live.now()
        order = await db.scalar(select(Order).where(Order.conversation_id == cid))
        payment = await db.scalar(select(Payment).where(Payment.order_id == order.id))
        if change == 'paid':
            from app.models.payment import TransactionStatus
            payment.status, payment.verified_at = TransactionStatus.SUCCESS, live.now()
            order.advance_paid = payment.amount
        elif change == 'receipt_claim':
            order.awaiting_payment_verification = True
        elif change == 'terms_changed':
            order.amount += 400
        elif change == 'failed_request':
            for message in messages:
                message.failed_at, message.delivered_at = live.now(), None
        elif change == 'unknown_request':
            payment.gateway_response = {**payment.gateway_response, 'dispatch_state': 'unknown'}
        else:
            session = await db.get(Session, sid)
            session.owner, session.status = 'human', 'paused'
        await db.commit()
    await due(fid)
    count = len(pilot.sent)
    assert await pilot.claim() is None
    assert len(pilot.sent) == count
