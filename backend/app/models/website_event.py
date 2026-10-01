"""First-party website observations, separate from verified transaction records.

The daily rotating visitor hash supports aggregate analytics only. Do not use
IP/UA-derived hashes to merge purchase journeys or claim customer identity.
Client event IDs deduplicate retries; occurred_at is browser-claimed time and
created_at is server receipt time. Hashing does not settle consent/retention.
"""

import enum
from datetime import datetime
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Numeric, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class WebsiteEvent(Base):
    """A single first-party analytics beacon from a brand storefront."""

    __tablename__ = "website_events"
    __table_args__ = (UniqueConstraint("brand_id", "event_id", name="uq_website_event_producer"),)
    # Nullable for legacy beacons. Received/server time stays created_at.
    event_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    occurred_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)

    brand_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True), ForeignKey("brands.id", ondelete="RESTRICT"), nullable=False, index=True
    )

    # Event name: "page_view" or a funnel event (view_design, reserve_click, ...).
    event: Mapped[str] = mapped_column(String(48), nullable=False)

    # Client-minted session UUID (sessionStorage, 30-min inactivity rotation).
    session_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    # Daily-rotating pseudonymous visitor hash (derived server-side at ingest).
    visitor_id: Mapped[str] = mapped_column(String(64), nullable=False)

    path: Mapped[str] = mapped_column(String(500), nullable=False, default="/")
    referrer: Mapped[Optional[str]] = mapped_column(String(500), nullable=True)
    utm_source: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    utm_medium: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    utm_campaign: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    # ISO-3166 alpha-2 from CF-IPCountry (visitor geo; buyer geo comes from orders).
    country: Mapped[Optional[str]] = mapped_column(String(2), nullable=True)
    device: Mapped[Optional[str]] = mapped_column(String(16), nullable=True)   # mobile|tablet|desktop
    browser: Mapped[Optional[str]] = mapped_column(String(24), nullable=True)  # chrome|safari|...

    # Money value for events that carry one (payment_success beacons); the
    # authoritative revenue numbers still come from orders/payments tables.
    value: Mapped[Optional[float]] = mapped_column(Numeric(10, 2), nullable=True)
    # Small event props (design slug, tier, plan...). Kept tiny by the ingest cap.
    meta: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )

    def __repr__(self) -> str:
        return f"<WebsiteEvent {self.event} {self.path} s={self.session_id[:8]}>"
