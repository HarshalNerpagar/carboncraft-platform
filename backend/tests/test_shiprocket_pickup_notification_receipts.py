"""Real status handler correlation on the isolated messaging fixture, no Meta."""
from unittest.mock import AsyncMock
from uuid import uuid4

import pytest
from sqlalchemy import select

from tests.test_shiprocket_pickup_notifications import case, run, read, ISOLATED
from app.core.database import async_session_maker
from app.models import Channel, Message
from app.models.shiprocket_pickup import ShiprocketPickupStep as Step
from app.schemas.message import WhatsAppStatusUpdate
from app.services import message_status_service as status_service, shiprocket_pickup_notifications as notices

pytestmark = [pytest.mark.asyncio, pytest.mark.skipif(not ISOLATED, reason='Exact disposable messaging DB required')]


async def test_real_handler_recovers_lost_response_and_document_delivery(case, monkeypatch):
    monkeypatch.setattr(status_service, 'record_confirmation_receipt', AsyncMock())
    monkeypatch.setattr(status_service, '_broadcast_status_update', AsyncMock())
    case.failure = True
    await run(case)
    row = await read(case)
    async with async_session_maker() as db:
        channel = await db.get(Channel, case.channel)
        phone_id = channel.phone_number_id
    status = WhatsAppStatusUpdate(id='integrated-late-document-' + uuid4().hex, status='read',
        timestamp=str(int(notices.now().timestamp())), recipient_id=case.recipient,
        biz_opaque_callback_data='cc-pickup-v1:' + str(row.id))
    await status_service.process_message_statuses([status], phone_number_id='unmatched-channel')
    assert (await read(case)).state == 'unknown'
    await status_service.process_message_statuses([status], phone_number_id=phone_id)
    async with async_session_maker() as db:
        row = await db.scalar(select(Step).where(Step.intent_id == case.id, Step.step == notices.STEP))
        message = await db.get(Message, row.result['message_id'])
        assert row.state == 'accepted' and row.result['delivery_status'] == 'read'
        assert message.message_type.value == 'document' and message.read_at and message.delivered_at
        assert message.media_url == 'pickup-label:' + str(case.id)
    await run(case)
    assert len(case.sent) == 1
