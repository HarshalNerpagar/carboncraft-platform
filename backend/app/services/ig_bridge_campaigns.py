"""
IG Lead Bridge campaigns: which reel listens for which keyword, for which design.

ContentStudio posts up to 4 trial reels a day, each ending with one keyword CTA
("comment PHOTO"). Right after a successful publish its scheduler calls
`cs-campaign register` (scripts/cs-campaign -> backend/scripts/ig_campaign.py),
which lands here. The words customers get are still only the founder-approved
texts in ig_bridge_texts; a campaign only supplies the keyword and the design
name that fills {card}, and the design name is linted inside every text it will
appear in before the campaign is accepted.

Registration is idempotent on media_id. It also catches up: comments that
arrived on the reel before it was registered (the publish/register race, or an
older reel registered late) are planned again, but only within the catch-up
window (founder, 2026-10-29: answer the last 24-48 hours, no older).
"""
from __future__ import annotations

import re
from datetime import datetime, timedelta, timezone
from typing import Optional

import httpx
import structlog
from sqlalchemy import delete, select

from app.models import Channel
from app.models.comment import Comment
from app.models.conversation import ConversationChannel
from app.models.ig_bridge import IgBridgeAction, IgReel
from app.services import ig_bridge as B
from app.services import ig_bridge_texts as T

logger = structlog.get_logger(__name__)

# Words the bridge already understands as intents on every reel. A campaign
# keyword equal to one of them would be ambiguous in DMs, so it is refused.
RESERVED_KEYWORDS = {
    "PRICE", "PRICES", "COST", "RATE", "DETAILS", "DETAIL", "INFO", "LINK", "DM", "YES", "NO", "OK", "OKAY",
    "HI", "HII", "HELLO", "HEY", "WANT", "NEED", "CARD", "METAL", "ORDER", "BUY", "STOP", "WHATSAPP", "NUMBER",
}
KEYWORD_RE = re.compile(r"^[A-Z]{3,20}$")
DESIGN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9 &'’.\-]{1,58}[A-Za-z0-9.']$")
SLUG_RE = re.compile(r"^[A-Za-z0-9_\-]{1,80}$")
MEDIA_RE = re.compile(r"^[0-9]{10,25}$")
DEFAULT_CATCH_UP = timedelta(hours=48)
MAX_CATCH_UP = B.PRIVATE_REPLY_MAX_AGE


class CampaignError(ValueError):
    """The request is refused; the message says why, in plain words."""


def validate(media_id: str, keyword: str, design: str, slug: Optional[str]) -> tuple[str, str]:
    media_id, keyword, design = (media_id or "").strip(), (keyword or "").strip().upper(), " ".join((design or "").split())
    if not MEDIA_RE.match(media_id):
        raise CampaignError("media id must be the numeric Instagram media id")
    if not KEYWORD_RE.match(keyword):
        raise CampaignError("keyword must be one word of 3-20 letters A-Z (e.g. PHOTO)")
    if keyword in RESERVED_KEYWORDS:
        raise CampaignError(f"keyword {keyword} is already understood on every reel; choose a distinct word")
    if not DESIGN_RE.match(design):
        raise CampaignError("design must be 3-60 letters/digits/spaces (the name customers will read)")
    if slug is not None and not SLUG_RE.match(slug):
        raise CampaignError("slug must be letters, digits, _ or -")
    # The design name is spoken in approved texts: every one of them must stay clean with it.
    problems = sorted({p for key in ("pr_opener", "pr_two_step", "dm_card", "dm_bridge")
                       for lang in T.TEXTS[key] for v in T.TEXTS[key][lang]
                       for p in T.lint(T.render_variant(v, card=design))})
    if problems:
        raise CampaignError("design name makes an approved text unsafe: " + "; ".join(problems))
    return keyword, design


async def _channel(db) -> Channel:
    channel = await db.scalar(select(Channel).where(
        Channel.channel_type == ConversationChannel.INSTAGRAM, Channel.is_active.is_(True),
        Channel.access_token.is_not(None)).limit(1))
    if channel is None:
        raise CampaignError("no active Instagram channel")
    return channel


TRANSIENT_CODES = {1, 2, 4, 17, 341}


async def fetch_media(channel, media_id: str) -> dict:
    """Meta's view of the media, which also proves it is on our account.

    A media id Meta rejects outright (code 100: no such object for this token) is
    refused. A temporary Meta error (seen right after publishing) is retried, then
    accepted as unverified, so a fresh reel is never left unregistered."""
    import asyncio
    from app.integrations.instagram_client import pooled_client
    base = B.settings.instagram_api_base or "https://graph.instagram.com/v21.0"
    err = {}
    for attempt in range(3):
        async with pooled_client(timeout=20.0) as client:
            resp = await client.get(f"{base.rstrip('/')}/{media_id}", params={
                "fields": "id,permalink,timestamp,media_product_type", "access_token": channel.access_token})
        data = resp.json() if resp.content else {}
        if resp.status_code < 400 and data.get("id"):
            return {**data, "verified": True}
        err = (data or {}).get("error") or {}
        if err.get("code") not in TRANSIENT_CODES:
            raise CampaignError(f"Instagram does not know media {media_id} on our account "
                                f"(code {err.get('code')}, subcode {err.get('error_subcode')})")
        await asyncio.sleep(3 * (attempt + 1))
    return {"verified": False, "warning": f"Instagram did not confirm the media yet (code {err.get('code')})"}


