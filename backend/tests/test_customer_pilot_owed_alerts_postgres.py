"""Per-person owed-item alerts: routing, hours, one reminder, the Done tap, staff numbers kept out of Mira,
and the four modes. Disposable PostgreSQL only; Meta is a fake and every number is synthetic."""
import importlib
from datetime import datetime, timedelta
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
import pytest_asyncio
import structlog
import structlog.testing
from sqlalchemy import select, update

from app.api.webhooks import whatsapp as webhook
from app.core.database import async_session_maker
from app.models import Conversation, Customer, Message, MessageType, SenderType
from app.models.customer_pilot import PilotTask as Task
from app.models.order import Order
from app.schemas.message import WhatsAppWebhookPayload
from app.services import customer_pilot as live, customer_pilot_owed as owed, customer_pilot_owed_alerts as alerts
from app.services import qualification_live
from app.services.customer_pilot_tasks import IST, OPEN, owner_for
from app.services.whatsapp_service import WhatsAppService
from test_customer_pilot_postgres import pilot, _ISOLATED  # noqa: F401
from test_mira_desk_postgres import H, M, chat, order, staff

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable *_customer_pilot_test database only')]

PEOPLE = {'sayali': '+919100000001', 'hitesh': '+919100000002', 'piyush': '+919100000003'}
FOUNDER = '+919100000009'
HOURS = [10, 21]


def at_ist(day, hour, minute=0):
    return datetime(2026, 11, day, hour, minute, tzinfo=IST)


class Fake:
    """Stands in for the Meta client; records what would have gone out."""
    def __init__(self, st):
        self.st = st

    async def send_template_message(self, to, template_name, language_code='en', components=None):
        if self.st.fail:
            raise self.st.fail
        self.st.log.append(('template', to, template_name, language_code, components))
        return {'messages': [{'id': 'wamid.' + uuid4().hex}]}

    async def send_text_message(self, to, message, **kwargs):
        self.st.log.append(('text', to, message))
        return {'messages': [{'id': 'wamid.' + uuid4().hex}]}


@pytest_asyncio.fixture
async def env(pilot, monkeypatch):
    st = pilot
    st.log, st.fail, st.clock = [], None, at_ist(2, 12)
    monkeypatch.setattr(owed, 'now', lambda: st.clock.astimezone(live.now().tzinfo))
    monkeypatch.setattr(alerts, 'whatsapp_client_for', lambda channel: Fake(st))
    monkeypatch.setattr(alerts, '_backoff_until', None)
    monkeypatch.setattr(alerts, '_failures', {})
    monkeypatch.setattr(alerts, '_shadow_seen', set())
    monkeypatch.setattr(alerts, '_hinted', {})
    st.cfg['owed_alerts'] = {'mode': 'live', 'hours_ist': HOURS, 'people': dict(PEOPLE)}
    async with async_session_maker() as db:  # items other suites left behind must not join this lane
        await db.execute(update(Task).where(Task.status.in_(OPEN)).values(status='resolved'))
        await db.commit()
    return st


def sent(st):
    return [entry for entry in st.log if entry[0] == 'template']


def said(st):
    return [entry for entry in st.log if entry[0] == 'text']


def values(entry):
    return [p['text'] for p in entry[4][0]['parameters']]


async def item(st, *, kind='other', owner=None, ago=H(2), due_in=H(1), status='open', title=None, summary='Owed to the customer.', **fields):
    cid, sid, rid = await chat(st)
    async with async_session_maker() as db:
        row = Task(id=uuid4(), session_id=sid, run_id=rid, kind=kind, title=title or f'{kind} owed', summary=summary, status=status,
            owner=owner or owner_for(kind), due_at=st.clock + due_in, created_at=st.clock - ago, **fields)
        db.add(row)
        await db.commit()
        phone = await db.scalar(select(Customer.phone).join(Conversation, Conversation.customer_id == Customer.id).where(Conversation.id == cid))
        return NS(id=row.id, cid=cid, sid=sid, rid=rid, phone=phone)


async def row(task):
    async with async_session_maker() as db:
        return await db.get(Task, task.id, populate_existing=True)


async def tick():
    async with async_session_maker() as db:
        return await owed.tick(db)


