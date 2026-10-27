"""Budgeted re-engagement: who gets a template, how much is spent, what is recorded.

Synthetic rows and a fake provider client; nothing reaches WhatsApp.
"""
from datetime import timedelta
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy import select, text

from app.core.database import async_session_maker
from app.models import Conversation, Customer, Message, MessageType, SenderType
from app.models.conversation import ConversationChannel
from app.models.customer_pilot import PilotSession as Session, PilotRun as Run, PilotOutbound as Outbound
from app.models.customer_pilot_reengage import PilotReengagement as Reengagement
from app.models.order import Order
from app.services import customer_pilot as live, customer_pilot_reengage as reengage
from test_customer_pilot_postgres import pilot, _ISOLATED

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable database only')]
SPEC = {'tier': 'classic', 'service': 'self', 'custom': True, 'pickup': False, 'discount': 0,
        'payment_plan': 'advance', 'mx_variant': None}


class FakeClient:
    sent = []
    fail = False

    def __init__(self, channel):
        self.channel = channel

    async def send_template_message(self, **kwargs):
        if FakeClient.fail:
            raise RuntimeError('(#131026) Message undeliverable')
        FakeClient.sent.append(kwargs)
        return {'messages': [{'id': 'wamid.reengage.' + uuid4().hex}]}


@pytest_asyncio.fixture
async def cfg(pilot, monkeypatch):
    FakeClient.sent, FakeClient.fail = [], False
    # The disposable database persists between tests: give each one an empty pool
    # and ledger so budget and eligibility are measured against this test alone.
    async with async_session_maker() as db:
        await db.execute(text("DELETE FROM customer_pilot_reengagements"))
        await db.execute(text("UPDATE customer_pilot_sessions SET status = 'stopped'"))
        await db.commit()
    async def phone():
        from app.models import Channel
        async with async_session_maker() as db:
            return (await db.get(Channel, pilot.channel_id)).phone_number_id
    pilot._phone = phone
    return {'reengage': {'enabled': True, 'tiers': [1, 2, 3, 4], 'send_hours_ist': [0, 24]}}


async def lead(pilot, *, name='Rahul Sharma', quiet=timedelta(days=2), offer=True, quote=True, heat='warm',
               intent='buying', customer_last=False, no_reply=False, order=False, stopped=False, outreach=None,
               human_recent=False, said_stop=False):
    from app.core.config import settings
    settings.whatsapp_phone_number_id = await pilot._phone()
    async with async_session_maker() as db:
        at = live.now() - quiet
        customer = Customer(id=uuid4(), phone='+9198' + str(uuid4().int)[:8], name=name)
        db.add(customer)
        await db.flush()
        conv = Conversation(id=uuid4(), customer_id=customer.id, channel_id=pilot.channel_id, brand_id=pilot.brand_id,
                            channel=ConversationChannel.WHATSAPP, started_at=at, last_customer_message_at=at)
        db.add(conv)
        await db.flush()
        session = Session(id=uuid4(), conversation_id=conv.id, status='stopped' if stopped else 'active', owner='pilot',
                          revision=1, summary='', lead={'heat': heat, 'intent': intent}, outreach_state=outreach)
        db.add(session)
        asked = Message(id=uuid4(), conversation_id=conv.id, sender_type=SenderType.CUSTOMER, message_type=MessageType.TEXT,
                        content='Not interested' if said_stop else 'What is the price?', created_at=at - timedelta(minutes=5))
        db.add(asked)
        await db.flush()
        run = Run(id=uuid4(), session_id=session.id, message_id=asked.id, revision=1, status='sent', proposal={},
                  quote={'spec': SPEC, 'total_paise': 349900, 'pay_now_paise': 100000} if quote or offer else None)
        db.add(run)
        reply = Message(id=uuid4(), conversation_id=conv.id, sender_type=SenderType.AI, message_type=MessageType.TEXT,
                        content='Total ₹3,499. Shall I send the payment QR?', created_at=at - timedelta(minutes=4),
                        whatsapp_message_id='out.' + uuid4().hex, delivered_at=at)
        db.add(reply)
        await db.flush()
        db.add(Outbound(id=uuid4(), run_id=run.id, ordinal=0, status='sent', provider_id=reply.whatsapp_message_id,
                        payload={'type': 'text', **({'_payment_offer': str(run.id)} if offer else {})}))
        if customer_last or no_reply:
            last = Message(id=uuid4(), conversation_id=conv.id, sender_type=SenderType.CUSTOMER,
                           message_type=MessageType.TEXT, content='I will confirm later', created_at=at)
            db.add(last)
            await db.flush()
            if no_reply:
                db.add(Run(id=uuid4(), session_id=session.id, message_id=last.id, revision=2, status='no_reply', proposal={}))
        if human_recent:
            from app.models import Agent
            from app.models.agent import AgentRole
            agent = Agent(id=uuid4(), email=uuid4().hex + '@invalid.test', password_hash='unused', name='Human',
                          role=AgentRole.ADMIN, is_active=True)
            db.add(agent)
            await db.flush()
            db.add(Message(id=uuid4(), conversation_id=conv.id, sender_type=SenderType.AGENT, agent_id=agent.id,
                           message_type=MessageType.TEXT, content='Hi, checking in', created_at=live.now() - timedelta(hours=5)))
        if order:
            from app.models.order import CardType, OrderStatus, PaymentStatus
            db.add(Order(id=uuid4(), customer_id=customer.id, brand_id=pilot.brand_id, order_number='SYN-' + uuid4().hex[:10],
                         amount=3499, subtotal=3499, advance_amount=1000, advance_paid=0, balance_paid=0, discount=0,
                         payment_status=PaymentStatus.PENDING, status=OrderStatus.PENDING, currency='INR', market='IN',
                         shipping_country='IN', card_type=CardType.CUSTOM))
        await db.commit()
        return conv.id, customer.id


