"""Durable manual-send reservation, separate from mere inbox presence."""
from uuid import uuid4
from inspect import unwrap, ismethod

from fastapi import HTTPException
from sqlalchemy import select

from app.models import Conversation
from app.models.customer_pilot import PilotSession
from app.services import customer_pilot as pilot
from app.services import customer_pilot_handback as handback


async def begin(db, conversation_id, actor_id):
    from app.services.qualification_live import human_takeover
    conv = await db.scalar(select(Conversation).where(Conversation.id == conversation_id)
        .with_for_update().execution_options(populate_existing=True))
    session = await db.scalar(select(PilotSession).where(
        PilotSession.conversation_id == conversation_id))
    cfg = await pilot.config(db)
    if not session and handback.enabled(cfg) and await pilot.scoped(db, cfg, conv):
        session = PilotSession(id=uuid4(), conversation_id=conversation_id,
            revision=0, summary='', status='active', owner='pilot')
        db.add(session)
        await db.flush()
    await human_takeover(db, conversation_id, agent_id=actor_id)
    token = None
    if session and handback.enabled(cfg):
        conv, session = await pilot.lock_session(db, session.id)
        if await pilot.scoped(db, cfg, conv):
            token = uuid4().hex
            if not await handback.manual_start(db, conv, session, cfg, token, actor_id=actor_id):
                raise HTTPException(409, 'This reply is already being sent.')
    await db.commit()
    return token


async def finish(db, conversation_id, token, outcome, *, message_id=None):
    if not token:
        return
    session = await db.scalar(select(PilotSession).where(
        PilotSession.conversation_id == conversation_id))
    if session:
        conv, session = await pilot.lock_session(db, session.id)
        # A flag change cannot discard a reservation already committed before
        # the provider request. Finish that operation using its stored token.
        cfg = {**await pilot.config(db), 'auto_handback_enabled': True}
        await handback.manual_finish(db, conv, session, cfg, token, outcome, message_id=message_id)


async def failed(db, conversation_id, token, *, attempted, error):
    from app.integrations.whatsapp_client import WhatsAppAPIError
    definitive_rejection = (isinstance(error, WhatsAppAPIError)
        and error.error_code in {100, 190, 131026, 131047, 131048, 131049, 132000, 132001, 132012, 132015, 132016})
    outcome = 'failed' if not attempted or definitive_rejection else 'unknown'
    await finish(db, conversation_id, token, outcome)
    await db.commit()


async def provider_call(client, method, *, reserved=False, **kwargs):
    """A reserved customer send must not retry an ambiguous network timeout."""
    bound = getattr(client, method)
    if reserved and ismethod(bound) and hasattr(bound, '__wrapped__'):
        return await unwrap(bound.__func__)(client, **kwargs)
    return await bound(**kwargs)
