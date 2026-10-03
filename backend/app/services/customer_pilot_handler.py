"""Cheap, read-only ownership projection for the inbox. Never runs inference."""
from fastapi import HTTPException
from sqlalchemy import select
from app.models import Agent, AgentRole, Conversation, ConversationStatus
from app.models.customer_pilot import PilotSession
from app.models.qualification import QualificationSession
from app.services import customer_pilot as pilot


async def handler(db, cid, actor):
    if not actor.is_active or actor.role not in {AgentRole.ADMIN, AgentRole.AGENT}:
        raise HTTPException(403, 'Staff access required')
    conv = await db.get(Conversation, cid)
    if not conv:
        raise HTTPException(404, 'Conversation not found')
    session = await db.scalar(select(PilotSession).where(PilotSession.conversation_id == cid))
    agent = await db.get(Agent, conv.assigned_to_id) if conv.assigned_to_id else None

    def result(state, label, detail):
        return {'state': state, 'label': label, 'detail': detail,
            'assigned_to': agent.name if agent else None,
            'needs_attention': conv.needs_attention,
            'checked_at': pilot.now().isoformat()}

    if conv.status == ConversationStatus.CLOSED:
        return result('closed', 'Resolved', 'This conversation is closed.')
    if session and session.status == 'stopped':
        return result('paused', 'Mira stopped', 'The customer opted out. Mira will not send automated replies.')
    if session and session.owner == 'human':
        if agent:
            return result('human', 'Human handling', f'{agent.name} is assigned. Mira is paused.')
        return result('paused', 'Mira paused', 'Your team is in control. Continue with Mira from the private panel when ready.')
    if session and session.owner == 'legacy':
        return result('flow', 'WhatsApp flow', 'The existing automated flow owns this chat while Mira is unavailable.')
    if session and session.owner == 'pilot':
        cfg = await pilot.config(db)
        from app.services.customer_pilot_staff_control import dispatch_pending
        if await dispatch_pending(db, session):
            return result('paused', 'Mira · action review', 'Mira retains this chat. A customer action is sending or needs delivery review before automatic replies continue.')
        if session.status != 'active' or not await pilot.scoped(db, cfg, conv):
            return result('paused', 'Mira paused', 'Automatic replies are paused or disabled for this conversation.')
        if pilot.runtime_blocked(cfg):
            return result('unavailable', 'Mira unavailable', 'Mira cannot reply currently. Capacity fallback is evaluated on the next message.')
        return result('mira', 'Mira handling', 'Mira handles incoming messages. Use the private panel to guide her or take over.')
    if agent or conv.last_agent_reply_at:
        return result('human', 'Human handling', f'{agent.name} is assigned.' if agent else 'This conversation is being handled by your team.')
    legacy = await db.scalar(select(QualificationSession).where(QualificationSession.conversation_id == cid))
    if legacy and legacy.status == 'active' and (legacy.state or {}).get('owner') != 'human':
        return result('flow', 'WhatsApp flow', 'The existing automated WhatsApp flow handles this conversation.')
    return result('unassigned', 'No active handler', 'Mira has not taken over this conversation. Assign a teammate or check the automation settings.')
