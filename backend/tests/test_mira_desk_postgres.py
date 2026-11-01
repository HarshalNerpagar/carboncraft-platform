"""Sales & Support desk feed and bulk task actions. Disposable PostgreSQL only; no sends."""
from datetime import datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError
from sqlalchemy import select

from app.core.database import async_session_maker
from app.models import Agent, AgentRole, Conversation, Customer, Message, MessageType, SenderType
from app.models.conversation import ConversationChannel
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotTask as Task, PilotOutbound as Outbound
from app.models.customer_pilot_collaboration import PilotStaffEntry as Entry
from app.models.order import CardType, Order, OrderStatus, PaymentStatus, ServiceType
from app.models.payment import Payment, PaymentType, TransactionStatus
from app.api.admin.mira_desk import feed, resolve_tasks, close_stale, ResolveTasks, CloseStale
from app.services import customer_pilot as live, mira_desk as desk
from test_customer_pilot_postgres import pilot, _ISOLATED  # noqa: F401

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable *_customer_pilot_test database only')]

H, M, D = (lambda n: timedelta(hours=n)), (lambda n: timedelta(minutes=n)), (lambda n: timedelta(days=n))
HOT = {'heat': 'hot', 'intent': 'buying', 'goal': 'AMEX metal card', 'reason': 'Asked for the advance amount.', 'next_action': 'Send the QR once they confirm the design.'}


async def staff():
    async with async_session_maker() as db:
        actor = Agent(id=uuid4(), email=uuid4().hex + '@invalid.test', password_hash='unused', name='Desk Admin', role=AgentRole.ADMIN, is_active=True)
        db.add(actor)
        await db.commit()
        return actor


async def chat(pilot, *, owner='pilot', status='active', handback=None, lead=None, last_error=None, name='Asha Synthetic'):
    async with async_session_maker() as db:
        customer = Customer(id=uuid4(), phone='+9198' + str(uuid4().int)[:8], name=name)
        db.add(customer)
        await db.flush()
        conv = Conversation(id=uuid4(), customer_id=customer.id, channel_id=pilot.channel_id, brand_id=pilot.brand_id,
            channel=ConversationChannel.WHATSAPP, started_at=live.now() - D(30))
        db.add(conv)
        await db.flush()
        session = Session(id=uuid4(), conversation_id=conv.id, owner=owner, status=status, handback_state=handback,
            lead=lead, last_error=last_error)
        db.add(session)
        # Old anchor message for runs/tasks; outside every desk window.
        anchor = Message(id=uuid4(), conversation_id=conv.id, sender_type=SenderType.AI, content='earlier', created_at=live.now() - D(40))
        db.add(anchor)
        await db.flush()
        run = Run(id=uuid4(), session_id=session.id, message_id=anchor.id, revision=0, status='sent')
        db.add(run)
        await db.commit()
        return conv.id, session.id, run.id


async def say(cid, sender, ago, *, kind=MessageType.TEXT, agent_id=None, run=None, error=None):
    async with async_session_maker() as db:
        at = live.now() - ago
        message = Message(id=uuid4(), conversation_id=cid, sender_type=sender, message_type=kind, content='synthetic',
            created_at=at, agent_id=agent_id)
        db.add(message)
        conv = await db.get(Conversation, cid)
        if sender == SenderType.CUSTOMER and (not conv.last_customer_message_at or conv.last_customer_message_at < at):
            conv.last_customer_message_at = at
        await db.flush()
        if run:
            session = await db.scalar(select(Session).where(Session.conversation_id == cid))
            db.add(Run(id=uuid4(), session_id=session.id, message_id=message.id, revision=0, status=run, error=error))
        await db.commit()
        return message.id


async def task(sid, rid, kind, *, ago=H(1), title=None, summary='Mira summary for the team.'):
    async with async_session_maker() as db:
        row = Task(id=uuid4(), session_id=sid, run_id=rid, kind=kind, title=title or f'{kind} title',
            summary=summary, status='open', created_at=live.now() - ago)
        db.add(row)
        await db.commit()
        return row.id


async def order(pilot, cid, *, verified=True, details=False, status=OrderStatus.CONFIRMED, qr_ago=None, payment_status=TransactionStatus.SUCCESS):
    async with async_session_maker() as db:
        conv = await db.get(Conversation, cid)
        row = Order(id=uuid4(), brand_id=pilot.brand_id, customer_id=conv.customer_id, conversation_id=cid,
            order_number='DESK-' + uuid4().hex[:10], status=status, amount=Decimal('2999'), advance_paid=Decimal('1000'),
            balance_paid=Decimal('0'), payment_status=PaymentStatus.ADVANCE_PAID, card_type=CardType.MATTE_BLACK,
            service_type=ServiceType.DIY, card_details_submitted_at=live.now() - H(1) if details else None)
        db.add(row)
        await db.flush()
        meta = {'direct_qr': {'image_state': 'sent', 'created_at': (live.now() - qr_ago).isoformat()}} if qr_ago else {}
        db.add(Payment(order_id=row.id, brand_id=pilot.brand_id, amount=Decimal('1000'), status=payment_status,
            payment_type=PaymentType.ADVANCE, verified_at=live.now() - D(2) if verified else None, gateway_response=meta))
        await db.commit()
        return row.order_number


