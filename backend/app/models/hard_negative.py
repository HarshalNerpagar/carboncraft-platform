"""
CarbonCraft AI System - Hard Negative Model

Stores hard negatives for contrastive learning (ULTRATHINK+ Step 7).
Hard negatives are plausible-but-failing responses that teach the AI
what NOT to do through contrastive examples.

Key Concepts:
- Plausibility: How realistic/reasonable the negative looks
- Contrastiveness: How different from the correct response
- Failure Types: timing_error, tone_mismatch, assumption_error, etc.
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Optional

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.training import ConversationAnalysis, ExtractedPattern


class FailureType:
    """Types of failures that hard negatives can represent."""
    TIMING_ERROR = "timing_error"  # Response at wrong point in conversation
    TONE_MISMATCH = "tone_mismatch"  # Wrong emotional register
    ASSUMPTION_ERROR = "assumption_error"  # Assumed something incorrectly
    MISSED_SIGNAL = "missed_signal"  # Missed important customer cue
    OVER_SELLING = "over_selling"  # Too pushy, aggressive
    UNDER_SELLING = "under_selling"  # Too passive, missed opportunity
    LANGUAGE_MISMATCH = "language_mismatch"  # Wrong language/formality
    CONTEXT_BLIND = "context_blind"  # Ignored previous conversation context


class HardNegative(Base):
    """
    Hard negatives for contrastive learning.

    Each hard negative represents a response that looks plausible
    but would fail for a specific reason. These are used to teach
    the AI what NOT to do through contrastive training.
    """
    __tablename__ = "hard_negatives"

    # Primary Key
    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
    )

    # Foreign Keys
    pattern_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("extracted_patterns.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
    )
    analysis_id: Mapped[Optional[uuid.UUID]] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("conversation_analyses.id", ondelete="SET NULL"),
        nullable=True,
    )

    # Hard Negative Content
    negative_response: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="The plausible-but-failing response text",
    )
    why_fails: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="Explanation of why this response would fail",
    )
    failure_type: Mapped[Optional[str]] = mapped_column(
        String(50),
        nullable=True,
        index=True,
        comment="Type of failure: timing_error, tone_mismatch, etc.",
    )
    trigger_context: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="What customer said that triggered this response opportunity",
    )
    correct_response: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="The correct/better response for comparison",
    )

    # Quality Scores
    plausibility_score: Mapped[float] = mapped_column(
        Float,
        default=0.7,
        nullable=False,
        comment="How plausible/realistic this negative looks (0.0-1.0)",
    )
    contrastiveness_score: Mapped[float] = mapped_column(
        Float,
        default=0.5,
        nullable=False,
        comment="How different from the correct response (0.0-1.0)",
    )

    # Status and Usage
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
        comment="Whether this hard negative is active for training",
    )
    used_in_training_count: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        comment="How many times used in training",
    )

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Relationships
    pattern: Mapped[Optional["ExtractedPattern"]] = relationship(
        "ExtractedPattern",
        foreign_keys=[pattern_id],
        lazy="selectin",
    )
    analysis: Mapped[Optional["ConversationAnalysis"]] = relationship(
        "ConversationAnalysis",
        foreign_keys=[analysis_id],
        lazy="selectin",
    )

    def to_contrastive_pair(self) -> dict:
        """
        Return as contrastive training pair.

        Returns:
            Dict with negative and positive examples for training
        """
        return {
            "trigger": self.trigger_context,
            "negative": self.negative_response,
            "positive": self.correct_response,
            "why_negative_fails": self.why_fails,
            "failure_type": self.failure_type,
            "plausibility": self.plausibility_score,
        }

    def __repr__(self) -> str:
        return (
            f"<HardNegative {self.failure_type} "
            f"plausibility={self.plausibility_score:.2f} "
            f"active={self.is_active}>"
        )
