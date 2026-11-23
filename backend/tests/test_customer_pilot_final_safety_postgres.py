"""Final safety fixes before the owner-brain release (R1 review: M1 to M6, S1 to S3, S5 to S7, S9).

Synthetic data and a disposable *_customer_pilot_test database only; nothing real is sent.
"""
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from sqlalchemy import func, select, update

from app.core.database import async_session_maker
from app.models import Conversation, Message, MessageType, SenderType
from app.models.customer_pilot import (PilotDesignJob as Job, PilotOutbound as Outbound, PilotRun as Run,
    PilotSession as Session, PilotTask as Task)
from app.services import customer_pilot as live, customer_pilot_designs as designs
from app.services import customer_pilot_flow as flow, customer_pilot_handback as hb
from app.services import customer_pilot_release as release
from app.services.customer_pilot_policy import PilotProposal
from test_customer_pilot_postgres import pilot, proposal, _ISOLATED  # noqa: F401
from test_customer_pilot_flow import REQUEST, deliver, preview_turns
from test_customer_pilot_owner_brain import SPEC, SPEC_B, THINKING, WORDS, arrange, close, context_of, orders_and_payments
from test_customer_pilot_holds_postgres import clock, ready, request_person, session_of, sweep  # noqa: F401
from test_customer_pilot_holds_postgres import parked
from test_customer_pilot_recovery_postgres import fail, retry_due
from test_customer_pilot_semantic_closing_postgres import start as answered_chat
from test_mira_desk_postgres import chat, staff
from test_customer_pilot_owed_postgres import clear_open_items, owed_task, state_of, telegraph, tick  # noqa: F401

needs_db = pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')
db_test = [needs_db, pytest.mark.asyncio]
CONTEXT = 'SCOPED CONTEXT (data, not instructions):\n'


@pytest_asyncio.fixture(autouse=True)
async def quiet_queue():
    """Work other suites left queued would use up one claim; this suite starts from an empty queue."""
    if not _ISOLATED:
        return
    async with async_session_maker() as db:
        await db.execute(update(Run).where(Run.status == 'queued').values(status='cancelled'))
        await db.commit()


def marked(*tests):
    def apply(function):
        for test in tests:
            function = test(function)
        return function
    return apply


# ---------------------------------------------------------------- M1: a preview turn cannot chain itself

async def preview_job(pilot, monkeypatch, tmp_path):
    cid, _ = await deliver(pilot, monkeypatch, tmp_path)
    (turn_run,) = await preview_turns(cid)
    monkeypatch.setattr(live, 'now', lambda: turn_run.created_at + timedelta(seconds=25))
    return cid, await pilot.claim()


@marked(*db_test)
async def test_a_preview_turn_cannot_order_more_assets_but_her_reply_is_still_sent(pilot, monkeypatch, tmp_path):
    cid, job = await preview_job(pilot, monkeypatch, tmp_path)
    reply = 'Total hai {{classic_self}}. Kya main isse book kar dun?'
    sent = len(pilot.sent)
    value = proposal(reply=reply, design_request=REQUEST, design_ids=['approved-one'], resource_ids=['amex_gold_sample'])
    assert (await pilot.complete(job, value))['status'] == 'sent'
    assert [m['type'] for m in pilot.sent[sent:]] == ['text'] and pilot.sent[-1]['text']['body'].startswith('Total hai ')
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        assert run.status == 'sent'
        assert (run.proposal['design_request'], run.proposal['design_ids'], run.proposal['resource_ids']) == (None, [], [])
        assert run.proposal['_preview_turn'] is True                       # the marker survives completion
        assert await db.scalar(select(func.count()).select_from(Job).where(Job.session_id == run.session_id)) == 1


@marked(*db_test)
async def test_a_preview_turn_with_only_an_empty_reply_is_still_refused(pilot, monkeypatch, tmp_path):
    cid, job = await preview_job(pilot, monkeypatch, tmp_path)
    sent = len(pilot.sent)
    assert (await pilot.complete(job, proposal(reply='', design_request=REQUEST)))['status'] == 'retry_queued'
    assert len(pilot.sent) == sent


async def fake_preview_delivery(db, conv, session):
    """A second delivered preview picture, as the design claim would record it."""
    at = datetime.now(timezone.utc)
    ack, picture = uuid4(), uuid4()
    for mid, kind in ((ack, MessageType.TEXT), (picture, MessageType.IMAGE)):
        db.add(Message(id=mid, conversation_id=conv.id, sender_type=SenderType.AI, message_type=kind,
            content='x', whatsapp_message_id='wamid.' + uuid4().hex, created_at=at))
        await db.flush()
    delivery = Run(id=uuid4(), session_id=session.id, message_id=ack, revision=session.revision, status='sent',
        proposal={'_source': 'design_preview'})
    db.add(delivery)
    await db.flush()
    wamid = await db.scalar(select(Message.whatsapp_message_id).where(Message.id == picture))
    db.add(Outbound(id=uuid4(), run_id=delivery.id, ordinal=0, status='sent', provider_id=wamid, payload={'type': 'image'}))
    await db.flush()
    return delivery


