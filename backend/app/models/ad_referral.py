"""
CarbonCraft AI System - Ad Referral Model

Append-only raw capture of every ad touch that reaches the inbox: one row per
inbound message carrying Meta's click-to-message `referral` object (click-to-
WhatsApp / click-to-Direct) or an `[ad:<slug>]` prefill.

Append-only on purpose. `conversations.first_ad_*` / `customers.first_ad_*` keep
only the FIRST touch (that is what a cost-per-conversation number must be built
on), so without this table the second and third touches — the customer who came
back through a different creative — would be lost. The ads engine reads it
read-only for multi-touch analysis; nothing in the CRM writes it except the
capture path in the WhatsApp/Instagram webhooks.

`wamid` is the idempotency key: Meta retries webhooks and arq redelivers on
worker restart, so the unique index turns a replay into a no-op insert.
"""

from datetime import datetime
from typing import Any, Dict, Optional
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class AdReferral(Base):
    """A single ad touch (referral and/or prefill) on an inbound message."""

    __tablename__ = "ad_referrals"

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)

    conversation_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    customer_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("customers.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    # SET NULL rather than CASCADE: a purged message must not erase the fact that
    # the ad was clicked — the touch is the evidence, the message is just context.
    message_id: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("messages.id", ondelete="SET NULL"),
        nullable=True,
    )
    brand_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("brands.id", ondelete="RESTRICT"),
        nullable=False,
    )

    # Provider message id (WhatsApp wamid or Instagram mid). Widened past the
    # 128 the spec sketched because IG mids run ~150+ chars (see
    # messages.instagram_message_id) and would otherwise be rejected outright.
    wamid: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        unique=True,
        index=True,
        comment="Provider message id (WhatsApp wamid / Instagram mid) — idempotency key",
    )
    channel: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        comment="whatsapp | instagram",
    )

    # ---- Meta's referral payload, flattened for querying ----
    source_type: Mapped[Optional[str]] = mapped_column(
        String(16),
        nullable=True,
        comment="Meta referral.source_type: ad | post (null for prefill-only touches)",
    )
    source_id: Mapped[Optional[str]] = mapped_column(
        String(64),
        nullable=True,
        index=True,
        comment="The Meta ad id (referral.source_id)",
    )
    ctwa_clid: Mapped[Optional[str]] = mapped_column(
        String(512),
        nullable=True,
        comment="Click id; absent on Status placements",
    )
    headline: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    body: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    source_url: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    media_type: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)

    # Our own creative naming, parsed from the `[ad:<slug>]` prefill in the SAME
    # message. Present on both prefill-only and referral touches.
    ad_slug: Mapped[Optional[str]] = mapped_column(
        String(64),
        nullable=True,
        index=True,
        comment="Creative slug parsed from the [ad:<slug>] prefill",
    )

    # The entire referral object as Meta sent it — the recovery path when a new
    # Meta field turns out to matter and the flattened columns don't have it.
    raw: Mapped[Optional[Dict[str, Any]]] = mapped_column(JSONB, nullable=True)

    received_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,
        comment="The message's created_at (when the touch reached us)",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    def __repr__(self) -> str:
        return f"<AdReferral {self.channel} slug={self.ad_slug} ad={self.source_id}>"
