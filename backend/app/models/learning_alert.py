"""
CarbonCraft AI System - Learning System Alert Models

Database models for tracking alerts from the autonomous learning system.
Supports multiple alert channels, rate limiting, and alert history.
"""

import enum
import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Enum as SQLEnum,
    Float,
    ForeignKey,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.core.database import Base


class AlertType(str, enum.Enum):
    """Type of learning system alert"""
    CONVERSION_DROP = "conversion_drop"  # Conversion rate dropped significantly
    NEW_PATTERN = "new_pattern"  # New high-confidence pattern discovered
    VARIANT_CONVERGENCE = "variant_convergence"  # A/B test winner found
    CYCLE_FAILURE = "cycle_failure"  # Learning cycle failed
    PATTERN_DRIFT = "pattern_drift"  # Existing pattern no longer effective
    ANOMALY = "anomaly"  # Anomalous behavior detected


class AlertSeverity(str, enum.Enum):
    """Severity level of alert"""
    CRITICAL = "critical"  # Immediate action required
    WARNING = "warning"  # Should investigate soon
    INFO = "info"  # Informational only


class AlertChannel(str, enum.Enum):
    """Channel through which alert was sent"""
    EMAIL = "email"
    SLACK = "slack"
    DATABASE = "database"
    WHATSAPP = "whatsapp"


class AlertStatus(str, enum.Enum):
    """Status of alert"""
    PENDING = "pending"  # Created but not sent
    SENT = "sent"  # Successfully sent
    FAILED = "failed"  # Failed to send
    ACKNOWLEDGED = "acknowledged"  # Admin acknowledged
    RESOLVED = "resolved"  # Issue resolved


class LearningAlert(Base):
    """
    Alerts triggered by the learning system.

    Tracks all alert events with support for:
    - Multiple alert channels (email, Slack, database)
    - Rate limiting per alert type
    - Alert history and acknowledgment
    - Detailed context and metadata
    """
    __tablename__ = "learning_alerts"

    # Primary Key
    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Alert classification
    alert_type = Column(
        SQLEnum(AlertType),
        nullable=False,
        index=True,
    )
    severity = Column(
        SQLEnum(AlertSeverity),
        nullable=False,
        default=AlertSeverity.INFO,
        index=True,
    )

    # Alert content
    title = Column(String(200), nullable=False)
    message = Column(Text, nullable=False)

    # Context data
    context = Column(
        JSONB,
        nullable=True,
        comment="Additional context data (metrics, patterns, etc.)",
    )

    # Related entities
    learning_cycle_id = Column(
        UUID(as_uuid=True),
        ForeignKey("learning_cycles.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
    )
    prompt_version_id = Column(
        UUID(as_uuid=True),
        ForeignKey("prompt_versions.id", ondelete="SET NULL"),
        nullable=True,
    )
    pattern_id = Column(
        UUID(as_uuid=True),
        ForeignKey("extracted_patterns.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Alert delivery
    status = Column(
        SQLEnum(AlertStatus),
        nullable=False,
        default=AlertStatus.PENDING,
        index=True,
    )
    channels_sent = Column(
        JSONB,
        nullable=True,
        comment="List of channels where alert was sent successfully",
    )
    send_attempts = Column(Integer, default=0)
    last_send_attempt = Column(DateTime(timezone=True), nullable=True)
    sent_at = Column(DateTime(timezone=True), nullable=True)

    # Delivery details
    email_sent = Column(Boolean, default=False)
    email_error = Column(Text, nullable=True)
    slack_sent = Column(Boolean, default=False)
    slack_error = Column(Text, nullable=True)

    # Alert management
    acknowledged_at = Column(DateTime(timezone=True), nullable=True)
    acknowledged_by = Column(String(100), nullable=True)
    resolved_at = Column(DateTime(timezone=True), nullable=True)
    resolution_notes = Column(Text, nullable=True)

    # Rate limiting tracking
    rate_limit_key = Column(
        String(100),
        nullable=True,
        index=True,
        comment="Key for rate limiting (type:identifier)",
    )

    # Timestamps
    created_at = Column(DateTime(timezone=True), server_default=func.now(), index=True)
    updated_at = Column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
    )

    # Relationships
    learning_cycle = relationship(
        "LearningCycle",
        back_populates="alerts",
        foreign_keys=[learning_cycle_id],
    )
    prompt_version = relationship(
        "PromptVersion",
        foreign_keys=[prompt_version_id],
    )
    pattern = relationship(
        "ExtractedPattern",
        foreign_keys=[pattern_id],
    )

    def __repr__(self) -> str:
        return (
            f"<LearningAlert(id={self.id}, type={self.alert_type}, "
            f"severity={self.severity}, status={self.status})>"
        )