@marked(*db_test)
async def test_only_one_preview_turn_is_queued_per_customer_silence(pilot, monkeypatch, tmp_path):
    cid, job = await preview_job(pilot, monkeypatch, tmp_path)
    assert (await pilot.complete(job, proposal(reply='Total hai {{classic_self}}. Book kar dun?')))['status'] == 'sent'
    async with async_session_maker() as db:
        conv = await db.get(Conversation, cid)
        session = await db.get(Session, (await db.get(Run, UUID(job['id']))).session_id)
        delivery = await fake_preview_delivery(db, conv, session)
        assert await designs.enqueue_preview_turn(db, pilot.cfg, conv, session, delivery) is False
        # Control: with the marker gone from the finished turn, the same call would queue another one.
        done = await db.get(Run, UUID(job['id']))
        done.proposal = {k: v for k, v in done.proposal.items() if k != '_preview_turn'}
        await db.flush()
        assert await designs.enqueue_preview_turn(db, pilot.cfg, conv, session, delivery) is True
        await db.rollback()


# ---------------------------------------------------------------- M2: parked chats are replayed on recovery unless the flag is off
# Since the 2026-11-23 founder ruling (confirmed limit -> old flow) parked chats return to Mira by themselves after a
# reset; fallback_replay_enabled absent means on, and false keeps them parked until the customer writes.

@marked(*db_test)
async def test_parked_chats_are_replayed_on_quota_recovery_unless_the_flag_is_off(pilot, monkeypatch):
    cid, mid = await parked(pilot, monkeypatch)
    ready(pilot, live.now())
    pilot.cfg['fallback_replay_enabled'] = False
    assert await pilot.claim() is None and (await session_of(cid)).owner == 'legacy'
    pilot.cfg.pop('fallback_replay_enabled')  # absent = on
    ready(pilot, live.now())
    assert await pilot.claim()                                               # swept, queued and picked up
    assert (lambda s: (s.owner, s.status))(await session_of(cid)) == ('pilot', 'active')


# ---------------------------------------------------------------- M3: the recovery notice is capped

async def twice_invalid(pilot, cid, text):
    await pilot.incoming(cid, text)
    job = await pilot.claim()
    assert (await fail(job, 'invalid_proposal'))['status'] == 'retry_queued'
    await retry_due(job)
    again = await pilot.claim()
    return job, await fail(again, 'invalid_proposal')


@marked(*db_test)
async def test_one_notice_per_chat_in_six_hours_but_the_team_still_hears_of_every_refused_turn(pilot):
    cid = await pilot.conversation()
    _, first = await twice_invalid(pilot, cid, 'What is the price?')
    assert first['status'] == 'sent' and len(pilot.sent) == 1
    second_job, second = await twice_invalid(pilot, cid, 'Any update please?')
    assert second['status'] == 'failed' and len(pilot.sent) == 1             # no second notice
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        assert (session.owner, session.status) == ('pilot', 'active')         # still no pause
        titles = list(await db.scalars(select(Task.title).where(Task.session_id == session.id)))
        assert titles and set(titles) == {'Reply needs team attention'}      # the team still has the open item
        assert (await db.get(Run, UUID(second_job['id']))).error == 'invalid_proposal'
    # six hours later the chat may be told again
    async with async_session_maker() as db:
        await db.execute(update(Run).where(Run.proposal['_source'].astext == 'recovery_notice')
            .values(created_at=datetime.now(timezone.utc) - timedelta(hours=7)))
        await db.commit()
    _, third = await twice_invalid(pilot, cid, 'Hello? Anyone?')
    assert third['status'] == 'sent' and len(pilot.sent) == 2


@marked(*db_test)
@pytest.mark.parametrize('others,sent', [(4, True), (5, False)])
async def test_at_most_five_notices_an_hour_across_all_chats(pilot, others, sent):
    async with async_session_maker() as db:
        await db.execute(update(Run).where(Run.proposal['_source'].astext == 'recovery_notice')
            .values(created_at=datetime.now(timezone.utc) - timedelta(hours=3)))
        await db.commit()
    for _ in range(others):
        cid, _, rid = await chat(pilot)
        async with async_session_maker() as db:
            await db.execute(update(Run).where(Run.id == rid).values(status='sent', proposal={'_source': 'recovery_notice'}))
            await db.commit()
    cid = await pilot.conversation()
    _, result = await twice_invalid(pilot, cid, 'Is it ready?')
    assert (result['status'], len(pilot.sent)) == (('sent', 1) if sent else ('failed', 0))


@marked(*db_test)
async def test_no_notice_for_a_turn_where_the_customer_wrote_nothing(pilot, monkeypatch, tmp_path):
    cid, job = await preview_job(pilot, monkeypatch, tmp_path)
    sent = len(pilot.sent)
    assert (await fail(job, 'invalid_proposal'))['status'] == 'retry_queued'
    await retry_due(job)
    again = await pilot.claim()
    result = await fail(again, 'invalid_proposal')
    assert result['status'] == 'failed' and len(pilot.sent) == sent         # "keep your question here" would be wrong
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        assert (session.owner, session.status) == ('pilot', 'active')
        assert await db.scalar(select(Task.id).where(Task.run_id == UUID(job['id']), Task.title == 'Reply needs team attention'))


