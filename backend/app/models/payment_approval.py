"""WhatsApp payment approval: one row per (payment screenshot, mode) shown to the approver."""
from datetime import datetime
from decimal import Decimal
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Index, Integer, Numeric, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class PaymentApproval(Base):
    __tablename__ = "payment_approvals"
    __table_args__ = (
        UniqueConstraint("attachment_id", "mode", name="uq_payment_approval_attachment_mode"),
        Index("ix_payment_approvals_status", "status"),
        # One live credit per image, enforced by the database.
        Index("uq_payment_approval_live_received_sha", "image_sha256", unique=True,
              postgresql_where=text("status = 'received' AND mode = 'live'")),
    )

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    order_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("orders.id", ondelete="CASCADE"), nullable=False)
    payment_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("payments.id", ondelete="CASCADE"), nullable=False)
    attachment_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey("order_attachments.id", ondelete="CASCADE"), nullable=False)
    mode: Mapped[str] = mapped_column(String(10), nullable=False)
    approver_phone: Mapped[str] = mapped_column(String(20), nullable=False)
    amount: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    button_token: Mapped[str] = mapped_column(String(64), nullable=False)
    # queued asked received not_received later unanswered closed duplicate send_failed
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    later_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    asked_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    next_ask_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    decided_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), nullable=True)
    provider_message_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    via: Mapped[Optional[str]] = mapped_column(String(12), nullable=True)
    decision_message_id: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    image_sha256: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    error: Mapped[Optional[str]] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
