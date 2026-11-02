"""Per-message link-open indicators from existing signed greeting analytics."""
import asyncio
import re
from uuid import UUID

import structlog
from sqlalchemy import func, select, tuple_

from app.core.database import async_session_maker
from app.models import Message, SenderType
from app.models.website_event import WebsiteEvent
from app.services.greeting_click_tracking import (
    BRAND_ID, REQUEST_EVENT, SENT_EVENT, TRACKING_URL_BASE, TOKEN_PATTERN, verify_token,
)

logger=structlog.get_logger(__name__)
TOKEN_RE=re.compile(re.escape(TRACKING_URL_BASE)+"("+TOKEN_PATTERN+r")(?![a-zA-Z0-9.])")


def marker_for(run_id, kind="video"):
    """The exact line a logged message carries so its own link, and only that, gets a click badge."""
    suffix = "" if kind == "video" else f"; {kind}"
    return f"[Greeting sequence: {UUID(str(run_id))}{suffix}]"


def tracked_link(message):
    """Do not infer clicks from read ticks or legacy direct/unverified URLs."""
    if not getattr(message, "whatsapp_message_id", None) or message.sender_type == SenderType.CUSTOMER:
        return None
    match=TOKEN_RE.search(message.content or "")
    if not match:
        return None
    try:
        link=verify_token(match[1])
    except ValueError:
        return None
    # Only associate our own generated greeting summary, never quoted link text.
    return link if marker_for(link.run_id, link.kind) in message.content else None


def indicator(count=0, first=None, last=None):
    return {"status":"clicked" if count else "not_clicked", "click_count":int(count),
            "first_clicked_at":first.isoformat() if first else None,
            "last_clicked_at":last.isoformat() if last else None}


async def tracking_for_messages(db, messages):
    """One indexed batch query for a whole page; untracked messages get no badge."""
    identities={str(m.id):(link.campaign, link.run_id) for m in messages if (link:=tracked_link(m))}
    if not identities:
        return {}
    query=select(WebsiteEvent.utm_campaign,WebsiteEvent.session_id,func.count().label("opens"),
                 func.min(WebsiteEvent.created_at).label("first"),
                 func.max(WebsiteEvent.created_at).label("last")).where(
        WebsiteEvent.brand_id==BRAND_ID,
        WebsiteEvent.event==REQUEST_EVENT,
        WebsiteEvent.meta["classification"].as_string()=="estimated_human",
        tuple_(WebsiteEvent.utm_campaign,WebsiteEvent.session_id).in_(set(identities.values())),
    ).group_by(WebsiteEvent.utm_campaign,WebsiteEvent.session_id)
    rows=(await db.execute(query)).mappings().all()
    by_run={(row["utm_campaign"],row["session_id"]):indicator(row["opens"],row["first"],row["last"]) for row in rows}
    return {mid:by_run.get(run,indicator()) for mid,run in identities.items()}


async def broadcast_greeting_link_state(link):
    """Persisted analytics are authoritative; websocket delivery is best effort."""
    from app.websocket.events import EventType, WebSocketEvent
    from app.websocket.manager import connection_manager
    try:
        async with asyncio.timeout(1):
            async with async_session_maker() as db:
                wamids=select(WebsiteEvent.meta["message_id"].as_string()).where(
                    WebsiteEvent.brand_id==BRAND_ID,WebsiteEvent.utm_campaign==link.campaign,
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
