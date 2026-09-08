"""
CarbonCraft AI System - Meta Ad Label Model

Readable names for the Meta ad ids the CRM captures. The CRM never calls the
Graph API — the ads engine (/opt/carboncraft-ads) owns the Meta token and pushes
the resolved ad -> ad set -> campaign names in via POST /api/v1/ads/labels.

So this table is a pure cache: a conversation stays fully usable with no row here
(the dashboard just shows the raw ad id), and a label push is an upsert on
`ad_id` that can be replayed as often as the resolver runs.
"""

from datetime import datetime
from typing import Optional

from sqlalchemy import DateTime, String, func
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class MetaAdLabel(Base):
    """Human-readable Meta names for one ad id, pushed by the ads engine."""

    __tablename__ = "meta_ad_labels"

    ad_id: Mapped[str] = mapped_column(
        String(64),
        primary_key=True,
        comment="Meta ad id — joins to conversations.first_ad_id / ad_referrals.source_id",
    )

    ad_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    adset_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    campaign_name: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)
    creative_slug: Mapped[Optional[str]] = mapped_column(
        String(64),
        nullable=True,
        comment="Our creative slug for this ad, when the ads engine can map it",
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    def __repr__(self) -> str:
        return f"<MetaAdLabel {self.ad_id} {self.ad_name!r}>"