# ---------------------------------------------------------------- routing (pure)

async def test_routing_by_owner_with_sayali_fallback_and_father_escalated_to_the_founder():
    people = alerts.people_of({'people': PEOPLE})
    assert alerts.route(people, 'hitesh') == ('hitesh', PEOPLE['hitesh'])
    assert alerts.route(people, 'piyush') == ('piyush', PEOPLE['piyush'])
    assert alerts.route(people, 'sayali') == ('sayali', PEOPLE['sayali'])
    assert alerts.route(people, 'founder') == ('sayali', PEOPLE['sayali'])
    assert alerts.route(people, 'someone_new') == ('sayali', PEOPLE['sayali'])
    # The approver is never alerted directly; his items go to the founder, here (no founder number) to the fallback.
    assert alerts.route(people, 'father') == ('sayali', PEOPLE['sayali']) == alerts.route(people, 'Father')
    with_founder = alerts.recipients({'people': PEOPLE, 'founder_phone': '+91 91000 00009'})
    assert alerts.route(with_founder, 'father') == ('founder', FOUNDER) == alerts.route(with_founder, 'founder')
    assert alerts.people_of({'people': PEOPLE, 'founder_phone': FOUNDER}) == PEOPLE  # send-only: not a staff number
    assert alerts.recipients({'people': {**PEOPLE, 'founder': '+919100000008'}, 'founder_phone': FOUNDER})['founder'] == '+919100000008'
    assert alerts.recipients({'people': PEOPLE, 'founder_phone': 'not a number'}) == PEOPLE
    assert alerts.route(people, None) is None
    only_sayali = alerts.people_of({'people': {'sayali': PEOPLE['sayali']}})
    assert alerts.route(only_sayali, 'piyush') == ('sayali', PEOPLE['sayali'])  # no number of their own
    assert alerts.route(alerts.people_of({'people': {'hitesh': PEOPLE['hitesh']}}), 'piyush') is None  # nobody to fall back to


async def test_people_config_ignores_bad_entries():
    assert alerts.people_of({}) == {} and alerts.people_of({'people': 'x'}) == {} and alerts.people_of(None) == {}
    people = alerts.people_of({'people': {'sayali': '+91 91000 00001', 'hitesh': 'not a number', 'piyush': '', 'Bad Name!': '+919100000009', 'a': None}})
    assert people == {'sayali': '+919100000001'}


async def test_alert_text_is_short_flat_and_marks_the_reminder():
    task = NS(title='Customer requested a call', summary='Wants a call about the design.\nLatest request (run 123): more text', due_at=None)
    assert alerts.what_to_do(task, 'new') == 'Customer requested a call. Wants a call about the design.'
    assert alerts.what_to_do(task, 'overdue').startswith('Overdue: ')
    long = NS(title='T' * 100, summary=('word ' * 200).strip(), due_at=None)
    text = alerts.what_to_do(long, 'new')
    assert len(text) <= 180 and '\n' not in text and text.endswith('...')
    repeated = NS(title='Call the customer', summary='Call the customer about the preview. Then more.', due_at=None)
    assert alerts.what_to_do(repeated, 'new') == 'Call the customer'  # the summary only repeats the title
    assert alerts.what_to_do(NS(title='', summary='', due_at=None), 'new')


# ---------------------------------------------------------------- one alert per item, to the right person

