"""Owed items: owner and clock, the deferral rule, silence that keeps a debt, close on evidence,
the digest, and the stuck snapshot. Disposable PostgreSQL only; nothing real is sent."""
import json
import re
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
from uuid import UUID, uuid4

import pytest
import pytest_asyncio
from sqlalchemy import select, update

from app.core.database import async_session_maker
from app.models import Conversation, Message, MessageType, SenderType
from app.models.customer_pilot import PilotOutbound as Outbound, PilotRun as Run, PilotSession as Session, PilotTask as Task
from app.services import customer_pilot as live, customer_pilot_owed as owed
from app.services.customer_pilot_tasks import BUYING_DUE, DEFAULT_DUE, IST, OPEN, add_team_time, team_hours
from test_customer_pilot_postgres import pilot, proposal, _ISOLATED  # noqa: F401
from test_mira_desk_postgres import H, M, chat, order, staff

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable *_customer_pilot_test database only')]

@pytest_asyncio.fixture(autouse=True)
async def quiet_queue():
    """Work other suites left queued would use up one claim; this suite starts from an empty queue."""
    async with async_session_maker() as db:
        await db.execute(update(Run).where(Run.status == 'queued').values(status='cancelled'))
        await db.commit()


HOT = dict(heat='hot', intent='buying', goal='Buy a card', reason='Asked for the advance', next_action='Send the QR')


def at_ist(day, hour, minute=0):
    from datetime import datetime
    return datetime(2026, 11, day, hour, minute, tzinfo=IST)


# ---------------------------------------------------------------- pure

async def test_team_time_counts_only_team_hours():
    ten = (10, 21)
    assert add_team_time(at_ist(2, 12), timedelta(hours=1)) == at_ist(2, 13)
    assert add_team_time(at_ist(2, 20, 50), timedelta(minutes=30), ten) == at_ist(3, 10, 20)  # spills into tomorrow morning
    assert add_team_time(at_ist(2, 3), timedelta(minutes=10), ten) == at_ist(2, 10, 10)  # night waits for the morning
    assert add_team_time(at_ist(2, 22), timedelta(hours=1), ten) == at_ist(3, 11)
    assert add_team_time(at_ist(2, 9), timedelta(hours=4), (10, 14)) == at_ist(2, 14)
    assert add_team_time(at_ist(2, 9), timedelta(hours=6), (10, 14)) == at_ist(3, 12)  # 4 h today, 2 h tomorrow
    assert add_team_time(at_ist(2, 12), timedelta(0)) == at_ist(2, 12)


async def test_team_hours_default_and_validation():
    assert team_hours({}) == (10, 21) and team_hours(None) == (10, 21)
    assert team_hours({'owed_alerts': {'hours_ist': [8, 22]}}) == (8, 22)
    for bad in ([21, 10], [10], 'x', [10, 25], [True, 5], [10.5, 12]):
        assert team_hours({'owed_alerts': {'hours_ist': bad}}) == (10, 21)


@pytest.mark.parametrize('text', [
    'Our team will check this and get back to you.', 'The team will review it and revert shortly.',
    "I'll pass your call request to our team. Meanwhile, I can help here.", 'I will check with the team and confirm.',
    'Let me check this with our senior and update you.', 'Our team will call you to verify the address.',
    'Hum team se confirm karke batayenge.', 'Team aapko call karegi.', 'Humari team check karke batayegi.',
    'We will pass this to our team.', 'The team shall get back to you tomorrow.'])
async def test_deferral_regex_matches_promises_of_team_action(text):
    assert owed.is_deferral(text)


@pytest.mark.parametrize('text', [
    'The metal card starts at Rs 2999.', 'Your order is confirmed.', 'You can share the chip photo later.',
    'Please send the photo of your card.', 'Self-transfer takes around 3 to 4 days.', 'Our team is based in Nashik.',
    'Thank you for your order.', '', None])
async def test_deferral_regex_ignores_ordinary_replies(text):
    assert not owed.is_deferral(text)


