"""Real database timer/ownership checks. Only disposable *_customer_pilot_test DBs."""
import asyncio
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from app.core.database import async_session_maker
from app.models import Conversation, Message, MessageType, SenderType
from app.models.conversation import ConversationStatus
from app.models.customer_pilot import (PilotSession as Session, PilotRun as Run,
    PilotOutbound as Outbound, PilotControlEvent as Event, PilotTask as Task)
from app.services import customer_pilot as live, customer_pilot_handback as hb
from test_customer_pilot_postgres import pilot, _ISOLATED

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')]


async def prepare_chat(pilot):
    pilot.cfg['auto_handback_enabled'] = False
    cid = await pilot.conversation()
    _, mid = await pilot.incoming(cid, 'What is the price?')
    pilot.cfg['auto_handback_enabled'] = True
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        return cid, session.id, mid


async def lock(db, sid):
    return await live.lock_session(db, sid)


async def inbound(db, conv, session, cfg, at, text='Can you send payment?', *, delayed=False):
    message = Message(id=uuid4(), conversation_id=conv.id, sender_type=SenderType.CUSTOMER,
        message_type=MessageType.TEXT, content=text, created_at=at,
        whatsapp_message_id='in.' + uuid4().hex)
    db.add(message)
    await db.flush()
    session.last_inbound_at = max(at, session.last_inbound_at) if session.last_inbound_at else at
    conv.last_customer_message_at = at
    await hb.observe_inbound(db, conv, session, cfg, message, received=at,
        delayed=delayed, now_at=at)
    return message


async def test_disabled_takeover_does_not_change_state(pilot):
    cid, sid, mid = await prepare_chat(pilot)
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        assert not await hb.takeover(db, conv, session, {}, now_at=hb.utcnow())
        # Only the conversation's recorded brain (customer_pilot_brain.assign_brain) may be there.
        assert session.owner == 'pilot' and set(session.handback_state or {}) <= {'brain'}


async def test_pending_original_turn_rescued_once_without_another_inbound(pilot):
    cid, sid, mid = await prepare_chat(pilot)
    at = hb.utcnow()
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        await hb.takeover(db, conv, session, pilot.cfg, now_at=at)
        assert session.handback_due_at == at + timedelta(seconds=120)
        await db.commit()
    async with async_session_maker() as db:
        assert await hb.sweep(db, pilot.cfg, now_at=at + timedelta(seconds=121)) == 1
        await db.commit()
    async with async_session_maker() as db:
        assert await hb.sweep(db, pilot.cfg, now_at=at + timedelta(minutes=20)) == 0
        session = await db.get(Session, sid)
        runs = list(await db.scalars(select(Run).where(Run.session_id == sid)))
        assert session.owner == 'pilot' and session.handback_due_at is None
        assert len(runs) == 1 and runs[0].message_id == mid and runs[0].status == 'queued'
        assert runs[0].proposal == {'_handback': True}
        assert session.handback_state['skip_onboarding']
        assert await db.scalar(select(func.count()).select_from(Message).where(Message.conversation_id == cid)) == 1
        assert await db.scalar(select(func.count()).select_from(Event).where(Event.session_id == sid)) == 2
    assert pilot.sent == []


async def test_bursts_do_not_extend_rescue_and_fresh_return_after_fifteen_minutes(pilot):
    cid, sid, mid = await prepare_chat(pilot)
    at = hb.utcnow()
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        await hb.takeover(db, conv, session, pilot.cfg, now_at=at)
        first_due = session.handback_due_at
        latest = await inbound(db, conv, session, pilot.cfg, at + timedelta(seconds=100))
        assert session.handback_due_at == first_due
        assert session.handback_state['pending_message_id'] == str(latest.id)
        await hb.observe_inbound(db, conv, session, pilot.cfg, latest,
            received=latest.created_at, now_at=at + timedelta(seconds=110))
        assert session.handback_due_at == first_due
        await inbound(db, conv, session, pilot.cfg, at + timedelta(minutes=16))
        assert session.owner == 'pilot'
        assert session.handback_state['skip_onboarding']


async def test_successful_manual_send_then_idle_return_has_no_new_greeting(pilot):
    cid, sid, mid = await prepare_chat(pilot)
    at = hb.utcnow()
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        await hb.manual_start(db, conv, session, pilot.cfg, 'test-key', now_at=at)
        await hb.manual_finish(db, conv, session, pilot.cfg, 'test-key', 'sent', now_at=at)
        assert session.handback_due_at == at + timedelta(minutes=15)
        assert not session.handback_state.get('pending_message_id')
        await db.commit()
    async with async_session_maker() as db:
        assert await hb.sweep(db, pilot.cfg, now_at=at + timedelta(minutes=16)) == 1
        await db.commit()
        session = await db.get(Session, sid)
        assert session.owner == 'pilot'
        assert not await db.scalar(select(Run.id).where(Run.session_id == sid, Run.status == 'queued'))
    assert not pilot.sent


