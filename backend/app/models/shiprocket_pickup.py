"""Durable inbound forward courier workflow, separate from outbound shipments."""
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class ShiprocketPickupIntent(Base):
    __tablename__ = 'shiprocket_pickup_intents'
    __table_args__ = (Index('uq_shiprocket_pickup_active_trial', 'purpose', unique=True,
        postgresql_where=text("purpose = 'founder_trial' AND state NOT IN ('cancelled','completed','pickup_scheduled','collected','in_transit')")),
        Index('ix_shiprocket_pickup_due', 'next_run_at', postgresql_where=text("state NOT IN ('cancelled','completed')")))
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    brand_id: Mapped[UUID] = mapped_column(ForeignKey('brands.id'), nullable=False)
    order_id: Mapped[UUID | None] = mapped_column(ForeignKey('orders.id'), unique=True, nullable=True)
    purpose: Mapped[str] = mapped_column(String(24), nullable=False)
    state: Mapped[str] = mapped_column(String(32), default='awaiting_confirmation', nullable=False)
    address: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    address_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    order_address_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    confirmed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    parcel: Mapped[dict] = mapped_column(JSONB, nullable=False)
    location_name: Mapped[str | None] = mapped_column(String(36), nullable=True)
    location_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    phone_verified: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    otp_requested: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    otp_guesses: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    otp_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    otp_next_send_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    provider_reference: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    provider_order_id: Mapped[int | None] = mapped_column(Integer, unique=True, nullable=True)
    provider_shipment_id: Mapped[int | None] = mapped_column(Integer, unique=True, nullable=True)
    awb: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    courier_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    courier: Mapped[str | None] = mapped_column(String(120), nullable=True)
    label_url: Mapped[str | None] = mapped_column(Text, nullable=True)
    pickup_token: Mapped[str | None] = mapped_column(String(255), nullable=True)
    pickup_date: Mapped[str | None] = mapped_column(String(64), nullable=True)
    tracking_status: Mapped[str | None] = mapped_column(String(120), nullable=True)
    tracking_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ShiprocketPickupStep(Base):
    __tablename__ = 'shiprocket_pickup_steps'
    __table_args__ = (UniqueConstraint('intent_id', 'step', name='uq_shiprocket_pickup_step'),)
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    intent_id: Mapped[UUID] = mapped_column(ForeignKey('shiprocket_pickup_intents.id'), nullable=False)
    step: Mapped[str] = mapped_column(String(100), nullable=False)
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    result: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ShiprocketOtpReservation(Base):
    __tablename__ = 'shiprocket_pickup_otp_reservations'
    account: Mapped[str] = mapped_column(String(64), primary_key=True)
    intent_id: Mapped[UUID | None] = mapped_column(ForeignKey('shiprocket_pickup_intents.id'), nullable=True)
    challenge_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    address_digest: Mapped[str | None] = mapped_column(String(64), nullable=True)
    state: Mapped[str] = mapped_column(String(32), nullable=False, default='idle')
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    guesses: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    sends: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