async def build(lane='all', sort='recent', within='all', limit=desk.MAX_LIMIT):
    """The feed endpoint with explicit arguments (FastAPI defaults are only resolved over HTTP)."""
    async with async_session_maker() as db:
        return await feed(lane=lane, sort=sort, within=within, limit=limit, db=db)


def by_conv(data):
    """Every returned item, including the pinned payments strip."""
    return {item['conversation_id']: item for item in [*data['pinned'], *data['items']]}


async def test_money_lane_screenshot_after_qr_and_payment_review(pilot):
    shot, _, _ = await chat(pilot)
    number = await order(pilot, shot, verified=False, payment_status=TransactionStatus.PENDING, qr_ago=H(5))
    await say(shot, SenderType.CUSTOMER, H(4), kind=MessageType.IMAGE, run='sent')
    await say(shot, SenderType.AI, H(4) - M(1))
    before, _, _ = await chat(pilot)
    await say(before, SenderType.CUSTOMER, H(6), kind=MessageType.IMAGE, run='sent')
    await order(pilot, before, verified=False, payment_status=TransactionStatus.PENDING, qr_ago=H(5))
    await say(before, SenderType.AI, H(5) - M(1))
    claim, sid, rid = await chat(pilot)
    await say(claim, SenderType.CUSTOMER, D(2), run='sent')
    await say(claim, SenderType.AI, D(2) - M(1))
    tid = await task(sid, rid, 'payment_review', ago=D(2))
    items = by_conv(await build())
    money = items[str(shot)]
    assert (money['lane'], money['value_inr'], money['order_number']) == ('money', 1000, number)
    assert money['title'] == f'Confirm ₹1,000 advance for {number}'
    assert 'payment screenshot' in money['why'] and money['priority'] >= 93
    assert str(before) not in items, 'an image before the QR is not a payment screenshot'
    assert items[str(claim)]['lane'] == 'money' and items[str(claim)]['title'] == 'Check payment claim'
    assert items[str(claim)]['task_ids'] == [str(tid)] and 'resolve_tasks' in items[str(claim)]['actions']


async def test_waiting_lane_reasons_bot_messages_and_exclusions(pilot):
    pilot.cfg.update(mode='production', production_enabled=True)
    asked, _, _ = await chat(pilot, owner='human', status='paused', handback={'mode': 'human_only', 'reason': 'customer_requested_human'})
    await say(asked, SenderType.AI, H(3))
    await say(asked, SenderType.CUSTOMER, H(2), run='sent')
    await say(asked, SenderType.AGENT, H(2) - M(1))  # scripted menu: agent with no agent_id
    typo, _, _ = await chat(pilot, owner='human', status='paused', handback={'mode': 'human_only', 'reason': 'asdasd'})
    await say(typo, SenderType.CUSTOMER, H(30), run='sent')
    legacy, _, _ = await chat(pilot, owner='legacy', status='fallback', handback={'mode': 'blocked', 'reason': 'quota_fallback_staff_review'})
    await say(legacy, SenderType.CUSTOMER, H(2), run='no_reply')
    stopped, _, _ = await chat(pilot, owner='human', status='stopped', handback={'mode': 'blocked', 'reason': 'customer_stop'})
    await say(stopped, SenderType.CUSTOMER, H(2), run='sent')
    actor = await staff()
    answered, _, _ = await chat(pilot, owner='human', status='paused', handback={'mode': 'human_only', 'reason': 'customer_requested_human'})
    await say(answered, SenderType.CUSTOMER, H(3), run='sent')
    await say(answered, SenderType.AGENT, H(2), agent_id=actor.id)
    old, _, _ = await chat(pilot, owner='human', status='paused', handback={'mode': 'human_only', 'reason': 'customer_requested_human'})
    await say(old, SenderType.CUSTOMER, D(8), run='sent')
    items = by_conv(await build())
    first = items[str(asked)]
    assert first['lane'] == 'waiting' and first['priority'] == 83
    assert 'asked to talk to a person' in first['why'] and first['title'].endswith('asked for a person')
    assert abs(datetime.fromisoformat(first['waiting_since']) - (live.now() - H(2))) < M(1), 'measured from the unanswered message'
    assert first['handler']['state'] == 'human' and first['handler']['continue_blocked_reason'] is None
    assert 'return_to_mira' in first['actions']
    assert items[str(typo)]['lane'] == 'waiting' and 'Team hold: asdasd' in items[str(typo)]['why']
    assert 'asdasd' != items[str(typo)]['why'].strip()
    assert items.get(str(legacy), {}).get('lane') != 'waiting', 'legacy/fallback is still answered by Mira'
    for cid in (stopped, answered, old):
        assert str(cid) not in items