async def test_each_item_goes_once_to_its_owner_with_a_done_button(env):
    order_chat = await item(env, kind='callback', title='Customer requested a call', summary='Wants a call about the design.')
    number = await order(env, order_chat.cid, verified=False)
    async with async_session_maker() as db:  # an order raised after the item would close it; this one came first
        await db.execute(update(Order).where(Order.order_number == number).values(created_at=env.clock - H(24)))
        await db.commit()
    designer = await item(env, kind='design_review')
    founder = await item(env, kind='damage_loss')
    father = await item(env, kind='payment_review', ago=H(1))  # inside its escalation grace
    plain = await item(env, kind='other')
    result = await tick()
    assert result['sent'] is True and result['alerts'] == 4
    by_phone = {}
    for entry in sent(env):
        by_phone.setdefault(entry[1], []).append(entry)
    assert sorted(by_phone) == sorted([PEOPLE['hitesh'], PEOPLE['piyush'], PEOPLE['sayali']])
    assert len(by_phone[PEOPLE['sayali']]) == 2  # founder fallback + the plain item
    ((_, to, name, language, components),) = by_phone[PEOPLE['hitesh']]
    assert (name, language) == ('owed_item_v1', 'en')
    what, customer_phone, order_number, due = values(by_phone[PEOPLE['hitesh']][0])
    assert what == 'Customer requested a call. Wants a call about the design.'
    assert customer_phone == order_chat.phone and customer_phone.startswith('+91') and order_number == number
    assert due == '2 Nov, 1:00 PM IST'
    assert components[1] == {'type': 'button', 'sub_type': 'quick_reply', 'index': '0',
        'parameters': [{'type': 'payload', 'payload': f'owed_done:{order_chat.id}'}]}
    no_order = [values(e) for e in by_phone[PEOPLE['piyush']]][0]
    assert no_order[2] == 'no order yet'
    assert (await row(father)).notified_at is None  # payment approval has its own flow first
    for task in (order_chat, designer, founder, plain):
        assert (await row(task)).notified_at is not None
    assert (await tick())['sent'] is False and len(sent(env)) == 4  # not again


async def test_no_people_means_nothing_is_sent(env):
    env.cfg['owed_alerts'] = {'mode': 'live', 'hours_ist': HOURS}
    task = await item(env)
    assert (await tick())['no_people'] is True
    assert sent(env) == [] and (await row(task)).notified_at is None


async def test_old_items_and_items_before_since_are_not_sent_as_new(env):
    old = await item(env, ago=H(60))
    before = await item(env, ago=H(5))
    fresh = await item(env, ago=H(1))
    env.cfg['owed_alerts']['since'] = (env.clock - H(2)).isoformat()
    await tick()
    assert [(await row(t)).notified_at is not None for t in (old, before, fresh)] == [False, False, True]


async def test_a_busy_backlog_is_spread_over_ticks(env):
    for _ in range(7):
        await item(env)
    assert (await tick())['alerts'] == alerts.MAX_PER_TICK
    assert (await tick())['alerts'] == 2
    assert (await tick())['sent'] is False


# ---------------------------------------------------------------- hours

async def test_nothing_is_sent_outside_team_hours_and_it_goes_when_the_window_opens(env):
    env.clock = at_ist(2, 21, 30)
    task = await item(env, ago=M(20), due_in=M(40))
    assert (await tick())['outside_hours'] is True and sent(env) == []
    env.clock = at_ist(3, 4)
    assert (await tick())['outside_hours'] is True and sent(env) == []
    env.clock = at_ist(3, 9, 59)
    assert (await tick())['outside_hours'] is True
    env.clock = at_ist(3, 10)
    assert (await tick())['alerts'] == 1
    assert len(sent(env)) == 1 and (await row(task)).notified_at is not None


async def test_an_item_created_in_hours_goes_on_the_next_tick(env):
    env.clock = at_ist(2, 10, 5)
    await item(env, ago=M(1))
    assert (await tick())['alerts'] == 1


# ---------------------------------------------------------------- exactly one reminder

async def test_one_reminder_after_due_and_never_more(env):
    task = await item(env, ago=M(10), due_in=M(30))
    await tick()
    assert len(sent(env)) == 1 and values(sent(env)[0])[0].startswith('Overdue') is False
    env.clock = at_ist(2, 12, 20)
    await tick()
    assert len(sent(env)) == 1  # not due yet
    env.clock = at_ist(2, 12, 31)
    assert (await tick())['alerts'] == 1
    reminder = sent(env)[1]
    assert values(reminder)[0].startswith('Overdue: ') and reminder[1] == PEOPLE['sayali']
    assert reminder[4][1]['parameters'][0]['payload'] == f'owed_done:{task.id}'
    for clock in (at_ist(2, 13), at_ist(2, 20), at_ist(3, 11), at_ist(5, 15)):
        env.clock = clock
        await tick()
    assert len(sent(env)) == 2
    saved = await row(task)
    assert saved.notified_at and saved.escalated_at and saved.escalated_at > saved.notified_at


