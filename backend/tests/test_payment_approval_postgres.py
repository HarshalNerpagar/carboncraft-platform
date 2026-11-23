"""WhatsApp payment approval against a disposable PostgreSQL database; Meta and Redis are synthetic."""
import hashlib
import json
import re
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from types import SimpleNamespace as NS
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
import pytest_asyncio
from PIL import Image, ImageDraw
from sqlalchemy import delete, select, update
from sqlalchemy.exc import IntegrityError

from app.api.webhooks import whatsapp as webhook
from app.core.database import async_session_maker
import importlib
from app.integrations.whatsapp_client import WhatsAppAPIError
from app.models import Agent, AgentRole, Channel, Conversation, Customer, Message, MessageType, OrderAuditLog, SenderType, SystemSettings
from app.models.customer_pilot import PilotRun, PilotSession, PilotTask
from app.models.order import CardType, Order, OrderStatus, PaymentStatus, ServiceType
from app.models.order_attachment import AttachmentType, OrderAttachment
from app.models.payment import Payment, PaymentMethod, PaymentType, TransactionStatus
from app.models.payment_approval import PaymentApproval as PA
from app.models.payment_proof_capture import PaymentProofCapture as Capture
from app.queue import client as queue
from app.schemas.message import WhatsAppWebhookPayload
from app.services import customer_pilot as live, customer_pilot_context as visual, order_payment_continuation as flow
from app.services import payment_approval as pa, qualification_live
from app.services.order_payment_proofs import PROVIDER
from app.services.payment_service import PaymentService
from app.services.whatsapp_service import WhatsAppService
from test_customer_pilot_postgres import pilot, _ISOLATED

wc = importlib.import_module('app.integrations.whatsapp_client')

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable PostgreSQL required')]
WARNING = 'Check the bank account, not only this screenshot. Tap Received only if this exact amount has arrived.'


def fresh_phone():
    return '+9197' + str(uuid4().int)[:8]


class Fake:
    """Stands in for the Meta client; records what would have gone out."""
    def __init__(self, st):
        self.st = st

    def _out(self, kind, *rest):
        if self.st.fail:
            raise self.st.fail
        self.st.log.append((kind, *rest))
        return {'messages': [{'id': 'wamid.' + uuid4().hex}]}

    async def upload_media(self, content, mime, name):
        self.st.log.append(('upload', mime, len(content)))
        return 'media-' + hashlib.sha256(content).hexdigest()[:10]

    async def send_interactive_buttons(self, to, body_text, buttons, header_text=None, footer_text=None, header_image_id=None):
        return self._out('interactive', to, body_text, buttons, header_image_id)

    async def send_template_message(self, to, template_name, language_code='en', components=None):
        return self._out('template', to, template_name, language_code, components)

    async def send_text_message(self, to, message, **kwargs):
        self.st.log.append(('text', to, message))
        return {'messages': [{'id': 'wamid.' + uuid4().hex}]}


@pytest_asyncio.fixture
async def env(pilot, monkeypatch, tmp_path):
    st = pilot
    st.log, st.fail, st.enq, st.tmp, st.cids = [], None, AsyncMock(), tmp_path, []
    st.clock = datetime(2026, 10, 31, 4, 0, tzinfo=timezone.utc)  # 09:30 IST
    st.phone = fresh_phone()
    st.cfg.update(mode='production', production_enabled=True)
    monkeypatch.setattr(visual, 'UPLOADS', tmp_path)
    monkeypatch.setattr(pa, 'now', lambda: st.clock)
    monkeypatch.setattr(pa, 'whatsapp_client_for', lambda channel: Fake(st))
    monkeypatch.setattr(queue, 'enqueue', st.enq)

    async def real_config(db):
        value = (await db.execute(select(SystemSettings.customer_pilot).where(SystemSettings.id == 1))).scalar_one_or_none()
        return value if isinstance(value, dict) else {}
    monkeypatch.setattr(live, 'config', real_config)

    async with async_session_maker() as db:  # disposable DB only: earlier tests' orders must not join this lane
        assert _ISOLATED
        await db.execute(delete(PA))
        await db.execute(update(Order).values(awaiting_payment_verification=False))
        approver = Agent(id=uuid4(), email=uuid4().hex + '@invalid.test', password_hash='unusable', name='Synthetic Approver', role=AgentRole.ADMIN)
        db.add(approver)
        await db.commit()
        st.agent = approver.id
    st.block = dict(mode='live', approver_phone=st.phone, approver_name='Synthetic Approver', approver_agent_id=str(st.agent),
                    since='2026-10-01T00:00:00+00:00', hours_ist=[8, 22])

    async def configure(reset=False, **changes):
        async with async_session_maker() as db:
            row = await db.get(SystemSettings, 1)
            if row is None:
                row = SystemSettings(id=1)
                db.add(row)
            current = st.block if reset else ((row.customer_pilot or {}).get('payment_approval')) or st.block
            row.customer_pilot = {**st.cfg, 'payment_approval': {**current, **changes}}
            await db.commit()

    async def block():
        async with async_session_maker() as db:
            return (await db.scalar(select(SystemSettings.customer_pilot).where(SystemSettings.id == 1)))['payment_approval']

    st.configure, st.read_block = configure, block
    async with async_session_maker() as db:
        before = await db.scalar(select(SystemSettings.customer_pilot).where(SystemSettings.id == 1))
    await configure(reset=True)
    yield st
    # Leave the shared disposable database as other pilot test files expect it.
    async with async_session_maker() as db:
        await db.execute(update(PilotRun).where(PilotRun.status.in_(['queued', 'running']), PilotRun.session_id.in_(
            select(PilotSession.id).where(PilotSession.conversation_id.in_(st.cids)))).values(status='cancelled', lease_token=None))
        row = await db.get(SystemSettings, 1)
        if row is not None:
            row.customer_pilot = before
        await db.commit()


def sends(st, *kinds):
    return [entry for entry in st.log if entry[0] in kinds]


def asks(st):
    return sends(st, 'interactive', 'template')


