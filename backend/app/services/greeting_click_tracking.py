"""Best-effort first-party greeting link analytics; never a video-view measurement.

Each greeting gets a random signed link, without customer data. A forwarded link
shares the original greeting's identity. Link-preview filtering is an estimate.
"""

import asyncio
import hashlib
import hmac
import re
import time
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from typing import Mapping
from uuid import UUID, uuid4

import structlog
from sqlalchemy import func, select

from app.core.config import settings
from app.core.database import async_session_maker
from app.models.website_event import WebsiteEvent
from app.services.order_guide_chapters import CHAPTERS, chapter_url

logger = structlog.get_logger(__name__)
DESTINATION_URL = "https://youtu.be/742ZIBOSYqs"
TRACKING_URL_BASE = "https://api-dashboard.carboncraft.in/api/v1/greeting-links/"
CAMPAIGN = "carboncraft_order_guide_742ZIBOSYqs"
# Each chapter of the founder's guide is its own link kind; the campaign stays the guide's, so one report counts both.
DESTINATIONS = {
    "video": DESTINATION_URL,
    "designs": "https://carboncraft.in/designs",
    "amex": "https://metalexpress.in",
    **{key: chapter_url(key) for key in CHAPTERS},
}
CAMPAIGNS = {
    "video": CAMPAIGN,
    "designs": "carboncraft_greeting_designs",
    "amex": "carboncraft_greeting_amex",
    **{key: CAMPAIGN for key in CHAPTERS},
}
_V2_KINDS = "|".join(["designs", "amex", *CHAPTERS])
TOKEN_PATTERN = (r"(?:v1\.\d{1,12}\.[01]\.[0-9a-f]{32}|v2\.\d{1,12}\.[01]\.[0-9a-f]{32}\.(?:" + _V2_KINDS
                 + r"))\.[0-9a-f]{32}")
BRAND_ID = UUID("11111111-1111-1111-1111-111111111111")
WRITE_TIMEOUT_SECONDS = 0.75
REQUEST_EVENT = "wa_guide_request"
SENT_EVENT = "wa_guide_sent"
BOT_RE = re.compile(
    r"bot|crawl|spider|slurp|headless|lighthouse|pingdom|uptime|monitor|"
    r"facebookexternalhit|meta-external|whatsapp|preview|python|curl|wget|httpx",
    re.IGNORECASE,
)


@dataclass(frozen=True)
class TrackingLink:
    run_id: str
    issued_at: int
    preview: bool
    kind: str = "video"

    @property
    def destination_url(self) -> str:
        return DESTINATIONS[self.kind]

    @property
    def campaign(self) -> str:
        return CAMPAIGNS[self.kind]


def _signature(payload: str) -> str:
    return hmac.new(
        settings.secret_key.encode(), ("wa-order-guide:" + payload).encode(), hashlib.sha256
    ).hexdigest()[:32]


def create_tracking_url(*, preview: bool = False, run_id=None, kind: str = "video") -> str:
    """Create a unique greeting URL with no database/network dependency."""
    identity = UUID(str(run_id)).hex if run_id is not None else uuid4().hex
    if kind not in DESTINATIONS:
        raise ValueError("Unknown greeting link kind")
    # Preserve every existing v1 video URL; v2 signs the catalogue destination too.
    issued = int(time.time())
    payload = (f"v1.{issued}.{int(preview)}.{identity}" if kind == "video"
               else f"v2.{issued}.{int(preview)}.{identity}.{kind}")
    return TRACKING_URL_BASE + payload + "." + _signature(payload)


def token_from_url(url: str) -> str:
    if not url.startswith(TRACKING_URL_BASE):
        raise ValueError("Unexpected tracking URL")
    return url[len(TRACKING_URL_BASE):]


def verify_token(token: str) -> TrackingLink:
    """Old genuine links remain usable; reject modified or malformed tokens."""
    if not re.fullmatch(TOKEN_PATTERN, token):
        raise ValueError("Invalid tracking token")
    payload, signature = token.rsplit(".", 1)
    if not hmac.compare_digest(signature, _signature(payload)):
        raise ValueError("Invalid tracking signature")
    _, issued, preview, identity, *parts = payload.split(".")
    if int(issued) > time.time() + 300:
        raise ValueError("Invalid tracking timestamp")
    return TrackingLink(identity, int(issued), preview == "1", parts[0] if parts else "video")


