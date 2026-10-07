"""First-party website observation ingest.

Browser observations are untrusted marketing evidence, not payment or identity
proof. Existing daily rotating visitor hashes are retained for aggregate
analytics only; the journey projector must not merge people through them.
Consent and retention obligations are separate from whether identifiers are hashed.
Analytics failures do not block checkout.
"""

import hashlib
import re
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, List, Optional
from zoneinfo import ZoneInfo
from uuid import UUID, uuid4
from urllib.parse import urlsplit
from sqlalchemy.dialects.postgresql import insert
from app.schemas.journey import clean_journey

import structlog
from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.database import get_db
from app.api.website.deps import get_website_brand
from app.models import Brand
from app.models.website_event import WebsiteEvent

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/events", tags=["website-events"])

IST = ZoneInfo("Asia/Kolkata")

# Beacons only fire from JS, so most crawlers never reach us — this catches the
# ones that execute pages (headless) plus link-preview fetchers (WhatsApp/Meta).
BOT_UA_RE = re.compile(
    r"bot|crawl|spider|slurp|headless|lighthouse|pingdom|uptime|monitor|"
    r"facebookexternalhit|whatsapp|telegrambot|preview|python-requests|curl|wget",
    re.IGNORECASE,
)

ALLOWED_EVENTS = {
    "advance_offer_exposure",
    "page_view",
    "journey_touch",
    "view_lp",
    "view_design",
    "compat_check_opened",
    "method_selected",
    "tier_selected",
    "reserve_click",
    "custom_book_click",
    "checkout_started",
    "payment_started",
    "custom_booked",
    "pickup_toggled",
    "payment_pending",
    "payment_success",
    "payment_failed",
    "details_completed",
    "balance_paid",
    "cod_confirmed",
    "whatsapp_click",
    "video_play",
    "video_open",
    "order_guide_prompt_shown",
    "order_guide_prompt_dismissed",
    "faq_open",
    "proof_video_progress",
    "ticker_pause",
}

MAX_EVENTS_PER_BATCH = 20
MAX_META_KEYS = 12


class BeaconEvent(BaseModel):
    event: str = Field(..., max_length=48)
    event_id: Optional[UUID] = None
    occurred_at: Optional[datetime] = None
    journey_context: Optional[Dict[str, Any]] = None
    session_id: str = Field(..., min_length=8, max_length=64)
    path: str = Field(default="/", max_length=500)
    referrer: Optional[str] = Field(None, max_length=500)
    utm_source: Optional[str] = Field(None, max_length=100)
    utm_medium: Optional[str] = Field(None, max_length=100)
    utm_campaign: Optional[str] = Field(None, max_length=100)
    value: Optional[float] = Field(None, ge=0, le=10_000_000)
    meta: Optional[Dict[str, Any]] = None


class BeaconBatch(BaseModel):
    events: List[BeaconEvent] = Field(..., max_length=MAX_EVENTS_PER_BATCH)
    # Visitor context, forwarded by the site's server-side /api/track route.
    # Hashed into visitor_id + parsed into device/browser, then discarded.
    ua: str = Field(default="", max_length=500)
    ip: str = Field(default="", max_length=64)
    country: Optional[str] = Field(None, max_length=2)


def _visitor_hash(ip: str, ua: str) -> str:
    """Daily-rotating pseudonymous visitor id (rotates at IST midnight)."""
    day = datetime.now(IST).strftime("%Y-%m-%d")
    raw = f"{settings.secret_key}:{day}:{ip}:{ua}"
    return hashlib.sha256(raw.encode()).hexdigest()[:32]


def _referrer_origin(value):
    try:
        parsed = urlsplit(value or "")
        return f"{parsed.scheme}://{parsed.hostname}" if parsed.scheme in {"http", "https"} and parsed.hostname else None
    except ValueError:
        return None


def _parse_device(ua: str) -> str:
    u = ua.lower()
    if "ipad" in u or ("tablet" in u and "mobile" not in u):
        return "tablet"
    if "mobi" in u or "android" in u or "iphone" in u:
        return "mobile"
    return "desktop"


