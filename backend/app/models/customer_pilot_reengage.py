"""Ledger of budgeted re-engagement template sends. One row per attempt."""
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Index, Integer, SmallInteger, String, func
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class PilotReengagement(Base):
    __tablename__ = "customer_pilot_reengagements"
    __table_args__ = (
        Index('ix_pilot_reengage_customer', 'customer_id', 'created_at'),
        Index('ix_pilot_reengage_month', 'created_at', 'status'),
    )
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(ForeignKey("customer_pilot_sessions.id"), index=True)
    conversation_id: Mapped[UUID] = mapped_column(ForeignKey("conversations.id"))
    customer_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True))
    tier: Mapped[int] = mapped_column(SmallInteger)
    template: Mapped[str] = mapped_column(String(60))
    category: Mapped[str] = mapped_column(String(16))
    # Reserved before the provider call so a crash or retry can never overspend.
    est_cost_paise: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), default='reserved')  # reserved|sent|unknown|failed
    wamid: Mapped[str | None] = mapped_column(String(128), nullable=True, unique=True)
    message_id: Mapped[UUID | None] = mapped_column(ForeignKey("messages.id"), nullable=True)
    error: Mapped[str | None] = mapped_column(String(200), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
