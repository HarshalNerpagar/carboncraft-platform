"""Durable, private signed WhatsApp deliveries, independent of Redis/HTTP work."""
from datetime import datetime
from typing import Optional
from sqlalchemy import DateTime, Index, Integer, String, func, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base


class WhatsAppWebhookInbox(Base):
    __tablename__ = "whatsapp_webhook_inbox"
    __table_args__ = (
        Index("ix_whatsapp_webhook_inbox_recovery", "status", "available_at"),
        Index("ix_whatsapp_webhook_inbox_cleanup", "updated_at",
              postgresql_where=text("status = 'complete' AND body <> '{}'::jsonb")),
    )

    # SHA256 of canonical JSON: retransmissions share one recoverable receipt.
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    body: Mapped[dict] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(16), nullable=False, default="received")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    last_error: Mapped[Optional[str]] = mapped_column(String(120), nullable=True)