def classify_request(method: str, headers: Mapping[str, str]) -> str:
    """Conservative heuristic: automated/unknown requests are never human opens."""
    if method.upper() != "GET":
        return "head_or_other"
    purpose = " ".join(headers.get(k, "") for k in ("purpose", "sec-purpose", "x-purpose", "x-moz"))
    if re.search(r"prefetch|preview|prerender", purpose, re.IGNORECASE):
        return "prefetch"
    ua = headers.get("user-agent", "")[:1000]
    if not ua or BOT_RE.search(ua):
        return "bot_or_unknown"
    if "mozilla/" not in ua.lower():
        return "bot_or_unknown"
    return "estimated_human"


async def _insert_event(link: TrackingLink, event: str, **metadata) -> None:
    async with async_session_maker() as db:
        db.add(WebsiteEvent(
            brand_id=BRAND_ID, event=event, session_id=link.run_id,
            visitor_id=hashlib.sha256((link.campaign + link.run_id).encode()).hexdigest(),
            path="/whatsapp/order-guide" if link.kind == "video" else f"/whatsapp/{link.kind}", utm_source="whatsapp", utm_medium="greeting",
            utm_campaign=link.campaign,
            meta={"kind": link.kind, "preview": link.preview, "issued_at": link.issued_at, **metadata},
        ))
        await db.commit()


async def _record(link: TrackingLink, event: str, **metadata) -> bool:
    try:
        await asyncio.wait_for(_insert_event(link, event, **metadata), WRITE_TIMEOUT_SECONDS)
        return True
    except Exception as exc:
        # Do not log token, UA, customer information or database connection text.
        logger.warning("greeting_analytics_write_failed", error_type=type(exc).__name__)
        return False


async def record_greeting_sent(token: str, *, message_id: str | None = None) -> bool:
    """Call after Meta accepted the greeting, preferably as a background task."""
    link = verify_token(token)
    recorded = await _record(link, SENT_EVENT, message_id=message_id)
    if recorded:
        from app.services.message_link_tracking import broadcast_greeting_link_state
        await broadcast_greeting_link_state(link)
    return recorded


async def record_link_request(link: TrackingLink, classification: str) -> bool:
    recorded = await _record(link, REQUEST_EVENT, classification=classification)
    if recorded and classification == "estimated_human":
        from app.services.message_link_tracking import broadcast_greeting_link_state
        await broadcast_greeting_link_state(link)
    return recorded


async def aggregate_report(db, *, days: int = 30, include_preview: bool = False,
                           run_id: str | None = None, kind: str = "video") -> dict:
    """Cohort by link creation time so later clicks match their greeting cohort.

No raw URLs, customer data or recipient identities are exposed in this report.
Accepted sends are not a delivery denominator; no misleading CTR is calculated.
"""
    campaign = CAMPAIGNS[kind]
    cutoff = int((datetime.now(timezone.utc) - timedelta(days=days)).timestamp())
    filters = [WebsiteEvent.brand_id == BRAND_ID, WebsiteEvent.utm_campaign == campaign,
               WebsiteEvent.meta["issued_at"].as_integer() >= cutoff]
    if not include_preview:
        filters.append(WebsiteEvent.meta["preview"].as_boolean().is_(False))
    if run_id:
        filters.append(WebsiteEvent.session_id == UUID(str(run_id)).hex)
    human = (WebsiteEvent.event == REQUEST_EVENT) & (
        WebsiteEvent.meta["classification"].as_string() == "estimated_human")
    query = select(
        func.count().filter(WebsiteEvent.event == REQUEST_EVENT).label("raw_requests"),
        func.count().filter(human).label("estimated_human_opens"),
        func.count(func.distinct(WebsiteEvent.session_id)).filter(human).label("unique_opened_greeting_links"),
        func.count(func.distinct(WebsiteEvent.session_id)).filter(
            WebsiteEvent.event == SENT_EVENT).label("accepted_greeting_links"),
    ).where(*filters)
    counts = dict((await db.execute(query)).mappings().one())
    return {"kind": kind, "campaign": campaign, "cohort_days": days, "includes_preview": include_preview,
            **counts, "excluded_automated_or_unknown_requests": counts["raw_requests"] - counts["estimated_human_opens"],
            "measurement": "Estimated link opens, not video views or unique people. Forwarded links share one greeting identity. Writes are best-effort; accepted sends do not prove delivery."}