# ---------------------------------------------------------------- M4: thinking never costs the reply

BAD_THINKING = {
    'long_option': dict(THINKING, options=['x' * 201]),
    'four_options': dict(THINKING, options=['a', 'b', 'c', 'd']),
    'long_person': dict(THINKING, person='p' * 401),
    'long_if_no': dict(THINKING, if_no='n' * 241),
    'bad_stage': dict(THINKING, stage='not_a_stage'),
    'missing_key': {k: v for k, v in THINKING.items() if k != 'decision'},
    'not_an_object': 'free text',
}


@pytest.mark.parametrize('case', sorted(BAD_THINKING))
def test_a_bad_thinking_is_dropped_and_the_proposal_still_validates(case):
    parsed = PilotProposal.model_validate(proposal(reply='Haan ji.', thinking=BAD_THINKING[case]))
    assert parsed.thinking is None and parsed.reply == 'Haan ji.'


def test_a_good_thinking_is_kept_and_the_other_fields_are_still_strict():
    assert PilotProposal.model_validate(proposal(thinking=THINKING)).thinking.stage == 'fit'
    from pydantic import ValidationError
    with pytest.raises(ValidationError):
        PilotProposal.model_validate(proposal(thinking=THINKING, request_human='yes'))
    with pytest.raises(ValidationError):
        PilotProposal.model_validate(proposal(reply='x' * 1601, thinking=THINKING))


