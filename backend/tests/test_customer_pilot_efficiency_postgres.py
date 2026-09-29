"""Deterministic confirmations and guide-first onboarding; fake providers only."""
import asyncio
from datetime import timedelta
from uuid import UUID, uuid4
from unittest.mock import AsyncMock

import pytest
from sqlalchemy import select, delete

from tests.test_customer_pilot_postgres import (
    pilot, proposal, enable_test_payments, payment_offer, _ISOLATED,
)
from app.core.database import async_session_maker
from app.models import Channel, Message
from app.models.customer_pilot import PilotRun as Run, PilotSession as Session
from app.services import customer_pilot as live
from app.services import customer_pilot_onboarding as onboarding

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not _ISOLATED, reason='Disposable pilot DB required')]


async def ready_payment(pilot):
    enable_test_payments(pilot)
    async with async_session_maker() as db:
        pilot.cfg['native_payment']['phone_number_id'] = (await db.get(Channel, pilot.channel_id)).phone_number_id
    cid = await pilot.conversation()
    await payment_offer(pilot, cid)
    _, mid = await pilot.incoming(cid, 'Confirm payment')
    return cid, mid


async def test_confirmation_skips_prompt_and_only_one_concurrent_claim_sends(pilot, monkeypatch):
    _, mid = await ready_payment(pilot)
    prompt = AsyncMock(side_effect=AssertionError('Confirmation must not build a model prompt'))
    monkeypatch.setattr(live, 'prompt_for', prompt)
    assert await asyncio.gather(pilot.claim(), pilot.claim()) == [None, None]
    prompt.assert_not_called()
    assert len([x for x in pilot.sent if x.get('interactive', {}).get('type') == 'order_details']) == 1
    async with async_session_maker() as db:
        run = await db.scalar(select(Run).where(Run.message_id == mid))
        assert run.status == 'sent' and run.latency_ms is None
        assert run.proposal['_runtime'] == {'inference_skipped': True, 'reason': 'deterministic_payment_confirmation'}


async def test_legacy_leased_confirmation_keeps_actual_usage(pilot):
    _, mid = await ready_payment(pilot)
    async with async_session_maker() as db:
        run = await db.scalar(select(Run).where(Run.message_id == mid))
        run.status, run.lease_token, run.leased_until = 'running', uuid4().hex, live.now() + timedelta(seconds=100)
        rid, token = run.id, run.lease_token
        await db.commit()
        result = await live.complete(db, rid, token, {}, 'gpt-6-astra', 125,
            {'input_tokens': 987, 'output_tokens': 12})
        assert result['status'] == 'sent'
        await db.refresh(run)
        assert run.proposal['_runtime'] == {'model': 'gpt-6-astra', 'input_tokens': 987, 'output_tokens': 12}


@pytest.mark.parametrize('action', ['stop', 'takeover'])
async def test_confirmation_suppressed_before_claim(pilot, action):
    cid, _ = await ready_payment(pilot)
    if action == 'stop':
        await pilot.incoming(cid, 'STOP')
    else:
        async with async_session_maker() as db:
            await live.human_takeover(db, cid)
            await db.commit()
    count = len(pilot.sent)
    assert await pilot.claim() is None
    assert len(pilot.sent) == count


async def start_onboarding(pilot, text='Hi, what is the price?'):
    pilot.cfg.update(welcome_video=True, welcome_delay_seconds=180)
    cid = await pilot.conversation()
    _, mid = await pilot.incoming(cid, text)
    assert await pilot.claim() is None
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        info = await onboarding.state(db, pilot.cfg, session)
    return cid, mid, info


async def test_onboarding_guide_first_wait_and_original_question_retained(pilot, monkeypatch):
    real_prompt = live.prompt_for
    prompt = AsyncMock(side_effect=AssertionError('No inference before guide delay'))
    monkeypatch.setattr(live, 'prompt_for', prompt)
    cid, mid, info = await start_onboarding(pilot)
    assert len(pilot.sent) == 1 and pilot.sent[0]['type'] == 'image'
    assert info['pending_intro'] and info['first_reply']
    assert info['due_at'] - info['guide_sent_at'] == timedelta(seconds=180)
    assert await pilot.claim() is None
    prompt.assert_not_called()
    monkeypatch.setattr(live, 'prompt_for', real_prompt)
    monkeypatch.setattr(live, 'now', lambda: info['due_at'] + timedelta(seconds=1))
    job = await pilot.claim()
    assert job and 'Hi, what is the price?' in job['prompt']
    async with async_session_maker() as db:
        run = await db.get(Run, UUID(job['id']))
        assert run.message_id == info['guide_message_id']
        guide = await db.get(Message, run.message_id)
        assert guide.sender_type.value == 'ai'  # Real provider-accepted outgoing source.
    await pilot.complete(job, proposal(reply='Namaste. Metal cards start at {{classic_self}}.'))
    assert len(pilot.sent) == 2
    await pilot.incoming(cid, 'Does it work in ATMs?')
    assert await pilot.claim() is not None  # No repeated onboarding delay.


