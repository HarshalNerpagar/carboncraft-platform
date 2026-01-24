"""
CarbonCraft AI System - Analysis Retry Queue Model

Database model for managing failed analysis retries with exponential backoff.
Part of the unified training pipeline.
"""

import enum
import random
import uuid
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

from sqlalchemy import (
    Boolean,
    Column,
    DateTime,
    Enum as SQLEnum,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.core.database import Base


class RetryStatus(str, enum.Enum):
    """Status of a retry queue entry."""
    PENDING = "pending"          # Waiting for retry
    PROCESSING = "processing"    # Currently being retried
    EXHAUSTED = "exhausted"      # Max retries reached, giving up
    SUCCEEDED = "succeeded"      # Retry succeeded


class AnalysisRetryQueue(Base):
    """
    Queue for retrying failed conversation analyses.

    Uses exponential backoff with jitter to avoid thundering herd:
    delay = base_delay * (multiplier ^ retry_count) * random(0.5, 1.5)

    Lifecycle:
    1. Failed analysis -> enqueue with status=PENDING
    2. Worker picks up -> status=PROCESSING
    3. Success -> status=SUCCEEDED
    4. Failure + retries left -> status=PENDING, retry_count++
    5. Failure + max retries -> status=EXHAUSTED
    """
    __tablename__ = "analysis_retry_queue"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Link to conversation
    conversation_id = Column(
        UUID(as_uuid=True),
        ForeignKey("training_conversations.id", ondelete="CASCADE"),
        unique=True,
        nullable=False,
        index=True
    )

    # Retry configuration
    retry_count = Column(Integer, default=0, nullable=False)
    max_retries = Column(Integer, default=3, nullable=False)

    # Backoff parameters
    base_delay_seconds = Column(Integer, default=60, nullable=False)
    backoff_multiplier = Column(Numeric(5, 2), default=Decimal("2.0"), nullable=False)

    # Scheduling
    next_retry_at = Column(DateTime(timezone=True), nullable=False)

    # Error tracking
    last_error_type = Column(String(100), nullable=True)
    last_error_message = Column(Text, nullable=True)

    # Status
    status = Column(
        String(20),
        default=RetryStatus.PENDING.value,
        nullable=False,
        index=True
    )

    # Timestamps
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    last_attempted_at = Column(DateTime(timezone=True), nullable=True)
    succeeded_at = Column(DateTime(timezone=True), nullable=True)

    # Relationship
    conversation = relationship(
        "TrainingConversation",
        lazy="selectin"
    )

    def calculate_next_retry(self) -> datetime:
        """
        Calculate next retry time with exponential backoff and jitter.

        Formula: delay = base * (multiplier ^ retry_count) * jitter
        Where jitter is random(0.5, 1.5) to spread retries.

        Returns:
            datetime: Next retry timestamp
        """
        base = self.base_delay_seconds
        multiplier = float(self.backoff_multiplier)
        exponent = self.retry_count

        # Exponential backoff
        delay = base * (multiplier ** exponent)

        # Add jitter (0.5x to 1.5x) to prevent thundering herd
        jitter = random.uniform(0.5, 1.5)
        delay_with_jitter = delay * jitter

        # Cap at 1 hour max
        delay_with_jitter = min(delay_with_jitter, 3600)

        return datetime.utcnow() + timedelta(seconds=delay_with_jitter)

    def can_retry(self) -> bool:
        """Check if more retries are allowed."""
        return self.retry_count < self.max_retries

    def mark_attempt(self, error_type: str, error_message: str) -> None:
        """
        Mark a retry attempt that failed.

        Updates retry count, error info, and schedules next retry or marks exhausted.
        """
        self.retry_count += 1
        self.last_error_type = error_type
        self.last_error_message = error_message[:2000] if error_message else None
        self.last_attempted_at = datetime.utcnow()

        if self.can_retry():
            self.status = RetryStatus.PENDING.value
            self.next_retry_at = self.calculate_next_retry()
        else:
            self.status = RetryStatus.EXHAUSTED.value

    def mark_succeeded(self) -> None:
        """Mark retry as successful."""
        self.status = RetryStatus.SUCCEEDED.value
        self.succeeded_at = datetime.utcnow()
        self.last_attempted_at = datetime.utcnow()

    def mark_processing(self) -> None:
        """Mark as currently being processed."""
        self.status = RetryStatus.PROCESSING.value

    def __repr__(self) -> str:
        return (
            f"<AnalysisRetryQueue conv={self.conversation_id} "
            f"status={self.status} retries={self.retry_count}/{self.max_retries}>"
        )
