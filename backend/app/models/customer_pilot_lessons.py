"""What Mira has been taught: reviewed, reversible lessons that outlive any one chat."""
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Index, Integer, String, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class PilotLesson(Base):
    __tablename__ = 'customer_pilot_lessons'
    __table_args__ = (
        CheckConstraint("status IN ('candidate','live','retired')", name='ck_pilot_lesson_status'),
        CheckConstraint("source IN ('founder','staff','self_review')", name='ck_pilot_lesson_source'),
        Index('ix_customer_pilot_lessons_status', 'status'),
        Index('uq_pilot_lesson_source_entry', 'source_entry_id', unique=True,
              postgresql_where=text('source_entry_id IS NOT NULL')),
    )
    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    status: Mapped[str] = mapped_column(String(16))  # candidate | live | retired
    situation: Mapped[str] = mapped_column(String(200))
    lesson: Mapped[str] = mapped_column(String(470))
    stages: Mapped[list] = mapped_column(JSONB, default=list, server_default=text("'[]'::jsonb"))
    source: Mapped[str] = mapped_column(String(20))  # founder | staff | self_review
    source_session_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    source_entry_id: Mapped[UUID | None] = mapped_column(PGUUID(as_uuid=True), nullable=True)
    created_by: Mapped[UUID | None] = mapped_column(ForeignKey('agents.id'), nullable=True)
    reviewed_by: Mapped[UUID | None] = mapped_column(ForeignKey('agents.id'), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    retired_reason: Mapped[str | None] = mapped_column(String(200), nullable=True)
    uses: Mapped[int] = mapped_column(Integer, default=0, server_default='0')
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