async def test_the_reminder_waits_for_team_hours(env):
    env.clock = at_ist(2, 19)
    task = await item(env, ago=M(5), due_in=M(110))  # due 20:50
    await tick()
    env.clock = at_ist(2, 21, 30)
    assert (await tick())['outside_hours'] is True and len(sent(env)) == 1
    env.clock = at_ist(3, 10)
    await tick()
    assert len(sent(env)) == 2 and (await row(task)).escalated_at is not None


async def test_an_item_closed_after_the_alert_gets_no_reminder(env):
    task = await item(env, ago=M(10), due_in=M(30))
    await tick()
    async with async_session_maker() as db:
        await db.execute(update(Task).where(Task.id == task.id).values(status='resolved'))
        await db.commit()
    env.clock = at_ist(2, 14)
    await tick()
    assert len(sent(env)) == 1


async def test_a_reminder_keeps_a_gap_after_the_first_alert(env):
    task = await item(env, ago=H(3), due_in=-H(1))  # already late when first alerted
    await tick()
    assert len(sent(env)) == 1
    env.clock += M(10)
    await tick()
    assert len(sent(env)) == 1
    env.clock += M(25)
    await tick()
    assert len(sent(env)) == 2 and (await row(task)).escalated_at is not None


# ---------------------------------------------------------------- closed before sending

async def test_an_item_closed_on_evidence_before_sending_is_never_sent(env):
    task = await item(env, ago=H(2))
    agent = await staff()
    async with async_session_maker() as db:  # a person already answered the customer
        db.add(Message(id=uuid4(), conversation_id=task.cid, sender_type=SenderType.AGENT, message_type=MessageType.TEXT,
            content='Human reply', agent_id=agent.id, whatsapp_message_id='wamid.' + uuid4().hex, created_at=env.clock - M(5)))
        await db.commit()
    result = await tick()
    assert result['closed'] == 1 and result['sent'] is False and sent(env) == []
    saved = await row(task)
    assert (saved.status, saved.closed_by, saved.notified_at) == ('resolved', 'human_message', None)


async def test_resolved_not_owed_and_ownerless_items_are_not_sent(env):
    await item(env, status='resolved')
    await item(env, kind='order_simulation')
    ownerless = await item(env)
    async with async_session_maker() as db:
        await db.execute(update(Task).where(Task.id == ownerless.id).values(owner=None))
        await db.commit()
    assert (await tick())['sent'] is False and sent(env) == []


# ---------------------------------------------------------------- modes

async def test_modes_off_close_shadow_and_live(env):
    task = await item(env)
    agent = await staff()
    answered = await item(env)
    async with async_session_maker() as db:
        db.add(Message(id=uuid4(), conversation_id=answered.cid, sender_type=SenderType.AGENT, message_type=MessageType.TEXT,
            content='Human reply', agent_id=agent.id, whatsapp_message_id='wamid.' + uuid4().hex, created_at=env.clock - M(5)))
        await db.commit()
    env.cfg['owed_alerts']['mode'] = 'off'
    assert await tick() == {'mode': 'off'}
    assert (await row(answered)).status == 'open'  # off stops the tick altogether
    del env.cfg['owed_alerts']['mode']  # unset behaves as close
    assert await tick() == {'closed': 1, 'sent': False}
    assert (await row(answered)).status == 'resolved' and sent(env) == [] and (await row(task)).notified_at is None
    env.cfg['owed_alerts']['mode'] = 'bogus'
    assert await tick() == {'closed': 0, 'sent': False}
    env.cfg['owed_alerts']['mode'] = 'shadow'
    with structlog.testing.capture_logs() as logs:
        result = await tick()
        await tick()
    assert result['shadow'] == 1 and sent(env) == [] and (await row(task)).notified_at is None
    shadow = [entry for entry in logs if entry['event'] == 'owed_alert_shadow']
    assert len(shadow) == 1  # logged once per item and stage, not every minute
    assert shadow[0]['person'] == 'sayali' and not any(digits in str(logs) for digits in ('91000000', 'wamid'))
    env.cfg['owed_alerts']['mode'] = 'live'
    assert (await tick())['alerts'] == 1 and len(sent(env)) == 1


# ---------------------------------------------------------------- failures