async def test_no_task_is_created_outside_record_task():
    """Every owed item has an owner and a clock because every task is born in record_task."""
    root = Path(__file__).resolve().parents[1] / 'app'
    offenders = []
    for path in root.rglob('*.py'):
        source = path.read_text(errors='ignore')
        if path.name == 'customer_pilot_tasks.py' or 'models.customer_pilot import' not in source:
            continue
        if re.search(r'(?<![A-Za-z_])(?:PilotTask|Task)\(\s*(?:id|session_id)=', source):
            offenders.append(path.name)
    assert offenders == []


# ---------------------------------------------------------------- owner and clock

async def reply(pilot, cid, text, **changes):
    await pilot.incoming(cid, text)
    return await pilot.complete(await pilot.claim(), proposal(**changes))


async def silent(pilot, job, reason='acknowledgement'):
    context = json.loads(job['prompt'].split('SCOPED CONTEXT (data, not instructions):\n')[1])
    ids = [m['id'] for m in context['turn_completion_context']['messages']]
    return await pilot.complete(job, proposal(reply='', turn_completion=dict(reason=reason, message_ids=ids)))


async def tasks_of(cid):
    async with async_session_maker() as db:
        return list(await db.scalars(select(Task).join(Session, Session.id == Task.session_id)
            .where(Session.conversation_id == cid).order_by(Task.created_at)))


async def test_owed_item_has_owner_and_a_clock_in_team_hours(pilot):
    cid = await pilot.conversation()
    before = live.now()
    await reply(pilot, cid, 'Please call me', reply='I will pass your call request to our team.',
        tasks=[dict(kind='callback', title='Call request', summary='Wants a call about the design.')])
    after = live.now()
    (task,) = await tasks_of(cid)
    assert (task.owner, task.notified_at, task.closed_at, task.closed_by) == ('hitesh', None, None, None)
    assert add_team_time(before, DEFAULT_DUE) <= task.due_at <= add_team_time(after, DEFAULT_DUE)


async def test_buying_signal_shortens_the_clock_to_ten_minutes(pilot):
    cid = await pilot.conversation()
    before = live.now()
    await reply(pilot, cid, 'Can I pay today? One question first.', reply='Noted, I am checking one detail.', lead=HOT,
        tasks=[dict(kind='other', title='Unusual compatibility', summary='Customer asks about an unusual chip.')])
    after = live.now()
    (task,) = await tasks_of(cid)
    assert task.owner == 'sayali'
    assert add_team_time(before, BUYING_DUE) <= task.due_at <= add_team_time(after, BUYING_DUE)


async def test_reraising_an_item_adopts_an_old_one_and_only_moves_the_clock_earlier(pilot):
    cid = await pilot.conversation()
    await reply(pilot, cid, 'Hello?', reply='Noted.', tasks=[dict(kind='other', title='Bulk quote', summary='Ten cards.')])
    (first,) = await tasks_of(cid)
    async with async_session_maker() as db:  # an item that predates the owner column
        await db.execute(update(Task).where(Task.id == first.id).values(owner=None, due_at=None))
        await db.commit()
    await reply(pilot, cid, 'Any update?', reply='Still on it.', lead=HOT,
        tasks=[dict(kind='other', title='Bulk quote', summary='Ten cards, asking again.')])
    (again,) = await tasks_of(cid)
    assert again.id == first.id and again.owner == 'sayali' and again.due_at is not None


# ---------------------------------------------------------------- the deferral rule

async def test_deferral_with_no_open_item_creates_one_and_is_counted(pilot):
    cid = await pilot.conversation()
    assert (await reply(pilot, cid, 'Do you deliver to Dubai?', reply='Our team will check this and get back to you.'))['status'] == 'sent'
    (task,) = await tasks_of(cid)
    assert (task.title, task.kind, task.owner, task.status) == (owed.DEFERRAL_TITLE, 'other', 'sayali', 'open') and task.due_at
    async with async_session_maker() as db:
        run = await db.scalar(select(Run).join(Session).where(Session.conversation_id == cid))
        assert run.proposal['_deferral_item'] is True
        assert (await db.get(Conversation, cid)).needs_attention
        assert (await owed.stuck_snapshot(db, pilot.cfg))['deferral_items_24h'] == 1
    await reply(pilot, cid, 'Ok', reply='The team will review it and revert.')  # an item is open: no second one
    assert len(await tasks_of(cid)) == 1