async def case(st, *, amount=1000, hours_ago=1, same_image=None, awaiting=True, order_status=OrderStatus.PENDING,
               payment_state='success', reviewed=False, extra_pending=False, with_attachment=True):
    cid = await st.conversation()
    st.cids.append(cid)
    await st.incoming(cid, 'I paid')
    path = same_image or st.tmp / (uuid4().hex + '.jpg')
    if not same_image:
        frame = Image.new('RGB', (360, 640), tuple(int(c) for c in uuid4().bytes[:3]))
        ImageDraw.Draw(frame).text((10, 10), 'Synthetic receipt ' + uuid4().hex, fill='black')
        frame.save(path, 'JPEG')
    uploaded = st.clock - timedelta(hours=hours_ago)
    async with async_session_maker() as db:
        conv = await db.get(Conversation, cid)
        order = Order(id=uuid4(), order_number='PA-' + uuid4().hex[:8].upper(), customer_id=conv.customer_id, conversation_id=cid,
            brand_id=conv.brand_id, card_type=CardType.GOLD, service_type=ServiceType.FULL_SERVICE, amount=Decimal(4999),
            subtotal=Decimal(4999), advance_amount=Decimal(amount), advance_paid=0, balance_paid=0, status=order_status,
            payment_status=PaymentStatus.PENDING, awaiting_payment_verification=awaiting)
        payment = Payment(id=uuid4(), order_id=order.id, brand_id=order.brand_id, amount=Decimal(amount),
            payment_type=PaymentType.ADVANCE, method=PaymentMethod.UPI, status=TransactionStatus.PENDING, currency='INR')
        message = Message(id=uuid4(), conversation_id=cid, sender_type=SenderType.CUSTOMER, message_type=MessageType.IMAGE,
            media_url='local:' + path.name, content='', created_at=uploaded, whatsapp_message_id='wamid.in.' + uuid4().hex)
        db.add_all([order, payment, message])
        await db.flush()
        attachment = OrderAttachment(id=uuid4(), order_id=order.id, file_type=AttachmentType.IMAGE, file_path=str(path),
            file_name='payment-screenshot.jpg', file_size=1, mime_type='image/jpeg', storage_provider=PROVIDER, public_url=None,
            is_payment_proof=True, source_message_id=message.id, uploaded_at=uploaded,
            payment_proof_reviewed_at=uploaded if reviewed else None, receipt_metadata={'payment_state': payment_state})
        if with_attachment:
            db.add(attachment)
        if extra_pending:
            db.add(Payment(id=uuid4(), order_id=order.id, brand_id=order.brand_id, amount=Decimal(500),
                payment_type=PaymentType.BALANCE, method=PaymentMethod.UPI, status=TransactionStatus.PENDING, currency='INR'))
        await db.commit()
        return NS(cid=cid, oid=order.id, pid=payment.id, aid=attachment.id, mid=message.id, path=path, number=order.order_number)


async def tick(st):
    async with async_session_maker() as db:
        return await pa.tick(db)


async def rows(oid=None):
    async with async_session_maker() as db:
        q = select(PA).order_by(PA.created_at, PA.id).execution_options(populate_existing=True)
        return list(await db.scalars(q.where(PA.order_id == oid) if oid else q))


async def row_of(c):
    found = await rows(c.oid)
    return found[-1] if found else None


async def money_state(c):
    async with async_session_maker() as db:
        payment, order = await db.get(Payment, c.pid, populate_existing=True), await db.get(Order, c.oid, populate_existing=True)
        return payment, order


async def channel(st):
    async with async_session_maker() as db:
        return await db.get(Channel, st.channel_id)


def tap_message(st, *, sender=None, message_id=None):
    return NS(id=message_id or 'wamid.tap.' + uuid4().hex, from_=sender or st.phone[1:], timestamp=str(int(st.clock.timestamp())), type='interactive')


async def tap(st, row, act, *, sender=None, token=None, message_id=None, reply_id=None):
    reply_id = reply_id or f'paycheck:{row.id}:{act}:{token or row.button_token}'
    return await pa.intercept(tap_message(st, sender=sender, message_id=message_id), {'reply_id': reply_id}, await channel(st))


def texts(st):
    return [entry[2] for entry in sends(st, 'text')]


# ---- what gets asked ----------------------------------------------------------------

async def test_eligible_proof_is_asked_once_with_template_when_window_closed(env):
    c = await case(env)
    result = await tick(env)
    row = await row_of(c)
    assert result['sent'] == str(row.id) and row.status == 'asked' and row.via == 'template' and row.attempts == 1
    assert row.amount == 1000 and row.image_sha256 and row.provider_message_id.startswith('wamid.') and row.mode == 'live'
    (_, to, name, language, components), = sends(env, 'template')
    assert (name, language) == ('payment_check_v1', 'en') and to == env.phone
    assert sends(env, 'upload') and components[0]['type'] == 'header' and components[0]['parameters'][0]['image']['id'].startswith('media-')
    assert components[0]['parameters'][0]['type'] == 'image'
    params = [p['text'] for p in components[1]['parameters']]
    assert params == [c.number, '₹1,000', 'Synthetic pilot fixture', '31 Oct, 8:30 AM']
    assert not any(ch in p for p in params for ch in '\n\t\r')
    assert [b['parameters'][0]['payload'] for b in components[2:]] == [f'paycheck:{row.id}:{a}:{row.button_token}' for a in 'rnl']
    assert [b['index'] for b in components[2:]] == ['0', '1', '2'] and all(b['sub_type'] == 'quick_reply' for b in components[2:])
    await tick(env)
    assert len(asks(env)) == 1  # not re-sent before the resend interval


async def test_window_open_uses_interactive_with_image_header_and_warning(env):
    await env.configure(last_inbound_at=(env.clock - timedelta(hours=2)).isoformat())
    c = await case(env)
    await tick(env)
    (_, to, body, buttons, header), = sends(env, 'interactive')
    assert not sends(env, 'template') and header.startswith('media-')
    assert body.endswith(WARNING) and c.number in body and '₹1,000' in body and 'Synthetic pilot fixture' in body and '31 Oct, 8:30 AM' in body
    row = await row_of(c)
    assert buttons == [{'id': f'paycheck:{row.id}:{a}:{row.button_token}', 'title': t} for a, t in zip('rnl', ['Received', 'Not received', 'Check later'])]
    assert row.via == 'interactive'


