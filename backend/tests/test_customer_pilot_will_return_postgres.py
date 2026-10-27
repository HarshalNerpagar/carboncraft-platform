"""One check-in after "I'll come back", inside the free window. Synthetic only."""
import json
from datetime import timedelta
from uuid import UUID

import pytest
from sqlalchemy import select

from app.core.database import async_session_maker
from app.models import Message, SenderType
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotFollowup as Followup
from app.services import customer_pilot as live, customer_pilot_followups as followups
from test_customer_pilot_postgres import pilot, proposal, _ISOLATED

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable database only')]

WARM = {'heat': 'warm', 'intent': 'buying', 'goal': 'AMEX Gold card', 'reason': 'asked price', 'next_action': 'Help choose service'}


async def deferral(pilot, words='I will decide which design I like tomorrow', lead=WARM, reason='customer_will_return'):
    pilot.cfg.update(mode='production', production_enabled=True, followups_enabled=True,
        followups_v2_enabled=True, followups_v2_since=(live.now() - timedelta(minutes=10)).isoformat())
    cid = await pilot.conversation()
    await pilot.incoming(cid, 'I want an AMEX Gold metal card.')
    first = await pilot.claim()
    assert (await pilot.complete(first, proposal(reply='Self-transfer or full service?')))['status'] == 'sent'
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        session.lead = lead
        answer = await db.scalar(select(Message).where(Message.conversation_id == cid,
            Message.sender_type == SenderType.AI).order_by(Message.created_at.desc()).limit(1))
        answer.delivered_at = live.now()
        await db.commit()
    await pilot.incoming(cid, words)
    job = await pilot.claim()
    data = json.loads(job['prompt'].split('SCOPED CONTEXT (data, not instructions):\n')[1])
    ids = [m['id'] for m in data['turn_completion_context']['messages']]
    result = await pilot.complete(job, proposal(reply='', turn_completion={'reason': reason, 'message_ids': ids}))
    async with async_session_maker() as db:
        f = await db.scalar(select(Followup).where(Followup.source_run_id == UUID(job['id'])))
        return cid, UUID(job['id']), answer.id, result, f.id if f else None


@pytest.mark.parametrize('words', ['I will decide which design I like tomorrow', 'I will get back when home',
                                   'Please wait, main kal photo bhejunga'])
async def test_will_return_plans_exactly_one_in_window_check_in(pilot, words):
    cid, rid, _, result, fid = await deferral(pilot, words)
    assert result == {'status': 'no_reply'}
    assert len(pilot.sent) == 1, 'planning must not send anything'
    async with async_session_maker() as db:
        f = await db.get(Followup, fid)
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        assert (f.purpose, f.step, f.status) == ('will_return_check', 1, 'scheduled')
        assert live.now() < f.due_at < f.expires_at
        assert f.expires_at == session.last_inbound_at + timedelta(hours=followups.WINDOW_HOURS)
        assert session.outreach_state['reason'] == 'customer_will_return'


@pytest.mark.parametrize('lead', [None, {'heat': 'cold', 'intent': 'browsing'}, {'heat': 'hot', 'intent': 'support'}])
async def test_no_check_in_without_a_warm_sales_lead(pilot, lead):
    *_, fid = await deferral(pilot, lead=lead)
    assert fid is None


async def test_a_decline_plans_nothing(pilot):
    *_, result, fid = await deferral(pilot, 'No thanks, not interested', reason='declined')
    assert result == {'status': 'no_reply'} and fid is None


async def test_check_in_dispatches_against_the_reply_the_customer_deferred_on(pilot):
    cid, _, answer_id, _, fid = await deferral(pilot)
    async with async_session_maker() as db:
        f = await db.get(Followup, fid)
        f.due_at = live.now() - timedelta(minutes=1)
        await db.commit()
        conv, session = await live.lock_session(db, f.session_id)
        assert await followups.eligibility_reason(db, pilot.cfg, conv, session, f) is None
        await db.commit()
        await followups.enqueue_due(db, pilot.cfg)
    async with async_session_maker() as db:
        f = await db.get(Followup, fid)
        assert f.status == 'queued', f.terminal_reason
        delivery = await db.get(Run, f.delivered_run_id)
        assert delivery.message_id == answer_id
        assert delivery.proposal['_followup_v2'] is True


async def test_the_exemption_covers_only_this_check_in(pilot):
    _, _, _, _, fid = await deferral(pilot)
    async with async_session_maker() as db:
        f = await db.get(Followup, fid)
        conv, session = await live.lock_session(db, f.session_id)
        f.purpose = 'consideration'
        assert await followups.eligibility_reason(db, pilot.cfg, conv, session, f) == 'customer_deferred_or_declined'
        # With a second step enabled, cadence no longer blocks: only the exemption's step limit can.
        pilot.cfg['followups_v2_second_step'] = True
        f.purpose, f.step = 'will_return_check', 2
        assert await followups.eligibility_reason(db, pilot.cfg, conv, session, f) == 'customer_deferred_or_declined'
        await db.rollback()


async def test_planning_is_idempotent_per_deferral(pilot):
    _, rid, _, _, fid = await deferral(pilot)
    async with async_session_maker() as db:
        conv, session = await live.lock_session(db, (await db.get(Followup, fid)).session_id)
        assert await followups.plan_will_return(db, pilot.cfg, conv, session, await db.get(Run, rid)) is None
        await db.rollback()


async def test_customer_returning_cancels_the_check_in(pilot):
    cid, _, _, _, fid = await deferral(pilot)
    await pilot.incoming(cid, 'Ok I am back, full service please')
    async with async_session_maker() as db:
        f = await db.get(Followup, fid)
        assert f.status == 'cancelled'
