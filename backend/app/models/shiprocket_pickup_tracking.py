"""Minimal trusted inbound carrier scan evidence, separate from workshop receipts."""
from datetime import datetime
from uuid import UUID, uuid4
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base


class ShiprocketPickupTrackingEvent(Base):
    __tablename__ = 'shiprocket_pickup_tracking_events'
    __table_args__ = (
        UniqueConstraint('intent_id', 'fingerprint', name='uq_shiprocket_pickup_tracking_fingerprint'),
        CheckConstraint("source IN ('poll','webhook')", name='ck_shiprocket_pickup_tracking_source'),
    )
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    intent_id: Mapped[UUID] = mapped_column(ForeignKey('shiprocket_pickup_intents.id'), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(120), nullable=False)
    provider_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    source: Mapped[str] = mapped_column(String(16), nullable=False)
    fingerprint: Mapped[str] = mapped_column(String(64), nullable=False)