def test_window_edges():
    t = datetime(2026, 10, 31, 4, 0, tzinfo=timezone.utc)
    assert pa.window_open({'last_inbound_at': (t - timedelta(hours=22, minutes=59)).isoformat()}, t)
    assert not pa.window_open({'last_inbound_at': (t - timedelta(hours=23, minutes=1)).isoformat()}, t)
    assert not pa.window_open({}, t) and not pa.window_open({'last_inbound_at': 'garbage'}, t)
    assert not pa.window_open({'last_inbound_at': (t + timedelta(hours=1)).isoformat()}, t)


async def test_proof_older_than_since_is_ignored(env):
    await env.configure(since=(env.clock - timedelta(minutes=30)).isoformat())
    c = await case(env, hours_ago=1)
    await tick(env)
    assert await rows(c.oid) == [] and env.log == []


@pytest.mark.parametrize('kwargs', [dict(reviewed=True), dict(payment_state='failed'), dict(order_status=OrderStatus.CANCELLED),
                                    dict(awaiting=False), dict(extra_pending=True)])
async def test_ineligible_cases_are_not_asked(env, kwargs):
    c = await case(env, **kwargs)
    await tick(env)
    assert await rows(c.oid) == [] and asks(env) == []


async def test_newest_proof_decides_for_the_order(env):
    c = await case(env, hours_ago=3)
    async with async_session_maker() as db:  # a newer screenshot read as failed overrides the older one
        newer = Message(id=uuid4(), conversation_id=c.cid, sender_type=SenderType.CUSTOMER, message_type=MessageType.IMAGE,
            media_url='local:' + c.path.name, content='', created_at=env.clock - timedelta(hours=1), whatsapp_message_id='wamid.in.' + uuid4().hex)
        db.add(newer)
        await db.flush()
        db.add(OrderAttachment(id=uuid4(), order_id=c.oid, file_type=AttachmentType.IMAGE, file_path=str(c.path), file_name='x.jpg', file_size=1,
            mime_type='image/jpeg', storage_provider=PROVIDER, is_payment_proof=True, source_message_id=newer.id,
            uploaded_at=env.clock - timedelta(hours=1), receipt_metadata={'payment_state': 'failed'}))
        await db.commit()
    await tick(env)
    assert asks(env) == []


async def test_only_one_asked_at_a_time_and_next_goes_after_a_decision(env):
    first, second = await case(env, hours_ago=3), await case(env, hours_ago=2)
    await tick(env)
    await tick(env)
    assert len(asks(env)) == 1
    assert (await row_of(first)).status == 'asked' and (await row_of(second)).status == 'queued'
    assert await tap(env, await row_of(first), 'n') is True
    assert (await row_of(first)).status == 'not_received'
    assert (await row_of(second)).status == 'asked' and len(asks(env)) == 2
    assert asks(env)[0][0] == 'template' and asks(env)[1][0] == 'interactive'  # his tap opened the window


async def test_hours_are_respected_but_closing_still_runs(env):
    c = await case(env)
    await tick(env)
    row = await row_of(c)
    other = await case(env)
    async with async_session_maker() as db:  # the dashboard verifies the first one
        await PaymentService(db).verify_payment(c.pid, env.agent)
    env.clock = datetime(2026, 10, 31, 20, 0, tzinfo=timezone.utc)  # 01:30 IST
    result = await tick(env)
    assert result == {'outside_hours': True}
    assert (await row_of(c)).status == 'closed' and await rows(other.oid) == [] and len(asks(env)) == 1
    env.clock = datetime(2026, 11, 1, 4, 0, tzinfo=timezone.utc)
    await tick(env)
    assert (await row_of(other)).status == 'asked'


async def test_overdue_reask_then_unanswered_and_lane_moves_on(env):
    first, second = await case(env, hours_ago=3), await case(env, hours_ago=2)
    await tick(env)
    row = await row_of(first)
    env.clock += timedelta(minutes=179)
    await tick(env)
    assert len(asks(env)) == 1
    env.clock += timedelta(minutes=2)
    await tick(env)
    again = await row_of(first)
    assert again.attempts == 2 and again.button_token == row.button_token and len(asks(env)) == 2 and (await row_of(second)).status == 'queued'
    env.clock += timedelta(minutes=181)
    await tick(env)
    assert (await row_of(first)).status == 'unanswered' and (await row_of(second)).status == 'asked'
    assert (await row_of(first)).attempts == 2


async def test_late_tap_on_unanswered_still_verifies(env):
    c = await case(env)
    await tick(env)
    row = await row_of(c)
    for _ in range(2):
        env.clock += timedelta(minutes=181)
        await tick(env)
    assert (await row_of(c)).status == 'unanswered'
    assert await tap(env, row, 'r') is True
    payment, order = await money_state(c)
    assert payment.status == TransactionStatus.SUCCESS and (await row_of(c)).status == 'received'


async def test_send_failures_back_off_then_mark_send_failed_and_lane_moves_on(env):
    first, second = await case(env, hours_ago=3), await case(env, hours_ago=2)
    env.fail = WhatsAppAPIError('synthetic', error_code=131047)
    await tick(env)
    row = await row_of(first)
    assert row.status == 'queued' and row.error == 'fail:1:131047' and row.next_ask_at == env.clock + timedelta(minutes=2)
    await tick(env)
    assert (await row_of(first)).error == 'fail:1:131047'  # backing off
    for step in (3, 5):
        env.clock += timedelta(minutes=step)
        await tick(env)
    assert (await row_of(first)).status == 'send_failed' and asks(env) == []
    env.fail = None
    await tick(env)
    assert (await row_of(second)).status == 'asked'


