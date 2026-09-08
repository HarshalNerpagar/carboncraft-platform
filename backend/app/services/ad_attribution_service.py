"""
CarbonCraft AI System - Ad Attribution Service

Records where a conversation came from, on the way in.

Two signals reach us, and they are not equally good:
  - Meta's `referral` object on a click-to-message thread ("ctwa") — carries the
    real Meta ad id, so spend can be joined to conversations.
  - Our `[ad:<slug>]` prefill inside the message body ("prefill") — carries only
    our own creative naming, but survives when Meta sends no referral (Status
    placements, forwarded links, a customer who retyped the prefill).

Precedence, per the growth-stack contract (§1.5):
  1. referral present -> ctwa; else an `[ad:<slug>]` match -> prefill.
  2. FIRST TOUCH WINS. first_ad_at is written once on the conversation and once
     on the customer, and is never overwritten.
  3. Exactly one upgrade is allowed: a later ctwa touch may fill a NULL
     first_ad_id on a row already attributed by prefill. first_ad_at and
     first_ad_source do not move.
  4. Every touch — first, second, tenth — is appended to ad_referrals, so
     multi-touch analysis is never lost to the first-touch freeze.

The first-touch guards live in the SQL WHERE clause, not in Python. By the time
the webhook calls us the conversation's FOR UPDATE lock is already gone (saving
the message commits the transaction), so a read-then-write in Python would let
two workers both believe they are first. `WHERE first_ad_at IS NULL` cannot.

Consequence worth knowing: these UPDATEs run with synchronize_session=False, so
the caller's in-memory Conversation/Customer objects keep their pre-call values.
Nothing downstream of capture reads first_ad_*; expiring the attributes instead
would risk an implicit lazy load on an async session.

This module never commits — the caller owns the transaction.
"""

import re
from datetime import datetime
from typing import Any, Dict, Optional
from uuid import UUID, uuid4

import structlog
from sqlalchemy import or_, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.ad_referral import AdReferral
from app.models.conversation import Conversation
from app.models.customer import Customer
from app.models.message import Message

logger = structlog.get_logger(__name__)

# The prefill tag we put in every ad's "Send message" text, e.g. "[ad:ace-of-spades]".
# 63 chars max, matching the ad_slug/first_ad_slug column width.
SLUG_RE = re.compile(r"\[ad:([a-z0-9][a-z0-9-]{0,62})\]", re.IGNORECASE)

SOURCE_CTWA = "ctwa"
SOURCE_PREFILL = "prefill"

# Column widths in ad_referrals — a value longer than Meta's documented shape
# must not cost us the whole row; `raw` still holds it untruncated.
_MAX_LEN = {
    "source_type": 16,
    "source_id": 64,
    "ctwa_clid": 512,
    "media_type": 16,
}


def extract_slug(content: Optional[str]) -> Optional[str]:
    """
    Pull our creative slug out of a message body, or None.

    Case-insensitive on the way in (customers forward and retype these), always
    lowercase on the way out, so one creative is one slug in the reports.
    """
    if not content:
        return None
    match = SLUG_RE.search(content)
    return match.group(1).lower() if match else None


def _text(value: Any, field: Optional[str] = None) -> Optional[str]:
    """
    Coerce a referral value to a string and trim it to its column width.

    The Instagram path hands us Meta's raw dict (no Pydantic in between), so a
    numeric ad id is a real possibility; and an over-long value must not cost us
    the whole row when `raw` still holds the original untruncated.
    """
    if value is None:
        return None
    text = value if isinstance(value, str) else str(value)
    limit = _MAX_LEN.get(field) if field else None
    return text[:limit] if limit else text


def _flatten_referral(referral: Dict[str, Any]) -> Dict[str, Optional[str]]:
    """
    Map Meta's referral object onto the ad_referrals columns.

    WhatsApp and Instagram send the same idea in two shapes: WhatsApp uses the
    flat `source_id`/`source_type`/`headline` keys, Instagram nests the creative
    under `ads_context_data` and names its source `source`/`ad_id`. Both are read
    here so one table serves both channels; anything unmapped survives in `raw`.
    """
    ads_context = referral.get("ads_context_data") or {}
    if not isinstance(ads_context, dict):
        ads_context = {}

    source_type = _text(referral.get("source_type") or referral.get("source"), "source_type")
    return {
        "source_type": source_type.lower() if source_type else None,
        "source_id": _text(referral.get("source_id") or referral.get("ad_id"), "source_id"),
        "ctwa_clid": _text(referral.get("ctwa_clid"), "ctwa_clid"),
        "headline": _text(referral.get("headline") or ads_context.get("ad_title")),
        "body": _text(referral.get("body")),
        "source_url": _text(referral.get("source_url")),
        "media_type": _text(referral.get("media_type"), "media_type"),
    }


