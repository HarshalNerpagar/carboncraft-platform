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


async def build():
    async with async_session_maker() as db:
        return await feed(db=db)


def by_conv(data):
    return {item['conversation_id']: item for item in data['items']}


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


async def test_one_item_per_conversation_with_all_signals_and_sorted(pilot):
    cid, sid, rid = await chat(pilot, owner='human', status='paused', lead=HOT,
        handback={'mode': 'human_only', 'reason': 'customer_requested_human'})
    await say(cid, SenderType.CUSTOMER, H(7), run='sent')
    review = await task(sid, rid, 'payment_review', ago=H(7))
    callback = await task(sid, rid, 'callback', ago=H(6))
    data = await build()
    mine = [i for i in data['items'] if i['conversation_id'] == str(cid)]
    assert len(mine) == 1
    item = mine[0]
    assert item['id'] == f'money:{cid}' and item['lane'] == 'money'
    assert item['signals'][0] == 'money' and {'waiting', 'mira_requests'} <= set(item['signals'])
    assert set(item['task_ids']) == {str(review), str(callback)}
    keys = [(-i['priority'], i['waiting_since']) for i in data['items']]
    assert keys == sorted(keys)
    assert all(0 <= i['priority'] <= 100 and i['lane'] in i['signals'] for i in data['items'])
    assert sum(data['counts'].values()) == len(data['items'])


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
