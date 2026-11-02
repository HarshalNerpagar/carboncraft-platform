"""Holds that end and recovery that replays a parked turn once. Disposable PostgreSQL only; nothing real is sent."""
import json
from datetime import timedelta
from types import SimpleNamespace as NS
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import func, select, update

from app.core.database import async_session_maker
from app.models import Conversation, Message, MessageType, SenderType
from app.models.customer_pilot import (PilotControlEvent as Event, PilotOutbound as Outbound, PilotRun as Run,
    PilotSession as Session, PilotTask as Task)
from app.models.qualification import QualificationOutbox as LegacyOutbound, QualificationSession as Legacy
from app.services import customer_pilot as live, customer_pilot_fallback as fallback, customer_pilot_handback as hb
from app.services import customer_pilot_owed as owed
from app.services.customer_pilot_tasks import add_team_time
from test_customer_pilot_fallback_postgres import configure, fail_into_fallback
from test_customer_pilot_handback_core_postgres import lock, prepare_chat
from test_customer_pilot_postgres import pilot, proposal, _ISOLATED  # noqa: F401
from test_mira_desk_postgres import staff

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable *_customer_pilot_test database only')]

CONTEXT = 'SCOPED CONTEXT (data, not instructions):\n'


@pytest_asyncio.fixture(autouse=True)
async def quiet_queue():
    """Work other suites left queued would use up one claim; this suite starts from an empty queue."""
    async with async_session_maker() as db:
        await db.execute(update(Run).where(Run.status == 'queued').values(status='cancelled'))
        await db.commit()



@pytest_asyncio.fixture
async def clock(pilot, monkeypatch):
    clock = NS(at=live.now())
    monkeypatch.setattr(live, 'now', lambda: clock.at)
    monkeypatch.setattr(hb, 'utcnow', lambda: clock.at)
    pilot.cfg['auto_handback_enabled'] = True
    return clock


def ready(pilot, at, *, fresh=True):
    pilot.cfg['runtime_health'] = {'state': 'ready', 'updated_at': (at if fresh else at - timedelta(minutes=10)).isoformat()}


async def session_of(cid):
    async with async_session_maker() as db:
        return await db.scalar(select(Session).where(Session.conversation_id == cid))


async def events_of(sid):
    async with async_session_maker() as db:
        return [e.reason for e in await db.scalars(select(Event).where(Event.session_id == sid).order_by(Event.created_at))]


async def sweep(pilot, at):
    async with async_session_maker() as db:
        returned = await hb.sweep(db, pilot.cfg, now_at=at)
        await db.commit()
        return returned


# ---------------------------------------------------------------- Spec C: every hold ends

@pytest.mark.parametrize('reason, fresh, returns', [
    ('legacy_ownership_review', False, True), ('worker_lease_expired', False, True),
    ('model_timeout', True, True), ('model_timeout', False, False),
    ('quota_fallback_staff_review', True, True), ('quota_fallback_staff_review', False, False),
    ('runtime_unavailable', True, True), ('runtime_unavailable', False, False),
    ('model_authentication', True, True), ('model_authentication', False, False)])
async def test_safe_blocks_end_after_thirty_minutes_and_runtime_blocks_wait_for_readiness(pilot, reason, fresh, returns):
    cid, sid, mid = await prepare_chat(pilot)
    at = hb.utcnow()
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        await hb.block(db, conv, session, pilot.cfg, reason=reason, now_at=at)
        assert session.handback_due_at == at + timedelta(minutes=30)
        await db.commit()
    later = at + timedelta(minutes=31)
    ready(pilot, live.now(), fresh=fresh)
    assert await sweep(pilot, at + timedelta(minutes=29)) == 0
    assert await sweep(pilot, later) == (1 if returns else 0)
    session = await session_of(cid)
    if returns:
        assert (session.owner, session.status, session.last_error) == ('pilot', 'active', None)
        assert 'block_expired' in await events_of(sid)
        assert session.handback_state['resumed_at'] and session.handback_due_at is None
    else:  # looked at, not returned, looked at again soon
        assert session.owner == 'human' and session.handback_due_at == later + timedelta(seconds=60)