async def test_stale_queued_row_is_closed_not_asked(env):
    first, second = await case(env, hours_ago=3), await case(env, hours_ago=2)
    await tick(env)
    async with async_session_maker() as db:  # staff reviews the second screenshot by hand
        (await db.get(OrderAttachment, second.aid)).payment_proof_reviewed_at = env.clock
        await db.commit()
    await tap(env, await row_of(first), 'n')
    assert (await row_of(second)).status == 'closed' and len(asks(env)) == 1


# ---- the taps -----------------------------------------------------------------------

async def asked(env, **kwargs):
    c = await case(env, **kwargs)
    await tick(env)
    return c, await row_of(c)


async def test_live_received_verifies_exactly_like_the_dashboard(env):
    c, row = await asked(env)
    assert await tap(env, row, 'r') is True
    payment, order = await money_state(c)
    assert payment.status == TransactionStatus.SUCCESS and payment.verified_at and payment.verified_amount == 1000
    assert order.advance_paid == 1000 and order.payment_status == PaymentStatus.ADVANCE_PAID and order.verified_by_agent_id == env.agent
    assert order.awaiting_payment_verification is False and order.status == OrderStatus.ADVANCE_RECEIVED
    gateway = payment.gateway_response
    assert gateway['verification_source'] == 'supervisor_bank_receipt' and gateway['verified_by'] == str(env.agent)
    assert gateway[flow.KEY]['actor_id'] == gateway['verified_by'] and gateway['approval'] == {'channel': 'whatsapp', 'approval_id': str(row.id)}
    done = await row_of(c)
    assert done.status == 'received' and done.decided_at and done.decision_message_id.startswith('wamid.tap.')
    async with async_session_maker() as db:
        assert (await db.get(OrderAttachment, c.aid, populate_existing=True)).payment_proof_reviewed_at is not None
        audit = list(await db.scalars(select(OrderAuditLog).where(OrderAuditLog.order_id == c.oid)))
        assert any(a.agent_id == env.agent and 'WhatsApp' in a.description and 'Synthetic Approver' in a.description for a in audit)
    env.enq.assert_awaited_once_with('continue_verified_payment_task', str(c.pid))
    assert f'Done. Order {c.number}, amount ₹1,000 marked received.' in texts(env)


async def test_retransmitted_tap_verifies_once_and_enqueues_once(env):
    c, row = await asked(env)
    assert await tap(env, row, 'r', message_id='wamid.same') is True
    before = (await money_state(c))[0].verified_at
    sent = len(env.log)
    assert await tap(env, row, 'r', message_id='wamid.same') is True
    payment, _ = await money_state(c)
    assert payment.verified_at == before and env.enq.await_count == 1 and len(env.log) == sent
    assert len([t for t in texts(env) if t.startswith('Done.')]) == 1
    assert await tap(env, row, 'r') is True  # a second, different tap is told it is done
    assert texts(env)[-1] == 'This one is already done. Nothing changed.' and env.enq.await_count == 1


async def test_shadow_received_changes_no_payment(env):
    await env.configure(mode='shadow')
    c, row = await asked(env)
    assert row.mode == 'shadow'
    assert await tap(env, row, 'r') is True
    payment, order = await money_state(c)
    assert payment.status == TransactionStatus.PENDING and not payment.verified_at and order.advance_paid == 0
    assert order.awaiting_payment_verification is True and order.verified_by_agent_id is None and 'approval' not in (payment.gateway_response or {})
    assert (await row_of(c)).status == 'received' and f'Test mode: nothing was changed. Order {c.number}' in texts(env)
    env.enq.assert_not_awaited()
    async with async_session_maker() as db:
        assert not list(await db.scalars(select(OrderAuditLog).where(OrderAuditLog.order_id == c.oid, OrderAuditLog.agent_id.is_not(None))))


async def test_dashboard_verified_first_then_late_tap_credits_nothing(env):
    c, row = await asked(env)
    async with async_session_maker() as db:
        other = Agent(id=uuid4(), email=uuid4().hex + '@invalid.test', password_hash='x', name='Dashboard', role=AgentRole.ADMIN)
        db.add(other)
        await db.commit()
        await PaymentService(db).verify_payment(c.pid, other.id)
    payment, order = await money_state(c)
    stamp = payment.verified_at
    assert await tap(env, row, 'r') is True
    payment, order = await money_state(c)
    assert payment.verified_at == stamp and order.verified_by_agent_id == other.id and order.advance_paid == 1000
    assert 'approval' not in payment.gateway_response and 'already' in texts(env)[-1].lower()
    assert (await row_of(c)).status == 'closed'
    env.enq.assert_not_awaited()


async def test_amount_changed_after_ask_is_refused(env):
    c, row = await asked(env)
    async with async_session_maker() as db:
        (await db.get(Payment, c.pid)).amount = Decimal(1500)
        await db.commit()
    assert await tap(env, row, 'r') is True
    payment, order = await money_state(c)
    assert payment.status == TransactionStatus.PENDING and order.advance_paid == 0 and 'changed' in texts(env)[-1]
    assert (await row_of(c)).status == 'closed'
    env.enq.assert_not_awaited()


async def test_unusable_approver_agent_changes_nothing_and_row_stays_open(env):
    c, row = await asked(env)
    async with async_session_maker() as db:
        (await db.get(Agent, env.agent)).is_active = False
        await db.commit()
    assert await tap(env, row, 'r') is True
    payment, _ = await money_state(c)
    assert payment.status == TransactionStatus.PENDING and (await row_of(c)).status == 'asked' and 'not set up' in texts(env)[-1]


async def test_not_received_changes_no_money_and_sends_no_customer_message(env):
    c, row = await asked(env)
    assert await tap(env, row, 'n') is True
    payment, order = await money_state(c)
    assert payment.status == TransactionStatus.PENDING and order.advance_paid == 0 and order.awaiting_payment_verification is True
    assert (await row_of(c)).status == 'not_received' and 'Noted. Nothing changed. The team will check.' in texts(env)
    assert {pa._digits(entry[1]) for entry in env.log if entry[0] != 'upload'} == {env.phone[1:]}
    async with async_session_maker() as db:
        audit = list(await db.scalars(select(OrderAuditLog).where(OrderAuditLog.order_id == c.oid)))
        assert any('not arrived' in (a.description or '') for a in audit)
        assert not list(await db.scalars(select(Message).where(Message.conversation_id == c.cid, Message.sender_type != SenderType.CUSTOMER)))
    env.enq.assert_not_awaited()