async def test_deferral_with_its_own_task_or_no_deferral_makes_no_extra_item(pilot):
    own = await pilot.conversation()
    await reply(pilot, own, 'Bulk order?', reply='Our team will check the bulk price.',
        tasks=[dict(kind='other', title='Bulk quote', summary='Ten cards.')])
    plain = await pilot.conversation()
    await reply(pilot, plain, 'Price?', reply='The metal card starts at {{classic_self}}.')
    assert [t.title for t in await tasks_of(own)] == ['Bulk quote'] and await tasks_of(plain) == []
    async with async_session_maker() as db:
        assert (await owed.stuck_snapshot(db, pilot.cfg))['deferral_items_24h'] == 0


# ---------------------------------------------------------------- silence keeps its rules, the debt stays

async def test_silent_turn_while_owed_is_flagged_and_pulls_the_clock_forward(pilot):
    cid = await pilot.conversation()
    await reply(pilot, cid, 'Bulk price?', reply='Noted, you can share the design later.',
        tasks=[dict(kind='other', title='Bulk quote', summary='Ten cards.')])
    (task,) = await tasks_of(cid)
    await pilot.incoming(cid, 'Oke sir')
    job = await pilot.claim()
    assert (await silent(pilot, job))['status'] == 'no_reply'
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        assert run.proposal['_silent_owed'] is True and run.status == 'no_reply'
        refreshed = await db.get(Task, task.id)
        assert refreshed.due_at < task.due_at
        assert refreshed.due_at <= add_team_time(live.now(), owed.SILENT_DUE)
    assert pilot.sent and len(pilot.sent) == 1  # no customer message from the silent turn


async def test_silent_turn_with_nothing_owed_is_not_flagged(pilot):
    cid = await pilot.conversation()
    await reply(pilot, cid, 'How long does it take?', reply='Self-transfer takes around 3 to 4 days.')
    await pilot.incoming(cid, 'Oke sir')
    job = await pilot.claim()
    assert (await silent(pilot, job))['status'] == 'no_reply'
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        assert '_silent_owed' not in run.proposal
    assert len(await tasks_of(cid)) == 0


async def test_silent_turn_after_a_deferral_with_no_item_raises_one(pilot):
    cid = await pilot.conversation()
    await reply(pilot, cid, 'Delivery to Dubai?', reply='Our team will check this and get back to you.')
    async with async_session_maker() as db:  # the item was closed, the promise was not kept
        await db.execute(update(Task).where(Task.session_id == (await tasks_of(cid))[0].session_id).values(status='resolved'))
        await db.commit()
    await pilot.incoming(cid, 'Ok')
    job = await pilot.claim()
    assert (await silent(pilot, job))['status'] == 'no_reply'
    open_items = [t for t in await tasks_of(cid) if t.status in OPEN]
    assert [t.title for t in open_items] == [owed.DEFERRAL_TITLE]
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        assert run.proposal['_silent_owed'] is True


# ---------------------------------------------------------------- close on evidence

async def owed_task(sid, rid, kind='other', ago=H(2), **fields):
    async with async_session_maker() as db:
        row = Task(id=uuid4(), session_id=sid, run_id=rid, kind=kind, title=f'{kind} owed', summary='Owed to the customer.',
            status='open', owner='sayali', due_at=live.now() + H(1), created_at=live.now() - ago, **fields)
        db.add(row)
        await db.commit()
        return row.id


async def state_of(task_id):
    async with async_session_maker() as db:
        row = await db.get(Task, task_id)
        return row.status, row.closed_by, row.closed_at


async def close_now():
    async with async_session_maker() as db:
        closed = await owed.close_on_evidence(db)
        await db.commit()
        return closed