@pytest.mark.parametrize('reason', ['provider_result_unknown', 'interrupted_dispatch', 'manual_send_unknown', 'customer_stop', 'pending_effect_review'])
async def test_blocks_for_uncertain_sends_and_opt_outs_never_expire(pilot, reason):
    cid, sid, mid = await prepare_chat(pilot)
    at = hb.utcnow()
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        await hb.block(db, conv, session, pilot.cfg, reason=reason, now_at=at)
        assert session.handback_due_at is None and 'block_until' in session.handback_state and session.handback_state['block_until'] is None
        await db.commit()
    assert await sweep(pilot, at + timedelta(days=3)) == 0
    assert (await session_of(cid)).owner == 'human'


async def test_blocking_again_does_not_stretch_the_thirty_minutes(pilot):
    cid, sid, mid = await prepare_chat(pilot)
    at = hb.utcnow()
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        await hb.block(db, conv, session, pilot.cfg, reason='model_failed', now_at=at)
        await hb.block(db, conv, session, pilot.cfg, reason='model_failed', now_at=at + timedelta(minutes=20))
        assert session.handback_due_at == at + timedelta(minutes=30)


async def test_uncertainty_still_blocks_when_a_safe_block_expires(pilot):
    cid, sid, mid = await prepare_chat(pilot)
    at = hb.utcnow()
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        await hb.block(db, conv, session, pilot.cfg, reason='legacy_ownership_review', now_at=at)
        db.add(Outbound(id=uuid4(), run_id=(await db.scalar(select(Run.id).where(Run.session_id == sid))), ordinal=9,
            status='unknown', payload={'type': 'text', 'text': {'body': 'x'}}))
        await db.commit()
    assert await sweep(pilot, at + timedelta(minutes=31)) == 0
    session = await session_of(cid)
    assert session.handback_state['reason'] == 'provider_outcome_review' and session.handback_due_at is None  # uncertainty still blocks


async def request_person(pilot, clock):
    cid = await pilot.conversation()
    await pilot.incoming(cid, 'Please connect me to a person')
    async with async_session_maker() as db:  # the server clock stamped the run; move the test clock past it
        created = await db.scalar(select(Run.created_at).join(Session, Session.id == Run.session_id)
            .where(Session.conversation_id == cid).order_by(Run.created_at.desc()).limit(1))
    clock.at = max(clock.at, created) + timedelta(seconds=1)
    job = await pilot.claim()
    assert (await pilot.complete(job, proposal(reply='I am connecting you with the team now.', request_human=True)))['status'] == 'sent'
    return cid, job


async def test_customer_requested_person_hold_ends_after_four_team_hours_and_returns_with_team_context(pilot, clock):
    before = clock.at
    cid, job = await request_person(pilot, clock)
    session = await session_of(cid)
    hold = hb.moment(session.handback_state['hold_until'])
    assert (session.handback_state['mode'], session.handback_state['reason']) == ('human_only', 'customer_requested_human')
    assert add_team_time(before, timedelta(hours=4)) <= hold <= add_team_time(clock.at, timedelta(hours=4))
    assert session.handback_due_at == hold and session.owner == 'human'
    async with async_session_maker() as db:  # the owner is told at the start
        callback = await db.scalar(select(Task).where(Task.session_id == session.id, Task.kind == 'callback'))
        assert (callback.owner, callback.status) == ('hitesh', 'open') and callback.due_at
    assert await sweep(pilot, hold - timedelta(minutes=1)) == 0
    assert await sweep(pilot, hold + timedelta(minutes=1)) == 1
    back = await session_of(cid)
    assert (back.owner, back.status, back.handback_due_at) == ('pilot', 'active', None)
    assert 'returning_after_team' in await events_of(session.id) and back.handback_state['resumed_at']
    async with async_session_maker() as db:
        context = json.loads((await live.prompt_for(db, back, read_only=True)).split(CONTEXT)[1])
    assert context['returning_after_team'] is True


async def test_the_hold_length_is_a_setting_and_zero_means_no_automatic_return(pilot, clock):
    pilot.cfg['human_hold_team_hours'] = 0
    cid, job = await request_person(pilot, clock)
    session = await session_of(cid)
    assert session.handback_state['hold_until'] is None and session.handback_due_at is None
    assert await sweep(pilot, clock.at + timedelta(days=2)) == 0