async def test_not_received_creates_a_payment_review_task_when_a_run_exists(env):
    c = await case(env)
    async with async_session_maker() as db:
        session = await db.scalar(select(PilotSession).where(PilotSession.conversation_id == c.cid))
        run = await db.scalar(select(PilotRun).where(PilotRun.session_id == session.id))
        if run is None:
            pytest.skip('this pilot configuration creates no run to attach a task to')
    await tick(env)
    await tap(env, await row_of(c), 'n')
    async with async_session_maker() as db:
        task = await db.scalar(select(PilotTask).where(PilotTask.kind == 'payment_review', PilotTask.session_id == session.id))
        assert task and c.number in task.summary and 'not arrived' in task.summary


# ---- disputes: the founder is told, Mira is told, no QR is re-sent -------------------

async def as_pilot_payment(c):
    """Bind the case's payment to its chat the way a Mira QR payment is bound."""
    async with async_session_maker() as db:
        payment = await db.get(Payment, c.pid)
        payment.gateway_response = {'pilot': {'conversation_id': str(c.cid)}}
        await db.commit()


async def test_a_dispute_is_a_fact_for_mira_and_blocks_a_resent_qr(env):
    from app.services.customer_pilot_orders import context as order_context
    from app.services.customer_pilot_payments import PAYMENT_DISPUTE_NOTICE, payment_context, prepare_offer
    c, row = await asked(env)
    await as_pilot_payment(c)
    async with async_session_maker() as db:
        assert 'payment_not_received' not in await payment_context(db, await db.get(Conversation, c.cid))
        assert await pa.disputes(db, [c.oid]) == {}
    await tap(env, row, 'n')
    async with async_session_maker() as db:
        conv = await db.get(Conversation, c.cid)
        state = await payment_context(db, conv)
        assert state['payment_not_received'] is True and state['payment_not_received_at'] == env.clock.isoformat()
        assert state['status'] == 'pending' and state['verified'] is False
        assert await pa.disputes(db, [c.oid, None]) == {c.oid: {'payment_id': c.pid, 'reported_at': env.clock.isoformat()}}
        cfg = {'real_payments': True, 'payment_mechanism': 'direct_upi_qr', 'direct_qr': {'ready': True}}
        assert await prepare_offer(db, cfg, conv, None, None, None) == (None, PAYMENT_DISPUTE_NOTICE)
        session = await db.scalar(select(PilotSession).where(PilotSession.conversation_id == c.cid))
        support = await order_context(db, conv, session, env.clock - timedelta(days=30))
        (entry,) = [o for o in support['orders'] if o['order_number'] == c.number]
        assert entry['payment_not_received'] is True and entry['payment_needs_review'] is True
        assert entry['payment_not_received_at'] == env.clock.isoformat()
    assert {pa._digits(entry[1]) for entry in env.log if entry[0] != 'upload'} == {env.phone[1:]}  # no customer message
    # Both brains are told what the fact means: the base always, the owner with the order contract (situational).
    assert 'PAYMENT NOT RECEIVED: payment_not_received=true' in live.SYSTEM_PROMPT
    assert 'PAYMENT NOT RECEIVED: payment_not_received=true' in live.OWNER_SITUATIONAL['order']
    assert 'PAYMENT NOT RECEIVED' not in live.OWNER_POLICY  # the owner's stable prefix is unchanged


async def test_the_dispute_fact_ends_when_money_moves_and_ignores_shadow_mode(env):
    c, row = await asked(env)
    await tap(env, row, 'n')
    async with async_session_maker() as db:
        assert c.oid in await pa.disputes(db, [c.oid])
        (await db.get(PA, row.id)).mode = 'shadow'
        await db.commit()
        assert await pa.disputes(db, [c.oid]) == {}
        (await db.get(PA, row.id)).mode = 'live'
        (await db.get(Payment, c.pid)).status = TransactionStatus.SUCCESS
        await db.commit()
        assert await pa.disputes(db, [c.oid]) == {}


async def test_a_dispute_task_is_the_founders_and_names_the_amount(env):
    from app.services import customer_pilot_owed_alerts as alerts
    c = await case(env)
    async with async_session_maker() as db:
        session = await db.scalar(select(PilotSession).where(PilotSession.conversation_id == c.cid))
        if await db.scalar(select(PilotRun).where(PilotRun.session_id == session.id)) is None:
            pytest.skip('this pilot configuration creates no run to attach a task to')
    await tick(env)
    await tap(env, await row_of(c), 'n')
    async with async_session_maker() as db:
        task = await db.scalar(select(PilotTask).where(PilotTask.kind == 'payment_review', PilotTask.session_id == session.id))
    assert task.owner == 'founder' and task.title == 'Approver says payment not received' and task.status == 'open'
    assert alerts.what_to_do(task, 'new') == ('Approver says payment not received. '
        f'Synthetic Approver says the ₹1,000 payment for order {c.number} has not arrived in the bank.')
    people = alerts.recipients({'people': {'sayali': '+919100000001'}, 'founder_phone': '+919100000009'})
    assert alerts.route(people, task.owner) == ('founder', '+919100000009')


async def test_a_father_item_escalates_only_when_no_approval_waits_on_him(env):
    from app.services import customer_pilot_owed_alerts as alerts
    c, row = await asked(env)
    old = NS(created_at=env.clock - timedelta(hours=3), session_id=None, kind='payment_review')
    young = NS(created_at=env.clock - timedelta(minutes=30), session_id=None, kind='payment_review')
    async with async_session_maker() as db:
        assert await alerts.escalation_due(db, old, c.cid, {}, env.clock) is False  # he is being asked right now
    await tap(env, row, 'l')
    async with async_session_maker() as db:
        assert await alerts.escalation_due(db, old, c.cid, {}, env.clock) is False  # 'later' still waits on him
    await tap(env, await row_of(c), 'n')
    async with async_session_maker() as db:
        assert await alerts.escalation_due(db, old, c.cid, {}, env.clock) is True
        assert await alerts.escalation_due(db, young, c.cid, {}, env.clock) is False
        assert await alerts.escalation_due(db, young, c.cid, {'escalate_after_minutes': 15}, env.clock) is True