async def test_activity_is_actual_work_but_expired_signal_does_not_live_forever(pilot):
    cid, sid, mid = await prepare_chat(pilot)
    at = hb.utcnow()
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        await hb.takeover(db, conv, session, pilot.cfg, now_at=at)
        await hb.activity(db, conv, session, pilot.cfg, now_at=at + timedelta(seconds=100))
        assert session.handback_due_at == at + timedelta(seconds=220)
        assert hb.view(session, pilot.cfg)['activity_until'] == (at + timedelta(seconds=130)).isoformat()
        await db.commit()
    async with async_session_maker() as db:
        assert await hb.sweep(db, pilot.cfg, now_at=at + timedelta(seconds=121)) == 0
        assert await hb.sweep(db, pilot.cfg, now_at=at + timedelta(seconds=221)) == 1


@pytest.mark.parametrize('outcome', ['unknown', 'interrupted'])
async def test_manual_provider_uncertainty_never_expires_to_mira(pilot, outcome):
    cid, sid, mid = await prepare_chat(pilot)
    at = hb.utcnow()
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        await hb.manual_start(db, conv, session, pilot.cfg, 'send', now_at=at)
        if outcome == 'unknown':
            await hb.manual_finish(db, conv, session, pilot.cfg, 'send', 'unknown', now_at=at)
        await db.commit()
    async with async_session_maker() as db:
        assert await hb.sweep(db, pilot.cfg, now_at=at + timedelta(minutes=6)) == 0
        await db.commit()
        conv, session = await lock(db, sid)
        assert hb.mode(session) == 'blocked' and session.owner == 'human'
        await inbound(db, conv, session, pilot.cfg, at + timedelta(minutes=20))
        assert session.owner == 'human' and session.handback_due_at is None
        assert not await hb.resume(db, conv, session, pilot.cfg, now_at=at + timedelta(minutes=21))


async def test_manual_send_does_not_consume_customer_message_during_provider_http(pilot):
    cid, sid, mid = await prepare_chat(pilot)
    at = hb.utcnow()
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        assert await hb.manual_start(db, conv, session, pilot.cfg, 'send', now_at=at)
        assert not await hb.manual_start(db, conv, session, pilot.cfg, 'send', now_at=at)
        new = await inbound(db, conv, session, pilot.cfg, at + timedelta(seconds=20))
        assert await hb.manual_finish(db, conv, session, pilot.cfg, 'send', 'sent', now_at=at + timedelta(seconds=40))
        assert session.handback_state['pending_message_id'] == str(new.id)
        assert session.handback_state['waiting_since'] == (at + timedelta(seconds=20)).isoformat()
        assert session.handback_due_at == at + timedelta(seconds=160)


async def test_failed_manual_send_keeps_unanswered_turn(pilot):
    cid, sid, mid = await prepare_chat(pilot)
    at = hb.utcnow()
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        await hb.manual_start(db, conv, session, pilot.cfg, 'send', now_at=at)
        await hb.manual_finish(db, conv, session, pilot.cfg, 'send', 'failed', now_at=at + timedelta(seconds=10))
        assert session.handback_state['pending_message_id'] == str(mid)
        assert session.handback_due_at == at + timedelta(seconds=120)


@pytest.mark.parametrize('kind', ['human_only', 'blocked', 'stopped'])
async def test_holds_and_blocks_survive_inbound_activity_and_manual_send(pilot, kind):
    cid, sid, mid = await prepare_chat(pilot)
    at = hb.utcnow()
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        if kind == 'human_only':
            await hb.hold(db, conv, session, pilot.cfg, reason='Customer requested a person', now_at=at)
        else:
            if kind == 'stopped': session.status = 'stopped'
            await hb.block(db, conv, session, pilot.cfg, reason='customer_stop' if kind == 'stopped' else 'provider_outcome_review', now_at=at)
        await inbound(db, conv, session, pilot.cfg, at + timedelta(minutes=20))
        assert not await hb.activity(db, conv, session, pilot.cfg, now_at=at)
        if kind != 'stopped':
            await hb.manual_start(db, conv, session, pilot.cfg, 'send', now_at=at)
            await hb.manual_finish(db, conv, session, pilot.cfg, 'send', 'sent', now_at=at)
        assert hb.mode(session) == ('human_only' if kind == 'human_only' else 'blocked')
        assert session.handback_due_at is None
        assert session.owner == 'human'