async def test_return_to_mira_hidden_when_continuation_is_blocked(pilot):
    pilot.cfg.update(mode='production', production_enabled=True)
    cid, _, rid = await chat(pilot, owner='human', status='paused', handback={'mode': 'blocked', 'reason': 'provider_result_unknown'})
    await say(cid, SenderType.CUSTOMER, H(1), run='sent')
    async with async_session_maker() as db:
        db.add(Outbound(id=uuid4(), run_id=rid, ordinal=0, payload={'type': 'text'}, status='unknown'))
        await db.commit()
    item = by_conv(await build())[str(cid)]
    assert item['lane'] == 'waiting' and item['handler']['state'] == 'blocked'
    assert 'needs delivery review' in item['handler']['continue_blocked_reason']
    assert 'return_to_mira' not in item['actions']


async def test_unanswered_flags_failures_but_not_deliberate_or_in_flight_turns(pilot):
    cases = {}
    for name, ago, run, error in [('failed', M(40), 'failed', 'model_failed'), ('missing', H(2), None, None),
            ('no_reply', M(40), 'no_reply', None), ('queued', M(40), 'queued', None), ('fresh', M(5), None, None),
            ('superseded', M(40), 'cancelled', 'newer_inbound'), ('old', H(30), None, None)]:
        cid, _, _ = await chat(pilot)
        await say(cid, SenderType.AI, ago + M(5))
        await say(cid, SenderType.CUSTOMER, ago, run=run, error=error)
        cases[name] = str(cid)
    data = await build()
    items = by_conv(data)
    assert items[cases['failed']]['lane'] == 'unanswered' and "Mira's reply failed: model failed." in items[cases['failed']]['why']
    assert items[cases['missing']]['lane'] == 'unanswered' and items[cases['missing']]['why'].startswith('No reply for 2 h.')
    for name in ('no_reply', 'queued', 'fresh', 'superseded', 'old'):
        assert cases[name] not in items, name
    assert any(a['kind'] == 'failure' and a['conversation_id'] == cases['failed'] for a in data['activity'])
    assert data['today']['unanswered_now'] >= 2


async def test_fulfil_paid_orders_needing_details(pilot):
    paid, _, _ = await chat(pilot)
    await say(paid, SenderType.CUSTOMER, D(1), run='sent')
    number = await order(pilot, paid)
    done, _, _ = await chat(pilot)
    await order(pilot, done, details=True)
    unpaid, _, _ = await chat(pilot)
    await order(pilot, unpaid, verified=False)
    shipped, _, _ = await chat(pilot)
    await order(pilot, shipped, status=OrderStatus.SHIPPED)
    items = by_conv(await build())
    item = items[str(paid)]
    assert (item['lane'], item['value_inr'], item['order_number']) == ('fulfil', 2999, number)
    assert item['title'] == f'Paid order {number}: collect card details'
    for cid in (done, unpaid, shipped):
        assert str(cid) not in items


async def test_problems_requests_drafts_and_stale_backlog(pilot):
    urgent, sid, rid = await chat(pilot)
    await say(urgent, SenderType.CUSTOMER, D(3), run='sent')
    await say(urgent, SenderType.AI, D(3) - M(1))
    await task(sid, rid, 'urgent_delivery', ago=D(3))
    asks, sid2, rid2 = await chat(pilot)
    await say(asks, SenderType.CUSTOMER, H(5), run='sent')
    await say(asks, SenderType.AI, H(5) - M(1))
    older = await task(sid2, rid2, 'design_review', ago=H(4), title='Older request')
    newer = await task(sid2, rid2, 'other', ago=H(2), title='Confirm engraving font', summary='Customer wants script font.')
    quiet, sid3, rid3 = await chat(pilot)
    await say(quiet, SenderType.CUSTOMER, D(8), run='sent')
    stale = await task(sid3, rid3, 'other', ago=D(8))
    actor = await staff()
    drafted, sid4, _ = await chat(pilot)
    await say(drafted, SenderType.CUSTOMER, H(1), run='sent')
    await say(drafted, SenderType.AI, H(1) - M(1))
    async with async_session_maker() as db:
        db.add(Entry(id=uuid4(), session_id=sid4, actor_id=actor.id, request_key=uuid4().hex, kind='draft',
            content='Draft a reply', status='ready', result={'answer': 'Suggested reply about delivery.'}))
        await db.commit()
    data = await build()
    items = by_conv(data)
    assert items[str(urgent)]['lane'] == 'problems' and items[str(urgent)]['priority'] >= 80
    request = items[str(asks)]
    assert request['lane'] == 'mira_requests' and request['title'] == 'Confirm engraving font'
    assert request['mira_says'] == 'Customer wants script font.' and set(request['task_ids']) == {str(older), str(newer)}
    assert items[str(drafted)]['lane'] == 'mira_requests' and 'nobody sent it' in items[str(drafted)]['why']
    assert str(quiet) not in items, 'tasks on stale chats go to the backlog, not a lane'
    assert data['backlog']['stale_tasks'] >= 1 and data['backlog']['oldest_task_at']
    async with async_session_maker() as db:
        stale_ids = set(await db.scalars(desk.stale_query(pilot.cfg, live.now() - desk.STALE_AFTER, live.now())))
    assert stale in stale_ids and older not in stale_ids


