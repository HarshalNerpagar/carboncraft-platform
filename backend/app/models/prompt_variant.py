"""
CarbonCraft AI System - Prompt Variant Model for A/B Testing

Extended model for testing multiple prompt variants simultaneously.
Uses Thompson Sampling (Beta distribution) for intelligent traffic allocation.

Key Features:
- Multi-armed bandit optimization
- Computed conversion rates
- Beta distribution parameters for exploration vs exploitation
- Confidence scoring for statistical significance
"""

import uuid
from datetime import datetime
from typing import Optional

from sqlalchemy import (
    Boolean,
    Column,
    Computed,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
)
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import relationship
from sqlalchemy.sql import func

from app.core.database import Base


class PromptVariant(Base):
    """
    A/B test variants for prompt optimization.

    Each PromptVersion can have multiple variants that are tested
    simultaneously using Thompson Sampling (multi-armed bandit).

    Thompson Sampling uses Beta distribution:
    - Alpha (α) = success_count + 1
    - Beta (β) = failure_count + 1
    - Sample from Beta(α, β) to select variant
    """
    __tablename__ = "prompt_variants"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Foreign key to parent PromptVersion
    prompt_version_id = Column(
        UUID(as_uuid=True),
        ForeignKey("prompt_versions.id", ondelete="CASCADE"),
        nullable=False,
        index=True
    )

    # Variant identification
    variant_name = Column(
        String(100),
        nullable=False
    )  # e.g., "control", "variant_a", "variant_b", "assertive_close", "empathetic_open"

    # Variant content (full prompt with this variant's modifications)
    variant_content = Column(Text, nullable=False)

    # Description of what this variant tests
    description = Column(Text, nullable=True)  # "Tests more assertive closing language"
    hypothesis = Column(Text, nullable=True)  # "We believe assertive language will increase conversions"

    # Performance tracking
    success_count = Column(Integer, default=0, nullable=False)  # Conversations that converted
    failure_count = Column(Integer, default=0, nullable=False)  # Conversations that did not convert
    total_uses = Column(Integer, default=0, nullable=False)  # Total times variant was selected

    # Computed conversion rate (PostgreSQL computed column)
    # Formula: success_count / NULLIF(success_count + failure_count, 0)
    conversion_rate = Column(
        Float,
        Computed(
            """
            CASE
                WHEN (success_count + failure_count) = 0 THEN NULL
                ELSE CAST(success_count AS FLOAT) / NULLIF(success_count + failure_count, 0)
            END
            """,
            persisted=True
        )
    )

    # Thompson Sampling (Beta distribution) parameters
    # These are used to sample which variant to show next
    alpha_param = Column(
        Float,
        default=1.0,
        nullable=False
    )  # Beta distribution alpha (successes + 1)
    beta_param = Column(
        Float,
        default=1.0,
        nullable=False
    )  # Beta distribution beta (failures + 1)

    # Statistical confidence
    confidence_score = Column(
        Float,
        nullable=True
    )  # Confidence that this variant is better than control (0.0 - 1.0)
    sample_size_needed = Column(
        Integer,
        nullable=True
    )  # Minimum samples needed for statistical significance

    # Status
    is_active = Column(
        Boolean,
        default=True,
        nullable=False,
        index=True
    )  # Whether this variant is included in A/B test

    is_winner = Column(
        Boolean,
        default=False,
        nullable=False
    )  # Whether this variant won the A/B test

    # Traffic allocation (manual override for Thompson Sampling)
    traffic_percentage = Column(
        Float,
        nullable=True
    )  # If set, overrides Thompson Sampling (0.0 - 1.0)

    # ULTRATHINK+ Regional A/B Testing
    regional_segment = Column(
        String(50),
        nullable=True,
        index=True
    )  # Target region: delhi_ncr, mumbai, bangalore, tier2, etc. (None = global)

    # Lifecycle timestamps
    created_at = Column(DateTime(timezone=True), server_default=func.now(), nullable=False)
    activated_at = Column(DateTime(timezone=True), nullable=True)  # When variant was activated
    retired_at = Column(DateTime(timezone=True), nullable=True)  # When variant was retired/stopped

    # Relationships
    prompt_version = relationship(
        "PromptVersion",
        back_populates="variants",
        foreign_keys=[prompt_version_id]
    )

    # Indexes for fast variant selection
    __table_args__ = (
        # Fast lookup of active variants for a prompt version
        Index(
            "ix_prompt_variants_version_active",
            "prompt_version_id",
            "is_active",
            postgresql_where=(Column("is_active") == True)
        ),
        # Fast lookup of winning variants
        Index(
            "ix_prompt_variants_winner",
            "is_winner",
            postgresql_where=(Column("is_winner") == True)
        ),
        # Unique constraint: variant name must be unique within a prompt version
        Index(
            "uq_prompt_variants_version_name",
            "prompt_version_id",
            "variant_name",
            unique=True
        ),
    )

    def update_beta_params(self) -> None:
        """
        Update Thompson Sampling Beta distribution parameters.

        Called after each conversation result to update exploration/exploitation.
        """
        self.alpha_param = self.success_count + 1.0
        self.beta_param = self.failure_count + 1.0

    def calculate_confidence(self, control_variant: Optional["PromptVariant"] = None) -> float:
        """
        Calculate confidence that this variant beats the control.

        Uses normal approximation for large samples:
        z = (p1 - p2) / sqrt(p1(1-p1)/n1 + p2(1-p2)/n2)

        Returns:
            float: Confidence score (0.0 - 1.0), or None if insufficient data
        """
        if not control_variant:
            return None

        # Need at least 30 samples for normal approximation
        if self.total_uses < 30 or control_variant.total_uses < 30:
            return None

        p1 = self.conversion_rate or 0.0
        p2 = control_variant.conversion_rate or 0.0

        n1 = self.success_count + self.failure_count
        n2 = control_variant.success_count + control_variant.failure_count

        if n1 == 0 or n2 == 0:
            return None

        # Standard error
        se = ((p1 * (1 - p1) / n1) + (p2 * (1 - p2) / n2)) ** 0.5

        if se == 0:
            return None

        # Z-score
        z = (p1 - p2) / se

        # Convert z-score to confidence (approximate using normal CDF)
        # For simplicity, using linear approximation
        # z > 1.96 => 95% confidence, z > 2.58 => 99% confidence
        confidence = min(max((z + 3) / 6, 0.0), 1.0)  # Map z from [-3, 3] to [0, 1]

        return confidence

    def __repr__(self) -> str:
        return (
            f"<PromptVariant {self.variant_name} "
            f"conv_rate={self.conversion_rate:.2%} "
            f"uses={self.total_uses} "
            f"active={self.is_active}>"
        )