async def test_a_teammate_working_the_chat_restarts_the_hold_and_it_is_checked_again(pilot, clock):
    cid, job = await request_person(pilot, clock)
    session = await session_of(cid)
    hold = hb.moment(session.handback_state['hold_until'])
    active = hold - timedelta(minutes=5)
    async with async_session_maker() as db:
        conv, locked = await lock(db, session.id)
        await hb.takeover(db, conv, locked, pilot.cfg, now_at=active)  # a teammate replied
        await db.commit()
    assert await sweep(pilot, hold + timedelta(minutes=1)) == 0
    pushed = await session_of(cid)
    restarted = add_team_time(active, timedelta(hours=4))  # real human work restarts the four team hours
    assert pushed.handback_due_at == restarted and pushed.owner == 'human'
    assert await sweep(pilot, restarted - timedelta(minutes=1)) == 0
    assert await sweep(pilot, restarted + timedelta(minutes=1)) == 1
    assert (await session_of(cid)).owner == 'pilot'


@pytest.mark.parametrize('how', ['open_payment_task', 'typed_reason'])
async def test_payment_disputes_never_return_on_their_own(pilot, clock, how):
    cid, sid, mid = await prepare_chat(pilot)
    at = hb.utcnow()
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        run = await db.scalar(select(Run).where(Run.session_id == sid))
        if how == 'open_payment_task':
            from app.services.customer_pilot_tasks import record_task
            await record_task(db, session, run, kind='payment_review', title='Customer disputes payment', summary='Bank shows debit.')
            await hb.hold(db, conv, session, pilot.cfg, reason='customer_requested_human', until=at + timedelta(hours=1), now_at=at)
        else:
            await hb.hold(db, conv, session, pilot.cfg, reason='Bank says the payment was not received', until=at + timedelta(hours=1), now_at=at)
        await db.commit()
    assert await sweep(pilot, at + timedelta(hours=2)) == 0
    held = await session_of(cid)
    assert held.owner == 'human' and held.handback_due_at is None


async def test_a_staff_hold_has_no_return_but_an_owner_and_a_due_time_and_release_closes_it(pilot):
    from app.services import customer_pilot_collaboration as collaboration
    pilot.cfg['auto_handback_enabled'] = True
    cid = await pilot.conversation()
    await pilot.incoming(cid, 'Can you do a custom design?')
    await pilot.complete(await pilot.claim(), proposal(reply='Yes, we can customise it.'))
    await pilot.incoming(cid, 'Great, one more question')
    sid = (await session_of(cid)).id
    actor = await staff()
    async with async_session_maker() as db:
        await collaboration.control(db, cid, actor, 'hold', uuid4().hex, reason='Waiting for the founder to decide a discount')
    held = await session_of(cid)
    assert held.owner == 'human' and held.handback_due_at is None
    async with async_session_maker() as db:
        item = await db.scalar(select(Task).where(Task.session_id == sid, Task.title == owed.STAFF_HOLD_TITLE))
        assert item.owner and item.due_at and item.status == 'open'
    ready(pilot, live.now())
    async with async_session_maker() as db:
        await collaboration.control(db, cid, actor, 'continue', uuid4().hex)
    async with async_session_maker() as db:
        item = await db.scalar(select(Task).where(Task.session_id == sid, Task.title == owed.STAFF_HOLD_TITLE))
        assert (item.status, item.closed_by) == ('resolved', 'hold_released')


async def make_legacy(cid, **state):
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        conv = await db.get(Conversation, cid)
        legacy = Legacy(id=uuid4(), conversation_id=cid, brand_id=conv.brand_id, channel_id=conv.channel_id, flow_version='v',
            status=state.pop('status', 'handoff'), state=state)
        db.add(legacy)
        session.owner, session.status = 'legacy', 'fallback'
        await db.commit()
        return session.id


@pytest.mark.parametrize('reason', ['agent_reply', 'agent_assigned', 'agent_assign'])
async def test_a_finished_legacy_human_exchange_returns_to_temporary_control_not_a_block(pilot, reason):
    cid, sid, mid = await prepare_chat(pilot)
    await make_legacy(cid, handoff_reason=reason, owner='human')
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        legacy = await db.scalar(select(Legacy).where(Legacy.conversation_id == cid))
        await fallback.restore_on_inbound(db, pilot.cfg, conv, session, legacy)
        assert hb.mode(session) == 'temporary' and session.owner == 'human'
        assert session.handback_due_at is not None


