"""
CarbonCraft AI System - Reasoning Trace Model

Stores reasoning traces extracted from successful conversations (ULTRATHINK+ Step 8).
These traces capture the causal chains that explain WHY patterns work,
not just WHAT works.

Key Concepts:
- Reasoning Chain: Step-by-step causal explanation
- Psychological Principle: Underlying principle (reciprocity, scarcity, etc.)
- Transferability: How generalizable the reasoning is
"""

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any, Dict, List, Optional

from sqlalchemy import Boolean, DateTime, Float, ForeignKey, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship
from sqlalchemy.sql import func

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.training import ConversationAnalysis, ExtractedPattern


class PsychologicalPrinciple:
    """Psychological principles that drive customer behavior."""
    RECIPROCITY = "reciprocity"  # Give something, expect something back
    SCARCITY = "scarcity"  # Limited availability increases desire
    SOCIAL_PROOF = "social_proof"  # Others doing it validates the choice
    COMMITMENT = "commitment"  # Small yeses lead to big yeses
    TRUST = "trust"  # Reliability and safety
    AUTHORITY = "authority"  # Expert knowledge
    LIKING = "liking"  # People buy from those they like
    URGENCY = "urgency"  # Time pressure drives action
    LOSS_AVERSION = "loss_aversion"  # Fear of missing out


class Transferability:
    """How generalizable a reasoning trace is."""
    HIGH = "high"  # Works in most similar contexts
    MEDIUM = "medium"  # Works with some adaptation
    LOW = "low"  # Very context-specific


class ReasoningTrace(Base):
    """
    Reasoning traces extracted from successful patterns.

    Each trace captures the causal chain that explains WHY a pattern works:
    [trigger] -> [response] -> [mechanism] -> [outcome]

    These are used to:
    1. Generate better responses in novel situations
    2. Explain decisions to humans
    3. Create more robust training data
    """
    __tablename__ = "reasoning_traces"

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

    # Reasoning Chain Content
    reasoning_chain: Mapped[List[Dict[str, Any]]] = mapped_column(
        JSONB,
        nullable=False,
        comment="Step-by-step reasoning: [{step, element, content}, ...]",
    )
    causal_mechanism: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="Plain English explanation of why this works",
    )
    psychological_principle: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
        index=True,
        comment="Primary psychological principle: reciprocity, scarcity, etc.",
    )

    # Context and Applicability
    context_conditions: Mapped[List[str]] = mapped_column(
        JSONB,
        default=list,
        nullable=True,
        comment="Conditions when this pattern applies",
    )
    counter_indications: Mapped[List[str]] = mapped_column(
        JSONB,
        default=list,
        nullable=True,
        comment="Conditions when this pattern should NOT be used",
    )

    # Quality and Validation
    confidence_score: Mapped[float] = mapped_column(
        Float,
        default=0.7,
        nullable=False,
        comment="Confidence in this reasoning (0.0-1.0)",
    )
    validated: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="Human validated as correct reasoning",
    )
    transferability: Mapped[Optional[str]] = mapped_column(
        String(20),
        nullable=True,
        comment="How generalizable: high, medium, low",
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

    def get_chain_summary(self) -> str:
        """
        Get a human-readable summary of the reasoning chain.

        Returns:
            String summary of the causal chain
        """
        if not self.reasoning_chain:
            return self.causal_mechanism

        steps = []
        for step in self.reasoning_chain:
            element = step.get("element", "step")
            content = step.get("content", "")
            steps.append(f"[{element}] {content}")

        return " -> ".join(steps)

    def to_training_example(self) -> dict:
        """
        Convert to training example format.

        Returns:
            Dict formatted for training data generation
        """
        return {
            "reasoning_chain": self.reasoning_chain,
            "mechanism": self.causal_mechanism,
            "principle": self.psychological_principle,
            "when_to_apply": self.context_conditions,
            "when_not_to_apply": self.counter_indications,
            "confidence": self.confidence_score,
            "transferability": self.transferability,
        }

    def __repr__(self) -> str:
        return (
            f"<ReasoningTrace {self.psychological_principle or 'unknown'} "
            f"confidence={self.confidence_score:.2f} "
            f"validated={self.validated}>"
        )
