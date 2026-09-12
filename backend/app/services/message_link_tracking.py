"""Per-message link-open indicators from existing signed greeting analytics."""
import asyncio
import re
from uuid import UUID

import structlog
from sqlalchemy import func, select

from app.core.database import async_session_maker
from app.models import Message, SenderType
from app.models.website_event import WebsiteEvent
from app.services.greeting_click_tracking import (
    BRAND_ID, CAMPAIGN, REQUEST_EVENT, SENT_EVENT, TRACKING_URL_BASE, verify_token,
)

logger=structlog.get_logger(__name__)
TOKEN_RE=re.compile(re.escape(TRACKING_URL_BASE)+r"(v1\.\d{1,12}\.[01]\.[0-9a-f]{32}\.[0-9a-f]{32})(?![a-zA-Z0-9.])")


def tracked_run(message):
    """Do not infer clicks from read ticks or legacy direct/unverified URLs."""
    if message.sender_type == SenderType.CUSTOMER or not message.whatsapp_message_id:
        return None
    match=TOKEN_RE.search(message.content or "")
    if not match:
        return None
    try:
        link=verify_token(match[1])
    except ValueError:
        return None
    # Only associate our own generated greeting summary, never quoted link text.
    marker=f"[Greeting sequence: {UUID(link.run_id)}]"
    return link.run_id if marker in message.content else None


def indicator(count=0, first=None, last=None):
    return {"status":"clicked" if count else "not_clicked", "click_count":int(count),
            "first_clicked_at":first.isoformat() if first else None,
            "last_clicked_at":last.isoformat() if last else None}


async def tracking_for_messages(db, messages):
    """One indexed batch query for a whole page; untracked messages get no badge."""
    identities={str(m.id):run for m in messages if (run:=tracked_run(m))}
    if not identities:
        return {}
    query=select(WebsiteEvent.session_id,func.count().label("opens"),
                 func.min(WebsiteEvent.created_at).label("first"),
                 func.max(WebsiteEvent.created_at).label("last")).where(
        WebsiteEvent.brand_id==BRAND_ID,WebsiteEvent.utm_campaign==CAMPAIGN,
        WebsiteEvent.event==REQUEST_EVENT,
        WebsiteEvent.meta["classification"].as_string()=="estimated_human",
        WebsiteEvent.session_id.in_(set(identities.values())),
    ).group_by(WebsiteEvent.session_id)
    rows=(await db.execute(query)).mappings().all()
    by_run={row["session_id"]:indicator(row["opens"],row["first"],row["last"]) for row in rows}
    return {mid:by_run.get(run,indicator()) for mid,run in identities.items()}


async def broadcast_greeting_link_state(link):
    """Persisted analytics are authoritative; websocket delivery is best effort."""
    from app.websocket.events import EventType, WebSocketEvent
    from app.websocket.manager import connection_manager
    try:
        async with asyncio.timeout(1):
            async with async_session_maker() as db:
                wamids=select(WebsiteEvent.meta["message_id"].as_string()).where(
                    WebsiteEvent.brand_id==BRAND_ID,WebsiteEvent.utm_campaign==CAMPAIGN,
                    WebsiteEvent.event==SENT_EVENT,WebsiteEvent.session_id==link.run_id,
                )
                messages=(await db.execute(select(Message).where(
                    Message.whatsapp_message_id.in_(wamids),
                    Message.sender_type!=SenderType.CUSTOMER,
                ))).scalars().all()
                states=await tracking_for_messages(db,messages)
                for message in messages:
                    state=states.get(str(message.id))
                    if state is None:
                        continue
                    event=WebSocketEvent(type=EventType.MESSAGE_LINK_CLICK,data={
                        "conversation_id":str(message.conversation_id),
                        "message_id":str(message.id),"link_tracking":state,
                    })
                    await connection_manager.send_to_conversation_subscribers(message.conversation_id,event)
    except Exception as exc:
        logger.warning("message_link_indicator_broadcast_failed",error_type=type(exc).__name__)