async def test_other_legacy_ownership_is_a_timed_block_a_request_for_a_person_is_a_timed_hold(pilot):
    unknown, sid1, _ = await prepare_chat(pilot)
    await make_legacy(unknown, handoff_reason='something_else', owner='human')
    asked, sid2, _ = await prepare_chat(pilot)
    await make_legacy(asked, human_requested=True, owner='human')
    async with async_session_maker() as db:
        for cid, sid in ((unknown, sid1), (asked, sid2)):
            conv, session = await lock(db, sid)
            legacy = await db.scalar(select(Legacy).where(Legacy.conversation_id == cid))
            await fallback.restore_on_inbound(db, pilot.cfg, conv, session, legacy)
        a, b = await db.get(Session, sid1), await db.get(Session, sid2)
        assert (hb.mode(a), a.handback_state['reason']) == ('blocked', 'legacy_ownership_review') and a.handback_due_at
        assert (hb.mode(b), b.handback_state['reason']) == ('human_only', 'customer_requested_human') and b.handback_due_at


async def test_the_one_off_release_is_a_dry_run_that_prints_counts_only(pilot):
    from app.services.customer_pilot_release import release
    safe, sid1, _ = await prepare_chat(pilot)
    asked, sid2, _ = await prepare_chat(pilot)
    typed, sid3, _ = await prepare_chat(pilot)
    paid, sid4, _ = await prepare_chat(pilot)
    unsure, sid5, _ = await prepare_chat(pilot)
    async with async_session_maker() as db:
        for sid, call in [(sid1, lambda c, s: hb.block(db, c, s, pilot.cfg, reason='model_timeout')),
                (sid2, lambda c, s: hb.hold(db, c, s, pilot.cfg, reason='customer_requested_human')),
                (sid3, lambda c, s: hb.hold(db, c, s, pilot.cfg, reason='On a call with the printer')),
                (sid4, lambda c, s: hb.hold(db, c, s, pilot.cfg, reason='Payment not received, bank dispute')),
                (sid5, lambda c, s: hb.block(db, c, s, pilot.cfg, reason='provider_result_unknown'))]:
            conv, session = await lock(db, sid)
            await call(conv, session)
            session.handback_due_at = None  # the world before expiry existed
        await db.commit()
    cfg = {**pilot.cfg}
    async with async_session_maker() as db:
        dry = await release(db, cfg)
        await db.rollback()
    assert dry['blocked_safe'] == 1 and dry['human_only_requested'] == 1 and dry['released'] == 0
    assert (dry['skipped_typed_hold'], dry['skipped_payment'], dry['skipped_blocked_other']) == (1, 1, 1)
    assert dry['reply_would_go_out'] == 2
    assert all(isinstance(v, int) for v in dry.values())  # counts only
    assert (await session_of(safe)).handback_due_at is None  # nothing was changed
    async with async_session_maker() as db:
        applied = await release(db, cfg, apply=True)
        await db.commit()
    assert applied['released'] == 2
    assert (await session_of(safe)).handback_due_at is not None and (await session_of(asked)).handback_due_at is not None
    assert (await session_of(typed)).handback_due_at is None and (await session_of(paid)).handback_due_at is None


# ---------------------------------------------------------------- Spec F: recovery replays the turn once

async def parked(pilot, monkeypatch, text='How much is a metal card?'):
    configure(pilot, monkeypatch)
    pilot.cfg['auto_handback_enabled'] = True
    cid, mid, job, lid = await fail_into_fallback(pilot)
    return cid, mid


async def sweep_fallback(pilot, limit=5):
    async with async_session_maker() as db:
        count = await fallback.sweep_fallback(db, pilot.cfg, limit=limit)
        await db.commit()
        return count


