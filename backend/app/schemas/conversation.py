"""
CarbonCraft AI System - Conversation Schemas

Pydantic schemas for conversation data validation and serialization.
"""

from datetime import datetime
from typing import List, Optional
from uuid import UUID

from pydantic import BaseModel, Field

from app.models.conversation import ConversationChannel, ConversationStatus
from app.schemas.customer import CustomerSummary


class ConversationBase(BaseModel):
    """Base conversation schema with shared fields."""

    channel: ConversationChannel = Field(
        default=ConversationChannel.WHATSAPP,
        examples=[ConversationChannel.WHATSAPP],
    )


class ConversationCreate(ConversationBase):
    """Schema for creating a new conversation."""

    customer_id: UUID = Field(..., description="ID of the customer")


class ConversationUpdate(BaseModel):
    """Schema for updating conversation."""

    status: Optional[ConversationStatus] = None
    assigned_to: Optional[str] = Field(None, max_length=100)
    ai_handled: Optional[bool] = None
    tags: Optional[List[str]] = Field(None, description="Conversation tags for analysis")

    model_config = {"from_attributes": True}


class ConversationTagUpdate(BaseModel):
    """Schema for updating conversation tags."""

    tags: List[str] = Field(..., description="List of tags to set on conversation")

    model_config = {"from_attributes": True}


class ConversationResponse(ConversationBase):
    """Schema for conversation API responses."""

    id: UUID
    customer_id: UUID
    status: ConversationStatus
    assigned_to: Optional[str] = None
    ai_handled: bool
    tags: Optional[List[str]] = None
    started_at: datetime
    ended_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class ConversationWithCustomer(ConversationResponse):
    """Conversation response with nested customer info."""

    customer: CustomerSummary

    model_config = {"from_attributes": True}


class ConversationAdInfo(BaseModel):
    """Ad attribution block on a conversation (growth stack spec 2.2).

    Serialised as `null` on organic conversations (`first_ad_at IS NULL`). The three
    `*_name` fields are filled from `meta_ad_labels` and stay `None` until the ads
    engine pushes labels in via `POST /api/v1/ads/labels`.
    """

    slug: Optional[str] = Field(None, description="Creative slug parsed from the ad prefill")
    ad_id: Optional[str] = Field(None, description="Meta ad id (absent for prefill-only attribution)")
    at: Optional[datetime] = Field(None, description="First ad touch — set once, never overwritten")
    source: Optional[str] = Field(None, description="Attribution source: ctwa | prefill | website_ref")
    ad_name: Optional[str] = None
    adset_name: Optional[str] = None
    campaign_name: Optional[str] = None

    model_config = {"from_attributes": True}


class AdSlugCount(BaseModel):
    """One row of the `ad_slugs` breakdown on the conversation counts endpoint."""

    slug: str
    count: int


class ConversationSummary(BaseModel):
    """Minimal conversation info for lists."""

    id: UUID
    status: ConversationStatus
    channel: ConversationChannel
    ai_handled: bool
    started_at: datetime
    message_count: int = Field(default=0, description="Number of messages")
    last_message_at: Optional[datetime] = None

    model_config = {"from_attributes": True}


class ConversationListItem(BaseModel):
    """Conversation list item with customer preview."""

    id: UUID
    status: ConversationStatus
    channel: ConversationChannel
    ai_handled: bool
    tags: Optional[List[str]] = None
    started_at: datetime
    customer: CustomerSummary
    last_message: Optional[str] = Field(None, description="Preview of last message")
    unread_count: int = Field(default=0, description="Unread message count")
    # Tracking fields for agent monitoring
    last_customer_message_at: Optional[datetime] = None
    last_agent_reply_at: Optional[datetime] = None
    last_ai_reply_at: Optional[datetime] = None
    needs_attention: bool = Field(default=False, description="Needs human attention")
    ai_confidence_low: bool = Field(default=False, description="AI flagged low confidence")
    # Ad attribution (spec 2.2) — None for organic conversations
    ad: Optional[ConversationAdInfo] = None

    model_config = {"from_attributes": True}


# DEPRECATED: Tag options are now stored in the database (tags table)
# Use GET /admin/tags endpoint to fetch available tags
# This list is kept for backwards compatibility reference only
CONVERSATION_TAG_OPTIONS = [
    "converted",
    "lost",
    "hot_lead",
    "cold_lead",
    "follow_up",
    "objection_price",
    "objection_trust",
    "objection_nfc",
    "needs_escalation",
    "bulk_order",
    "custom_design",
    "returning_customer",
    "vip",
]