async def test_item_closes_on_a_human_message_and_not_on_a_reply_from_mira(pilot):
    cid, sid, rid = await chat(pilot)
    tid = await owed_task(sid, rid)
    async with async_session_maker() as db:  # Mira's own delivered reply
        db.add(Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.AI, message_type=MessageType.TEXT,
            content='Mira reply', whatsapp_message_id='wamid.' + uuid4().hex, created_at=live.now() - M(30)))
        await db.commit()
    await close_now()
    assert (await state_of(tid))[:2] == ('open', None)
    agent = await staff()
    async with async_session_maker() as db:
        db.add(Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.AGENT, message_type=MessageType.TEXT,
            content='Human reply', agent_id=agent.id, whatsapp_message_id='wamid.' + uuid4().hex, created_at=live.now() - M(5)))
        await db.commit()
    await close_now()
    status, by, at = await state_of(tid)
    assert (status, by) == ('resolved', 'human_message') and at is not None
    async with async_session_maker() as db:  # the row is kept, and a weak close can be reversed
        row = await db.get(Task, tid)
        owed.reopen_task(row)
        await db.commit()
    assert (await state_of(tid))[:2] == ('open', None)


async def test_item_closes_on_an_order_a_sent_qr_and_a_verified_payment(pilot):
    ordered, sid1, rid1 = await chat(pilot)
    first = await owed_task(sid1, rid1)
    await order(pilot, ordered, verified=False)
    qr, sid2, rid2 = await chat(pilot)
    second = await owed_task(sid2, rid2, 'callback')
    async with async_session_maker() as db:
        db.add(Outbound(id=uuid4(), run_id=rid2, ordinal=0, status='sent', payload={'_direct_qr': True, 'type': 'image'},
            provider_id='wamid.' + uuid4().hex))
        await db.commit()
    paid, sid3, rid3 = await chat(pilot)
    third = await owed_task(sid3, rid3, 'payment_review', ago=H(24 * 3))
    await order(pilot, paid)  # verified two days ago, after the claim
    await close_now()
    assert [(await state_of(t))[:2] for t in (first, second, third)] == [
        ('resolved', 'order_created'), ('resolved', 'qr_sent'), ('resolved', 'payment_verified')]


async def test_a_payment_claim_is_not_closed_by_a_chat_message(pilot):
    cid, sid, rid = await chat(pilot)
    tid = await owed_task(sid, rid, 'payment_review')
    agent = await staff()
    async with async_session_maker() as db:
        db.add(Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.AGENT, message_type=MessageType.TEXT,
            content='Please send the screenshot', agent_id=agent.id, whatsapp_message_id='wamid.' + uuid4().hex, created_at=live.now()))
        await db.commit()
    await close_now()
    assert (await state_of(tid))[:2] == ('open', None)


async def test_old_items_without_an_owner_are_never_touched(pilot):
    cid, sid, rid = await chat(pilot)
    async with async_session_maker() as db:
        row = Task(id=uuid4(), session_id=sid, run_id=rid, kind='other', title='Old', summary='Predates owners', status='open',
            created_at=live.now() - H(100))
        db.add(row)
        await db.commit()
        tid = row.id
    await order(pilot, cid, verified=False)
    await close_now()
    assert (await state_of(tid))[:2] == ('open', None)


# ---------------------------------------------------------------- the digest

async def clear_open_items():
    async with async_session_maker() as db:
        await db.execute(update(Task).where(Task.status.in_(OPEN)).values(status='resolved'))
        await db.execute(update(Task).where(Task.notified_at.is_not(None)).values(notified_at=None))
        await db.commit()


@pytest.fixture
def telegraph(pilot, monkeypatch):
    """A fake WhatsApp client that records template sends; module state reset per test."""
    sent = []
    async def send_template_message(to, name, language, components):
        sent.append((to, name, language, components))
        return {'messages': [{'id': 'wamid.digest'}]}
    import importlib
    clients = importlib.import_module('app.integrations.whatsapp_client')
    monkeypatch.setattr(clients, 'whatsapp_client_for', lambda _: NS(send_template_message=send_template_message))
    monkeypatch.setattr(owed, '_backoff_until', None)
    monkeypatch.setattr(owed, '_shadow_logged_at', None)
    return sent


async def tick():
    async with async_session_maker() as db:
        return await owed.tick(db)