async def test_a_failed_send_gives_the_claim_back_and_retries_after_the_backoff(env):
    a, b = await item(env), await item(env)
    env.fail = RuntimeError('template not approved')
    result = await tick()
    assert result['send_failed'] is True and sent(env) == []
    assert [(await row(t)).notified_at for t in (a, b)] == [None, None]
    assert (await tick())['backoff'] is True  # not retried every minute
    env.fail = None
    env.clock += M(11)
    assert (await tick())['alerts'] == 2
    assert [bool((await row(t)).notified_at) for t in (a, b)] == [True, True]


async def test_an_item_that_keeps_failing_is_left_alone(env):
    task = await item(env)
    env.fail = RuntimeError('rejected')
    for _ in range(alerts.MAX_ATTEMPTS + 2):
        await tick()
        env.clock += M(11)
    env.fail = None
    await tick()
    assert sent(env) == [] and (await row(task)).notified_at is None


# ---------------------------------------------------------------- the Done tap

def tap_message(sender, message_id=None):
    return NS(id=message_id or 'wamid.tap.' + uuid4().hex, from_=sender.lstrip('+'), timestamp='1', type='button')


async def channel(st):
    from app.models import Channel
    async with async_session_maker() as db:
        return await db.get(Channel, st.channel_id)


async def tap(st, task_id, sender, *, payload=None):
    return await alerts.intercept(tap_message(sender), {'reply_id': payload or f'owed_done:{task_id}'}, await channel(st))


async def test_done_from_the_owner_closes_the_item_and_replies(env):
    task = await item(env, kind='callback')
    await tick()
    env.clock = at_ist(2, 14, 5)
    assert await tap(env, task.id, PEOPLE['hitesh']) is True
    saved = await row(task)
    assert (saved.status, saved.closed_by) == ('resolved', 'done:hitesh') and saved.closed_at is not None
    assert 'Hitesh' in saved.resolution_note and '2 Nov, 2:05 PM' in saved.resolution_note
    assert said(env) == [('text', PEOPLE['hitesh'].lstrip('+'), '✅ Done')]
    env.clock = at_ist(2, 20)
    await tick()
    assert len(sent(env)) == 1  # closed, so no reminder


async def test_done_for_a_fallback_owner_comes_from_sayali(env):
    task = await item(env, kind='damage_loss')  # owner 'founder', alerted to sayali
    await tick()
    assert sent(env)[0][1] == PEOPLE['sayali']
    await tap(env, task.id, PEOPLE['sayali'])
    assert (await row(task)).closed_by == 'done:sayali'


@pytest.mark.parametrize('who', ['other_staff', 'stranger', 'founder_owner_for_hitesh_item'])
async def test_done_from_anyone_but_the_owners_number_changes_nothing(env, who):
    task = await item(env, kind='callback')  # owner hitesh
    await tick()
    sender = {'other_staff': PEOPLE['sayali'], 'stranger': '+919800000099', 'founder_owner_for_hitesh_item': PEOPLE['piyush']}[who]
    assert await tap(env, task.id, sender) is True  # consumed either way
    saved = await row(task)
    assert (saved.status, saved.closed_at, saved.closed_by) == ('open', None, None)
    assert said(env) == []


async def test_done_for_unknown_malformed_father_and_closed_items_changes_nothing(env):
    env.cfg['owed_alerts']['founder_phone'] = FOUNDER  # the father item is the founder's, not sayali's
    assert await tap(env, uuid4(), PEOPLE['sayali']) is True
    assert await tap(env, None, PEOPLE['sayali'], payload='owed_done:not-a-uuid') is True
    father = await item(env, kind='payment_review')
    await tap(env, father.id, PEOPLE['sayali'])
    assert (await row(father)).status == 'open'
    closed = await item(env, kind='callback')
    async with async_session_maker() as db:
        await db.execute(update(Task).where(Task.id == closed.id).values(status='resolved', closed_by='staff'))
        await db.commit()
    await tap(env, closed.id, PEOPLE['hitesh'])
    saved = await row(closed)
    assert (saved.status, saved.closed_by) == ('resolved', 'staff')
    assert [t[2] for t in said(env)] == ['This one is already closed. Nothing changed.']