async def test_leads_lane_quiet_buyers_only(pilot):
    hot, _, _ = await chat(pilot, lead=HOT)
    await say(hot, SenderType.CUSTOMER, H(8), run='sent')
    await say(hot, SenderType.AI, H(8) - M(1))
    warm, _, _ = await chat(pilot, lead={**HOT, 'heat': 'warm'})
    await say(warm, SenderType.CUSTOMER, D(2), run='sent')
    await say(warm, SenderType.AI, D(2) - M(1))
    recent, _, _ = await chat(pilot, lead=HOT)
    await say(recent, SenderType.CUSTOMER, H(2), run='sent')
    await say(recent, SenderType.AI, H(2) - M(1))
    bought, _, _ = await chat(pilot, lead=HOT)
    await say(bought, SenderType.CUSTOMER, H(8), run='sent')
    await say(bought, SenderType.AI, H(8) - M(1))
    await order(pilot, bought, details=True)
    browsing, _, _ = await chat(pilot, lead={**HOT, 'heat': 'warm', 'intent': 'browsing'})
    await say(browsing, SenderType.CUSTOMER, H(8), run='sent')
    await say(browsing, SenderType.AI, H(8) - M(1))
    items = by_conv(await build())
    lead = items[str(hot)]
    assert lead['lane'] == 'leads' and lead['priority'] == 45 + 1 and lead['title'].endswith('(hot lead)')
    assert lead['mira_says'] == HOT['next_action'] and lead['why'] == HOT['reason']
    assert items[str(warm)]['lane'] == 'leads' and items[str(warm)]['priority'] < lead['priority'] + 10
    for cid in (recent, bought, browsing):
        assert str(cid) not in items


async def test_one_item_per_conversation_with_all_signals_and_priority_sort(pilot):
    cid, sid, rid = await chat(pilot, owner='human', status='paused', lead=HOT,
        handback={'mode': 'human_only', 'reason': 'customer_requested_human'})
    await say(cid, SenderType.CUSTOMER, H(7), run='sent')
    review = await task(sid, rid, 'payment_review', ago=H(7))
    callback = await task(sid, rid, 'callback', ago=H(6))
    data = await build(sort='priority')
    mine = [i for i in [*data['pinned'], *data['items']] if i['conversation_id'] == str(cid)]
    assert len(mine) == 1
    item = mine[0]
    assert item['id'] == f'money:{cid}' and item['lane'] == 'money'
    assert item['signals'][0] == 'money' and {'waiting', 'mira_requests'} <= set(item['signals'])
    assert set(item['task_ids']) == {str(review), str(callback)}
    keys = [(-i['priority'], i['waiting_since']) for i in data['items']]
    assert keys == sorted(keys)
    assert all(0 <= i['priority'] <= 100 and i['lane'] in i['signals'] for i in data['items'])
    assert sum(data['counts'].values()) == data['total'] + len(data['pinned']) == len(data['items']) + len(data['pinned'])
    assert data['counts_all'] == data['counts'] and [i['id'] for i in data['pinned']] == [item['id']], 'money is pinned, not repeated'


