"""Isolated founder pilot state. No commercial objects are created here."""
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Index, Integer, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class PilotSession(Base):
    __tablename__ = "customer_pilot_sessions"
    __table_args__ = (Index('ix_pilot_handback_due', 'handback_due_at',
        postgresql_where=text('handback_due_at IS NOT NULL')),)
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    conversation_id: Mapped[UUID] = mapped_column(ForeignKey("conversations.id"), unique=True)
    status: Mapped[str] = mapped_column(String(24), default="active")
    owner: Mapped[str] = mapped_column(String(16), default="pilot")
    revision: Mapped[int] = mapped_column(Integer, default=0)
    summary: Mapped[str] = mapped_column(Text, default="")
    lead: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    outreach_state: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    handback_state: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    handback_due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_error: Mapped[str | None] = mapped_column(String(80), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    last_inbound_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_reply_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class PilotControlEvent(Base):
    """Ownership transitions, independent of the retired qualification flow."""
    __tablename__ = 'customer_pilot_control_events'
    __table_args__ = (Index('ix_pilot_control_conversation_created', 'conversation_id', 'created_at'),)
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    conversation_id: Mapped[UUID] = mapped_column(ForeignKey('conversations.id'), nullable=False)
    session_id: Mapped[UUID | None] = mapped_column(ForeignKey('customer_pilot_sessions.id'), nullable=True)
    actor_id: Mapped[UUID | None] = mapped_column(ForeignKey('agents.id'), nullable=True)
    message_id: Mapped[UUID | None] = mapped_column(ForeignKey('messages.id'), nullable=True)
    from_mode: Mapped[str] = mapped_column(String(24), nullable=False)
    to_mode: Mapped[str] = mapped_column(String(24), nullable=False)
    reason: Mapped[str] = mapped_column(String(120), nullable=False)
    version: Mapped[int] = mapped_column(Integer, nullable=False)
    details: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PilotRun(Base):
    __tablename__ = "customer_pilot_runs"
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(ForeignKey("customer_pilot_sessions.id"), index=True)
    message_id: Mapped[UUID] = mapped_column(ForeignKey("messages.id"), unique=True)
    revision: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(24), default="queued", index=True)
    lease_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    leased_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    proposal: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    quote: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
    error: Mapped[str | None] = mapped_column(String(80), nullable=True)
    latency_ms: Mapped[int | None] = mapped_column(Integer, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PilotTask(Base):
    __tablename__ = "customer_pilot_tasks"
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(ForeignKey("customer_pilot_sessions.id"), index=True)
    run_id: Mapped[UUID] = mapped_column(ForeignKey("customer_pilot_runs.id"))
    kind: Mapped[str] = mapped_column(String(40))
    title: Mapped[str] = mapped_column(String(120))
    summary: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(24), default="open")
    resolution_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    # Owed-item fields (additive, null on rows that predate them; nothing is backfilled).
    owner: Mapped[str | None] = mapped_column(String(24), nullable=True)
    due_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    notified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    escalated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    closed_by: Mapped[str | None] = mapped_column(String(24), nullable=True)


class PilotOutbound(Base):
    __tablename__ = "customer_pilot_outbound"
    __table_args__ = (UniqueConstraint("run_id", "ordinal", name="uq_pilot_outbound_ordinal"),)
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    run_id: Mapped[UUID] = mapped_column(ForeignKey("customer_pilot_runs.id"), index=True)
    ordinal: Mapped[int] = mapped_column(Integer)
    payload: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(24), default="pending")
    provider_id: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PilotDesignJob(Base):
    __tablename__ = "customer_pilot_design_jobs"
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(ForeignKey("customer_pilot_sessions.id"), index=True)
    run_id: Mapped[UUID] = mapped_column(ForeignKey("customer_pilot_runs.id"), unique=True)
    status: Mapped[str] = mapped_column(String(24), default="queued", index=True)
    brief: Mapped[str] = mapped_column(Text)
    finish_id: Mapped[str] = mapped_column(String(24))
    lease_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    leased_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    filename: Mapped[str | None] = mapped_column(String(100), nullable=True)
    error: Mapped[str | None] = mapped_column(String(80), nullable=True)
    delivery_run_id: Mapped[UUID | None] = mapped_column(ForeignKey("customer_pilot_runs.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class PilotFollowup(Base):
    __tablename__ = "customer_pilot_followups"
    __table_args__ = (
        UniqueConstraint('episode_id', 'step', name='uq_pilot_followup_episode_step'),
        Index('ix_pilot_followup_due', 'status', 'due_at'),
        Index('ix_pilot_followup_budget', 'recipient_key', 'reserved_at'),
        Index('uq_pilot_followup_active_v2', 'session_id', unique=True,
              postgresql_where=text("policy_version = 'v2' AND status IN ('scheduled', 'queued')")),
    )
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(ForeignKey("customer_pilot_sessions.id"), index=True)
    source_run_id: Mapped[UUID] = mapped_column(ForeignKey("customer_pilot_runs.id"), unique=True)
    status: Mapped[str] = mapped_column(String(24), default="scheduled", index=True)
    due_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    reason: Mapped[str] = mapped_column(Text)
    delivered_run_id: Mapped[UUID | None] = mapped_column(ForeignKey("customer_pilot_runs.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    policy_version: Mapped[str | None] = mapped_column(String(24), nullable=True)
    purpose: Mapped[str | None] = mapped_column(String(40), nullable=True)
    episode_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    step: Mapped[int] = mapped_column(Integer, default=1, server_default='1')
    recipient_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_revision: Mapped[int | None] = mapped_column(Integer, nullable=True)
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    terminal_reason: Mapped[str | None] = mapped_column(String(80), nullable=True)
    reserved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    attempted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    delivered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    authorization: Mapped[dict | None] = mapped_column(JSONB, nullable=True)