async def capture_attribution(
    db: AsyncSession,
    *,
    conversation: Conversation,
    customer: Customer,
    message: Message,
    brand_id: UUID,
    channel: str,
    wamid: str,
    referral: Optional[Dict[str, Any]],
    content: Optional[str],
    received_at: datetime,
) -> None:
    """
    Record one inbound message's ad touch (append + first-touch freeze).

    Args:
        db: Session owned by the caller — this function does NOT commit.
        conversation: Conversation the message landed in.
        customer: Customer who sent it.
        message: The saved inbound message row (kept as context on the touch).
        brand_id: Brand of the channel it arrived on (never derived from the ad).
        channel: "whatsapp" | "instagram".
        wamid: Provider message id — the idempotency key for the append.
        referral: Meta's referral object as a plain dict, or None.
        content: Message body, searched for the `[ad:<slug>]` prefill.
        received_at: The message's created_at; becomes first_ad_at on a first touch.

    A message with neither signal is organic and is a no-op.
    """
    # The Instagram path forwards Meta's JSON untouched, so defend the shape once
    # here instead of trusting every caller.
    if not isinstance(referral, dict):
        referral = None

    slug = extract_slug(content)
    if not referral and not slug:
        return

    fields = _flatten_referral(referral) if referral else {}
    source = SOURCE_CTWA if referral else SOURCE_PREFILL
    ad_id = fields.get("source_id")

    # Rule 4: every touch is appended. ON CONFLICT DO NOTHING on the provider
    # message id makes a Meta retry or an arq redelivery a genuine no-op.
    await db.execute(
        insert(AdReferral)
        .values(
            id=uuid4(),
            conversation_id=conversation.id,
            customer_id=customer.id,
            message_id=message.id,
            brand_id=brand_id,
            wamid=wamid,
            channel=channel,
            ad_slug=slug,
            raw=referral,
            received_at=received_at,
            **fields,
        )
        .on_conflict_do_nothing(index_elements=["wamid"])
    )

    # Rule 2: first touch wins — the WHERE clause is the guard, so a second
    # message (or a second worker) simply matches no rows.
    await db.execute(
        update(Conversation)
        .where(Conversation.id == conversation.id, Conversation.first_ad_at.is_(None))
        .values(
            first_ad_slug=slug,
            first_ad_id=ad_id,
            first_ad_at=received_at,
            first_ad_source=source,
        )
        .execution_options(synchronize_session=False)
    )
    await db.execute(
        update(Customer)
        .where(Customer.id == customer.id, Customer.first_ad_at.is_(None))
        .values(first_ad_slug=slug, first_ad_id=ad_id, first_ad_at=received_at)
        .execution_options(synchronize_session=False)
    )

    # Rule 3: the one allowed upgrade. A conversation attributed by prefill has
    # no Meta ad id; the first ctwa touch afterwards supplies it, which is what
    # separates a warm ad from a cold one. Nothing else about the first touch
    # moves.
    if source == SOURCE_CTWA and ad_id:
        await db.execute(
            update(Conversation)
            .where(
                Conversation.id == conversation.id,
                Conversation.first_ad_id.is_(None),
                Conversation.first_ad_source == SOURCE_PREFILL,
            )
            .values(first_ad_id=ad_id)
            .execution_options(synchronize_session=False)
        )
        # The customer row has no first_ad_source, so "attributed but with no ad
        # id" IS its prefill case. The extra slug guard matters here and not on
        # the conversation: a person's touches can span DIFFERENT creatives, and
        # stamping ad B's id next to ad A's slug would quietly invent a lead.
        await db.execute(
            update(Customer)
            .where(
                Customer.id == customer.id,
                Customer.first_ad_id.is_(None),
                or_(Customer.first_ad_slug.is_(None), Customer.first_ad_slug == slug),
            )
            .values(first_ad_id=ad_id)
            .execution_options(synchronize_session=False)
        )

    logger.info(
        "Ad touch captured",
        conversation_id=str(conversation.id),
        channel=channel,
        source=source,
        ad_slug=slug,
        ad_id=ad_id,
    )