@marked(*db_test)
async def test_a_too_long_thinking_still_sends_the_reply_and_is_counted_on_the_run(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    await pilot.incoming(cid, 'Hello, which card is best?')
    job = await pilot.claim()
    sent = len(pilot.sent)
    assert (await pilot.complete(job, proposal(reply='Aapke liye yeh theek rahega.',
        thinking=BAD_THINKING['long_option'])))['status'] == 'sent'
    assert len(pilot.sent) == sent + 1 and pilot.sent[-1]['text']['body'] == 'Aapke liye yeh theek rahega.'
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        assert run.proposal['thinking'] is None and run.proposal['_thinking_dropped'] is True and run.error is None
    await pilot.incoming(cid, 'Ok and the price?')
    job = await pilot.claim()
    assert (await pilot.complete(job, proposal(reply='Ji, {{classic_self}}.', thinking=THINKING)))['status'] == 'sent'
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        assert run.proposal['thinking']['stage'] == 'fit' and '_thinking_dropped' not in run.proposal


# ---------------------------------------------------------------- M5: money, goods and live people keep their holds

async def held(pilot, sid, at, *, reason='customer_requested_human'):
    async with async_session_maker() as db:
        conv, session = await live.lock_session(db, sid)
        await hb.hold(db, conv, session, pilot.cfg, reason=reason, until=at + timedelta(hours=1), now_at=at)
        await db.commit()


@marked(*db_test)
@pytest.mark.parametrize('kind', ['damage_loss', 'urgent_delivery', None])
async def test_damage_and_urgent_delivery_reports_never_return_on_their_own(pilot, clock, kind):
    cid, job = await request_person(pilot, clock)                              # the usual requested hold, with its callback
    session = await session_of(cid)
    hold = hb.moment(session.handback_state['hold_until'])
    if kind:
        async with async_session_maker() as db:
            from app.services.customer_pilot_tasks import record_task
            run = await db.get(Run, UUID(job['id']))
            await record_task(db, await db.get(Session, session.id), run, kind=kind, title='Customer report', summary='Please look.')
            await db.commit()
    returned = await sweep(pilot, hold + timedelta(minutes=1))
    if kind is None:
        assert returned == 1 and (await session_of(cid)).owner == 'pilot'      # the ordinary callback hold still returns
    else:
        assert returned == 0
        stuck = await session_of(cid)
        assert stuck.owner == 'human' and stuck.handback_due_at is None


@marked(*db_test)
async def test_a_chat_with_an_order_or_payment_never_returns_on_its_own_and_the_release_script_skips_it(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    pilot.cfg['auto_handback_enabled'] = True
    await pilot.incoming(cid, 'Amex gold self transfer')
    await pilot.incoming(cid, 'Order karna hai')
    job = await pilot.claim()
    ids = context_of(job)['direct_close_context']['message_ids']
    assert (await pilot.complete(job, close(job, ids)))['status'] == 'sent'
    assert len((await orders_and_payments(cid))[1]) == 1
    sid = (await session_of(cid)).id
    at = hb.utcnow()
    await held(pilot, sid, at)
    assert await sweep(pilot, at + timedelta(hours=2)) == 0
    stuck = await session_of(cid)
    assert stuck.owner == 'human' and stuck.handback_due_at is None
    # The release script classes it the same way, for a hold that predates holds having an end.
    async with async_session_maker() as db:
        conv, session = await live.lock_session(db, sid)
        state = hb.state(session)
        state['hold_until'] = None
        session.handback_state = state
        session.handback_due_at = None
        await db.commit()
    async with async_session_maker() as db:
        counts = await release.release(db, pilot.cfg)
        await db.rollback()
    assert counts['skipped_payment'] >= 1 and counts['released'] == 0


@marked(*db_test)
async def test_a_teammate_working_a_requested_hold_restarts_its_clock(pilot, clock):
    cid, job = await request_person(pilot, clock)
    session = await session_of(cid)
    hold = hb.moment(session.handback_state['hold_until'])
    active = hold - timedelta(minutes=5)
    async with async_session_maker() as db:
        conv, locked = await live.lock_session(db, session.id)
        await hb.takeover(db, conv, locked, pilot.cfg, now_at=active)
        await db.commit()
    restarted = await session_of(cid)
    until = hb.moment(restarted.handback_state['hold_until'])
    from app.services.customer_pilot_tasks import add_team_time
    assert until == add_team_time(active, timedelta(hours=4)) and restarted.handback_due_at == until
    assert await sweep(pilot, hold + timedelta(hours=1)) == 0                 # the old end no longer returns Mira
    assert await sweep(pilot, until + timedelta(minutes=1)) == 1
    assert (await session_of(cid)).owner == 'pilot'


# ---------------------------------------------------------------- M6: one failure never stops every reply

@pytest.fixture
def tick_log(monkeypatch):
    events = []
    monkeypatch.setattr(live, 'logger', NS(error=lambda event, **fields: events.append((event, fields)),
        warning=lambda *a, **k: None, info=lambda *a, **k: None))
    return events


async def two_chats(pilot):
    a, b = await pilot.conversation(), await pilot.conversation()
    await pilot.incoming(a, 'First customer, long ago')
    async with async_session_maker() as db:  # make A the oldest queued run
        sid = await db.scalar(select(Session.id).where(Session.conversation_id == a))
        await db.execute(update(Run).where(Run.session_id == sid).values(created_at=datetime.now(timezone.utc) - timedelta(minutes=5)))
        await db.commit()
    _, mid_b = await pilot.incoming(b, 'Second customer')
    return a, b, mid_b


@marked(*db_test)
@pytest.mark.parametrize('step', ['sweep_handbacks', 'sweep_fallback', 'recover_onboarding'])
async def test_a_failing_sweep_is_logged_without_customer_data_and_never_stops_the_claim(pilot, monkeypatch, tick_log, step):
    from app.services import customer_pilot_fallback as fallback, customer_pilot_onboarding as onboarding
    boom = AsyncMock(side_effect=RuntimeError('customer said 4111 1111 1111 1111'))
    monkeypatch.setattr({'sweep_handbacks': hb, 'sweep_fallback': fallback, 'recover_onboarding': onboarding}[step],
        {'sweep_handbacks': 'sweep', 'sweep_fallback': 'sweep_fallback', 'recover_onboarding': 'recover'}[step], boom)
    pilot.cfg.update(fallback_replay_enabled=True, auto_handback_enabled=True)
    ready(pilot, live.now())
    a, b, mid_b = await two_chats(pilot)
    job = await pilot.claim()
    assert job and boom.await_count == 1                                       # the claim carried on and returned a job
    assert tick_log == [('customer_pilot_tick_failed', {'step': step, 'error_type': 'RuntimeError'})]
    assert (await pilot.complete(job, proposal()))['status'] == 'sent'
    assert await pilot.claim()                                                 # and the other chat is served too


@marked(*db_test)
@pytest.mark.parametrize('step', ['debounce_seconds', 'prompt_for', 'inference_payload'])
async def test_an_exception_preparing_one_run_hands_that_chat_to_a_person_and_the_others_carry_on(pilot, monkeypatch, tick_log, step):
    from app.services import customer_pilot_prompt as prompt_module
    calls = []
    if step == 'debounce_seconds':
        original = flow.debounce_seconds
        async def broken(*args, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                raise ValueError('customer said 4111 1111 1111 1111')
            return await original(*args, **kwargs)
        monkeypatch.setattr(flow, 'debounce_seconds', broken)
    elif step == 'prompt_for':
        original = live.prompt_for
        async def broken(*args, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                raise ValueError('customer said 4111 1111 1111 1111')
            return await original(*args, **kwargs)
        monkeypatch.setattr(live, 'prompt_for', broken)
    else:
        original = prompt_module.inference_payload
        def broken(*args, **kwargs):
            calls.append(1)
            if len(calls) == 1:
                raise ValueError('customer said 4111 1111 1111 1111')
            return original(*args, **kwargs)
        monkeypatch.setattr(prompt_module, 'inference_payload', broken)
    pilot.cfg['debounce_seconds'] = 0
    a, b, mid_b = await two_chats(pilot)
    job = await pilot.claim()
    assert job and len(calls) >= 2
    async with async_session_maker() as db:
        run_b = await db.scalar(select(Run).where(Run.message_id == mid_b))
        assert job['id'] == str(run_b.id)                                       # B was served in the same claim
        session_a = await db.scalar(select(Session).where(Session.conversation_id == a))
        run_a = await db.scalar(select(Run).where(Run.session_id == session_a.id))
        assert (session_a.owner, session_a.status, session_a.last_error) == ('human', 'paused', 'prompt_build_failed')
        assert (run_a.status, run_a.error) == ('failed', 'prompt_build_failed')
        assert await db.scalar(select(Task.id).where(Task.run_id == run_a.id, Task.title == 'Reply needs team attention'))
        assert (await db.get(Conversation, a)).needs_attention
    assert tick_log == [('customer_pilot_tick_failed', {'step': step, 'error_type': 'ValueError'})]
    assert pilot.sent == []


def test_the_two_steps_that_send_are_never_inside_a_try_block():
    import ast
    import inspect
    import textwrap
    tree = ast.parse(textwrap.dedent(inspect.getsource(live.claim)))
    wrapped = {call.func.id for node in ast.walk(tree) if isinstance(node, ast.Try) for stmt in node.body
        for call in ast.walk(stmt) if isinstance(call, ast.Call) and isinstance(call.func, ast.Name)}
    called = {call.func.id for call in ast.walk(tree) if isinstance(call, ast.Call) and isinstance(call.func, ast.Name)}
    assert {'complete_payment_confirmation', 'prepare_onboarding'} <= called
    assert not {'complete_payment_confirmation', 'prepare_onboarding'} & wrapped


# ---------------------------------------------------------------- S1: a yes after an ask is for her to answer

@pytest.mark.parametrize('text,expected', [
    ('Shall I send the QR now', True), ('Let me know if you want the QR.', True), ('Kya main QR bhej doon', True),
    ('Done ji, QR bhej rahi hoon. Tell me if you want the team to do it', True), ('کیا آپ چاہتے ہیں؟', True),
    ('Your card is booked.', False), ('Total is 2999. Advance 1000.', False), ('', False)])
def test_ends_in_ask_reads_asks_with_or_without_a_question_mark(text, expected):
    assert flow.ends_in_ask(text) is expected


@marked(*db_test)
@pytest.mark.parametrize('answer,word,model', [
    ('Let me know if you want the QR.', 'yes', True), ('Kya main QR bhej doon', 'haan', True), ('Please tell me which design.', 'ji', True),
    ('کیا آپ QR چاہتے ہیں؟', 'ok', True),     # Urdu question mark
    ('Your card is booked.', 'yes', False), ('Let me know if you want the QR.', 'ok', False), ('Your card is booked.', 'ok thanks', False)])
async def test_a_bare_yes_after_an_ask_goes_to_the_model_and_a_plain_ok_still_closes(pilot, answer, word, model):
    cid, *_ = await answered_chat(pilot, answer)
    await pilot.incoming(cid, word)
    assert bool(await pilot.claim()) is model


# ---------------------------------------------------------------- S2: a cancelled QR does not block the next one

async def prepared_close(pilot, monkeypatch):
    """A direct close whose three rows (her words, QR image, QR text) are queued but not yet dispatched."""
    cid = await arrange(pilot, monkeypatch)
    await pilot.incoming(cid, 'Amex gold self transfer')
    await pilot.incoming(cid, 'Order karna hai')
    job = await pilot.claim()
    ids = context_of(job)['direct_close_context']['message_ids']
    with monkeypatch.context() as patch:
        patch.setattr(live, 'dispatch', AsyncMock())
        assert (await pilot.complete(job, close(job, ids) | {'reply': WORDS}))['status'] == 'sending'
    async with async_session_maker() as db:
        rows = list(await db.scalars(select(Outbound).where(Outbound.run_id == UUID(job['id'])).order_by(Outbound.ordinal)))
        assert [r.status for r in rows] == ['pending'] * 3
    return cid, job


async def qr_states(cid):
    async with async_session_maker() as db:
        payment = (await orders_and_payments(cid))[1][0]
        return payment.gateway_response['direct_qr']


@marked(*db_test)
@pytest.mark.parametrize('how', ['new_customer_message', 'expired_lease', 'interrupted_dispatch'])
async def test_a_qr_cancelled_before_it_left_is_marked_so_on_its_payment(pilot, monkeypatch, how):
    cid, job = await prepared_close(pilot, monkeypatch)
    rid = UUID(job['id'])
    assert (await qr_states(cid))['image_state'] == 'prepared'
    if how == 'new_customer_message':
        async with async_session_maker() as db:
            conv, session = await live.lock_session(db, (await session_of(cid)).id)
            await live.cancel_pending(db, session, 'newer_inbound')
            await db.commit()
    else:
        async with async_session_maker() as db:  # her words were being sent when the process went away
            words = await db.scalar(select(Outbound).where(Outbound.run_id == rid, Outbound.ordinal == 0))
            words.status = 'attempting'
            if how == 'expired_lease':
                (await db.get(Run, rid)).leased_until = datetime.now(timezone.utc) - timedelta(seconds=5)
            await db.commit()
        if how == 'expired_lease':
            assert await pilot.claim() is None
        else:
            async with async_session_maker() as db:
                await live.dispatch(db, rid)
    async with async_session_maker() as db:
        rows = list(await db.scalars(select(Outbound).where(Outbound.run_id == rid).order_by(Outbound.ordinal)))
        assert [r.status for r in rows[1:]] == ['cancelled', 'cancelled']
    states = await qr_states(cid)
    assert (states['image_state'], states['text_state']) == ('cancelled', 'cancelled')
    assert pilot.sent == [] or all(m['type'] != 'image' for m in pilot.sent)
    if how == 'new_customer_message':
        # The customer's next ask presents the QR once, on the same order and payment (it used to be refused).
        before = len(pilot.sent)
        await pilot.incoming(cid, 'qr bhejo')
        again = await pilot.claim()
        assert (await pilot.complete(again, proposal(reply='Ji, QR bhej rahi hoon.', quote=SPEC, payment_offer=True)))['status'] == 'sent'
        assert [m['type'] for m in pilot.sent[before:]] == ['image', 'text']
        orders, payments = await orders_and_payments(cid)
        assert len(orders) == 1 and len(payments) == 1 and payments[0].gateway_response['direct_qr']['image_state'] == 'sent'


@marked(*db_test)
async def test_a_words_row_with_an_unknown_result_marks_the_unsent_qr_cancelled(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    await pilot.incoming(cid, 'Amex gold self transfer')
    await pilot.incoming(cid, 'Order karna hai')
    job = await pilot.claim()
    ids = context_of(job)['direct_close_context']['message_ids']
    pilot.fail = True
    assert (await pilot.complete(job, close(job, ids) | {'reply': WORDS}))['status'] == 'unknown'
    pilot.fail = False
    states = await qr_states(cid)
    assert (states['image_state'], states['text_state']) == ('cancelled', 'cancelled')


# ---------------------------------------------------------------- S3: a stale failure's block ends

async def lease_expired(pilot, monkeypatch, *, outbound=False):
    pilot.cfg['auto_handback_enabled'] = True
    cid = await pilot.conversation()
    await pilot.incoming(cid, 'What is the price of a metal card?')
    job = await pilot.claim()
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        run.leased_until = datetime.now(timezone.utc) - timedelta(seconds=5)
        if outbound:
            db.add(Outbound(id=uuid4(), run_id=run.id, ordinal=0, status='cancelled', payload={'type': 'text', 'text': {'body': 'x'}}))
        await db.commit()
    assert await pilot.claim() is None
    session = await session_of(cid)
    assert session.handback_state['reason'] == 'worker_lease_expired' and session.owner == 'human'
    return cid, UUID(job['id'])


@marked(*db_test)
async def test_a_restart_that_left_nothing_behind_is_replayed_once_when_its_block_ends(pilot, monkeypatch):
    cid, rid = await lease_expired(pilot, monkeypatch)
    at = hb.utcnow() + timedelta(minutes=31)
    assert await sweep(pilot, at) == 1
    back = await session_of(cid)
    assert (back.owner, back.status) == ('pilot', 'active') and back.handback_state['mode'] == 'auto'
    async with async_session_maker() as db:
        run = await db.get(Run, rid)
        assert run.status == 'queued' and run.proposal['_handback'] is True and run.proposal['_operator_retry_count'] == 1
        assert not await db.scalar(select(Task.id).where(Task.run_id == rid, Task.status == 'open'))
    # The replay itself is cut off the same way: that one goes to a person, not round again.
    async with async_session_maker() as db:
        (await db.get(Run, rid)).status = 'running'
        (await db.get(Run, rid)).leased_until = datetime.now(timezone.utc) - timedelta(seconds=5)
        await db.commit()
    assert await pilot.claim() is None
    assert await sweep(pilot, hb.utcnow() + timedelta(minutes=31)) == 0
    assert (await session_of(cid)).handback_state['reason'] == 'pending_effect_review'


@marked(*db_test)
async def test_a_failed_run_with_a_recorded_outbound_is_never_replayed(pilot, monkeypatch):
    cid, rid = await lease_expired(pilot, monkeypatch, outbound=True)
    assert await sweep(pilot, hb.utcnow() + timedelta(minutes=31)) == 0
    assert (await session_of(cid)).handback_state['reason'] == 'pending_effect_review'


# ---------------------------------------------------------------- S5: closing runs even with alerts unset

@marked(*db_test)
async def test_items_close_on_evidence_with_alerts_unset_and_nothing_is_sent(pilot, telegraph):
    await clear_open_items()
    pilot.cfg.pop('owed_alerts', None)
    cid, sid, rid = await chat(pilot)
    tid = await owed_task(sid, rid, 'callback')
    async with async_session_maker() as db:
        db.add(Outbound(id=uuid4(), run_id=rid, ordinal=0, status='sent', payload={'_direct_qr': True, 'type': 'image'},
            provider_id='wamid.' + uuid4().hex))
        await db.commit()
    assert await tick() == {'closed': 1, 'sent': False}
    assert (await state_of(tid))[:2] == ('resolved', 'qr_sent') and telegraph == []
    # An explicit off still stops everything, as the kill switch.
    pilot.cfg['owed_alerts'] = {'mode': 'off'}
    other, sid2, rid2 = await chat(pilot)
    second = await owed_task(sid2, rid2, 'callback')
    async with async_session_maker() as db:
        db.add(Outbound(id=uuid4(), run_id=rid2, ordinal=0, status='sent', payload={'_direct_qr': True, 'type': 'image'},
            provider_id='wamid.' + uuid4().hex))
        await db.commit()
    assert await tick() == {'mode': 'off'}
    assert (await state_of(second))[:2] == ('open', None)


# ---------------------------------------------------------------- S6: TapNpay needs the chip check

async def tapnpay_offer(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    await pilot.incoming(cid, 'Custom tapnpay ka total batao')
    job = await pilot.claim()
    assert (await pilot.complete(job, proposal(reply='Bas ek haan likh dijiye.', quote=SPEC_B, payment_offer=True)))['status'] == 'sent'
    return cid


async def customer_picture(pilot, cid):
    """The customer sends a photo and Mira answers it, as in a real chat; the photo arrives after the quote."""
    mid = uuid4()
    async with async_session_maker() as db:
        db.add(Message(id=mid, conversation_id=cid, sender_type=SenderType.CUSTOMER, message_type=MessageType.IMAGE,
            content='', media_url='local:chip.jpg', whatsapp_message_id='in.' + uuid4().hex, created_at=datetime.now(timezone.utc)))
        await db.commit()
    await pilot.incoming(cid, message_id=mid)
    job = await pilot.claim()
    # Chip checked: she offers the QR again, a fresh question the customer can answer with an ok.
    assert (await pilot.complete(job, proposal(reply='Chip dekh li ji. Ok likhiye, QR bhej deti hoon.',
        quote=SPEC_B, payment_offer=True)))['status'] == 'sent'


async def accept(pilot, cid, **changes):
    await pilot.incoming(cid, 'ok')
    job = await pilot.claim()
    checkout = context_of(job)['checkout_context']
    decision = {'kind': 'accept_offer', 'quote_run_id': checkout['quote']['quote_run_id'],
        'message_ids': [m['id'] for m in checkout['customer_messages']], 'payment_question_message_id': None}
    return await pilot.complete(job, proposal(reply='Done.', quote=SPEC_B, payment_offer=True, payment_decision=decision, **changes))


@marked(*db_test)
@pytest.mark.parametrize('picture,stated', [(False, False), (True, False), (False, True)])
async def test_no_tapnpay_qr_without_both_a_customer_picture_and_the_model_saying_the_chip_is_cleared(pilot, monkeypatch, picture, stated):
    cid = await tapnpay_offer(pilot, monkeypatch)
    if picture:
        await customer_picture(pilot, cid)
    before = len(pilot.sent)
    assert (await accept(pilot, cid, **({'chip_cleared': True} if stated else {})))['status'] == 'sent'
    assert [m['type'] for m in pilot.sent[before:]] == ['text']
    assert 'photo of the chip' in pilot.sent[-1]['text']['body']
    assert not (await orders_and_payments(cid))[0]                             # no order, no payment, nothing charged


@marked(*db_test)
async def test_a_tapnpay_qr_goes_with_a_picture_after_the_quote_and_the_models_statement(pilot, monkeypatch):
    cid = await tapnpay_offer(pilot, monkeypatch)
    await customer_picture(pilot, cid)
    before = len(pilot.sent)
    assert (await accept(pilot, cid, chip_cleared=True))['status'] == 'sent'
    assert [m['type'] for m in pilot.sent[before:]] == ['image', 'text']
    orders, payments = await orders_and_payments(cid)
    assert len(orders) == 1 and len(payments) == 1 and payments[0].gateway_response['direct_qr']['image_state'] == 'sent'


@marked(*db_test)
async def test_a_picture_from_before_the_tapnpay_quote_does_not_count(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch)
    await customer_picture(pilot, cid)                                       # e.g. a design photo, sent first
    await pilot.incoming(cid, 'Custom tapnpay ka total batao')
    job = await pilot.claim()
    assert (await pilot.complete(job, proposal(reply='Bas ek haan likh dijiye.', quote=SPEC_B, payment_offer=True)))['status'] == 'sent'
    assert (await accept(pilot, cid, chip_cleared=True))['status'] == 'sent'
    assert 'photo of the chip' in pilot.sent[-1]['text']['body'] and not (await orders_and_payments(cid))[0]


@marked(*db_test)
@pytest.mark.parametrize('owner,spec', [(False, SPEC_B), (True, SPEC)])
async def test_the_gate_is_for_tapnpay_only_and_can_be_limited_to_the_owner_brain(pilot, monkeypatch, owner, spec):
    # The owner brain on a Classic card, and the base brain on TapNpay with chip_check.base_brain=false, are exactly
    # as before: no chip check.
    cid = await arrange(pilot, monkeypatch, owner=owner)
    pilot.cfg['chip_check'] = {'base_brain': False}
    await pilot.incoming(cid, 'Tapnpay ka total batao' if spec is SPEC_B else 'Self transfer ka total batao')
    job = await pilot.claim()
    assert (await pilot.complete(job, proposal(reply='Ok likhiye.', quote=spec, payment_offer=True)))['status'] == 'sent'
    await pilot.incoming(cid, 'ok')
    job = await pilot.claim()
    checkout = context_of(job)['checkout_context']
    decision = {'kind': 'accept_offer', 'quote_run_id': checkout['quote']['quote_run_id'],
        'message_ids': [m['id'] for m in checkout['customer_messages']], 'payment_question_message_id': None}
    assert (await pilot.complete(job, proposal(reply='Done.', quote=spec, payment_offer=True, payment_decision=decision)))['status'] == 'sent'
    assert len((await orders_and_payments(cid))[1]) == 1


async def base_tapnpay_offer(pilot, monkeypatch):
    cid = await arrange(pilot, monkeypatch, owner=False)
    await pilot.incoming(cid, 'Tapnpay ka total batao')
    job = await pilot.claim()
    assert (await pilot.complete(job, proposal(reply='Ok likhiye.', quote=SPEC_B, payment_offer=True)))['status'] == 'sent'
    return cid


@marked(*db_test)
@pytest.mark.parametrize('setting', [None, {}, {'base_brain': True}, {'base_brain': 'yes'}])
async def test_the_base_brain_gets_no_tapnpay_qr_without_a_chip_picture_by_default(pilot, monkeypatch, setting):
    cid = await base_tapnpay_offer(pilot, monkeypatch)
    if setting is not None:
        pilot.cfg['chip_check'] = setting
    before = len(pilot.sent)
    assert (await accept(pilot, cid))['status'] == 'sent'
    assert [m['type'] for m in pilot.sent[before:]] == ['text'] and 'photo of the chip' in pilot.sent[-1]['text']['body']
    assert not (await orders_and_payments(cid))[0]                             # no order, no payment, nothing charged


@marked(*db_test)
async def test_the_base_brain_gets_its_tapnpay_qr_once_a_chip_picture_follows_the_quote(pilot, monkeypatch):
    # The base policy has no chip_cleared field: the picture after the TapNpay quote is its gate.
    cid = await base_tapnpay_offer(pilot, monkeypatch)
    await customer_picture(pilot, cid)
    before = len(pilot.sent)
    assert (await accept(pilot, cid))['status'] == 'sent'
    assert [m['type'] for m in pilot.sent[before:]] == ['image', 'text']
    assert len((await orders_and_payments(cid))[1]) == 1


@marked(*db_test)
async def test_the_base_brain_saying_the_chip_is_not_cleared_blocks_the_qr(pilot, monkeypatch):
    cid = await base_tapnpay_offer(pilot, monkeypatch)
    await customer_picture(pilot, cid)
    assert (await accept(pilot, cid, chip_cleared=False))['status'] == 'sent'
    assert 'photo of the chip' in pilot.sent[-1]['text']['body'] and not (await orders_and_payments(cid))[0]


def test_the_base_brain_chip_gate_setting_is_on_unless_explicitly_false():
    from app.services.customer_pilot_payments import chip_check_for_base
    assert chip_check_for_base({}) and chip_check_for_base({'chip_check': None}) and chip_check_for_base({'chip_check': []})
    assert chip_check_for_base({'chip_check': {'base_brain': True}}) and chip_check_for_base({'chip_check': {'base_brain': 0}})
    assert not chip_check_for_base({'chip_check': {'base_brain': False}})


def test_chip_cleared_is_an_optional_boolean_outside_thinking():
    schema = PilotProposal.model_json_schema()
    assert 'chip_cleared' in schema['required'] and 'chip_cleared' not in schema['$defs']['Thinking']['properties']
    assert PilotProposal.model_validate(proposal()).chip_cleared is None
    assert PilotProposal.model_validate(proposal(chip_cleared=True)).chip_cleared is True


# ---------------------------------------------------------------- S7: no promise that one word changes the service

def test_the_prompt_and_example_15_do_not_promise_one_word_changes_the_service():
    text = live.OWNER_POLICY
    assert 'and that one word changes it.' not in text and "just say 'full service'" not in text
    assert 'Never promise that one word changes it' in text
    assert 'tell you if they want our team to do it instead' in text
    assert "If you'd rather our team moved the chip, tell me and I'll see what can be done." in text


# ---------------------------------------------------------------- S9: a named teammate keeps the chat

@marked(*db_test)
async def test_a_requested_hold_does_not_return_while_a_teammate_is_assigned_and_does_after(pilot, clock):
    cid, job = await request_person(pilot, clock)
    session = await session_of(cid)
    hold = hb.moment(session.handback_state['hold_until'])
    actor = await staff()
    async with async_session_maker() as db:
        (await db.get(Conversation, cid)).assigned_to_id = actor.id
        await db.commit()
    assert await sweep(pilot, hold + timedelta(minutes=1)) == 0
    waiting = await session_of(cid)
    assert waiting.owner == 'human' and waiting.handback_due_at == hold + timedelta(minutes=1) + timedelta(seconds=hb.HUMAN_SECONDS)
    async with async_session_maker() as db:
        (await db.get(Conversation, cid)).assigned_to_id = None
        await db.commit()
    assert await sweep(pilot, waiting.handback_due_at + timedelta(minutes=1)) == 1
    assert (await session_of(cid)).owner == 'pilot'