async def run(cfg, now=None):
    async with async_session_maker() as db:
        return await reengage.send_due(db, cfg, now, client_for=FakeClient)


async def test_offer_lead_gets_one_interactive_template_and_a_ledger_entry(pilot, cfg):
    cid, customer_id = await lead(pilot)
    assert (await run(cfg))['sent'] == 1
    call = FakeClient.sent[0]
    assert call['template_name'] == 'cc_offer_return_v1'
    header, body, *buttons = call['components']
    assert header['parameters'][0]['image']['link'] == reengage.HERO
    assert [p['text'] for p in body['parameters']] == ['Rahul', 'custom metal card']
    assert [b['index'] for b in buttons] == ['0', '1', '2']
    async with async_session_maker() as db:
        entry = await db.scalar(select(Reengagement).where(Reengagement.customer_id == customer_id))
        assert (entry.status, entry.tier, entry.est_cost_paise) == ('sent', 1, 115)
        assert all(b['parameters'][0]['payload'] == f'reengage:{entry.id}:{b["index"]}' for b in buttons)
        message = await db.get(Message, entry.message_id)
        assert message.sender_type == SenderType.AI and message.whatsapp_message_id == entry.wamid
        assert 'Send payment QR · I have a question · Not interested' in message.content
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        assert session.last_reply_at == entry.sent_at


async def test_quote_only_and_hot_leads_get_the_design_template(pilot, cfg):
    await lead(pilot, offer=False, quote=True)
    await lead(pilot, offer=False, quote=False, heat='hot', intent='browsing', name='kingsannu1998')
    assert (await run(cfg))['sent'] == 2
    assert {c['template_name'] for c in FakeClient.sent} == {'cc_design_return_v1'}
    assert sorted(c['components'][1]['parameters'][0]['text'] for c in FakeClient.sent) == ['Rahul', 'there']


async def test_highest_tier_goes_first_when_room_is_short(pilot, cfg):
    await lead(pilot, offer=False, quote=False, heat='hot', intent='buying')
    await lead(pilot, offer=True)
    cfg['reengage']['per_run'] = 1
    assert (await run(cfg))['sent'] == 1
    assert FakeClient.sent[0]['template_name'] == 'cc_offer_return_v1'


@pytest.mark.parametrize('kind', ['order', 'stopped', 'declined', 'said_stop', 'human_recent', 'customer_waiting',
                                  'too_recent', 'too_old', 'cold', 'support'])
async def test_leads_that_must_never_be_messaged(pilot, cfg, kind):
    await lead(pilot, **{'order': {'order': True}, 'stopped': {'stopped': True},
        'declined': {'outreach': {'reason': 'declined'}}, 'said_stop': {'said_stop': True},
        'human_recent': {'human_recent': True}, 'customer_waiting': {'customer_last': True},
        'too_recent': {'quiet': timedelta(hours=6)}, 'too_old': {'quiet': timedelta(days=45)},
        'cold': {'offer': False, 'quote': False, 'heat': 'cold'},
        'support': {'intent': 'support'}}[kind])
    assert (await run(cfg))['sent'] == 0 and FakeClient.sent == []


async def test_a_deliberately_closed_deferral_is_eligible(pilot, cfg):
    await lead(pilot, no_reply=True)
    assert (await run(cfg))['sent'] == 1


async def test_budget_is_a_hard_ceiling_across_runs(pilot, cfg):
    for _ in range(3):
        await lead(pilot)
    cfg['reengage']['monthly_budget_paise'] = 250  # room for two sends at 115 paise
    assert (await run(cfg))['sent'] == 2
    second = await run(cfg)
    assert second['sent'] == 0 and second['status'] == 'budget_or_cap'
    async with async_session_maker() as db:
        assert await reengage.spent_paise(db, reengage.month_start()) == 230


