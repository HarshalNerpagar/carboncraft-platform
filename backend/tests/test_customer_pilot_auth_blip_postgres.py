"""A sign-in blip must not stop Mira: short sign-in cooldowns are waited out, the block after a real sign-in
failure ends by itself, and one chat can be returned by hand. Synthetic data, disposable database only."""
import importlib.util
import json
from datetime import timedelta
from pathlib import Path

import pytest
import pytest_asyncio
from sqlalchemy import select, update

from app.api import customer_pilot as api
from app.core.database import async_session_maker
from app.models import SystemSettings
from app.models.customer_pilot import PilotOutbound as Outbound, PilotRun as Run, PilotSession as Session, PilotTask as Task
from app.services import customer_pilot as live, customer_pilot_handback as hb
from test_customer_pilot_postgres import pilot, proposal, _ISOLATED  # noqa: F401
from test_customer_pilot_holds_postgres import ready, session_of, sweep
from test_customer_pilot_handback_core_postgres import lock, prepare_chat
from test_customer_pilot_recovery_postgres import fail, retry_due

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable *_customer_pilot_test database only')]
REPLY = 'The metal card starts at {{classic_self}}.'


@pytest_asyncio.fixture(autouse=True)
async def quiet_queue(pilot):
    """Work other suites left queued would use up one claim; this suite starts from an empty queue."""
    async with async_session_maker() as db:
        await db.execute(update(Run).where(Run.status == 'queued').values(status='cancelled'))
        await db.commit()


@pytest_asyncio.fixture
async def settings_row(pilot):
    """The health endpoint reads the stored settings, not the test's in-memory copy."""
    async with async_session_maker() as db:
        row = await db.get(SystemSettings, 1)
        before = None if row is None else dict(row.customer_pilot or {})
        if row is None:
            db.add(SystemSettings(id=1, customer_pilot=dict(pilot.cfg)))
        else:
            row.customer_pilot = dict(pilot.cfg)
        await db.commit()
    yield
    async with async_session_maker() as db:
        (await db.get(SystemSettings, 1)).customer_pilot = before or {}
        await db.commit()


def cooldown(pilot, seconds, state='authentication'):
    pilot.cfg['runtime_health'] = {'state': state, 'cooldown_until': int(live.now().timestamp()) + seconds}


async def runs_of(cid):
    async with async_session_maker() as db:
        return list(await db.scalars(select(Run).join(Session, Session.id == Run.session_id)
            .where(Session.conversation_id == cid).order_by(Run.created_at)))


async def report(state, seconds):
    async with async_session_maker() as db:
        return await api.runtime_health(api.RuntimeHealth(state=state, cooldown_until=int(live.now().timestamp()) + seconds), db)


# ---------------------------------------------------------------- fix 3: short sign-in cooldowns are waited out

@pytest.mark.parametrize('seconds', [60, 300, 600])
async def test_a_turn_arriving_in_a_short_sign_in_cooldown_waits_and_is_answered_when_it_clears(pilot, seconds):
    cooldown(pilot, seconds)
    cid = await pilot.conversation()
    await pilot.incoming(cid, 'What is the price of a metal card?')
    session = await session_of(cid)
    assert (session.owner, session.status) == ('pilot', 'active')
    [run] = await runs_of(cid)
    assert (run.status, run.error) == ('queued', None)
    async with async_session_maker() as db:
        assert not await db.scalar(select(Task.id).where(Task.session_id == session.id))
    assert await pilot.claim() is None and not pilot.sent  # still cooling down: nothing is claimed or sent
    ready(pilot, live.now())
    job = await pilot.claim()
    assert job and job['id'] == str(run.id)
    assert (await pilot.complete(job, proposal(reply=REPLY)))['status'] == 'sent'
    assert len(pilot.sent) == 1


