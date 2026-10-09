"""Paid address-confirmation invitations, fake Meta and actual isolated PG."""
import asyncio
from datetime import timedelta
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy import select

from tests.test_shiprocket_pickup_notifications import case, ISOLATED
from app.core.database import async_session_maker
from app.models import Message
from app.models.customer_pilot import PilotSession
from app.models.order import Order
from app.models.shiprocket_pickup import ShiprocketPickupIntent as Intent, ShiprocketPickupStep as Step
from app.services import shiprocket_pickup_notifications as notices, shiprocket_pickup_service as flow
from app.services import shiprocket_pickup_form_templates as template

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not ISOLATED, reason='Exact disposable messaging DB required')]


async def ready(case):
    async with async_session_maker() as db:
        intent = await db.get(Intent, case.id)
        intent.state = 'awaiting_confirmation'
        intent.awb = intent.pickup_date = intent.label_url = intent.courier = None
        intent.address = {'name': 'Synthetic Collection Contact', 'phone': '9000000000',
            'address': '12 Synthetic Road', 'landmark': '', 'city': 'Nashik',
            'state': 'Maharashtra', 'pincode': '422003', 'email': 'synthetic@example.invalid'}
        intent.address_digest = flow.digest(intent.address)
        await db.commit()


async def run(case):
    async with async_session_maker() as db:
        await notices.notify_form(db, case.id)


async def row(case):
    async with async_session_maker() as db:
        return await db.scalar(select(Step).where(Step.intent_id == case.id, Step.step == notices.FORM_STEP))


async def test_five_concurrent_invites_send_one_secure_form_to_buyer(case):
    await ready(case)
    case.delay = True
    await asyncio.gather(*(run(case) for _ in range(5)))
    assert len(case.sent) == 1
    payload = case.sent[0]
    assert payload['to'] == case.recipient and payload['to'] != '919000000000'
    assert payload['type'] == 'text' and payload['text']['preview_url'] is False
    assert 'https://shiprocket.carboncraft.in/pickup/forward/' in payload['text']['body']
    assert 'review and confirm the pickup details' in payload['text']['body']
    async with async_session_maker() as db:
        intent = await db.get(Intent, case.id)
        assert flow.token_for(intent) in payload['text']['body']
        assert intent.state == 'awaiting_confirmation' and intent.confirmed_at is None
        assert not intent.otp_requested and not intent.provider_order_id and not intent.provider_shipment_id
        notice = await db.scalar(select(Step).where(Step.intent_id == case.id, Step.step == notices.FORM_STEP))
        message = await db.get(Message, notice.result['message_id'])
        assert message.message_type.value == 'text' and not message.media_url
        assert flow.token_for(intent) not in message.content
    await run(case)
    assert len(case.sent) == 1


@pytest.mark.parametrize('owner,status,reason', [('human', 'paused', 'human_owned'), ('human', 'stopped', 'stopped')])
async def test_ownership_and_stop_hold_form_invites(case, owner, status, reason):
    await ready(case)
    async with async_session_maker() as db:
        session = await db.get(PilotSession, case.sid)
        session.owner, session.status = owner, status
        await db.commit()
    await run(case)
    assert not case.sent and (await row(case)).result['reason'] == reason


async def test_outside_window_only_exact_approved_url_template(case, monkeypatch):
    await ready(case)
    async with async_session_maker() as db:
        session = await db.get(PilotSession, case.sid)
        session.last_inbound_at = notices.now() - timedelta(days=2)
        await db.commit()
    approved = AsyncMock(return_value=False)
    monkeypatch.setattr(notices, 'approved_template', approved)
    await run(case)
    assert not case.sent and (await row(case)).result['reason'] == 'form_template_required'
    assert approved.call_args.args[1] is template
    approved.return_value = True
    await run(case)
    payload = case.sent[0]
    assert payload['type'] == 'template' and payload['template']['name'] == template.NAME
    assert payload['template']['components'][1]['sub_type'] == 'url'


async def test_customer_advance_during_template_check_cancels_invite(case, monkeypatch):
    await ready(case)
    async with async_session_maker() as db:
        session = await db.get(PilotSession, case.sid)
        session.last_inbound_at = notices.now() - timedelta(days=2)
        await db.commit()
    async def approved(*args):
        async with async_session_maker() as other:
            intent = await other.get(Intent, case.id)
            intent.state, intent.confirmed_at = 'queued', notices.now()
            await other.commit()
        return True
    monkeypatch.setattr(notices, 'approved_template', approved)
    await run(case)
    assert not case.sent and (await row(case)).state == 'cancelled'


