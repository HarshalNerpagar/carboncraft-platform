"""Durable pre-payment cart and observation chain; payments remain authoritative."""
from datetime import datetime
from typing import Optional
from uuid import UUID, uuid4
from sqlalchemy import BigInteger, DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base

class JourneyCheckoutIntent(Base):
    __tablename__ = "journey_checkout_intents"
    __table_args__ = (UniqueConstraint("brand_id", "request_key", name="uq_journey_checkout_request"),)
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    brand_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("brands.id", ondelete="RESTRICT"), nullable=False, index=True)
    request_key: Mapped[str] = mapped_column(String(128), nullable=False)
    cart_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    cart: Mapped[dict] = mapped_column(JSONB, nullable=False)
    context: Mapped[Optional[dict]] = mapped_column(JSONB)
    context_status: Mapped[str] = mapped_column(String(16), nullable=False, default="absent")
    session_id: Mapped[Optional[str]] = mapped_column(String(64), index=True)
    amount_minor: Mapped[int] = mapped_column(BigInteger, nullable=False)
    currency: Mapped[str] = mapped_column(String(3), nullable=False)
    provider: Mapped[str] = mapped_column(String(16), nullable=False, default="razorpay")
    provider_order_id: Mapped[Optional[str]] = mapped_column(String(64), unique=True)
    order_id: Mapped[Optional[UUID]] = mapped_column(PGUUID(as_uuid=True), ForeignKey("orders.id", ondelete="SET NULL"), index=True)
    state: Mapped[str] = mapped_column(String(24), nullable=False, default="prepared")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False)