async def test_outbound_uncertainty_blocks_handback(pilot):
    cid, sid, mid = await prepare_chat(pilot)
    at = hb.utcnow()
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        run = await db.scalar(select(Run).where(Run.message_id == mid))
        db.add(Outbound(id=uuid4(), run_id=run.id, ordinal=0, payload={'type': 'text'}, status='unknown'))
        await hb.takeover(db, conv, session, pilot.cfg, now_at=at)
        await db.commit()
    async with async_session_maker() as db:
        assert await hb.sweep(db, pilot.cfg, now_at=at + timedelta(seconds=121)) == 0
        await db.commit()
        assert hb.mode(await db.get(Session, sid)) == 'blocked'


async def test_completed_business_effect_is_not_replayed(pilot):
    cid, sid, mid = await prepare_chat(pilot)
    at = hb.utcnow()
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        run = await db.scalar(select(Run).where(Run.message_id == mid))
        run.quote = {'total': 3499}
        run.proposal = {'reply': 'Confirmed', '_payment_id': 'recorded-effect'}
        await hb.takeover(db, conv, session, pilot.cfg, now_at=at)
        await db.commit()
    async with async_session_maker() as db:
        assert await hb.sweep(db, pilot.cfg, now_at=at + timedelta(seconds=121)) == 0
        await db.commit()
        session = await db.get(Session, sid)
        assert hb.mode(session) == 'blocked'
        assert session.handback_state['reason'] == 'pending_effect_review'


async def test_concurrent_sweeps_queue_one_run(pilot):
    cid, sid, mid = await prepare_chat(pilot)
    at = hb.utcnow()
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        await hb.takeover(db, conv, session, pilot.cfg, now_at=at)
        await db.commit()
    async def sweep():
        async with async_session_maker() as db:
            result = await hb.sweep(db, pilot.cfg, now_at=at + timedelta(seconds=121))
            await asyncio.sleep(0.03)
            await db.commit()
            return result
    assert sum(await asyncio.gather(sweep(), sweep())) == 1
    async with async_session_maker() as db:
        assert await db.scalar(select(func.count()).select_from(Run).where(Run.message_id == mid)) == 1


async def test_delayed_webhook_does_not_migrate_or_resume(pilot):
    cid, sid, mid = await prepare_chat(pilot)
    at = hb.utcnow()
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        await hb.takeover(db, conv, session, pilot.cfg, now_at=at)
        before = dict(session.handback_state)
        await inbound(db, conv, session, pilot.cfg, at + timedelta(days=2), delayed=True)
        assert session.handback_state == before and session.owner == 'human'


async def test_runtime_pause_retries_timer_without_handing_to_absent_model(pilot):
    cid, sid, mid = await prepare_chat(pilot)
    at = hb.utcnow()
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        await hb.takeover(db, conv, session, pilot.cfg, now_at=at)
        await db.commit()
    pilot.cfg['runtime_health'] = {'state': 'authentication', 'cooldown_until': int((at + timedelta(hours=1)).timestamp())}
    async with async_session_maker() as db:
        assert await hb.sweep(db, pilot.cfg, now_at=at + timedelta(minutes=3)) == 0
        await db.commit()
        assert (await db.get(Session, sid)).handback_due_at == at + timedelta(minutes=4)
    pilot.cfg['runtime_health'] = {}
    async with async_session_maker() as db:
        assert await hb.sweep(db, pilot.cfg, now_at=at + timedelta(minutes=4, seconds=1)) == 1


async def test_unproven_legacy_manual_pause_remains_reviewable(pilot):
    cid, sid, mid = await prepare_chat(pilot)
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        session.owner, session.status, session.handback_state = 'human', 'paused', None
        await inbound(db, conv, session, pilot.cfg, hb.utcnow())
        assert hb.mode(session) == 'blocked'
        assert session.handback_state['reason'] == 'legacy_ownership_review'


async def test_expired_customer_window_returns_ownership_without_outbound(pilot):
    cid, sid, mid = await prepare_chat(pilot)
    at = hb.utcnow()
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        await hb.takeover(db, conv, session, pilot.cfg, now_at=at)
        await db.commit()
    async with async_session_maker() as db:
        assert await hb.sweep(db, pilot.cfg, now_at=at + timedelta(days=2)) == 1
        await db.commit()
        assert not await db.scalar(select(Run.id).where(Run.session_id == sid, Run.status == 'queued'))
    assert not pilot.sent


