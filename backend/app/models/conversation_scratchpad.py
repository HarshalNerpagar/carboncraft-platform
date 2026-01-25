"""
Conversation Scratchpad Model

Stores hidden reasoning from Claude CLI extended thinking.
Enables learning from successful reasoning patterns and
captures psychological signals and complexity analysis.
"""

from datetime import datetime
from enum import Enum
from typing import List, Optional
from uuid import UUID

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.core.database import Base


class MarkerType(str, Enum):
    """Types of internal reasoning markers."""
    INTERNAL_ANALYSIS = "internal_analysis"
    THOUGHT = "thought"
    OBSERVATION = "observation"
    REFLECTION = "reflection"
    PLAN = "plan"


class ComplexityLevel(str, Enum):
    """Query complexity levels."""
    SIMPLE = "simple"
    MODERATE = "moderate"
    COMPLEX = "complex"
    CRITICAL = "critical"


class ConversationScratchpad(Base):
    """
    Stores hidden reasoning from Claude CLI extended thinking.

    This table captures:
    - Raw scratchpad content from <internal_analysis> blocks
    - Complexity analysis and token budget decisions
    - Psychological signals and emotional state detection
    - Cognitive roles used and principles recommended
    - Outcome tracking for learning effectiveness
    """

    __tablename__ = "conversation_scratchpads"

    # Primary key
    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        server_default=func.gen_random_uuid()
    )

    # Foreign keys
    conversation_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )
    message_id: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("messages.id", ondelete="SET NULL"),
        nullable=True,
        index=True
    )

    # Scratchpad content
    scratchpad_content: Mapped[str] = mapped_column(Text, nullable=False)
    marker_type: Mapped[str] = mapped_column(
        String(50),
        default=MarkerType.INTERNAL_ANALYSIS.value,
        nullable=False
    )

    # Complexity analysis
    token_budget: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    complexity_level: Mapped[Optional[str]] = mapped_column(String(20), nullable=True, index=True)
    complexity_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Psychological signals extracted
    psychological_signals: Mapped[Optional[dict]] = mapped_column(
        JSONB,
        default=dict,
        nullable=True
    )
    detected_intent: Mapped[Optional[str]] = mapped_column(String(50), nullable=True, index=True)
    detected_emotion: Mapped[Optional[str]] = mapped_column(String(50), nullable=True, index=True)
    detected_stage: Mapped[Optional[str]] = mapped_column(String(50), nullable=True)

    # Reasoning analysis
    cognitive_roles_used: Mapped[Optional[list]] = mapped_column(
        JSONB,
        default=list,
        nullable=True
    )
    principles_recommended: Mapped[Optional[list]] = mapped_column(
        JSONB,
        default=list,
        nullable=True
    )
    approach_recommendation: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    tone_recommendation: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    # Outcome tracking
    response_sent: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    customer_response: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    was_effective: Mapped[Optional[bool]] = mapped_column(Boolean, nullable=True)
    effectiveness_score: Mapped[Optional[float]] = mapped_column(Float, nullable=True)

    # Ethical guardrails
    guardrail_violations: Mapped[Optional[list]] = mapped_column(
        JSONB,
        default=list,
        nullable=True
    )
    guardrail_passed: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)

    # Processing metadata
    processing_time_ms: Mapped[Optional[int]] = mapped_column(Integer, nullable=True)
    react_trace: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True
    )

    # Relationships
    conversation = relationship("Conversation", back_populates="scratchpads")
    message = relationship("Message", back_populates="scratchpad")

    def __repr__(self) -> str:
        return (
            f"<ConversationScratchpad("
            f"id={self.id}, "
            f"complexity={self.complexity_level}, "
            f"intent={self.detected_intent}, "
            f"effective={self.was_effective}"
            f")>"
        )

    def to_dict(self) -> dict:
        """Convert to dictionary for API responses."""
        return {
            "id": str(self.id),
            "conversation_id": str(self.conversation_id),
            "message_id": str(self.message_id) if self.message_id else None,
            "scratchpad_content": self.scratchpad_content[:500] if self.scratchpad_content else None,
            "marker_type": self.marker_type,
            "token_budget": self.token_budget,
            "complexity_level": self.complexity_level,
            "complexity_score": self.complexity_score,
            "psychological_signals": self.psychological_signals,
            "detected_intent": self.detected_intent,
            "detected_emotion": self.detected_emotion,
            "detected_stage": self.detected_stage,
            "cognitive_roles_used": self.cognitive_roles_used,
            "principles_recommended": self.principles_recommended,
            "approach_recommendation": self.approach_recommendation,
            "tone_recommendation": self.tone_recommendation,
            "was_effective": self.was_effective,
            "effectiveness_score": self.effectiveness_score,
            "guardrail_passed": self.guardrail_passed,
            "processing_time_ms": self.processing_time_ms,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }

    def to_learning_dict(self) -> dict:
        """
        Convert to dictionary optimized for learning system.

        Includes full scratchpad content and all psychological signals
        for pattern extraction.
        """
        return {
            "scratchpad": self.scratchpad_content,
            "complexity": {
                "level": self.complexity_level,
                "score": self.complexity_score,
                "token_budget": self.token_budget,
            },
            "psychology": {
                "signals": self.psychological_signals,
                "intent": self.detected_intent,
                "emotion": self.detected_emotion,
                "stage": self.detected_stage,
            },
            "reasoning": {
                "roles": self.cognitive_roles_used,
                "principles": self.principles_recommended,
                "approach": self.approach_recommendation,
                "tone": self.tone_recommendation,
            },
            "outcome": {
                "response": self.response_sent,
                "customer_reply": self.customer_response,
                "was_effective": self.was_effective,
                "effectiveness_score": self.effectiveness_score,
            },
            "guardrails": {
                "passed": self.guardrail_passed,
                "violations": self.guardrail_violations,
            },
            "metadata": {
                "processing_time_ms": self.processing_time_ms,
                "react_trace": self.react_trace,
                "created_at": self.created_at.isoformat() if self.created_at else None,
            }
        }