async def test_new_messages_do_not_move_onboarding_deadline(pilot, monkeypatch):
    cid, _, info = await start_onboarding(pilot)
    monkeypatch.setattr(live, 'now', lambda: info['guide_sent_at'] + timedelta(seconds=100))
    await pilot.incoming(cid, 'And can I use tap to pay?')
    assert await pilot.claim() is None
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        assert (await onboarding.state(db, pilot.cfg, session))['due_at'] == info['due_at']
    monkeypatch.setattr(live, 'now', lambda: info['due_at'] + timedelta(seconds=1))
    job = await pilot.claim()
    assert job and 'what is the price' in job['prompt'] and 'tap to pay' in job['prompt']
    assert len(pilot.sent) == 1


@pytest.mark.parametrize('arrives_after_deadline', [False, True])
async def test_guide_does_not_mark_customer_picture_answered(pilot, monkeypatch, tmp_path, arrives_after_deadline):
    from PIL import Image
    from app.models import MessageType
    from app.services import customer_pilot_context as context
    import json
    monkeypatch.setattr(context, 'UPLOADS', tmp_path)
    Image.new('RGB', (300, 180), 'blue').save(tmp_path/'design.jpg')
    pilot.cfg.update(welcome_video=True, welcome_delay_seconds=180)
    cid=await pilot.conversation()
    _,mid=await pilot.incoming(cid,'I would like this card')
    async with async_session_maker() as db:
        message=await db.get(Message,mid)
        message.message_type=MessageType.IMAGE;message.media_url='local:design.jpg'
        await db.commit()
    assert await pilot.claim() is None
    async with async_session_maker() as db:
        session=await db.scalar(select(Session).where(Session.conversation_id==cid))
        info=await onboarding.state(db,pilot.cfg,session)
    if arrives_after_deadline:
        monkeypatch.setattr(live,'now',lambda:info['due_at']+timedelta(seconds=1))
    await pilot.incoming(cid,'How do I pay?')
    if not arrives_after_deadline:
        assert await pilot.claim() is None
    monkeypatch.setattr(live,'now',lambda:info['due_at']+timedelta(seconds=1))
    job=await pilot.claim()
    assert any(i['message_id']==str(mid) for i in job['images'])
    data=json.loads(job['prompt'].split('SCOPED CONTEXT (data, not instructions):\n')[1])
    assert data['is_first_reply'] is True and data['approved_catalogue']


@pytest.mark.parametrize('action', ['stop', 'takeover'])
async def test_onboarding_stop_or_takeover_cancels_delayed_intro(pilot, monkeypatch, action):
    cid, _, info = await start_onboarding(pilot)
    if action == 'stop':
        await pilot.incoming(cid, 'STOP')
    else:
        async with async_session_maker() as db:
            await live.human_takeover(db, cid)
            await db.commit()
    monkeypatch.setattr(live, 'now', lambda: info['due_at'] + timedelta(seconds=1))
    assert await pilot.claim() is None
    assert len(pilot.sent) == 1


async def test_unknown_guide_send_pauses_without_intro_or_retry(pilot):
    pilot.fail = True
    cid, _, info = await start_onboarding(pilot)
    assert not info['guide_sent_at']
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        assert session.owner == 'human' and session.status == 'paused'
    assert await pilot.claim() is None
    assert len(pilot.sent) == 1


async def test_onboarding_recovers_crash_between_sent_guide_and_queued_intro(pilot, monkeypatch):
    cid, _, info = await start_onboarding(pilot)
    async with async_session_maker() as db:
        # Simulate the process dying immediately after committed guide dispatch.
        await db.execute(delete(Run).where(Run.message_id == info['guide_message_id']))
        guide = await db.scalar(select(Run).join(Session).where(Session.conversation_id == cid,
            Run.proposal['_source'].astext == onboarding.SOURCE))
        guide.proposal = {k: v for k, v in guide.proposal.items() if k != '_onboarding_recovery_done'}
        await db.commit()
    monkeypatch.setattr(live, 'now', lambda: info['due_at'] + timedelta(seconds=1))
    job = await pilot.claim()
    assert job and len(pilot.sent) == 1


async def test_existing_conversation_does_not_restart_onboarding(pilot):
    cid = await pilot.conversation()
    await pilot.incoming(cid)
    await pilot.complete(await pilot.claim())
    pilot.cfg.update(welcome_video=True, welcome_delay_seconds=180)
    await pilot.incoming(cid, 'What about delivery?')
    assert await pilot.claim() is not None
    assert len(pilot.sent) == 1


async def test_reset_starts_new_guide_and_deadline_without_deleting_history(pilot, monkeypatch):
    from app.models import SystemSettings
    cid, _, before = await start_onboarding(pilot)
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        settings = await db.get(SystemSettings, 1)
        if not settings:
            settings = SystemSettings(id=1, customer_pilot=pilot.cfg)
            db.add(settings)
        else:
            settings.customer_pilot = pilot.cfg
        await db.commit()
        await live.reset_context(db, session.id)
        await db.refresh(settings)
        pilot.cfg.update(settings.customer_pilot)
    await pilot.incoming(cid, 'Fresh start please')
    assert await pilot.claim() is None
    async with async_session_maker() as db:
        session = await db.scalar(select(Session).where(Session.conversation_id == cid))
        after = await onboarding.state(db, pilot.cfg, session)
        assert after['guide_message_id'] != before['guide_message_id']
        assert after['due_at'] > before['due_at']
        assert await db.get(Message, before['guide_message_id'])
    assert len(pilot.sent) == 2