async def test_silent_completion_does_not_become_an_unanswered_turn(pilot):
    cid, sid, mid = await prepare_chat(pilot)
    at = hb.utcnow()
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        run = await db.scalar(select(Run).where(Run.message_id == mid))
        run.status, run.proposal = 'no_reply', {'turn_completion': {'reason': 'acknowledgement'}}
        await hb.takeover(db, conv, session, pilot.cfg, now_at=at)
        assert not session.handback_state.get('pending_message_id')
        assert session.handback_due_at == at + timedelta(minutes=15)
        await db.commit()
    async with async_session_maker() as db:
        assert await hb.sweep(db, pilot.cfg, now_at=at + timedelta(minutes=16)) == 1
        await db.commit()
        assert (await db.scalar(select(Run).where(Run.message_id == mid))).status == 'no_reply'


async def test_onboarding_video_is_not_a_reply_to_customer_question(pilot):
    cid, sid, mid = await prepare_chat(pilot)
    at = hb.utcnow()
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        run = await db.scalar(select(Run).where(Run.message_id == mid))
        # A separate actual welcome-video source, like existing onboarding.
        welcome = Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.AI,
            message_type=MessageType.IMAGE, content='Watch our order guide',
            whatsapp_message_id='guide.' + uuid4().hex, created_at=at)
        db.add(welcome)
        await db.flush()
        run.status, run.proposal = 'sent', {'_source': 'onboarding_guide'}
        db.add(Outbound(id=uuid4(), run_id=run.id, ordinal=0, payload={'_resource': 'order_guide'},
            status='sent', provider_id=welcome.whatsapp_message_id))
        await db.flush()
        assert not await hb._handled(db, session, await db.get(Message, mid))


async def test_timed_hold_observes_newest_customer_message_without_extending_hold(pilot):
    cid, sid, mid = await prepare_chat(pilot)
    at = hb.utcnow()
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        await hb.hold(db, conv, session, pilot.cfg, reason='On a call',
            until=at + timedelta(minutes=10), now_at=at)
        message = await inbound(db, conv, session, pilot.cfg, at + timedelta(minutes=9))
        assert session.handback_due_at == at + timedelta(minutes=10)
        assert session.handback_state['pending_message_id'] == str(message.id)
        await db.commit()
    async with async_session_maker() as db:
        assert await hb.sweep(db, pilot.cfg, now_at=at + timedelta(minutes=11)) == 1
        await db.commit()
        assert (await db.scalar(select(Run).where(Run.message_id == message.id))).status == 'queued'


async def test_completed_manual_reservation_cannot_be_replayed(pilot):
    cid, sid, mid = await prepare_chat(pilot)
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        assert await hb.manual_start(db, conv, session, pilot.cfg, 'once')
        assert await hb.manual_finish(db, conv, session, pilot.cfg, 'once', 'sent')
        assert not await hb.manual_start(db, conv, session, pilot.cfg, 'once')


async def test_fresh_customer_reopens_resolved_hold_but_not_explicit_human_hold(pilot):
    cid, sid, mid = await prepare_chat(pilot)
    at = hb.utcnow()
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        await hb.hold(db, conv, session, pilot.cfg, reason='agent_resolved', now_at=at)
        conv.status = ConversationStatus.WAITING  # webhook has reopened
        await inbound(db, conv, session, pilot.cfg, at + timedelta(days=1))
        assert session.owner == 'pilot' and session.handback_state['reason'] == 'customer_reopened'
        await hb.hold(db, conv, session, pilot.cfg, reason='customer_requested_human', now_at=at)
        await hb.hold(db, conv, session, pilot.cfg, reason='agent_resolved', now_at=at)
        await inbound(db, conv, session, pilot.cfg, at + timedelta(days=2))
        assert session.owner == 'human' and session.handback_state['reason'] == 'customer_requested_human'


async def test_newer_completed_mira_turn_clears_older_handback_obligation(pilot):
    cid, sid, mid = await prepare_chat(pilot)
    at = hb.utcnow()
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        await hb.takeover(db, conv, session, pilot.cfg, now_at=at)
        assert await hb.resume(db, conv, session, pilot.cfg, recover_pending=True, now_at=at)
        assert session.handback_state.get('pending_message_id') == str(mid)
        latest = await inbound(db, conv, session, pilot.cfg, at + timedelta(seconds=10))
        await hb.on_answer(db, conv, session, pilot.cfg, source_message_id=latest.id)
        assert session.handback_state.get('pending_message_id') is None
        assert session.handback_state['answered_message_id'] == str(latest.id)


