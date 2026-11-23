"""Ops brain job queue (docs/ops-hub/brain.md). Created by alembic revision ops_brain_001 (after ops_hub_001).

The backend (Docker) has no Claude Code CLI. It writes one row per model call it wants; the host worker
(ops/brain-runner/runner.py, on the founder's Claude subscription) claims it over /internal/ops/brain, runs
`claude -p` with all tools off and the job's JSON schema, and posts the result back. The backend validates the
result and continues (proposal / reply through the outbox). Models never act: a result is only data.

Strings, not PostgreSQL enums (same rule as models/ops.py).
"""
from datetime import datetime, timezone
from typing import Any, Optional
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Index, Integer, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def _ts(nullable: bool = True, now: bool = False) -> Any:
    extra = {"server_default": func.now(), "default": _utcnow} if now else {}
    return mapped_column(DateTime(timezone=True), nullable=nullable, **extra)


class OpsBrainJob(Base):
    """One model call. Lifecycle: queued -> running -> done | failed;  queued -> expired (nobody claimed it in time)."""
    __tablename__ = "ops_brain_jobs"
    __table_args__ = (Index("ix_ops_brain_jobs_status_created", "status", "created_at"),)

    id: Mapped[UUID] = mapped_column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)
    kind: Mapped[str] = mapped_column(String(16), nullable=False)          # intent, answer, digest, rule_extract
    input: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"), default=dict)
    schema_name: Mapped[str] = mapped_column(String(32), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, server_default="queued", default="queued")
    result: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    model: Mapped[str] = mapped_column(String(48), nullable=False)          # CLI --model value (haiku, sonnet, ...)
    # what the backend does with the result (reply target, proposal context); never sent to the model
    continuation: Mapped[dict] = mapped_column(JSONB, nullable=False, server_default=text("'{}'::jsonb"), default=dict)
    lease_token: Mapped[Optional[str]] = mapped_column(String(64), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, server_default="0", default=0)
    usage: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)     # cost_usd, duration_ms, model_usage
    created_at: Mapped[datetime] = _ts(False, True)
    expires_at: Mapped[Optional[datetime]] = _ts()                          # queued past this -> expired, never run
    started_at: Mapped[Optional[datetime]] = _ts()
    finished_at: Mapped[Optional[datetime]] = _ts()


OPS_BRAIN_TABLES = ("ops_brain_jobs",)
