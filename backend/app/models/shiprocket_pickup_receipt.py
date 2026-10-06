"""Staff evidence of original cards physically received, separate from carrier scans."""
from datetime import datetime
from uuid import UUID, uuid4
from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base


class ShiprocketPickupReceipt(Base):
    __tablename__ = 'shiprocket_pickup_receipts'
    __table_args__ = (CheckConstraint('card_count > 0', name='ck_shiprocket_pickup_receipt_cards'),)
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    intent_id: Mapped[UUID] = mapped_column(ForeignKey('shiprocket_pickup_intents.id'), unique=True, nullable=False)
    order_id: Mapped[UUID] = mapped_column(ForeignKey('orders.id'), nullable=False, index=True)
    agent_id: Mapped[UUID] = mapped_column(ForeignKey('agents.id'), nullable=False)
    card_count: Mapped[int] = mapped_column(Integer, nullable=False)
    note: Mapped[str | None] = mapped_column(String(500), nullable=True)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
