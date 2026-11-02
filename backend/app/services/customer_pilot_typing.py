"""Typing indicator while an owner-brain turn is being prepared.

Marks the customer's message read and shows "typing" through the Cloud API. It is fire and forget:
no message row, no billing, no effect on the run, and every failure is swallowed. Meta shows it for
about 25 seconds, so the attempt status poll refreshes it at most every 20 seconds while the same
run is still active. It is never sent for a follow-up, a preview turn, a guide, or a payment turn,
because their trigger is not a customer message that is waiting for an answer.
"""
import asyncio
import time
from uuid import UUID

import structlog

logger = structlog.get_logger(__name__)

REFRESH_SECONDS = 20
API_VERSION = 'v21.0'  # the version the pilot already sends on; cfg owner_brain.typing_api_version overrides
SKIP_MARKERS = ('_followup_id', '_followup_v2', '_payment_confirmation', '_preview_turn', '_onboarding_intro', '_design_failure_turn')

_sent = {}    # run id -> monotonic time of the last indicator (one gunicorn worker by default)
_tasks = set()


def due(run_id, moment=None):
    moment = time.monotonic() if moment is None else moment
    for key in [k for k, at in _sent.items() if moment - at > 300]:
        _sent.pop(key, None)
    return moment - _sent.get(str(run_id), float('-inf')) >= REFRESH_SECONDS


async def send(run_id, *, session_factory=None, client_factory=None):
    """True when an indicator went out. Never raises."""
    run_id = str(run_id)
    try:
        moment = time.monotonic()
        if not due(run_id, moment):
            return False
        from app.core.database import async_session_maker
        from app.integrations.whatsapp_client import whatsapp_client_for
        from app.models import Channel, Conversation, Message, SenderType, SystemSettings
        from app.models.customer_pilot import PilotRun
        from app.services import customer_pilot as pilot
        async with (session_factory or async_session_maker)() as db:
            run = await db.get(PilotRun, UUID(run_id))
            proposal = (run.proposal or {}) if run else {}
            if not run or run.status != 'running' or proposal.get('_brain') != 'owner' or any(proposal.get(k) for k in SKIP_MARKERS):
                return False
            message = await db.get(Message, run.message_id)
            if not message or message.sender_type != SenderType.CUSTOMER or not message.whatsapp_message_id:
                return False
            row = await db.get(SystemSettings, 1)
            brain_cfg = (await pilot.config(db)).get('owner_brain') or {}
            if (row is not None and row.typing_indicator_enabled is False) or brain_cfg.get('typing_indicator') is False:
                return False
            conv = await db.get(Conversation, message.conversation_id)
            client = (client_factory or whatsapp_client_for)(await db.get(Channel, conv.channel_id))
            wamid = message.whatsapp_message_id
            version = brain_cfg.get('typing_api_version', API_VERSION)
        # The HTTP call happens after the database session is released.
        _sent[run_id] = moment
        client.base_url = client.base_url.replace('/v18.0/', f'/{version}/')
        return bool(await client.send_typing_indicator(wamid))
    except Exception as exc:  # the turn must never notice
        logger.warning('customer_pilot_typing_failed', error_type=type(exc).__name__)
        return False


async def _quietly(run_id, kwargs):
    try:
        await send(run_id, **kwargs)
    except Exception as exc:  # send() already swallows everything; this keeps even a replaced send() from leaking
        logger.warning('customer_pilot_typing_failed', error_type=type(exc).__name__)


def start(run_id, **kwargs):
    """Schedule send() and return at once. Safe anywhere; never raises."""
    try:
        if not due(run_id):
            return None
        task = asyncio.get_running_loop().create_task(_quietly(run_id, kwargs))
        _tasks.add(task)
        task.add_done_callback(_tasks.discard)
        return task
    except Exception:
        return None
