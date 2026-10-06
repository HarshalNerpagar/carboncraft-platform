"""Outward DTDC intents are durable jobs; an intent owns exactly one docket."""
from datetime import datetime
from uuid import UUID, uuid4
from typing import Optional
from sqlalchemy import String, ForeignKey, DateTime, Text, LargeBinary, Integer, func
from sqlalchemy.dialects.postgresql import UUID as PGUUID, JSONB
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base


class DtdcAwb(Base):
    __tablename__ = "dtdc_awbs"
    awb: Mapped[str] = mapped_column(String(30), primary_key=True)
    customer_code: Mapped[str] = mapped_column(String(30), nullable=False)
    state: Mapped[str] = mapped_column(String(20), nullable=False, default="available")
    service_code: Mapped[str] = mapped_column(String(60), nullable=False, default="B2C PRIORITY")


class DtdcIntent(Base):
    __tablename__ = "dtdc_intents"
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    order_id: Mapped[UUID] = mapped_column(ForeignKey("orders.id"), unique=True, nullable=False)
    shipment_id: Mapped[Optional[UUID]] = mapped_column(ForeignKey("shipments.id"), unique=True)
    created_by: Mapped[UUID] = mapped_column(ForeignKey("agents.id"), nullable=False)
    token_hash: Mapped[Optional[str]] = mapped_column(String(64), unique=True)
    expires_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    state: Mapped[str] = mapped_column(String(30), nullable=False, default="awaiting_address")
    # Server-owned settings and immutable submitted request, excluding secrets.
    config: Mapped[dict] = mapped_column(JSONB, nullable=False)
    payload: Mapped[Optional[dict]] = mapped_column(JSONB)
    awb: Mapped[Optional[str]] = mapped_column(ForeignKey("dtdc_awbs.awb"), unique=True)
    response: Mapped[Optional[dict]] = mapped_column(JSONB)
    error: Mapped[Optional[str]] = mapped_column(Text)
    label_pdf: Mapped[Optional[bytes]] = mapped_column(LargeBinary, deferred=True)
    label_ready: Mapped[bool] = mapped_column(default=False, nullable=False)
    next_run_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True), index=True)
    submitted_at: Mapped[Optional[datetime]] = mapped_column(DateTime(timezone=True))
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class DtdcExternalAllocation(Base):
    """Shared-pool audit installed by Remora's shared-dtdc-pool.sql.

    Register the externally managed table so future autogeneration preserves it.
    Allocation happens through the shared SQL function, never a second pool.
    """
    __tablename__ = "dtdc_external_allocations"
    reference: Mapped[str] = mapped_column(Text, primary_key=True)
    awb: Mapped[str] = mapped_column(String(30), ForeignKey("dtdc_awbs.awb"), unique=True, nullable=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), nullable=False)