def _parse_time(value: Optional[str]) -> Optional[datetime]:
    if not value:
        return None
    v = value.strip().replace("Z", "+00:00")
    if re.fullmatch(r".*[+-]\d{4}$", v):
        v = v[:-2] + ":" + v[-2:]
    dt = datetime.fromisoformat(v)
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


async def register(db, *, media_id: str, keyword: str, design: str, slug: Optional[str] = None,
                   posted_at: Optional[str] = None, trial: bool = False, actor: str = "contentstudio",
                   catch_up: timedelta = DEFAULT_CATCH_UP, verify=fetch_media) -> dict:
    keyword, design = validate(media_id, keyword, design, slug)
    media_id = media_id.strip()
    catch_up = min(max(catch_up, timedelta(0)), MAX_CATCH_UP)
    channel = await _channel(db)
    meta = await verify(channel, media_id) if verify else {}
    when = _parse_time(posted_at) or _parse_time(meta.get("timestamp"))

    reel = await db.scalar(select(IgReel).where(IgReel.media_id == media_id).with_for_update())
    created = reel is None
    if created:
        reel = IgReel(media_id=media_id, created_by=actor[:40])
        db.add(reel)
    changed = created or (reel.keyword, reel.card_name, reel.active) != (keyword, design, True)
    reel.keyword, reel.card_name, reel.active = keyword, design, True
    reel.aliases = list(reel.aliases or [])
    reel.reel_slug = slug or reel.reel_slug
    reel.posted_at = when or reel.posted_at
    reel.is_trial = bool(trial) or bool(reel.is_trial)
    reel.permalink = meta.get("permalink") or reel.permalink
    reel.updated_at = B.now()
    await db.commit()
    await db.refresh(reel)

    caught_up = await _catch_up(db, media_id, catch_up)
    logger.info("IG campaign registered", media_id=media_id, keyword=keyword, created=created, caught_up=caught_up)
    return {"ok": True, "campaign_id": str(reel.id), "media_id": media_id, "keyword": keyword, "design": design,
            "slug": reel.reel_slug, "trial": reel.is_trial, "posted_at": reel.posted_at.isoformat() if reel.posted_at else None,
            "permalink": reel.permalink, "created": created, "changed": changed,
            "card_image": bool(B.card_image_url(design)), "comments_caught_up": caught_up,
            "verified": meta.get("verified", verify is None), **({"warning": meta["warning"]} if meta.get("warning") else {})}


async def _catch_up(db, media_id: str, window: timedelta) -> int:
    """Re-decide comments that arrived before the reel had a keyword (only within the window)."""
    if window <= timedelta(0):
        return 0
    since = B.now() - window
    comments = (await db.execute(select(Comment).where(
        Comment.ig_media_id == media_id, Comment.is_reply.is_(False),
        Comment.comment_created_time >= since))).scalars().all()
    ids = [c.ig_comment_id for c in comments]
    if not ids:
        return 0
    # Only "nothing to do" decisions are re-opened; anything sent, queued or for the team stays as it is.
    await db.execute(delete(IgBridgeAction).where(
        IgBridgeAction.comment_id.in_(ids), IgBridgeAction.kind == "none", IgBridgeAction.status == "done"))
    await db.commit()
    planned = 0
    for c in comments:
        channel = await db.get(Channel, c.channel_id)
        if channel is None:
            continue
        action = await B.plan_comment(db, channel, c)
        if action is not None and action.kind == "private_reply":
            planned += 1
    return planned


async def deactivate(db, media_id: str) -> dict:
    reel = await db.scalar(select(IgReel).where(IgReel.media_id == (media_id or "").strip()))
    if reel is None:
        raise CampaignError(f"no campaign for media {media_id}")
    reel.active, reel.updated_at = False, B.now()
    await db.commit()
    return {"ok": True, "campaign_id": str(reel.id), "media_id": reel.media_id, "active": False}


async def list_campaigns(db) -> dict:
    rows = (await db.execute(select(IgReel).order_by(IgReel.created_at.desc()))).scalars().all()
    return {"ok": True, "campaigns": [{
        "campaign_id": str(r.id), "media_id": r.media_id, "keyword": r.keyword, "design": r.card_name,
        "slug": r.reel_slug, "trial": r.is_trial, "active": r.active,
        "posted_at": r.posted_at.isoformat() if r.posted_at else None, "permalink": r.permalink} for r in rows]}