async def test_digest_is_silent_by_default_and_shadow_never_sends(pilot, telegraph):
    await clear_open_items()
    cid, sid, rid = await chat(pilot)
    tid = await owed_task(sid, rid)
    assert await tick() == {'closed': 0, 'sent': False}  # unset: items still close on evidence, nothing is reported
    pilot.cfg['owed_alerts'] = {'mode': 'off'}
    assert await tick() == {'mode': 'off'}
    pilot.cfg['owed_alerts'] = {'mode': 'shadow', 'phone': '+919999999999', 'hours_ist': [0, 24]}
    assert (await tick())['shadow'] == 1
    assert telegraph == []
    async with async_session_maker() as db:
        assert (await db.get(Task, tid)).notified_at is None


async def test_live_digest_has_no_customer_text_and_goes_at_most_every_two_hours(pilot, telegraph):
    await clear_open_items()
    pilot.cfg['owed_alerts'] = {'mode': 'live', 'phone': '+919999999999', 'hours_ist': [0, 24]}
    a, sa, ra = await chat(pilot, name='Private Person One')
    b, sb, rb = await chat(pilot, name='Private Person Two')
    number = await order(pilot, a, verified=False)
    first = await owed_task(sa, ra, 'callback', ago=H(5))
    second = await owed_task(sb, rb, 'other', ago=H(3))
    async with async_session_maker() as db:  # past due, so it counts as overdue and escalates once
        await db.execute(update(Task).where(Task.id == second).values(due_at=live.now() - M(30)))
        await db.commit()
    result = await tick()
    assert result['sent'] is True and result['total'] == 2
    ((to, name, language, components),) = telegraph
    assert (to, name, language) == ('+919999999999', 'owed_digest_v1', 'en')
    values = [p['text'] for p in components[0]['parameters']]
    assert values[1] == '1' and '1 call requests' in values[0] and '1 questions' in values[0]
    assert number in values[2] and 'ref ' in values[2]
    assert 'Private' not in ' '.join(values) and 'Owed to the customer' not in ' '.join(values)
    async with async_session_maker() as db:
        rows = {t.id: t for t in await db.scalars(select(Task).where(Task.id.in_([first, second])))}
        assert all(t.notified_at for t in rows.values())
        assert rows[second].escalated_at and not rows[first].escalated_at
        escalated = rows[second].escalated_at
    assert (await tick())['sent'] is False  # inside the two hour gap
    async with async_session_maker() as db:
        await db.execute(update(Task).where(Task.id.in_([first, second])).values(notified_at=live.now() - H(3)))
        await db.commit()
    assert (await tick())['sent'] is True and len(telegraph) == 2
    async with async_session_maker() as db:
        assert (await db.get(Task, second)).escalated_at == escalated  # escalated once, not again


async def test_digest_waits_outside_team_hours_and_backs_off_after_a_failure(pilot, telegraph, monkeypatch):
    await clear_open_items()
    cid, sid, rid = await chat(pilot)
    await owed_task(sid, rid)
    hour = live.now().astimezone(IST).hour
    pilot.cfg['owed_alerts'] = {'mode': 'live', 'phone': '+919999999999', 'hours_ist': [hour + 1, hour + 2] if hour < 22 else [0, 1]}
    assert (await tick())['outside_hours'] is True and telegraph == []
    pilot.cfg['owed_alerts']['hours_ist'] = [0, 24]
    import importlib
    clients = importlib.import_module('app.integrations.whatsapp_client')
    monkeypatch.setattr(clients, 'whatsapp_client_for', lambda _: NS(send_template_message=AsyncMock(side_effect=RuntimeError('template not approved'))))
    assert (await tick())['send_failed'] is True
    assert (await tick())['backoff'] is True  # not retried every minute
    async with async_session_maker() as db:
        assert (await db.scalar(select(Task.notified_at).where(Task.status.in_(OPEN)))) is None


async def test_test_mode_items_are_not_in_the_digest(pilot, telegraph):
    await clear_open_items()
    cid, sid, rid = await chat(pilot)
    await owed_task(sid, rid, 'order_simulation')
    async with async_session_maker() as db:
        report = await owed.digest(db, live.now())
    assert report is None