async def test_one_template_per_lead_within_the_cooldown(pilot, cfg):
    await lead(pilot)
    assert (await run(cfg))['sent'] == 1
    assert (await run(cfg))['sent'] == 0


async def test_refused_and_undelivered_sends_are_not_counted(pilot, cfg):
    await lead(pilot)
    FakeClient.fail = True
    assert (await run(cfg))['failed'] == 1
    async with async_session_maker() as db:
        assert await reengage.spent_paise(db, reengage.month_start()) == 0
    FakeClient.fail = False
    _, customer_id = await lead(pilot)
    assert (await run(cfg))['sent'] == 1
    async with async_session_maker() as db:
        entry = await db.scalar(select(Reengagement).where(Reengagement.customer_id == customer_id))
        message = await db.get(Message, entry.message_id)
        message.failed_at, message.failure_reason = live.now(), '131049 marketing limit'
        await db.commit()
        await reengage.reconcile(db)
        await db.commit()
        assert (await db.get(Reengagement, entry.id)).status == 'failed'


async def test_disabled_or_outside_hours_sends_nothing(pilot, cfg):
    await lead(pilot)
    cfg['reengage']['enabled'] = False
    assert (await run(cfg))['status'] == 'idle'
    cfg['reengage'].update(enabled=True, send_hours_ist=[0, 0])
    assert (await run(cfg))['status'] == 'idle'
    assert FakeClient.sent == []


async def test_stats_report_spend_and_eligibility(pilot, cfg):
    await lead(pilot)
    await lead(pilot, offer=False, quote=False, heat='hot', intent='buying')
    cfg['reengage']['tiers'] = [1]
    await run(cfg)
    async with async_session_maker() as db:
        s = await reengage.stats(db, cfg)
    assert s['spent_paise'] == 115 and s['remaining_paise'] == 300000 - 115
    assert s['by_tier'][0]['tier'] == 1 and s['by_tier'][0]['sent'] == 1
    assert {e['tier']: e['count'] for e in s['eligible_now']}[3] == 1


async def test_a_refused_send_is_not_billed_but_still_cools_down(pilot, cfg):
    await lead(pilot)
    FakeClient.fail = True
    assert (await run(cfg))['failed'] == 1
    FakeClient.fail = False
    # 131049 and similar refusals repeat if retried at once; the lead waits out the cooldown.
    assert (await run(cfg))['sent'] == 0
    async with async_session_maker() as db:
        assert await reengage.spent_paise(db, reengage.month_start()) == 0


async def test_tapping_send_payment_qr_reaches_an_authorised_checkout(pilot, cfg):
    """The button must lead to a payment, not to Mira asking the question again."""
    from app.services.customer_pilot_payment_intent import checkout_context
    from app.models.customer_pilot import PilotRun as Run
    cid, _ = await lead(pilot, quiet=timedelta(days=2))
    # The quote message must carry the amounts it disclosed, as real quotes do.
    async with async_session_maker() as db:
        quote_msg = await db.scalar(select(Message).where(Message.conversation_id == cid,
            Message.sender_type == SenderType.AI).order_by(Message.created_at.desc()))
        quote_run = await db.scalar(select(Run).where(Run.message_id == (await db.scalar(select(Message.id).where(
            Message.conversation_id == cid, Message.sender_type == SenderType.CUSTOMER)))))
        from app.services.customer_pilot_policy import QuoteSpec, compute_quote
        from dataclasses import asdict
        q = compute_quote(QuoteSpec.model_validate(SPEC))
        quote_run.quote = {**asdict(q), 'spec': SPEC}
        quote_msg.content = f'Total price is ₹{q.total_paise // 100:,} with self-transfer. ₹{q.pay_now_paise // 100:,} advance to confirm your order. Shall I send the payment QR?'
        # Production sessions predate their quotes; context_start reads from session start.
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        session.created_at = live.now() - timedelta(days=5)
        await db.commit()
    assert (await run(cfg))['sent'] == 1
    _, mid = await pilot.incoming(cid, 'Send payment QR')
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        conv = await db.get(Conversation, cid)
        tap_run = await db.scalar(select(Run).where(Run.message_id == mid))
        if tap_run is None:  # The fixture only queues runs for its allowed recipient.
            tap_run = Run(id=uuid4(), session_id=session.id, message_id=mid, revision=session.revision, status='running', proposal={})
            db.add(tap_run)
            await db.flush()
        context = await checkout_context(db, conv, session, tap_run)
    assert context and context['decision_allowed'], context
    assert [m['text'] for m in context['customer_messages']] == ['Send payment QR']
