"""SQLAlchemy models for watchdog issue tracking and metrics."""

from datetime import datetime
from enum import Enum
from typing import Optional
from uuid import uuid4

from sqlalchemy import (
    Boolean,
    DateTime,
    Enum as SAEnum,
    Float,
    Integer,
    String,
    Text,
    func,
    Index,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """Base class for all models."""
    pass


class IssueType(str, Enum):
    """Types of infrastructure issues."""
    CONTAINER_UNHEALTHY = "container_unhealthy"
    CONTAINER_STOPPED = "container_stopped"
    CONTAINER_NOT_FOUND = "container_not_found"
    HTTP_ENDPOINT_DOWN = "http_endpoint_down"
    HTTP_HIGH_LATENCY = "http_high_latency"
    DATABASE_UNHEALTHY = "database_unhealthy"
    DATABASE_HIGH_CONNECTIONS = "database_high_connections"
    REDIS_UNHEALTHY = "redis_unhealthy"
    REDIS_HIGH_MEMORY = "redis_high_memory"
    HIGH_DISK_USAGE = "high_disk_usage"
    HIGH_MEMORY = "high_memory"
    HIGH_CPU = "high_cpu"
    BACKUP_STALE = "backup_stale"
    BACKUP_MISSING = "backup_missing"
    CERTIFICATE_EXPIRING = "certificate_expiring"


class IssueSeverity(str, Enum):
    """Severity levels for issues."""
    INFO = "info"
    WARNING = "warning"
    ERROR = "error"
    CRITICAL = "critical"


class IssueStatus(str, Enum):
    """Status of an issue."""
    OPEN = "open"
    HEALING = "healing"
    RESOLVED = "resolved"
    ESCALATED = "escalated"


class Issue(Base):
    """Active or recent infrastructure issues."""

    __tablename__ = "watchdog_issues"

    id: Mapped[str] = mapped_column(
        PGUUID(as_uuid=False),
        primary_key=True,
        default=lambda: str(uuid4()),
    )

    component: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
        comment="Component name (e.g., backend, postgres, redis)",
    )

    issue_type: Mapped[IssueType] = mapped_column(
        SAEnum(IssueType, name="watchdog_issue_type"),
        nullable=False,
        index=True,
    )

    severity: Mapped[IssueSeverity] = mapped_column(
        SAEnum(IssueSeverity, name="watchdog_issue_severity"),
        nullable=False,
        default=IssueSeverity.ERROR,
    )

    status: Mapped[IssueStatus] = mapped_column(
        SAEnum(IssueStatus, name="watchdog_issue_status"),
        nullable=False,
        default=IssueStatus.OPEN,
        index=True,
    )

    message: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="Human-readable issue description",
    )

    details: Mapped[Optional[dict]] = mapped_column(
        JSONB,
        nullable=True,
        comment="Additional details about the issue (JSON)",
    )

    first_seen: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    last_seen: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    occurrence_count: Mapped[int] = mapped_column(
        Integer,
        default=1,
        nullable=False,
        comment="Number of times this issue has occurred",
    )

    resolved_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    resolved_by: Mapped[Optional[str]] = mapped_column(
        String(50),
        nullable=True,
        comment="How issue was resolved: auto:level1, auto:level2, auto:claude, manual, timeout",
    )

    __table_args__ = (
        Index("ix_watchdog_issues_status_severity", "status", "severity"),
        Index("ix_watchdog_issues_component_type", "component", "issue_type"),
    )


class HealingAttempt(Base):
    """Record of healing attempts for issues."""

    __tablename__ = "watchdog_healing_attempts"

    id: Mapped[str] = mapped_column(
        PGUUID(as_uuid=False),
        primary_key=True,
        default=lambda: str(uuid4()),
    )

    issue_id: Mapped[str] = mapped_column(
        PGUUID(as_uuid=False),
        nullable=False,
        index=True,
        comment="Reference to the issue being healed",
    )

    level: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="Healing level (1=restart, 2=claude, 3=escalate)",
    )

    action: Mapped[str] = mapped_column(
        String(200),
        nullable=False,
        comment="Description of action taken",
    )

    success: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        comment="Whether the healing attempt succeeded",
    )

    output: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="Output or error message from healing attempt",
    )

    duration_seconds: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        default=0.0,
        comment="How long the healing attempt took",
    )

    attempted_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    __table_args__ = (
        Index("ix_watchdog_healing_issue_time", "issue_id", "attempted_at"),
    )


class HealthMetric(Base):
    """Time-series health metrics for trending and analysis."""

    __tablename__ = "watchdog_health_metrics"

    id: Mapped[str] = mapped_column(
        PGUUID(as_uuid=False),
        primary_key=True,
        default=lambda: str(uuid4()),
    )

    metric_name: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
        comment="Name of the metric (e.g., cpu_percent, memory_mb, response_time_ms)",
    )

    component: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        index=True,
        comment="Component this metric belongs to",
    )

    value: Mapped[float] = mapped_column(
        Float,
        nullable=False,
        comment="Metric value",
    )

    unit: Mapped[Optional[str]] = mapped_column(
        String(20),
        nullable=True,
        comment="Unit of measurement (percent, mb, ms, etc.)",
    )

    tags: Mapped[Optional[dict]] = mapped_column(
        JSONB,
        nullable=True,
        comment="Additional tags/labels for the metric",
    )

    recorded_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
    )

    __table_args__ = (
        Index("ix_watchdog_metrics_component_name_time", "component", "metric_name", "recorded_at"),
    )
