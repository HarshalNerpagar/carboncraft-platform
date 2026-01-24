"""
CarbonCraft AI System - Conversation Analysis Model

Stores Teacher AI (Claude Opus 4.5) analysis results for live production conversations.
Separate from TrainingConversation analysis - this tracks real-time conversation quality.
"""

from datetime import datetime
from typing import TYPE_CHECKING, Optional
from uuid import UUID, uuid4

from sqlalchemy import DateTime, Float, ForeignKey, Integer, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.conversation import Conversation


class ProductionConversationAnalysis(Base):
    """
    Stores Teacher AI analysis results for production conversations.

    Teacher AI (Claude Opus 4.5) analyzes completed conversations to:
    - Evaluate conversation quality and effectiveness
    - Identify successful patterns and missed opportunities
    - Calculate conversion likelihood and success scores
    - Extract insights for continuous improvement

    This differs from training.ConversationAnalysis which analyzes
    imported WhatsApp exports for the learning system.
    """

    __tablename__ = "production_conversation_analysis"

    # Primary Key
    id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    # Foreign Key - Links to production conversation
    conversation_id: Mapped[UUID] = mapped_column(
        PGUUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,  # One analysis per conversation
        index=True,
    )

    # Analysis Metadata
    analysis_date: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        index=True,  # Frequently filtered by date
        comment="When the analysis was performed",
    )

    # Success Metrics (0.0 - 1.0 scale)
    success_score: Mapped[Optional[float]] = mapped_column(
        Float,
        nullable=True,
        index=True,  # For ranking/filtering conversations
        comment="Overall conversation success score (0.0 - 1.0)",
    )

    conversion_likelihood: Mapped[Optional[float]] = mapped_column(
        Float,
        nullable=True,
        comment="Predicted likelihood of conversion (0.0 - 1.0)",
    )

    # Pattern Analysis (JSONB for flexibility)
    identified_patterns: Mapped[Optional[dict]] = mapped_column(
        JSONB,
        nullable=True,
        comment="Patterns detected in conversation (winning, losing, objection_handling, etc.)",
    )

    # Key Insights (Human-readable summary)
    key_insights: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="Teacher AI's key insights and observations about the conversation",
    )

    # Detailed Analysis Sections (JSONB for structured data)
    customer_behavior: Mapped[Optional[dict]] = mapped_column(
        JSONB,
        nullable=True,
        comment="Customer psychology, urgency, trust level, communication style",
    )

    ai_performance: Mapped[Optional[dict]] = mapped_column(
        JSONB,
        nullable=True,
        comment="AI response quality, tone appropriateness, timing effectiveness",
    )

    objections: Mapped[Optional[list]] = mapped_column(
        JSONB,
        nullable=True,
        comment="List of objections raised and how they were handled",
    )

    missed_opportunities: Mapped[Optional[list]] = mapped_column(
        JSONB,
        nullable=True,
        comment="Opportunities the AI missed to improve conversion",
    )

    recommendations: Mapped[Optional[list]] = mapped_column(
        JSONB,
        nullable=True,
        comment="Specific recommendations for improving similar conversations",
    )

    # Quality Scores (0.0 - 1.0 scale)
    response_quality_score: Mapped[Optional[float]] = mapped_column(
        Float,
        nullable=True,
        comment="Quality of AI responses (clarity, relevance, tone)",
    )

    engagement_score: Mapped[Optional[float]] = mapped_column(
        Float,
        nullable=True,
        comment="How well the AI maintained customer engagement",
    )

    trust_building_score: Mapped[Optional[float]] = mapped_column(
        Float,
        nullable=True,
        comment="Effectiveness of trust-building techniques",
    )

    objection_handling_score: Mapped[Optional[float]] = mapped_column(
        Float,
        nullable=True,
        comment="How well objections were identified and addressed",
    )

    # Token Tracking
    analysis_tokens_used: Mapped[Optional[int]] = mapped_column(
        Integer,
        nullable=True,
        default=0,
        comment="Tokens consumed by Teacher AI for this analysis",
    )

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )

    updated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        onupdate=func.now(),
        comment="Last updated timestamp (if analysis is re-run)",
    )

    # Relationships
    conversation: Mapped["Conversation"] = relationship(
        "Conversation",
        back_populates="analysis",
        lazy="selectin",
    )

    def __repr__(self) -> str:
        return f"<ProductionConversationAnalysis(id={self.id}, conversation_id={self.conversation_id}, success_score={self.success_score})>"