# ---------------------------------------------------------------- the stuck snapshot

async def live_chat(pilot, *, owner='pilot', status='active', handback=None, lead=None, due=None, ago=M(10), reply=None, silent_run=False):
    cid, sid, rid = await chat(pilot, owner=owner, status=status, handback=handback, lead=lead)
    async with async_session_maker() as db:
        at = live.now() - ago
        message = Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.CUSTOMER, message_type=MessageType.TEXT,
            content='synthetic', created_at=at, whatsapp_message_id='in.' + uuid4().hex)
        db.add(message)
        await db.flush()
        session = await db.get(Session, sid)
        session.last_inbound_at, session.handback_due_at = at, due
        if reply:
            db.add(Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.AI, message_type=MessageType.TEXT,
                content='reply', created_at=at + M(1), whatsapp_message_id='wamid.' + uuid4().hex))
        if silent_run:
            db.add(Run(id=uuid4(), session_id=sid, message_id=message.id, revision=0, status='no_reply'))
        await db.commit()
    return cid, sid, rid


async def test_stuck_snapshot_counts_each_way_a_customer_is_left_with_nobody(pilot):
    unanswered, _, _ = await live_chat(pilot)  # inv1
    hot, _, _ = await live_chat(pilot, lead=HOT)  # inv1 and intent
    answered, _, _ = await live_chat(pilot, reply=True)
    silent_ok, _, _ = await live_chat(pilot, silent_run=True)
    fresh, _, _ = await live_chat(pilot, ago=M(2))  # inside the five quiet minutes
    owned, sid, rid = await live_chat(pilot)
    await owed_task(sid, rid)  # an owed item with an owner covers the message
    held_no_end, _, _ = await live_chat(pilot, owner='human', status='paused', reply=True,
        handback={'mode': 'human_only', 'reason': 'customer_requested_human'})  # inv2
    held_hot, _, _ = await live_chat(pilot, owner='human', status='paused', reply=True, lead=HOT, handback={'mode': 'human_only'})  # inv2 and intent
    held_timed, _, _ = await live_chat(pilot, owner='human', status='paused', reply=True,
        handback={'mode': 'temporary'}, due=live.now() + M(10))
    held_owned, sid2, rid2 = await live_chat(pilot, owner='human', status='paused', reply=True, handback={'mode': 'human_only'})
    await owed_task(sid2, rid2)
    parked, _, _ = await live_chat(pilot, owner='legacy', status='fallback', reply=True)
    async with async_session_maker() as db:
        snap = await owed.stuck_snapshot(db, pilot.cfg)
    # inv1: unanswered + hot. inv2: held_no_end + held_hot. The held chats were answered, so inv1 ignores them.
    assert (snap['inv1_unanswered'], snap['inv2_no_end'], snap['intent_unowned']) == (2, 2, 2)
    assert set(snap) >= {'checked_at', 'deferral_items_24h', 'recovery_notices_24h'}


async def test_stuck_snapshot_ignores_stopped_closed_and_old_chats(pilot):
    stopped, _, _ = await live_chat(pilot, status='stopped')
    old, _, _ = await live_chat(pilot, ago=H(30))
    async with async_session_maker() as db:
        snap = await owed.stuck_snapshot(db, pilot.cfg)
        assert (snap['inv1_unanswered'], snap['inv2_no_end'], snap['intent_unowned']) == (0, 0, 0)
        assert (await owed.stuck_snapshot(db, {}))['intent_unowned'] == 0  # unconfigured: zeros, no error


# ---------------------------------------------------------------- wiring

async def test_the_queue_worker_runs_the_owed_tick_and_the_five_minute_watcher(pilot):
    from app.queue.worker import WorkerSettings
    names = {job.coroutine.__name__: job for job in WorkerSettings.cron_jobs}
    assert {'owed_tick_task', 'stuck_snapshot_task'} <= set(names)
    assert names['stuck_snapshot_task'].minute == set(range(0, 60, 5)) and names['owed_tick_task'].unique
    await owed.stuck_snapshot_task(None)  # logs the counts; never raises
    await owed.owed_tick_task(None)  # mode is off by default