async def bulk_leads(pilot, count):
    """Many quiet hot leads in one transaction (the cap regression needs more than the page maximum)."""
    async with async_session_maker() as db:
        now = live.now()
        customers = [Customer(id=uuid4(), phone='+9197' + str(uuid4().int)[:8], name=f'Lead {n}') for n in range(count)]
        db.add_all(customers)
        await db.flush()
        convs = [Conversation(id=uuid4(), customer_id=c.id, channel_id=pilot.channel_id, brand_id=pilot.brand_id,
            channel=ConversationChannel.WHATSAPP, started_at=now - D(30), last_customer_message_at=now - D(3) - M(n)) for n, c in enumerate(customers)]
        db.add_all(convs)
        await db.flush()
        db.add_all(Session(id=uuid4(), conversation_id=c.id, owner='pilot', status='active', lead=HOT) for c in convs)
        for n, c in enumerate(convs):
            db.add(Message(id=uuid4(), conversation_id=c.id, sender_type=SenderType.CUSTOMER, message_type=MessageType.TEXT,
                content='synthetic', created_at=now - D(3) - M(n)))
            db.add(Message(id=uuid4(), conversation_id=c.id, sender_type=SenderType.AI, message_type=MessageType.TEXT,
                content='synthetic', created_at=now - D(3) - M(n) + M(1)))
        await db.commit()


async def test_fresh_work_is_never_cut_by_a_cap_and_counts_are_uncut(pilot):
    await bulk_leads(pilot, 210)
    fresh, sid, rid = await chat(pilot)
    await say(fresh, SenderType.CUSTOMER, M(20), run='sent')
    await say(fresh, SenderType.AI, M(19))
    await task(sid, rid, 'other', ago=M(10), title='Fresh question')
    data = await build(lane='all')
    assert data['counts']['leads'] == 210 and data['counts']['mira_requests'] == 1 and data['total'] == 211
    assert len(data['items']) == desk.MAX_LIMIT and data['items'][0]['conversation_id'] == str(fresh)
    assert data['items'][0]['title'] == 'Fresh question'
    default = await build(lane='needs', limit=desk.DEFAULT_LIMIT)
    assert [i['conversation_id'] for i in default['items']] == [str(fresh)], 'needs excludes leads'
    assert default['total'] == 1 and default['counts']['leads'] == 210 and default['counts_all']['leads'] == 210
    page = await build(lane='leads', limit=50)
    assert len(page['items']) == 50 and page['total'] == 210
    times = [i['last_customer_at'] for i in page['items']]
    assert times == sorted(times, reverse=True), 'newest customer message first'
    assert len((await build(lane='leads', limit=500))['items']) == desk.MAX_LIMIT and len((await build(lane='leads', limit=0))['items']) == 1


async def test_sorts_time_windows_and_lane_filters(pilot):
    pilot.cfg.update(mode='production', production_enabled=True)
    # recent_task: oldest wait but newest customer message; big_task: biggest value.
    newest, sid1, rid1 = await chat(pilot)
    await say(newest, SenderType.CUSTOMER, M(30), run='sent')
    await say(newest, SenderType.AI, M(29))
    await task(sid1, rid1, 'other', ago=D(5), title='Newest message')
    older, sid2, rid2 = await chat(pilot)
    await say(older, SenderType.CUSTOMER, D(3), run='sent')
    await say(older, SenderType.AI, D(3) - M(1))
    await task(sid2, rid2, 'urgent_delivery', ago=D(3), title='Three days quiet')
    held, _, _ = await chat(pilot, owner='human', status='paused', handback={'mode': 'human_only', 'reason': 'customer_requested_human'})
    await say(held, SenderType.CUSTOMER, H(5), run='sent')
    legacy, _, _ = await chat(pilot, owner='legacy', status='fallback', last_error='subscription_usage_fallback')
    await say(legacy, SenderType.CUSTOMER, H(30))
    lead, _, _ = await chat(pilot, lead=HOT)
    await say(lead, SenderType.CUSTOMER, H(9), run='sent')
    await say(lead, SenderType.AI, H(9) - M(1))
    ids = lambda data: [i['conversation_id'] for i in data['items']]
    order = await build(lane='all', sort='recent')
    assert ids(order) == [str(c) for c in (newest, held, lead, legacy, older)]
    waiting = await build(lane='all', sort='waiting')
    stamps = [i['waiting_since'] for i in waiting['items']]
    assert stamps == sorted(stamps) and ids(waiting)[0] == str(newest), 'longest wait first: the 5 d task'
    priority = await build(lane='all', sort='priority')
    keys = [(-i['priority'], i['waiting_since']) for i in priority['items']]
    assert keys == sorted(keys)
    # (c) time window on the customer's last message; counts_all ignores it.
    day = await build(lane='all', within='24h')
    assert set(ids(day)) == {str(newest), str(held), str(lead)}, 'the 30 h and 3 d chats are outside 24 h'
    assert day['counts']['problems'] == 0 and day['counts_all']['problems'] == 1 and day['total'] == 3
    assert ids(await build(lane='all', within='1h')) == [str(newest)]
    assert str(older) in ids(await build(lane='all', within='7d'))
    # (d) comma list, (e) needs alias.
    both = await build(lane='unanswered,waiting')
    assert set(ids(both)) == {str(held), str(legacy)} and both['pinned'] == []
    needs = await build(lane='needs')
    assert str(lead) not in ids(needs) and {str(newest), str(older), str(held), str(legacy)} <= set(ids(needs))
    assert needs['counts']['leads'] == 1 and needs['total'] == 4
    # (f) legacy unanswered at 30 h is returned; the Mira-owned 30 h case stays out (see the unanswered test).
    item = by_conv(await build())[str(legacy)]
    assert item['lane'] == 'unanswered' and 'Only the automated WhatsApp menu answered' in item['why']
    assert item['window_open'] is False and 'return_to_mira' not in item['actions'] and item['handler']['continue_blocked_reason'] is None
    # (g) a task on a chat quiet for 3-4 days is a lane item, not a backlog hole.
    assert by_conv(await build())[str(older)]['lane'] == 'problems'
    with pytest.raises(Exception):
        await build(lane='nonsense')
    with pytest.raises(Exception):
        await build(sort='nonsense')


