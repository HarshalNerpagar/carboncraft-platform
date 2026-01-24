"""
CarbonCraft AI System - Rubric Score Model

Stores LLM-as-a-Judge scoring results for conversation quality evaluation.
"""

from datetime import datetime
from typing import TYPE_CHECKING, Optional
from uuid import UUID, uuid4

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.ext.hybrid import hybrid_property
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.conversation import Conversation


class RubricScore(Base):
    """
    Rubric-based scoring of conversation quality using LLM-as-a-Judge.

    Evaluates conversations across 4 dimensions:
    - Helpfulness: How helpful and responsive was the agent?
    - Product Knowledge: Did the agent demonstrate expertise?
    - Objection Handling: How well were customer concerns addressed?
    - Closing Effectiveness: How well did the agent guide toward conversion?

    Overall score is computed as the average of these 4 dimensions.
    """

    __tablename__ = "rubric_scores"

    # Primary Key
    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    # Foreign Key
    conversation_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="Conversation being scored",
    )

    # Scoring Dimensions (1-10 scale)
    helpfulness_score: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="How helpful and responsive was the agent? (1-10)",
    )
    product_knowledge_score: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="Did the agent demonstrate product expertise? (1-10)",
    )
    objection_handling_score: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="How well were customer objections addressed? (1-10)",
    )
    closing_effectiveness_score: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="How effectively did the agent guide toward conversion? (1-10)",
    )

    # LLM Judge Details
    rationale: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="LLM's detailed explanation of the scores",
    )
    judge_model: Mapped[str] = mapped_column(
        String(100),
        nullable=False,
        comment="Model used for judging (e.g., 'claude-opus-4-5')",
    )

    # Timestamps
    scored_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,  # For time-series queries and trends
        comment="When this score was generated",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    # Relationships
    conversation: Mapped["Conversation"] = relationship(
        "Conversation",
        back_populates="rubric_scores",
        lazy="selectin",
    )

    @hybrid_property
    def overall_score(self) -> float:
        """
        Computed overall score as average of 4 dimensions.

        Returns:
            float: Average score (1.0 - 10.0)
        """
        return (
            self.helpfulness_score
            + self.product_knowledge_score
            + self.objection_handling_score
            + self.closing_effectiveness_score
        ) / 4.0

    def __repr__(self) -> str:
        return (
            f"<RubricScore(id={self.id}, "
            f"conversation_id={self.conversation_id}, "
            f"overall={self.overall_score:.1f})>"
        )