async def test_recovery_replays_a_parked_turn_once_when_mira_is_ready(pilot, monkeypatch):
    cid, mid = await parked(pilot, monkeypatch)
    session = await session_of(cid)
    assert (session.owner, session.status) == ('legacy', 'fallback')
    assert await sweep_fallback(pilot) == 0  # quota not over: the health signal says usage_limit
    ready(pilot, live.now())
    assert await sweep_fallback(pilot) == 1
    session = await session_of(cid)
    assert (session.owner, session.status, session.last_error) == ('pilot', 'active', None)
    async with async_session_maker() as db:
        run = await db.scalar(select(Run).where(Run.message_id == mid))
        assert run.status == 'queued' and run.proposal == {'_handback': True}
        assert await db.scalar(select(func.count()).select_from(Run).where(Run.session_id == session.id)) == 1  # Run.message_id stays unique
    assert await sweep_fallback(pilot) == 0  # a second sweep does nothing
    job = await pilot.claim()
    assert job and job['id'] == str(run.id)
    assert (await pilot.complete(job, proposal(reply='The metal card starts at {{classic_self}}.')))['status'] == 'sent'


async def test_a_bot_faq_answer_counts_as_handled_so_nothing_is_replayed(pilot, monkeypatch):
    cid, mid = await parked(pilot, monkeypatch)
    async with async_session_maker() as db:
        legacy = await db.scalar(select(Legacy).where(Legacy.conversation_id == cid))
        provider = 'wamid.' + uuid4().hex
        db.add(Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.AI, message_type=MessageType.TEXT,
            content='Menu answer', whatsapp_message_id=provider, created_at=live.now()))
        db.add(LegacyOutbound(id=uuid4(), session_id=legacy.id, source_message_id=mid, ordinal=0, status='sent',
            message={'card_id': 'faq_answer'}, provider_message_id=provider))
        await db.commit()
    ready(pilot, live.now())
    assert await sweep_fallback(pilot) == 1
    session = await session_of(cid)
    assert (session.owner, session.status) == ('pilot', 'active')
    async with async_session_maker() as db:
        assert (await db.scalar(select(Run.status).where(Run.message_id == mid))) == 'cancelled'  # not queued again
    assert await pilot.claim() is None


async def test_recovery_is_small_oldest_first_and_stops_when_quota_returns(pilot, monkeypatch):
    configure(pilot, monkeypatch)
    pilot.cfg['auto_handback_enabled'] = True
    chats = []
    for _ in range(3):
        ready(pilot, live.now(), fresh=False)  # not stale enough to look like quota, too stale to trigger the sweep
        cid, mid, job, lid = await fail_into_fallback(pilot)
        chats.append(cid)
    async with async_session_maker() as db:  # stagger arrival so "oldest first" is observable
        for index, cid in enumerate(chats):
            await db.execute(update(Session).where(Session.conversation_id == cid).values(
                last_inbound_at=live.now() - timedelta(hours=3 - index)))
        await db.commit()
    ready(pilot, live.now())
    assert await sweep_fallback(pilot, limit=2) == 2
    owners = [(await session_of(c)).owner for c in chats]
    assert owners == ['pilot', 'pilot', 'legacy']
    # Quota trips again: nothing more is swept.
    exhausted_cfg = {**pilot.cfg['runtime_health'], 'state': 'usage_limit'}
    pilot.cfg['runtime_health'] = exhausted_cfg
    assert await sweep_fallback(pilot, limit=2) == 0
    assert (await session_of(chats[2])).owner == 'legacy'


async def test_chats_past_the_reply_window_are_not_swept(pilot, monkeypatch):
    cid, mid = await parked(pilot, monkeypatch)
    async with async_session_maker() as db:
        await db.execute(update(Session).where(Session.conversation_id == cid).values(last_inbound_at=live.now() - timedelta(hours=25)))
        await db.commit()
    ready(pilot, live.now())
    assert await sweep_fallback(pilot) == 0
    assert (await session_of(cid)).owner == 'legacy'


async def test_a_parked_chat_a_person_owns_goes_to_spec_c_not_to_mira(pilot, monkeypatch):
    cid, mid = await parked(pilot, monkeypatch)
    async with async_session_maker() as db:
        legacy = await db.scalar(select(Legacy).where(Legacy.conversation_id == cid))
        legacy.status, legacy.state = 'handoff', {**legacy.state, 'handoff_reason': 'agent_reply', 'owner': 'human'}
        await db.commit()
    ready(pilot, live.now())
    assert await sweep_fallback(pilot) == 1
    session = await session_of(cid)
    assert session.owner == 'human' and hb.mode(session) == 'temporary'
    assert await pilot.claim() is None