@pytest.mark.parametrize('state, seconds', [('authentication', 700), ('authentication', 3600)])
async def test_longer_sign_in_cooldowns_still_fail_the_turn_to_the_team(pilot, state, seconds):
    cooldown(pilot, seconds, state)
    cid = await pilot.conversation()
    await pilot.incoming(cid, 'What is the price of a metal card?')
    [run] = await runs_of(cid)
    assert (run.status, run.error) == ('failed', 'runtime_unavailable')
    session = await session_of(cid)
    assert session.owner == 'human'
    async with async_session_maker() as db:
        assert await db.scalar(select(Task.id).where(Task.session_id == session.id))
    assert await pilot.claim() is None and not pilot.sent


async def test_the_wait_applies_to_sign_in_cooldowns_of_ten_minutes_or_less_and_nothing_else(monkeypatch):
    at = live.now().replace(microsecond=0)
    monkeypatch.setattr(live, 'now', lambda: at)
    def wait(state, seconds):
        return live.short_auth_wait({'runtime_health': {'state': state, 'cooldown_until': int(at.timestamp()) + seconds}})
    assert wait('authentication', 1) and wait('authentication', 600)
    assert not wait('authentication', 601) and not wait('authentication', 0) and not wait('authentication', -5)
    assert not wait('usage_limit', 60) and not wait('bridge_unavailable', 60) and not wait('ready', 60)
    assert not live.short_auth_wait({}) and not live.short_auth_wait({'runtime_health': {'state': 'authentication'}})


async def test_a_newer_message_during_the_wait_replaces_the_queued_turn(pilot):
    cooldown(pilot, 300)
    cid = await pilot.conversation()
    await pilot.incoming(cid, 'First question')
    await pilot.incoming(cid, 'Second question')
    runs = await runs_of(cid)
    assert [r.status for r in runs] == ['cancelled', 'queued'] and runs[0].error == 'newer_inbound'
    ready(pilot, live.now())
    job = await pilot.claim()
    assert job and job['id'] == str(runs[1].id)
    assert await pilot.claim() is None


async def test_a_turn_that_waited_past_the_revision_guard_is_not_answered(pilot):
    """The waiting turn keeps every claim-time guard: a takeover while it waited cancels it."""
    cooldown(pilot, 300)
    cid = await pilot.conversation()
    await pilot.incoming(cid, 'What is the price of a metal card?')
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        session.revision += 1  # a person acted on the chat while Mira waited
        await db.commit()
    ready(pilot, live.now())
    assert await pilot.claim() is None and not pilot.sent


async def test_a_health_report_keeps_a_young_turn_through_a_short_cooldown_and_hands_an_old_one_to_the_team(pilot, settings_row):
    cid = await pilot.conversation()
    await pilot.incoming(cid, 'What is the price of a metal card?')
    [run] = await runs_of(cid)
    assert run.status == 'queued'
    await report('authentication', 300)
    assert (await runs_of(cid))[0].status == 'queued' and (await session_of(cid)).owner == 'pilot'
    async with async_session_maker() as db:
        (await db.get(Run, run.id)).created_at = live.now() - timedelta(minutes=16)
        await db.commit()
    await report('authentication', 300)
    assert (await runs_of(cid))[0].status != 'queued'
    session = await session_of(cid)
    assert (session.owner, session.status) == ('human', 'paused')
    async with async_session_maker() as db:
        assert await db.scalar(select(Task.id).where(Task.session_id == session.id))


async def test_a_health_report_of_a_longer_sign_in_stop_still_retires_queued_turns_at_once(pilot, settings_row):
    cid = await pilot.conversation()
    await pilot.incoming(cid, 'What is the price of a metal card?')
    await report('authentication', 3600)
    assert (await runs_of(cid))[0].status != 'queued'
    assert (await session_of(cid)).owner == 'human'