@pytest.mark.parametrize('change', ['no_address', 'changed_digest', 'already_confirmed', 'trial', 'old_intent', 'rollout_off', 'old_unselected_order'])
async def test_ineligible_form_stages_never_send(case, monkeypatch, change):
    await ready(case)
    async with async_session_maker() as db:
        intent, order = await db.get(Intent, case.id), await db.get(Order, case.order_id)
        if change == 'no_address': intent.address = None
        if change == 'changed_digest': intent.address = {**intent.address, 'address': 'Changed without accepted snapshot'}
        if change == 'already_confirmed': intent.state, intent.confirmed_at = 'awaiting_otp', notices.now()
        if change == 'trial': intent.purpose, intent.state = 'founder_trial', 'cancelled'
        if change == 'old_intent': intent.created_at = notices.now() - timedelta(days=1)
        if change == 'rollout_off': monkeypatch.setenv('SR_FORWARD_PICKUP_ENABLED', 'false')
        if change == 'old_unselected_order': order.created_at = notices.now() - timedelta(days=1)
        await db.commit()
    await run(case)
    assert not case.sent


async def test_exact_old_order_exception_delegates_to_service_not_broad_backfill(case, monkeypatch):
    await ready(case)
    async with async_session_maker() as db:
        order = await db.get(Order, case.order_id)
        order.created_at = notices.now() - timedelta(days=1)
        await db.commit()
    monkeypatch.setenv('SR_FORWARD_PICKUP_EXISTING_ORDER_ID', str(case.order_id))
    await run(case)
    assert len(case.sent) == 1


async def test_existing_order_exception_requires_global_rollout(case, monkeypatch):
    await ready(case)
    async with async_session_maker() as db:
        order = await db.get(Order, case.order_id)
        order.created_at = notices.now() - timedelta(days=1)
        await db.commit()
    monkeypatch.setenv('SR_FORWARD_PICKUP_EXISTING_ORDER_ID', str(case.order_id))
    monkeypatch.setenv('SR_FORWARD_PICKUP_ENABLED', 'false')
    await run(case)
    assert not case.sent and (await row(case)).result['reason'] == 'order_unavailable'


async def test_valid_stored_website_advance_is_not_forced_to_ordinary_amount(case):
    await ready(case)
    async with async_session_maker() as db:
        order = await db.get(Order, case.order_id)
        order.advance_amount, order.advance_paid = 900, 900  # Signed ₹500 advance + ₹400 pickup.
        await db.commit()
    await run(case)
    assert len(case.sent) == 1


async def test_scheduler_dispatches_form_stage_without_customer_confirmation(case):
    await ready(case)
    await notices.process_due()
    own = [payload for payload in case.sent if payload['to'] == case.recipient]
    assert len(own) == 1 and own[0]['type'] == 'text'
    async with async_session_maker() as db:
        intent = await db.get(Intent, case.id)
        assert not intent.otp_requested and not intent.confirmed_at and not intent.provider_order_id
    await notices.process_due()
    assert len([payload for payload in case.sent if payload['to'] == case.recipient]) == 1


async def test_scheduler_cancels_only_known_unsent_obsolete_invitation(case):
    await ready(case)
    async with async_session_maker() as db:
        intent = await db.get(Intent, case.id)
        intent.state, intent.confirmed_at = 'queued', notices.now()
        db.add(Step(intent_id=case.id, step=notices.FORM_STEP, state='blocked',
            result={'reason': 'human_owned'}))
        await db.commit()
    await notices.process_due()
    assert (await row(case)).state == 'cancelled'
    assert not [payload for payload in case.sent if payload['to'] == case.recipient]


async def test_unknown_form_receipt_recovers_text_only_and_never_resends(case):
    await ready(case)
    case.failure = True
    await run(case)
    notice = await row(case)
    assert notice.state == 'unknown'
    await run(case)
    assert len(case.sent) == 1
    provider_id = 'synthetic-form-receipt-' + uuid4().hex
    async with async_session_maker() as db:
        await notices.record_receipt(db, provider_id, 'delivered',
            opaque='cc-pickup-v1:' + str(notice.id), channel_id=case.channel)
        assert (await notices.summary(db, case.id, step=notices.FORM_STEP))['state'] == 'unknown'
        await notices.record_receipt(db, provider_id, 'delivered',
            opaque='cc-pickup-form-v1:' + str(notice.id), channel_id=case.channel)
        result = await notices.summary(db, case.id, step=notices.FORM_STEP)
        assert result['kind'] == 'confirm_collection_address' and result['delivery_status'] == 'delivered'
        notice = await db.get(Step, notice.id, populate_existing=True)
        message = await db.get(Message, notice.result['message_id'])
        assert message.message_type.value == 'text' and not message.media_url
    assert len(case.sent) == 1


async def test_form_template_rejects_unapproved_and_wrong_button_schema():
    value = template.registration_payload() | {'status': 'APPROVED'}
    assert template.matches(value)
    value['status'] = 'PENDING'
    assert not template.matches(value)
    value['status'] = 'APPROVED'
    value['components'][-1]['buttons'][0]['url'] = 'https://invalid.test/{{1}}'
    assert not template.matches(value)
