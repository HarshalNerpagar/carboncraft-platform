"""Operator-only inbound trials; never occupy an order's outbound shipment."""
from datetime import datetime
from uuid import UUID, uuid4
from sqlalchemy import String, Text, ForeignKey, DateTime, LargeBinary, func
from sqlalchemy.dialects.postgresql import UUID as PGUUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base

class DtdcPickupAttempt(Base):
    __tablename__ = 'dtdc_pickup_attempts'
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    order_id: Mapped[UUID] = mapped_column(ForeignKey('orders.id'), unique=True, nullable=False)
    awb: Mapped[str] = mapped_column(ForeignKey('dtdc_awbs.awb'), unique=True, nullable=False)
    state: Mapped[str] = mapped_column(String(32), nullable=False)
    approval_note: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict] = mapped_column(JSONB, nullable=False)
    response: Mapped[dict | None] = mapped_column(JSONB)
    tracking: Mapped[dict | None] = mapped_column(JSONB)
    error: Mapped[str | None] = mapped_column(Text)
    label_pdf: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