async def test_a_father_item_already_answered_by_a_verified_payment_is_not_escalated(env):
    from app.services import customer_pilot_owed_alerts as alerts
    c, row = await asked(env)
    async with async_session_maker() as db:
        session = await db.scalar(select(PilotSession).where(PilotSession.conversation_id == c.cid))
    item = NS(created_at=env.clock - timedelta(hours=3), session_id=session.id, kind='payment_review')
    await tap(env, row, 'r')  # verified after the item was opened: the item is answered, only not yet swept
    async with async_session_maker() as db:
        assert await alerts.escalation_due(db, item, c.cid, {}, env.clock + timedelta(hours=1)) is False
        assert await alerts.escalation_due(db, NS(created_at=env.clock - timedelta(hours=3), session_id=session.id,
            kind='urgent_delivery'), c.cid, {}, env.clock + timedelta(hours=1)) is True  # evidence that cannot close it


async def test_check_later_returns_later_and_parks_after_the_limit(env):
    c, row = await asked(env)
    assert await tap(env, row, 'l') is True
    later = await row_of(c)
    assert later.status == 'later' and later.later_count == 1 and later.next_ask_at == env.clock + timedelta(minutes=120)
    payment, order = await money_state(c)
    assert payment.status == TransactionStatus.PENDING and order.advance_paid == 0
    await tick(env)
    assert len(asks(env)) == 1
    for count in (2, 3):
        env.clock += timedelta(minutes=121)
        await tick(env)
        assert (await row_of(c)).status == 'asked'
        await tap(env, await row_of(c), 'l')
    assert (await row_of(c)).status == 'unanswered' and (await row_of(c)).later_count == 3
    assert {pa._digits(entry[1]) for entry in env.log if entry[0] != 'upload'} == {env.phone[1:]}


# ---- who may tap --------------------------------------------------------------------

@pytest.mark.parametrize('how', ['forged_token', 'wrong_sender', 'suffix_only_number', 'malformed', 'bad_uuid', 'bad_action', 'unknown_row', 'foreign_row_phone'])
async def test_untrusted_taps_have_no_effect(env, how):
    c, row = await asked(env)
    sent = len(env.log)
    kwargs = {}
    if how == 'forged_token':
        kwargs = dict(token='forged-' + row.button_token)
    elif how == 'wrong_sender':
        kwargs = dict(sender='919000000099')
    elif how == 'suffix_only_number':
        kwargs = dict(sender=env.phone[-10:])  # same last ten digits, no country code
    elif how == 'malformed':
        kwargs = dict(reply_id=f'paycheck:{row.id}:r')
    elif how == 'bad_uuid':
        kwargs = dict(reply_id='paycheck:not-a-uuid:r:' + row.button_token)
    elif how == 'bad_action':
        kwargs = dict(reply_id=f'paycheck:{row.id}:x:{row.button_token}')
    elif how == 'unknown_row':
        kwargs = dict(reply_id=f'paycheck:{uuid4()}:r:{row.button_token}')
    elif how == 'foreign_row_phone':
        async with async_session_maker() as db:
            (await db.get(PA, row.id)).approver_phone = '+919000000098'
            await db.commit()
    assert await tap(env, row, 'r', **kwargs) is True
    payment, order = await money_state(c)
    assert payment.status == TransactionStatus.PENDING and order.advance_paid == 0
    assert (await row_of(c)).status == 'asked' and (await row_of(c)).decision_message_id is None
    assert len(env.log) == sent  # no reply to a forger
    env.enq.assert_not_awaited()
    if how in {'wrong_sender', 'suffix_only_number'}:  # a stranger cannot open the approver's window
        assert (await env.read_block()).get('last_inbound_at') is None


async def test_tap_on_another_channel_has_no_effect(env):
    c, row = await asked(env)
    other = NS(id=uuid4(), phone_number_id='other')
    assert await pa.intercept(tap_message(env), {'reply_id': f'paycheck:{row.id}:r:{row.button_token}'}, other) is True
    assert (await money_state(c))[0].status == TransactionStatus.PENDING and (await row_of(c)).status == 'asked'


async def test_ordinary_customers_and_mode_off_are_untouched(env):
    stranger = NS(id='wamid.x', from_='919000000077', timestamp='1', type='text')
    assert await pa.intercept(stranger, {'reply_id': None, 'content': 'hello'}, await channel(env)) is False
    assert await pa.intercept(stranger, {'reply_id': 'some_other_button'}, await channel(env)) is False
    approver_text = tap_message(env)
    assert await pa.intercept(approver_text, {'reply_id': None}, await channel(env)) is True  # live: consumed
    await env.configure(mode='off')
    assert await pa.intercept(approver_text, {'reply_id': None}, await channel(env)) is False
    assert await pa.intercept(stranger, {'reply_id': 'paycheck:x'}, await channel(env)) is True  # swallowed even when off


async def test_mode_off_is_inert_and_unknown_mode_counts_as_off(env):
    c, row = await asked(env)
    sent = len(asks(env))
    for mode in ('off', 'banana', None):
        await env.configure(mode=mode)
        other = await case(env)
        assert await tick(env) == {'mode': 'off'}
        assert await rows(other.oid) == [] and len(asks(env)) == sent
    assert await tap(env, row, 'r') is True  # a stale button while off
    assert (await money_state(c))[0].status == TransactionStatus.PENDING and len(asks(env)) == sent
    assert 'not active' in texts(env)[-1] and (await row_of(c)).status == 'asked'
    env.enq.assert_not_awaited()