async def test_request_task_on_a_chat_quiet_for_four_days_is_visible(pilot):
    quiet, sid, rid = await chat(pilot)
    await say(quiet, SenderType.CUSTOMER, D(4), run='sent')
    await say(quiet, SenderType.AI, D(4) - M(1))
    await task(sid, rid, 'design_review', ago=D(4))
    item = by_conv(await build())[str(quiet)]
    assert item['lane'] == 'mira_requests'
    async with async_session_maker() as db:
        assert desk.REQUEST_WINDOW == desk.STALE_AFTER and not list(await db.scalars(desk.stale_query(pilot.cfg, live.now() - desk.STALE_AFTER, live.now())))


async def test_item_fields_for_actions_answered_in_chat_and_window(pilot):
    pilot.cfg.update(mode='production', production_enabled=True)
    actor = await staff()
    answered, sid, rid = await chat(pilot)
    await say(answered, SenderType.CUSTOMER, H(6), run='sent')
    await say(answered, SenderType.AI, H(6) - M(1))
    await task(sid, rid, 'other', ago=H(5))
    await say(answered, SenderType.AGENT, H(3), agent_id=actor.id)
    await say(answered, SenderType.AGENT, H(2))  # scripted menu: not a team reply
    open_q, sid2, rid2 = await chat(pilot)
    await say(open_q, SenderType.CUSTOMER, H(6), run='sent')
    await say(open_q, SenderType.AI, H(6) - M(1))
    await task(sid2, rid2, 'other', ago=H(5))
    items = by_conv(await build())
    one, two = items[str(answered)], items[str(open_q)]
    assert one['team_replied_after'] is True and 'close_answered' in one['actions'] and 'resolve_tasks' in one['actions']
    assert two['team_replied_after'] is False and 'close_answered' not in two['actions']
    assert abs(datetime.fromisoformat(one['last_customer_at']) - (live.now() - H(6))) < M(1)
    assert one['window_open'] is True and one['order_id'] is None and one['needs_check'] is False
    assert 'verify_payment' not in one['actions']


async def test_pinned_payments_strip_keeps_old_money_out_of_the_list(pilot):
    pilot.cfg.update(mode='production', production_enabled=True)
    fresh, _, _ = await chat(pilot)
    number = await order(pilot, fresh, verified=False, payment_status=TransactionStatus.PENDING, qr_ago=H(5))
    await say(fresh, SenderType.CUSTOMER, H(4), kind=MessageType.IMAGE, run='sent')
    await say(fresh, SenderType.AI, H(4) - M(1))
    old, _, _ = await chat(pilot)
    await order(pilot, old, verified=False, payment_status=TransactionStatus.PENDING, qr_ago=D(12))
    await say(old, SenderType.CUSTOMER, D(10), kind=MessageType.IMAGE, run='sent')
    await say(old, SenderType.AI, D(10) - M(1))
    other, sid, rid = await chat(pilot)
    await say(other, SenderType.CUSTOMER, H(1), run='sent')
    await say(other, SenderType.AI, H(1) - M(1))
    await task(sid, rid, 'other', ago=M(30))
    for lane in ('needs', 'all'):
        data = await build(lane=lane, limit=50)
        assert [i['conversation_id'] for i in data['pinned']] == [str(fresh), str(old)], 'any age, newest customer message first'
        assert [i['conversation_id'] for i in data['items']] == [str(other)]
        assert data['pinned'][0]['order_number'] == number and data['pinned'][0]['order_id'] and 'verify_payment' in data['pinned'][0]['actions'] and data['pinned'][0]['payment_task_ids'] == []
        assert data['pinned_count'] == 2 and data['pinned_total_inr'] == 2000
    money = await build(lane='money')
    assert money['pinned'] == [] and [i['conversation_id'] for i in money['items']] == [str(fresh), str(old)]