def _parse_browser(ua: str) -> str:
    u = ua.lower()
    if "edg/" in u:
        return "edge"
    if "samsungbrowser" in u:
        return "samsung"
    if "opr/" in u or "opera" in u:
        return "opera"
    if "firefox" in u:
        return "firefox"
    if "chrome" in u or "crios" in u:
        return "chrome"
    if "safari" in u:
        return "safari"
    return "other"


async def _bump_live_session(brand_slug: str, session_id: str) -> None:
    """Track 'visitors right now' in a Redis ZSET (score = unix ts). Best-effort."""
    import time

    import redis.asyncio as aioredis

    r = aioredis.from_url(settings.redis_url)
    try:
        key = f"cc:wa:live:{brand_slug}"
        now = time.time()
        pipe = r.pipeline()
        pipe.zadd(key, {session_id: now})
        pipe.zremrangebyscore(key, 0, now - 300)  # 5-minute activity window
        pipe.expire(key, 600)
        await pipe.execute()
    finally:
        await r.aclose()


@router.post("")
@router.post("/")
async def ingest_events(
    batch: BeaconBatch,
    db: AsyncSession = Depends(get_db),
    brand: Brand = Depends(get_website_brand),
):
    """
    POST /api/v1/events — store a batch of analytics beacons for a brand.
    Always answers {success: true} (with counts); analytics must never surface
    errors to the storefront.
    """
    if BOT_UA_RE.search(batch.ua or ""):
        return {"success": True, "stored": 0, "dropped": len(batch.events)}

    visitor_id = _visitor_hash(batch.ip or "0", batch.ua or "-")
    device = _parse_device(batch.ua or "")
    browser = _parse_browser(batch.ua or "")
    country = (batch.country or "").upper()[:2] or None

    stored = 0
    last_session: Optional[str] = None
    try:
        for ev in batch.events:
            if ev.event not in ALLOWED_EVENTS:
                continue
            meta = None
            if isinstance(ev.meta, dict) and ev.meta:
                # Keep rows tiny: shallow, capped, stringified values only.
                meta = {
                    str(k)[:40]: (str(v)[:120] if not isinstance(v, (int, float, bool)) else v)
                    for k, v in list(ev.meta.items())[:MAX_META_KEYS]
                }
            context = clean_journey(ev.journey_context)
            if context:
                meta = {**(meta or {}), "journey_context": context, "journey_context_status": "valid"}
            elif ev.journey_context is not None:
                meta = {**(meta or {}), "journey_context_status": "invalid"}
            occurred_at = ev.occurred_at
            now = datetime.now(timezone.utc)
            if occurred_at and (occurred_at.tzinfo is None or
                    not now-timedelta(days=7) <= occurred_at <= now+timedelta(minutes=5)):
                occurred_at = None  # invalid client clock stays unknown
            statement = insert(WebsiteEvent).values(
                id=uuid4(), brand_id=brand.id, event=ev.event,
                event_id=ev.event_id, occurred_at=occurred_at,
                session_id=ev.session_id, visitor_id=visitor_id,
                path=(ev.path or "/").split("?", 1)[0].split("#", 1)[0][:500],
                referrer=_referrer_origin(ev.referrer),  # origin only; no tokens or contact fields
                utm_source=ev.utm_source, utm_medium=ev.utm_medium,
                utm_campaign=ev.utm_campaign, country=country, device=device,
                browser=browser, value=ev.value, meta=meta,
            ).on_conflict_do_nothing(index_elements=["brand_id", "event_id"]).returning(WebsiteEvent.id)
            inserted = (await db.execute(statement)).scalar_one_or_none()
            last_session = ev.session_id
            stored += int(inserted is not None)
        if stored:
            await db.commit()
    except Exception as e:
        await db.rollback()
        logger.warning("website_events ingest failed", brand=brand.slug, error=str(e))
        return {"success": True, "stored": 0}

    if last_session:
        try:
            await _bump_live_session(brand.slug, last_session)
        except Exception:
            pass

    return {"success": True, "stored": stored}
