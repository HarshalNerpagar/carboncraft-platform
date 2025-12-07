"""
CarbonCraft Media Schemas

Pydantic schemas for media-related API responses.
"""

from datetime import datetime
from typing import Optional
from uuid import UUID

from pydantic import BaseModel, Field


class SignedMediaURL(BaseModel):
    """A signed URL for secure media access."""
    message_id: UUID
    url: str = Field(..., description="Signed URL with token")
    expires_at: datetime = Field(..., description="When the URL expires")


class ConversationMediaURLs(BaseModel):
    """Collection of signed media URLs for a conversation."""
    conversation_id: UUID
    urls: dict[str, str] = Field(
        default_factory=dict,
        description="Map of message_id to signed URL"
    )
    expires_in_seconds: int = Field(
        default=3600,
        description="How long the URLs are valid"
    )
    generated_at: datetime = Field(
        default_factory=lambda: datetime.now(),
        description="When the URLs were generated"
    )


class MediaAccessResponse(BaseModel):
    """Response when media access is requested."""
    success: bool
    message_id: Optional[UUID] = None
    content_type: Optional[str] = None
    filename: Optional[str] = None
    error: Optional[str] = None


class MediaUploadResponse(BaseModel):
    """Response after uploading media."""
    success: bool
    message_id: UUID
    media_url: str = Field(..., description="Local reference (not signed)")
    signed_url: Optional[str] = Field(None, description="Signed URL for immediate access")
