"""Inference accounting independent of delivery leases; never customer content."""
from datetime import datetime
from uuid import UUID, uuid4
from sqlalchemy import DateTime, ForeignKey, String, Integer, func
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base


class PilotInferenceAttempt(Base):
    __tablename__ = 'customer_pilot_inference_attempts'
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(ForeignKey('customer_pilot_sessions.id'), index=True)
    run_id: Mapped[UUID | None] = mapped_column(ForeignKey('customer_pilot_runs.id'), nullable=True)
    design_job_id: Mapped[UUID | None] = mapped_column(ForeignKey('customer_pilot_design_jobs.id'), nullable=True)
    staff_job_id: Mapped[UUID | None] = mapped_column(ForeignKey('customer_pilot_staff_entries.id'), nullable=True)
    proof_capture_id: Mapped[UUID | None] = mapped_column(ForeignKey('order_payment_proof_captures.id', ondelete='SET NULL'), nullable=True)
    token_sha256: Mapped[str] = mapped_column(String(64))
    model: Mapped[str] = mapped_column(String(80))
    workload: Mapped[str] = mapped_column(String(24))
    outcome: Mapped[str] = mapped_column(String(16), default='issued')
    metrics: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    reported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PilotQuotaSnapshot(Base):
    __tablename__ = 'customer_pilot_quota_snapshots'
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    quota: Mapped[dict] = mapped_column(JSONB)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
