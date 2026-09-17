"""
CarbonCraft AI System - Customer Model

Stores customer information, lead scoring, and contact details.
"""

import enum
from datetime import datetime
from typing import TYPE_CHECKING, Any, Dict, List, Optional
from uuid import uuid4

from sqlalchemy import CheckConstraint, Boolean, DateTime, Enum, Float, Integer, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base

if TYPE_CHECKING:
    from app.models.call import Call
    from app.models.conversation import Conversation
    from app.models.lead_score import LeadScoreHistory
    from app.models.order import Order


class LeadStatus(str, enum.Enum):
    """Lead status stages in the sales funnel."""

    NEW_LEAD = "new_lead"
    WARM_LEAD = "warm_lead"
    HOT_LEAD = "hot_lead"
    PAYMENT = "payment"
    CUSTOMER = "customer"
    CLOSED_WON = "closed_won"
    CLOSED_LOST = "closed_lost"


class CustomerSource(str, enum.Enum):
    """Source where the customer came from."""

    WHATSAPP = "whatsapp"
    INSTAGRAM = "instagram"
    WEBSITE = "website"
    DASHBOARD = "dashboard"


class Customer(Base):
    """
    Customer model for storing lead and customer information.

    Tracks contact details, lead scoring, and customer journey.
    """

    __tablename__ = "customers"
    __table_args__ = (
        CheckConstraint("phone IS NULL OR phone ~ '^\\+[1-9][0-9]{6,14}$'", name="ck_customers_phone_international"),
    )

    # Primary Key
    id: Mapped[UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid4,
    )

    # Contact Information.
    # phone is nullable so Instagram-origin customers (who have no phone, only an
    # IGSID) can exist. UNIQUE is kept — Postgres allows many NULLs, so WhatsApp
    # de-duplication by phone still holds.
    phone: Mapped[Optional[str]] = mapped_column(
        String(16),
        unique=True,
        index=True,
        nullable=True,
    )
    # Instagram-scoped user id (IGSID) — the identity key for Instagram customers.
    instagram_id: Mapped[Optional[str]] = mapped_column(
        String(50),
        unique=True,
        index=True,
        nullable=True,
        comment="Instagram-scoped ID (IGSID) for Instagram-origin customers",
    )
    instagram_username: Mapped[Optional[str]] = mapped_column(
        String(100),
        nullable=True,
        comment="Instagram @username (display only)",
    )
    # Cached profile picture URL (served from our own /uploads). Populated for
    # Instagram customers (WhatsApp Cloud API exposes no profile photo); when
    # null the dashboard falls back to a generated initials avatar.
    profile_picture_url: Mapped[Optional[str]] = mapped_column(
        String(500),
        nullable=True,
        comment="Cached customer profile picture URL (Instagram); null = use initials avatar",
    )
    name: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    email: Mapped[Optional[str]] = mapped_column(String(255), nullable=True)

    # Internal agent notes (free-text, dashboard-only; never shown to the customer)
    notes: Mapped[Optional[str]] = mapped_column(
        Text,
        nullable=True,
        comment="Internal agent notes about this customer (dashboard only)",
    )

    # Lead Management
    lead_status: Mapped[LeadStatus] = mapped_column(
        Enum(LeadStatus, values_callable=lambda x: [e.value for e in x]),
        default=LeadStatus.NEW_LEAD,
        nullable=False,
    )
    lead_score: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        index=True,
        comment="Lead score 0-100 based on engagement and intent signals",
    )

    # Score component breakdown (cached for quick access)
    engagement_score: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        comment="Engagement component: max 30 points",
    )
    intent_score: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        comment="Purchase intent component: max 40 points",
    )
    profile_score: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        comment="Customer profile component: max 20 points",
    )
    negative_score: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        comment="Total negative deductions",
    )

    # Scoring metadata
    last_score_update: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When lead score was last updated",
    )
    score_version: Mapped[int] = mapped_column(
        Integer,
        default=1,
        nullable=False,
        comment="Scoring algorithm version for tracking changes",
    )

    # Conversion tracking
    is_converted: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        index=True,
        comment="Whether customer has converted (placed order)",
    )
    converted_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When customer converted",
    )
    conversion_value: Mapped[Optional[float]] = mapped_column(
        Float,
        nullable=True,
        comment="Value of conversion (order amount)",
    )
    source: Mapped[CustomerSource] = mapped_column(
        Enum(CustomerSource, values_callable=lambda x: [e.value for e in x]),
        default=CustomerSource.WHATSAPP,
        nullable=False,
    )

    # Ad attribution — the FIRST ad touch across ALL of this customer's
    # conversations, written once and never overwritten (a returning customer
    # stays credited to the ad that originally acquired them). Mirrors the
    # conversation-level columns, minus first_ad_source: at the person level the
    # only question that matters is which creative brought them in.
    first_ad_slug: Mapped[Optional[str]] = mapped_column(
        String(64),
        nullable=True,
        comment="Creative slug from the [ad:<slug>] prefill (our own naming)",
    )
    first_ad_id: Mapped[Optional[str]] = mapped_column(
        String(64),
        nullable=True,
        comment="Meta ad id (referral.source_id); null when only a prefill was seen",
    )
    first_ad_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When this customer's first ad touch arrived",
    )

    # Location
    city: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)
    state: Mapped[Optional[str]] = mapped_column(String(100), nullable=True)

    # ===== SMART CONTEXT MANAGEMENT - CUSTOMER PROFILE FIELDS =====
    # Persistent preferences (learned over time from conversations)
    preferred_language: Mapped[Optional[str]] = mapped_column(
        String(20),
        default="hinglish",
        nullable=True,
        comment="Customer's preferred language: hindi, english, hinglish",
    )
    preferred_products: Mapped[Optional[List[str]]] = mapped_column(
        JSONB,
        default=list,
        nullable=True,
        comment="Products customer has shown interest in: matte_black, glossy, gold, rose_gold, nfc_card",
    )
    budget_range: Mapped[Optional[str]] = mapped_column(
        String(50),
        nullable=True,
        comment="Customer's budget range: 2999-3999, 4999-5999, premium, etc.",
    )
    communication_style: Mapped[Optional[str]] = mapped_column(
        String(50),
        default="friendly",
        nullable=True,
        comment="Preferred communication style: formal, casual, brief, friendly",
    )

    # Purchase history summary (aggregated from orders)
    total_orders: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        comment="Total number of completed orders",
    )
    total_spent: Mapped[float] = mapped_column(
        Float,
        default=0.0,
        nullable=False,
        comment="Total amount spent in INR",
    )
    last_order_date: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="Date of last order",
    )
    favorite_card_type: Mapped[Optional[str]] = mapped_column(
        String(50),
        nullable=True,
        comment="Most frequently ordered card type",
    )

    # Engagement metrics
    total_conversations: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False,
        comment="Total number of conversations with this customer",
    )
    avg_sentiment: Mapped[Optional[float]] = mapped_column(
        Float,
        nullable=True,
        comment="Average sentiment across conversations (0.0-1.0)",
    )
    common_objections: Mapped[Optional[List[str]]] = mapped_column(
        JSONB,
        default=list,
        nullable=True,
        comment="Most frequent objections raised by this customer",
    )
    conversion_likelihood: Mapped[Optional[float]] = mapped_column(
        Float,
        nullable=True,
        comment="Predicted conversion probability based on behavior (0.0-1.0)",
    )

    # Profile tracking
    profile_updated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When profile was last updated from conversation data",
    )

    # ===== ULTRATHINK+ CUSTOMER PROFILING =====
    # Language Matrix: Tracks language usage patterns across conversations
    # Format: {"hindi": 0.4, "english": 0.3, "hinglish": 0.3, "dominant": "hindi", "messages_analyzed": 50}
    language_matrix: Mapped[Optional[Dict[str, Any]]] = mapped_column(
        JSONB,
        default=dict,
        nullable=True,
        comment="Language usage patterns: hindi, english, hinglish percentages",
    )

    # Buying Temperature: Purchase momentum indicator (0.0 = cold, 1.0 = hot)
    # Calculated from: recency of engagement, frequency, intent signals
    buying_temperature: Mapped[Optional[float]] = mapped_column(
        Float,
        default=0.0,
        nullable=True,
        comment="Purchase momentum: 0.0 (cold) to 1.0 (hot)",
    )

    # Regional Classification for A/B testing
    # Values: "delhi_ncr", "mumbai", "bangalore", "chennai", "kolkata", "tier2", "tier3"
    regional_classification: Mapped[Optional[str]] = mapped_column(
        String(50),
        nullable=True,
        index=True,
        comment="Regional segment for A/B testing",
    )

    # When language matrix was last analyzed
    language_matrix_updated_at: Mapped[Optional[datetime]] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="When language matrix was last updated",
    )

    # Timestamps
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )

    # Relationships
    conversations: Mapped[List["Conversation"]] = relationship(
        "Conversation",
        back_populates="customer",
        lazy="selectin",
    )
    orders: Mapped[List["Order"]] = relationship(
        "Order",
        back_populates="customer",
        lazy="selectin",
    )
    score_history: Mapped[List["LeadScoreHistory"]] = relationship(
        "LeadScoreHistory",
        back_populates="customer",
        cascade="all, delete-orphan",
        lazy="selectin",
    )

    def __repr__(self) -> str:
        return f"<Customer(id={self.id}, phone={self.phone}, status={self.lead_status.value})>"