async def test_config_unreadable_only_blocks_paycheck_messages(env, monkeypatch):
    async def broken(db):
        raise RuntimeError('database unavailable')
    monkeypatch.setattr(live, 'config', broken)
    stranger = NS(id='wamid.x', from_='919000000077', timestamp='1', type='text')
    assert await pa.intercept(stranger, {'reply_id': 'btn'}, await channel(env)) is False
    with pytest.raises(RuntimeError):
        await pa.intercept(stranger, {'reply_id': 'paycheck:abc'}, await channel(env))


async def test_failed_verification_raises_for_retry_and_retry_verifies_once(env, monkeypatch):
    c, row = await asked(env)
    original = PaymentService.verify_payment

    async def boom(self, *args, **kwargs):
        raise RuntimeError('synthetic database failure')
    monkeypatch.setattr(PaymentService, 'verify_payment', boom)
    with pytest.raises(RuntimeError):
        await tap(env, row, 'r', message_id='wamid.retry')
    payment, order = await money_state(c)
    assert payment.status == TransactionStatus.PENDING and order.advance_paid == 0
    after = await row_of(c)
    assert after.status == 'asked' and after.decision_message_id is None and 'approval' not in (payment.gateway_response or {})
    monkeypatch.setattr(PaymentService, 'verify_payment', original)
    assert await tap(env, row, 'r', message_id='wamid.retry') is True
    assert (await money_state(c))[0].status == TransactionStatus.SUCCESS and env.enq.await_count == 1


# ---- the same image twice -----------------------------------------------------------

async def test_duplicate_of_a_credited_image_is_never_asked_or_credited(env):
    first, row = await asked(env)
    second = await case(env, same_image=first.path)
    await tap(env, row, 'r')
    assert (await money_state(first))[0].status == TransactionStatus.SUCCESS
    await tick(env)
    dup = await row_of(second)
    assert dup.status == 'duplicate' and len(asks(env)) == 1
    assert (await money_state(second))[0].status == TransactionStatus.PENDING


@pytest.mark.parametrize('where', ['capture', 'evidence'])
async def test_image_used_on_another_order_is_never_asked(env, where):
    other = await case(env, awaiting=False)
    target = await case(env, same_image=other.path)
    async with async_session_maker() as db:
        sha = hashlib.sha256(await visual.read_message_image(await db.get(Message, target.mid))).hexdigest()
        if where == 'capture':
            session = await db.scalar(select(PilotSession).where(PilotSession.conversation_id == other.cid))
            db.add(Capture(id=uuid4(), session_id=session.id, conversation_id=other.cid, message_id=other.mid, order_id=other.oid,
                status='captured', attempts=1, image_sha256=sha))
        else:
            (await db.get(Payment, other.pid)).gateway_response = {'receipt_evidence': {'image_sha256': sha}}
        await db.commit()
    await tick(env)
    assert (await row_of(target)).status == 'duplicate' and asks(env) == []


async def test_image_credited_between_ask_and_tap_is_refused(env):
    other = await case(env, awaiting=False)
    c, row = await asked(env)
    async with async_session_maker() as db:
        db.add(PA(id=uuid4(), order_id=other.oid, payment_id=other.pid, attachment_id=other.aid, mode='live', approver_phone=row.approver_phone,
            amount=Decimal(1000), button_token='t', status='received', image_sha256=row.image_sha256))
        await db.commit()
    assert await tap(env, row, 'r') is True
    assert (await money_state(c))[0].status == TransactionStatus.PENDING and (await row_of(c)).status == 'duplicate'
    assert 'already used' in texts(env)[-1]
    env.enq.assert_not_awaited()


async def test_database_allows_one_live_received_row_per_image(env):
    a, b = await case(env, awaiting=False), await case(env, awaiting=False)
    sha = 'f' * 64

    async def add(c, **kw):
        async with async_session_maker() as db:
            db.add(PA(id=uuid4(), order_id=c.oid, payment_id=c.pid, attachment_id=c.aid, approver_phone='+919000000001', amount=Decimal(1),
                button_token='t', image_sha256=sha, **kw))
            await db.commit()
    await add(a, mode='live', status='received')
    await add(b, mode='shadow', status='received')
    await add(b, mode='live', status='asked')
    with pytest.raises(IntegrityError):
        await add(b, mode='live', status='received')
    with pytest.raises(IntegrityError):  # one row per attachment and mode
        await add(a, mode='live', status='asked')


# ---- the webhook hook ---------------------------------------------------------------

def webhook_payload(st, phone_number_id, sender, **fields):
    message = {'from': sender, 'id': 'wamid.in.' + uuid4().hex, 'timestamp': str(int(st.clock.timestamp()))} | fields
    body = {'object': 'whatsapp_business_account', 'entry': [{'id': 'w', 'changes': [{'field': 'messages', 'value': {
        'messaging_product': 'whatsapp', 'metadata': {'phone_number_id': phone_number_id, 'display_phone_number': 'x'},
        'contacts': [{'wa_id': sender, 'profile': {'name': 'Synthetic'}}], 'messages': [message]}}]}]}
    payload = WhatsAppWebhookPayload.model_validate(body)
    return payload, payload.get_messages_with_phone_number_id()


def interactive(row, act='r'):
    return dict(type='interactive', interactive={'type': 'button_reply', 'button_reply': {'id': f'paycheck:{row.id}:{act}:{row.button_token}', 'title': 'Received'}})


def quick_reply(row, act='r'):
    return dict(type='button', button={'payload': f'paycheck:{row.id}:{act}:{row.button_token}', 'text': 'Received'})


async def phone_number_id(st):
    return (await channel(st)).phone_number_id


@pytest.mark.parametrize('shape', [interactive, quick_reply])
async def test_reply_id_is_populated_for_button_and_interactive(env, shape):
    c, row = await asked(env)
    payload, pairs = webhook_payload(env, await phone_number_id(env), env.phone[1:], **shape(row))
    parsed = WhatsAppService().parse_incoming_message(pairs[0][0])
    assert parsed['reply_id'] == f'paycheck:{row.id}:r:{row.button_token}'