@pytest.mark.parametrize('seconds', [60, 300, 3 * 86400])
async def test_a_usage_limit_holds_turns_in_the_queue_instead_of_failing_them_to_the_team(pilot, settings_row, seconds):
    """A usage limit is waited out, however long: no per-chat task, no pause; claims resume when Mira is ready."""
    cid = await pilot.conversation()
    await pilot.incoming(cid, 'What is the price of a metal card?')
    await report('usage_limit', seconds)
    cooldown(pilot, seconds, 'usage_limit')
    await pilot.incoming(cid, 'Hello?')
    runs = await runs_of(cid)
    assert [r.status for r in runs] == ['cancelled', 'queued'] and runs[1].error is None
    session = await session_of(cid)
    assert (session.owner, session.status) == ('pilot', 'active')
    async with async_session_maker() as db:
        assert not await db.scalar(select(Task.id).where(Task.session_id == session.id,
            Task.title != 'Mira is out of capacity: replies are queued'))
    assert await pilot.claim() is None and not pilot.sent
    ready(pilot, live.now())
    job = await pilot.claim()
    assert job and job['id'] == str(runs[1].id)


# ---------------------------------------------------------------- the retry the worker relies on, and fix 4

async def test_a_connection_error_is_retried_once_and_then_the_chat_waits_out_a_thirty_minute_block(pilot):
    pilot.cfg['auto_handback_enabled'] = True
    cid = await pilot.conversation()
    await pilot.incoming(cid, 'What is the price of a metal card?')
    job = await pilot.claim()
    assert (await fail(job, 'model_connection'))['status'] == 'retry_queued'
    await retry_due(job)
    again = await pilot.claim()
    assert again and again['id'] == job['id']
    assert (await fail(again, 'model_connection'))['status'] == 'failed'
    session = await session_of(cid)
    assert session.owner == 'human' and session.handback_state['reason'] == 'model_connection' and session.handback_due_at


async def test_the_block_after_a_real_sign_in_failure_ends_and_replays_the_turn_once_when_mira_is_ready(pilot):
    pilot.cfg['auto_handback_enabled'] = True
    cid = await pilot.conversation()
    await pilot.incoming(cid, 'What is the price of a metal card?')
    job = await pilot.claim()
    assert (await fail(job, 'model_authentication'))['status'] == 'failed'  # not an automatic retry: a real sign-in failure
    session = await session_of(cid)
    assert session.owner == 'human' and session.handback_state['reason'] == 'model_authentication'
    assert session.handback_due_at and session.handback_state['block_until']  # it ends by itself
    at = hb.utcnow() + timedelta(minutes=31)
    ready(pilot, live.now(), fresh=False)
    assert await sweep(pilot, at) == 0  # the same fresh-ready requirement as quota and runtime stops
    assert (await session_of(cid)).owner == 'human'
    ready(pilot, live.now())
    assert await sweep(pilot, at + timedelta(minutes=2)) == 1
    session = await session_of(cid)
    assert (session.owner, session.status) == ('pilot', 'active')
    async with async_session_maker() as db:
        run = await db.get(Run, job['id'] if not isinstance(job['id'], str) else __import__('uuid').UUID(job['id']))
        assert run.status == 'queued' and run.proposal['_handback'] is True and run.proposal['_operator_retry_count'] == 1
        assert not await db.scalar(select(Task.id).where(Task.run_id == run.id, Task.status == 'open'))
    again = await pilot.claim()
    assert again and again['id'] == job['id']
    assert (await pilot.complete(again, proposal(reply=REPLY)))['status'] == 'sent'


# ---------------------------------------------------------------- fix 5: the one-off resume tool