async def test_a_repeated_done_tap_is_harmless(env):
    task = await item(env, kind='callback')
    await tap(env, task.id, PEOPLE['hitesh'])
    first = await row(task)
    await tap(env, task.id, PEOPLE['hitesh'])
    again = await row(task)
    assert (again.closed_at, again.closed_by, again.resolution_note) == (first.closed_at, first.closed_by, first.resolution_note)
    assert [t[2] for t in said(env)] == ['✅ Done', '✅ Done']


async def test_done_in_mode_off_changes_nothing_but_is_still_consumed(env):
    task = await item(env, kind='callback')
    env.cfg['owed_alerts']['mode'] = 'off'
    assert await tap(env, task.id, PEOPLE['hitesh']) is True
    assert (await row(task)).status == 'open' and said(env) == []


# ---------------------------------------------------------------- the approver's items escalate to the founder

async def test_a_father_money_item_goes_to_the_founder_after_its_grace_and_once(env):
    env.cfg['owed_alerts']['founder_phone'] = FOUNDER
    task = await item(env, kind='payment_review', ago=H(1), title='Check balance payment for CC-2611-0001',
        summary='Customer sent a balance screenshot. Match it against the bank.')
    assert (await tick())['sent'] is False and sent(env) == []
    env.clock += H(1)
    result = await tick()
    assert result['alerts'] == 1
    ((_, to, name, _, _),) = sent(env)
    assert to == FOUNDER and name == 'owed_item_v1'
    assert values(sent(env)[0])[0] == 'Check balance payment for CC-2611-0001. Customer sent a balance screenshot.'
    assert (await row(task)).notified_at is not None
    await tick()
    assert len(sent(env)) == 1
    await tap(env, task.id, FOUNDER)
    saved = await row(task)
    assert (saved.status, saved.closed_by) == ('resolved', 'done:founder')


async def test_the_escalation_grace_is_configurable_and_old_items_do_not_flood(env):
    env.cfg['owed_alerts'].update(founder_phone=FOUNDER, escalate_after_minutes=0)
    fresh = await item(env, kind='payment_review', ago=timedelta(minutes=1))
    old = await item(env, kind='payment_review', ago=H(60))  # the backlog before go-live is listed, never sent
    await tick()
    assert [e[1] for e in sent(env)] == [FOUNDER]
    assert (await row(fresh)).notified_at is not None and (await row(old)).notified_at is None


async def test_a_founder_owned_item_goes_to_the_founder_number(env):
    env.cfg['owed_alerts']['founder_phone'] = FOUNDER
    task = await item(env, kind='payment_review', owner='founder', title='Approver says payment not received',
        summary='Father says the ₹1,000 payment for order CC-2611-0002 has not arrived in the bank. More.')
    await tick()
    ((_, to, _, _, _),) = sent(env)
    assert to == FOUNDER
    assert values(sent(env)[0])[0] == ('Approver says payment not received. '
        'Father says the ₹1,000 payment for order CC-2611-0002 has not arrived in the bank.')
    await tap(env, task.id, PEOPLE['sayali'])  # not the routed number
    assert (await row(task)).status == 'open'


async def test_the_founder_number_is_send_only_its_messages_still_reach_mira(env):
    env.cfg['owed_alerts']['founder_phone'] = FOUNDER
    message = NS(id='wamid.' + uuid4().hex, from_=FOUNDER.lstrip('+'), timestamp='1', type='text')
    assert await alerts.intercept(message, {'reply_id': None}, await channel(env)) is False
    assert said(env) == []
    sayali_item = await item(env, kind='other')
    assert await tap(env, sayali_item.id, FOUNDER) is True  # consumed, but not the founder's item
    assert (await row(sayali_item)).status == 'open'
    env.cfg['owed_alerts']['mode'] = 'off'
    founder_item = await item(env, kind='damage_loss')
    assert await tap(env, founder_item.id, FOUNDER) is True and (await row(founder_item)).status == 'open'


# ---------------------------------------------------------------- staff messages never reach Mira