@pytest.mark.parametrize('shape', [interactive, quick_reply])
async def test_customer_sending_a_paycheck_payload_creates_nothing_and_reaches_no_pilot(env, monkeypatch, shape):
    c, row = await asked(env)
    pilot_inbound, flow_inbound = AsyncMock(return_value=True), AsyncMock(return_value=None)
    monkeypatch.setattr(live, 'record_inbound', pilot_inbound)
    monkeypatch.setattr(qualification_live, 'record_inbound', flow_inbound)
    stranger = '9198' + str(uuid4().int)[:8]
    payload, pairs = webhook_payload(env, await phone_number_id(env), stranger, **shape(row))
    await webhook.process_incoming_messages(payload, pairs)
    pilot_inbound.assert_not_awaited()
    flow_inbound.assert_not_awaited()
    async with async_session_maker() as db:
        assert await db.scalar(select(Customer.id).where(Customer.phone == '+' + stranger)) is None
        assert await db.scalar(select(Message.id).where(Message.whatsapp_message_id == pairs[0][0].id)) is None
    assert (await money_state(c))[0].status == TransactionStatus.PENDING and (await row_of(c)).status == 'asked'


async def test_approver_text_creates_no_customer_and_never_reaches_record_inbound(env, monkeypatch):
    c, row = await asked(env)
    pilot_inbound, flow_inbound = AsyncMock(return_value=True), AsyncMock(return_value=None)
    monkeypatch.setattr(live, 'record_inbound', pilot_inbound)
    monkeypatch.setattr(qualification_live, 'record_inbound', flow_inbound)
    env.clock += timedelta(minutes=5)
    payload, pairs = webhook_payload(env, await phone_number_id(env), env.phone[1:], type='text', text={'body': 'hello'})
    await webhook.process_incoming_messages(payload, pairs)
    pilot_inbound.assert_not_awaited()
    flow_inbound.assert_not_awaited()
    async with async_session_maker() as db:
        assert await db.scalar(select(Customer.id).where(Customer.phone == env.phone)) is None
        assert await db.scalar(select(Message.id).where(Message.whatsapp_message_id == pairs[0][0].id)) is None
    assert 'Only the buttons work here. Payment checks waiting: 1' in texts(env)
    assert pa._when((await env.read_block())['last_inbound_at']) == env.clock.replace(microsecond=0)


async def test_approver_tap_through_the_webhook_verifies_and_is_consumed(env, monkeypatch):
    c, row = await asked(env)
    pilot_inbound = AsyncMock(return_value=True)
    monkeypatch.setattr(live, 'record_inbound', pilot_inbound)
    payload, pairs = webhook_payload(env, await phone_number_id(env), env.phone[1:], **quick_reply(row))
    await webhook.process_incoming_messages(payload, pairs)
    pilot_inbound.assert_not_awaited()
    assert (await money_state(c))[0].status == TransactionStatus.SUCCESS


async def test_handler_failure_on_a_tap_fails_the_batch_so_the_inbox_retries(env, monkeypatch):
    c, row = await asked(env)

    async def boom(self, *args, **kwargs):
        raise RuntimeError('synthetic')
    monkeypatch.setattr(PaymentService, 'verify_payment', boom)
    payload, pairs = webhook_payload(env, await phone_number_id(env), env.phone[1:], **interactive(row))
    with pytest.raises(RuntimeError, match='inbound_messages_failed:1'):
        await webhook.process_incoming_messages(payload, pairs)


# ---- the client and helpers ---------------------------------------------------------

async def test_interactive_payload_is_unchanged_without_header_image_id(monkeypatch):
    sent = []

    class Http:
        async def post(self, url, headers=None, json=None, **kwargs):
            sent.append(json)
            return NS(status_code=200, json=lambda: {'messages': [{'id': 'wamid.x'}]}, text='')

    @asynccontextmanager
    async def pool(**kwargs):
        yield Http()
    monkeypatch.setattr(wc, 'pooled_client', pool)
    client = wc.WhatsAppClient(phone_number_id='1', access_token='t')
    buttons = [{'id': 'a', 'title': 'A'}, {'id': 'b', 'title': 'B'}]
    await client.send_interactive_buttons('919000000001', 'Body', buttons)
    await client.send_interactive_buttons('919000000001', 'Body', buttons, header_text='H', footer_text='F')
    await client.send_interactive_buttons('919000000001', 'Body', buttons, header_image_id='media-1')
    plain = {'messaging_product': 'whatsapp', 'recipient_type': 'individual', 'to': '919000000001', 'type': 'interactive',
             'interactive': {'type': 'button', 'body': {'text': 'Body'}, 'action': {'buttons': [
                 {'type': 'reply', 'reply': {'id': 'a', 'title': 'A'}}, {'type': 'reply', 'reply': {'id': 'b', 'title': 'B'}}]}}}
    assert json.dumps(sent[0]) == json.dumps(plain)
    texty = json.loads(json.dumps(plain))
    texty['interactive']['header'] = {'type': 'text', 'text': 'H'}
    texty['interactive']['footer'] = {'text': 'F'}
    assert json.dumps(sent[1]) == json.dumps(texty)
    imagey = json.loads(json.dumps(plain))
    imagey['interactive']['header'] = {'type': 'image', 'image': {'id': 'media-1'}}
    assert json.dumps(sent[2]) == json.dumps(imagey)


def test_customer_name_and_parameter_hygiene():
    assert pa.clean('Ra\njesh\t  Kumar-Singh Jr.') == 'Rajesh Kumar-Singh Jr.'
    assert pa.clean('  <b>Asha</b>_{{x}}  ') == 'bAshabx'
    assert pa.clean('') == pa.clean(None) == pa.clean('!!! ??') == 'Customer'
    assert len(pa.clean('x' * 100)) == 30 and pa.clean('Zoë Müller') == 'Zoë Müller'
    assert pa.flat('a\n\nb\tc  d') == 'a b c d'
    assert pa.stamp(datetime(2026, 10, 31, 10, 11, tzinfo=timezone.utc)) == '31 Oct, 3:41 PM'
    assert pa.stamp(datetime(2026, 11, 1, 18, 30, tzinfo=timezone.utc)) == '2 Nov, 12:00 AM'