def load_script():
    path = Path(__file__).resolve().parents[1] / 'scripts' / 'mira_resume_chats.py'
    spec = importlib.util.spec_from_file_location('mira_resume_chats', path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


async def blocked_chat(pilot, reason='model_authentication'):
    cid, sid, mid = await prepare_chat(pilot)
    async with async_session_maker() as db:
        conv, session = await lock(db, sid)
        await hb.block(db, conv, session, pilot.cfg, reason=reason)
        await db.commit()
    return cid, sid


async def run_script(script, capsys, sid, *, apply=False, raw=False):
    prefix = str(sid)[:8]
    await script.main([prefix], apply)
    out = capsys.readouterr().out
    return out if raw else json.loads(out)['sessions'][prefix]


async def test_the_resume_tool_is_a_dry_run_by_default_and_apply_returns_the_chat_through_resume(pilot, capsys):
    script = load_script()
    cid, sid = await blocked_chat(pilot)
    ready(pilot, live.now())
    assert await run_script(script, capsys, sid) == 'would_resume'
    session = await session_of(cid)
    assert session.owner == 'human' and session.handback_state['reason'] == 'model_authentication'  # a dry run changes nothing
    out = await run_script(script, capsys, sid, apply=True, raw=True)
    assert json.loads(out)['sessions'] == {str(sid)[:8]: 'resumed:queued'}
    assert 'price' not in out.lower() and set(json.loads(out)) == {'applied', 'sessions'}  # status only, no customer data
    session = await session_of(cid)
    assert (session.owner, session.status) == ('pilot', 'active')
    assert [r.status for r in await runs_of(cid)] == ['queued']
    assert await run_script(script, capsys, sid, apply=True) == 'refused:not_in_a_block'  # a second run does nothing


@pytest.mark.parametrize('case, expected', [
    ('stale_ready', 'refused:runtime_not_confirmed_ready'), ('cooldown', 'refused:runtime_not_ready'),
    ('opt_out_block', 'refused:block_does_not_end_by_itself'), ('uncertain_send', 'refused:continuation_refused'),
    ('handback_off', 'refused:handback_disabled')])
async def test_the_resume_tool_keeps_every_existing_refusal_and_leaves_the_chat_as_it_was(pilot, capsys, case, expected):
    script = load_script()
    cid, sid = await blocked_chat(pilot, 'customer_stop' if case == 'opt_out_block' else 'model_authentication')
    ready(pilot, live.now(), fresh=case != 'stale_ready')
    if case == 'cooldown':
        cooldown(pilot, 300)
    if case == 'handback_off':
        pilot.cfg['auto_handback_enabled'] = False
    if case == 'uncertain_send':
        async with async_session_maker() as db:
            db.add(Outbound(id=__import__('uuid').uuid4(), run_id=await db.scalar(select(Run.id).where(Run.session_id == sid)), ordinal=9,
                status='unknown', payload={'type': 'text', 'text': {'body': 'x'}}))
            await db.commit()
    before = [r.status for r in await runs_of(cid)]
    for apply in (False, True):
        assert await run_script(script, capsys, sid, apply=apply) == expected
    session = await session_of(cid)
    assert session.owner == 'human' and session.status == 'paused'
    assert session.handback_state['reason'] in {'model_authentication', 'customer_stop'}
    assert [r.status for r in await runs_of(cid)] == before  # no turn was queued or cancelled


async def test_the_resume_tool_reports_an_unknown_prefix_and_refuses_more_than_ten_chats(pilot, capsys):
    script = load_script()
    await script.main(['0badc0de'], False)
    assert json.loads(capsys.readouterr().out)['sessions'] == {'0badc0de': 'not_found'}
    ids = ['%06x' % (i + 0xabc000) for i in range(11)]
    with pytest.raises(SystemExit):
        script.parse(['--session', *ids])
    assert script.parse(['--session', *ids[:10]]) == (ids[:10], False)
    assert script.parse(['--session', ids[0], ids[0].upper(), '--apply']) == ([ids[0]], True)  # repeats count once
    for bad in (['--session', 'abc'], ['--session', 'not-hex-at-all'], ['--session', "a'; drop table x;--"]):
        with pytest.raises(SystemExit):
            script.parse(bad)