async def test_money_claim_after_a_verified_payment_is_hygiene_not_a_queue_item(pilot):
    leftover, sid, rid = await chat(pilot)
    await say(leftover, SenderType.CUSTOMER, D(1), run='sent')
    await say(leftover, SenderType.AI, D(1) - M(1))
    await order(pilot, leftover, details=True)  # verified 2 days ago; card details in, so not a fulfil item
    stale_task = await task(sid, rid, 'payment_review', ago=D(3))
    genuine, sid2, rid2 = await chat(pilot)
    await say(genuine, SenderType.CUSTOMER, H(3), run='sent')
    await say(genuine, SenderType.AI, H(3) - M(1))
    await order(pilot, genuine, details=True)
    live_task = await task(sid2, rid2, 'payment_review', ago=H(2))  # claimed after the earlier payment
    balance, sid3, rid3 = await chat(pilot)
    await say(balance, SenderType.CUSTOMER, D(1), run='sent')
    await say(balance, SenderType.AI, D(1) - M(1))
    await order(pilot, balance, details=True)
    pending_number = await order(pilot, balance, verified=False, payment_status=TransactionStatus.PENDING, qr_ago=D(1) + H(1))
    check_task = await task(sid3, rid3, 'payment_review', ago=D(3))
    data = await build()
    items = by_conv(data)
    assert str(leftover) not in items and str(stale_task) in set(data['hygiene']['paid_money_tasks'])
    assert data['hygiene']['paid_money_chats'] == 1 and data['hygiene']['paid_money_tasks_total'] == 1
    assert items[str(genuine)]['lane'] == 'money' and items[str(genuine)]['needs_check'] is False
    assert str(live_task) not in data['hygiene']['paid_money_tasks']
    maybe = items[str(balance)]
    assert maybe['lane'] == 'money' and maybe['needs_check'] is True and maybe['order_number'] == pending_number
    assert maybe['payment_task_ids'] == [str(check_task)] and 'verify_payment' in maybe['actions']
    assert maybe['order_id'] and 'balance claim' in maybe['why'] and str(check_task) not in data['hygiene']['paid_money_tasks']
    actor = await staff()
    async with async_session_maker() as db:
        result = await resolve_tasks(ResolveTasks(task_ids=data['hygiene']['paid_money_tasks'], note='Payment already verified; closing the leftover check.'), db=db, admin=actor)
    assert result == {'resolved': 1, 'skipped': 0}
    assert (await build())['hygiene'] == {'paid_money_tasks': [], 'paid_money_tasks_total': 0, 'paid_money_chats': 0}


async def test_bulk_resolve_reuses_collaboration_and_is_idempotent(pilot):
    cid, sid, rid = await chat(pilot)
    await say(cid, SenderType.CUSTOMER, H(1), run='sent')
    first, second = await task(sid, rid, 'other'), await task(sid, rid, 'design_review')
    actor = await staff()
    note = 'Called the customer and confirmed the design.'
    async with async_session_maker() as db:
        result = await resolve_tasks(ResolveTasks(task_ids=[first, second, uuid4()], note=note), db=db, admin=actor)
    assert result == {'resolved': 2, 'skipped': 1}
    async with async_session_maker() as db:
        rows = list(await db.scalars(select(Task).where(Task.id.in_([first, second]))))
        assert {r.status for r in rows} == {'resolved'} and {r.resolution_note for r in rows} == {note}
        entries = list(await db.scalars(select(Entry).where(Entry.session_id == sid, Entry.kind == 'task_outcome')))
        assert len(entries) == 2 and {e.actor_id for e in entries} == {actor.id}
        assert {e.request_key for e in entries} == {desk.request_key(first), desk.request_key(second)}
        again = await resolve_tasks(ResolveTasks(task_ids=[first, second], note=note), db=db, admin=actor)
    assert again == {'resolved': 0, 'skipped': 2}
    async with async_session_maker() as db:
        assert len(list(await db.scalars(select(Entry).where(Entry.session_id == sid, Entry.kind == 'task_outcome')))) == 2
    with pytest.raises(ValidationError):
        ResolveTasks(task_ids=[uuid4()] * 51, note=note)
    with pytest.raises(ValidationError):
        ResolveTasks(task_ids=[first], note='ok')


