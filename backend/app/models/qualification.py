"""Durable, versioned WhatsApp qualification journey and append-only evidence."""
from datetime import datetime
from uuid import UUID, uuid4
from sqlalchemy import DateTime, ForeignKey, Integer, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column
from app.core.database import Base


class QualificationSession(Base):
    __tablename__ = 'qualification_sessions'
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    conversation_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey('conversations.id', ondelete='CASCADE'), unique=True, nullable=False)
    brand_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey('brands.id'), nullable=False, index=True)
    channel_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey('channels.id'), nullable=False)
    state: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    flow_version: Mapped[str] = mapped_column(String(40), nullable=False, default='live-v1')
    status: Mapped[str] = mapped_column(String(24), nullable=False, default='active', index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), onupdate=func.now())


class QualificationEvent(Base):
    __tablename__ = 'qualification_events'
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey('qualification_sessions.id', ondelete='CASCADE'), nullable=False, index=True)
    kind: Mapped[str] = mapped_column(String(40), nullable=False, index=True)
    action: Mapped[str | None] = mapped_column(String(80))
    dedupe_key: Mapped[str | None] = mapped_column(String(255), unique=True)
    message_id: Mapped[str | None] = mapped_column(String(255))
    details: Mapped[dict] = mapped_column(JSONB, nullable=False, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now(), index=True)


class QualificationOutbox(Base):
    __tablename__ = 'qualification_outbox'
    __table_args__ = (UniqueConstraint('source_message_id', 'ordinal', name='uq_qualification_source_ordinal'),)
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    session_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey('qualification_sessions.id', ondelete='CASCADE'), nullable=False, index=True)
    source_message_id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), ForeignKey('messages.id', ondelete='CASCADE'), nullable=False)
    ordinal: Mapped[int] = mapped_column(Integer, nullable=False)
    message: Mapped[dict] = mapped_column(JSONB, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default='pending', index=True)
    provider_message_id: Mapped[str | None] = mapped_column(String(255), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False, server_default=func.now())
    attempted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