async def test_live_dispatch_defers_handback_without_creating_permanent_pause(pilot):
    cid, sid, mid = await prepare_chat(pilot)
    at = hb.utcnow()
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        run = await db.scalar(select(Run).where(Run.message_id == mid))
        run.status, run.leased_until, run.proposal = 'sending', at + timedelta(minutes=4), {'reply': 'A useful answer'}
        out = Outbound(id=uuid4(), run_id=run.id, ordinal=0, payload={'type': 'text'}, status='attempting')
        db.add(out)
        await db.flush()
        await hb.takeover(db, conv, session, pilot.cfg, now_at=at)
        await db.commit()
    async with async_session_maker() as db:
        assert await hb.sweep(db, pilot.cfg, now_at=at + timedelta(seconds=121)) == 0
        await db.commit()
        session = await db.get(Session, sid)
        assert hb.mode(session) == 'temporary'
        assert session.handback_due_at == at + timedelta(seconds=151)
        run = await db.scalar(select(Run).where(Run.message_id == mid))
        out = await db.scalar(select(Outbound).where(Outbound.run_id == run.id))
        out.status, out.provider_id, run.status = 'sent', 'accepted.' + uuid4().hex, 'sent'
        db.add(Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.AI,
            content='A useful answer', message_type=MessageType.TEXT,
            whatsapp_message_id=out.provider_id, created_at=at + timedelta(seconds=130)))
        await db.commit()
    async with async_session_maker() as db:
        assert await hb.sweep(db, pilot.cfg, now_at=at + timedelta(seconds=152)) == 1
        await db.commit()
        assert (await db.get(Session, sid)).owner == 'pilot'
        assert not await db.scalar(select(Run.id).where(Run.session_id == sid, Run.status == 'queued'))


async def test_old_unknown_outbound_does_not_stop_a_human_reply_or_free_mira(pilot):
    cid, sid, mid = await prepare_chat(pilot)
    at = hb.utcnow()
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        run = await db.scalar(select(Run).where(Run.message_id == mid))
        db.add(Outbound(id=uuid4(), run_id=run.id, ordinal=0, payload={'type': 'text'}, status='unknown'))
        await hb.block(db, conv, session, pilot.cfg, reason='outbound_unknown', now_at=at)
        await db.flush()
        assert await hb.manual_start(db, conv, session, pilot.cfg, 'human', now_at=at)
        assert hb.mode(session) == 'blocked' and session.owner == 'human'
        assert not await hb.resume(db, conv, session, pilot.cfg, now_at=at)
        assert not await db.scalar(select(Run.id).where(Run.session_id == sid, Run.status == 'queued'))


async def test_unknown_manual_reservation_does_not_stop_the_next_human_reply(pilot):
    cid, sid, mid = await prepare_chat(pilot)
    at = hb.utcnow()
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        assert await hb.manual_start(db, conv, session, pilot.cfg, 'first', now_at=at)
        assert await hb.manual_finish(db, conv, session, pilot.cfg, 'first', 'unknown', now_at=at)
        assert await hb.manual_start(db, conv, session, pilot.cfg, 'second', now_at=at + timedelta(minutes=1))
        assert hb.mode(session) == 'blocked'


async def test_live_provider_attempt_still_refuses_a_second_send(pilot):
    cid, sid, mid = await prepare_chat(pilot)
    at = hb.utcnow()
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        run = await db.scalar(select(Run).where(Run.message_id == mid))
        run.status, run.leased_until = 'sending', at + timedelta(minutes=4)
        db.add(Outbound(id=uuid4(), run_id=run.id, ordinal=0, payload={'type': 'text'}, status='attempting'))
        await db.flush()
        with pytest.raises(HTTPException) as refused:
            await hb.manual_start(db, conv, session, pilot.cfg, 'human', now_at=at)
        assert refused.value.status_code == 409


async def test_sending_reservation_refuses_until_it_expires(pilot):
    cid, sid, mid = await prepare_chat(pilot)
    at = hb.utcnow()
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        await hb.block(db, conv, session, pilot.cfg, reason='runtime_unavailable', now_at=at)
        assert await hb.manual_start(db, conv, session, pilot.cfg, 'first', now_at=at)
        with pytest.raises(HTTPException) as refused:
            await hb.manual_start(db, conv, session, pilot.cfg, 'second', now_at=at + timedelta(seconds=1))
        assert refused.value.status_code == 409
        expires = hb.moment(session.handback_state['manual_send']['expires_at'])
        assert await hb.manual_start(db, conv, session, pilot.cfg, 'second', now_at=expires + timedelta(seconds=1))
        assert hb.mode(session) == 'blocked'