def webhook_payload(st, phone_number_id, sender, **fields):
    message = {'from': sender, 'id': 'wamid.in.' + uuid4().hex, 'timestamp': '1767225600'} | fields
    body = {'object': 'whatsapp_business_account', 'entry': [{'id': 'w', 'changes': [{'field': 'messages', 'value': {
        'messaging_product': 'whatsapp', 'metadata': {'phone_number_id': phone_number_id, 'display_phone_number': 'x'},
        'contacts': [{'wa_id': sender, 'profile': {'name': 'Synthetic'}}], 'messages': [message]}}]}]}
    payload = WhatsAppWebhookPayload.model_validate(body)
    return payload, payload.get_messages_with_phone_number_id()


@pytest.mark.parametrize('mode', ['live', 'shadow', 'close', 'off'])
@pytest.mark.parametrize('shape', [
    dict(type='text', text={'body': 'hello Mira, are you there'}),
    dict(type='button', button={'payload': 'owed_done:' + str(uuid4()), 'text': 'Done'}),
    dict(type='button', button={'payload': 'something else', 'text': 'Yes'}),
    dict(type='interactive', interactive={'type': 'button_reply', 'button_reply': {'id': 'x', 'title': 'Yes'}}),
    dict(type='image', image={'id': 'media-1', 'mime_type': 'image/jpeg', 'sha256': 'a'})])
async def test_a_staff_number_never_becomes_a_customer_and_never_reaches_mira(env, monkeypatch, mode, shape):
    env.cfg['owed_alerts']['mode'] = mode
    pilot_inbound, flow_inbound = AsyncMock(return_value=True), AsyncMock(return_value=None)
    monkeypatch.setattr(live, 'record_inbound', pilot_inbound)
    monkeypatch.setattr(qualification_live, 'record_inbound', flow_inbound)
    # An unlisted number would be handled as a customer: use a number that is in `people` but has no customer yet.
    number = PEOPLE['piyush']
    async with async_session_maker() as db:
        assert await db.scalar(select(Customer.id).where(Customer.phone == number)) is None
    payload, pairs = webhook_payload(env, (await channel(env)).phone_number_id, number.lstrip('+'), **shape)
    await webhook.process_incoming_messages(payload, pairs)
    pilot_inbound.assert_not_awaited()
    flow_inbound.assert_not_awaited()
    async with async_session_maker() as db:
        assert await db.scalar(select(Customer.id).where(Customer.phone == number)) is None
        assert await db.scalar(select(Message.id).where(Message.whatsapp_message_id == pairs[0][0].id)) is None


async def test_staff_text_gets_one_hint_an_hour_and_ordinary_customers_pass_through(env):
    for _ in range(3):
        message = NS(id='wamid.' + uuid4().hex, from_=PEOPLE['hitesh'].lstrip('+'), timestamp='1', type='text')
        assert await alerts.intercept(message, {'reply_id': None}, await channel(env)) is True
    assert len(said(env)) == 1 and 'Done button' in said(env)[0][2]
    env.clock += H(2)
    assert await alerts.intercept(message, {'reply_id': None}, await channel(env)) is True and len(said(env)) == 2
    customer = NS(id='wamid.' + uuid4().hex, from_='919800000042', timestamp='1', type='text')
    assert await alerts.intercept(customer, {'reply_id': None}, await channel(env)) is False
    assert len(said(env)) == 2
    forged = NS(id='wamid.' + uuid4().hex, from_='919800000042', timestamp='1', type='button')
    assert await alerts.intercept(forged, {'reply_id': f'owed_done:{uuid4()}'}, await channel(env)) is True


async def test_nobody_is_a_staff_number_when_no_people_are_configured(env):
    env.cfg['owed_alerts'] = {'mode': 'live'}
    message = NS(id='wamid.' + uuid4().hex, from_=PEOPLE['hitesh'].lstrip('+'), timestamp='1', type='text')
    assert await alerts.intercept(message, {'reply_id': None}, await channel(env)) is False


async def test_a_done_tap_is_parsed_from_a_template_quick_reply(env):
    task = await item(env, kind='callback')
    payload, pairs = webhook_payload(env, (await channel(env)).phone_number_id, PEOPLE['hitesh'].lstrip('+'),
        type='button', button={'payload': f'owed_done:{task.id}', 'text': 'Done'})
    assert WhatsAppService().parse_incoming_message(pairs[0][0])['reply_id'] == f'owed_done:{task.id}'
    await webhook.process_incoming_messages(payload, pairs)
    assert (await row(task)).closed_by == 'done:hitesh'