async def test_close_stale_skips_recent_conversations(pilot):
    quiet, sid, rid = await chat(pilot)
    await say(quiet, SenderType.CUSTOMER, D(10), run='sent')
    stale = await task(sid, rid, 'other', ago=D(10))
    busy, sid2, rid2 = await chat(pilot)
    await say(busy, SenderType.CUSTOMER, H(1), run='sent')
    old_task_recent_chat = await task(sid2, rid2, 'other', ago=D(20))
    review, sid3, rid3 = await chat(pilot)
    await say(review, SenderType.CUSTOMER, D(10), run='sent')
    protected = await task(sid3, rid3, 'payment_review', ago=D(10))  # still in the money lane (14 days)
    actor = await staff()
    async with async_session_maker() as db:
        result = await close_stale(CloseStale(older_than_days=7, note='Weekly backlog sweep'), db=db, admin=actor)
    assert result == {'closed': 1}
    async with async_session_maker() as db:
        rows = {t.id: t for t in await db.scalars(select(Task).where(Task.id.in_([stale, old_task_recent_chat, protected])))}
    assert rows[stale].status == 'resolved'
    assert rows[stale].resolution_note == 'Closed as stale by Desk Admin: Weekly backlog sweep'
    assert rows[old_task_recent_chat].status == 'open' and rows[protected].status == 'open'
    with pytest.raises(ValidationError):
        CloseStale(older_than_days=3, note='Weekly backlog sweep')


async def test_mira_status_and_reason_text_are_plain_english(pilot):
    now = live.now()
    ready = {'enabled': True, 'model': 'gpt-6.1-sol', 'mode': 'production', 'runtime_health': {'state': 'ready', 'updated_at': now.isoformat(),
        'quota': {'primary': {'used_percent': 3.0, 'window_minutes': 300, 'resets_at': int(now.timestamp()) + 3600}}}}
    status = desk.mira_status(ready, now)
    assert status['state'] == 'live' and status['quota']['primary']['used_percent'] == 3.0 and status['quota']['secondary'] is None
    busy = {**ready, 'runtime_health': {**ready['runtime_health'], 'quota': {'secondary': {'used_percent': 91.0, 'window_minutes': 10080, 'resets_at': int(now.timestamp()) + 3600}}}}
    assert desk.mira_status(busy, now)['state'] == 'limited' and 'weekly' in desk.mira_status(busy, now)['detail']
    blocked = {**ready, 'runtime_health': {'state': 'usage_limit', 'cooldown_until': int(now.timestamp()) + 600, 'updated_at': now.isoformat()}}
    assert desk.mira_status(blocked, now)['state'] == 'offline' and desk.mira_status(blocked, now)['cooldown_until']
    stale = {**ready, 'runtime_health': {'state': 'ready', 'updated_at': (now - M(30)).isoformat()}}
    assert desk.mira_status(stale, now)['state'] == 'offline'
    assert desk.mira_status({**ready, 'enabled': False}, now)['state'] == 'off'
    assert desk.reason_text('asdasd', 'human_only') == 'Team hold: asdasd'
    assert desk.reason_text('weird_code', 'blocked') == 'Paused for a team check (weird code).'
    assert desk.rupees(100000) == '₹1,00,000' and desk.rupees(999) == '₹999'


async def test_silence_we_owe_for_stays_on_the_desk_with_its_own_reason(pilot):
    owed_silence, _, _ = await chat(pilot)
    await say(owed_silence, SenderType.AI, M(45))
    mid = await say(owed_silence, SenderType.CUSTOMER, M(40), run='no_reply')
    plain, _, _ = await chat(pilot)
    await say(plain, SenderType.AI, M(45))
    await say(plain, SenderType.CUSTOMER, M(40), run='no_reply')
    async with async_session_maker() as db:
        run = await db.scalar(select(Run).where(Run.message_id == mid))
        run.proposal = {'_response_mode': 'no_reply', '_silent_owed': True}
        await db.commit()
    items = by_conv(await build())
    assert items[str(owed_silence)]['lane'] == 'unanswered'
    assert 'stayed quiet on purpose' in items[str(owed_silence)]['why'] and 'No reply for' in items[str(owed_silence)]['why']
    assert str(plain) not in items, 'a silence nobody owes anything for is still accepted'


async def test_desk_carries_the_one_stuck_number(pilot):
    stuck_lead, _, _ = await chat(pilot, owner='human', status='paused', lead=HOT, handback={'mode': 'human_only'})
    async with async_session_maker() as db:
        await db.execute(Session.__table__.update().where(Session.conversation_id == stuck_lead).values(last_inbound_at=live.now() - M(10)))
        await db.commit()
    data = await build()
    assert data['stuck']['intent_unowned'] == 1 and data['stuck']['inv2_no_end'] == 1
    from app.api.admin.customer_pilot import stuck
    async with async_session_maker() as db:
        assert (await stuck(db=db))['intent_unowned'] == 1
