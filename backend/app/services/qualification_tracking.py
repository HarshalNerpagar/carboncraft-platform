"""Signed, fixed-destination live-flow links. Opens are estimates, never playback.

Tokens contain random session/outbox identities, never a phone or customer name.
Forwarding retains the originating conversation; previews are kept separately.
"""
from __future__ import annotations

import hashlib
import hmac
import re
from uuid import UUID

from app.core.config import settings

BASE_URL = "https://api-dashboard.carboncraft.in/api/v1/flow-links/"
DESTINATIONS = {
    "video": "https://www.youtube.com/watch?v=742ZIBOSYqs",
    "designs": "https://carboncraft.in/designs",
    "amex": "https://metalexpress.in",
    "faq": "https://carboncraft.in/faq",
    "self_transfer": "https://drive.google.com/file/d/14HNEfLAgZu2K-xHaTpue_uG5suqdKLiN/view",
}


def _signature(payload):
    return hmac.new(settings.secret_key.encode(), ("qualification-link-v1:" + payload).encode(),
                    hashlib.sha256).hexdigest()[:32]


def tracked_message_url(session_id, outbox_id, canonical_url):
    kind = next((key for key, value in DESTINATIONS.items() if value == canonical_url), None)
    if kind is None:
        return None
    payload = f"v1.{UUID(str(session_id)).hex}.{UUID(str(outbox_id)).hex}.{kind}"
    return BASE_URL + payload + "." + _signature(payload)


def verify_link(token):
    if not re.fullmatch(r"v1\.[a-f0-9]{32}\.[a-f0-9]{32}\.(?:video|designs|amex|faq|self_transfer)\.[a-f0-9]{32}", token):
        raise ValueError("Invalid link")
    payload, signature = token.rsplit(".", 1)
    if not hmac.compare_digest(signature, _signature(payload)):
        raise ValueError("Invalid link")
    _, session, outbox, kind = payload.split(".")
    return UUID(session), UUID(outbox), kind


async def record_request(session_id, outbox_id, kind, classification):
    """Best effort after redirect; analytics failure must not break browsing."""
    import asyncio
    import structlog
    from sqlalchemy import select
    from app.core.database import async_session_maker
    from app.models.qualification import QualificationEvent, QualificationOutbox

    async def insert():
        async with async_session_maker() as db:
            outbound = await db.scalar(select(QualificationOutbox).where(
                QualificationOutbox.id == outbox_id,
                QualificationOutbox.session_id == session_id,
                QualificationOutbox.status.in_(["sent", "unknown", "attempting"])))
            if outbound is None:
                return
            db.add(QualificationEvent(session_id=session_id, kind="link_request", action=kind,
                details={"classification": classification, "outbox_id": str(outbox_id)}))
            await db.commit()
    try:
        await asyncio.wait_for(insert(), timeout=1.0)
    except Exception as exc:
        structlog.get_logger(__name__).warning("flow_link_record_failed", error_type=type(exc).__name__)
