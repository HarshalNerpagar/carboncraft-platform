"""
CarbonCraft AI System - Message Schemas

Pydantic schemas for message data and WhatsApp webhook payloads.
"""

from datetime import datetime
from typing import Any, Dict, List, Optional, Union
from uuid import UUID

from pydantic import BaseModel, Field, field_validator, model_validator

from app.models.message import MessageType, SenderType


# ===========================================
# Message Schemas
# ===========================================


class MessageBase(BaseModel):
    """Base message schema with shared fields."""

    content: str = Field(..., min_length=1, max_length=4096)
    message_type: MessageType = Field(default=MessageType.TEXT)


class MessageCreate(MessageBase):
    """Schema for creating a new message."""

    conversation_id: UUID
    sender_type: SenderType
    whatsapp_message_id: Optional[str] = None


class MessageResponse(MessageBase):
    """Schema for message API responses."""

    id: UUID
    conversation_id: UUID
    sender_type: SenderType
    whatsapp_message_id: Optional[str] = None
    delivered_at: Optional[datetime] = None
    read_at: Optional[datetime] = None
    failed_at: Optional[datetime] = None
    failure_reason: Optional[str] = None
    delivery_status: Optional[str] = Field(
        None,
        description='Computed tick: "sent"|"delivered"|"read"|"failed"; None for customer/Instagram messages',
    )
    created_at: datetime

    model_config = {"from_attributes": True}


class MessageSummary(BaseModel):
    """Minimal message info for lists."""

    id: UUID
    sender_type: SenderType
    content: str = Field(max_length=100)
    created_at: datetime

    model_config = {"from_attributes": True}


# ===========================================
# WhatsApp Webhook Schemas
# ===========================================


class WhatsAppProfile(BaseModel):
    """WhatsApp user profile."""

    name: str


class WhatsAppContact(BaseModel):
    """WhatsApp contact information."""

    profile: Optional[WhatsAppProfile] = None  # Optional - Meta sometimes sends contacts without profile
    wa_id: Optional[str] = Field(None, description="WhatsApp ID (phone number); absent for a business-scoped id")
    user_id: Optional[str] = Field(None, description="Business-scoped user id, when Meta sends one")


class WhatsAppTextMessage(BaseModel):
    """WhatsApp text message content."""

    body: str


class WhatsAppImageMessage(BaseModel):
    """WhatsApp image message content."""

    id: str = Field(description="Media ID")
    mime_type: str
    sha256: str
    caption: Optional[str] = None


class WhatsAppAudioMessage(BaseModel):
    """WhatsApp audio message content."""

    id: str = Field(description="Media ID")
    mime_type: str


class WhatsAppDocumentMessage(BaseModel):
    """WhatsApp document message content."""

    id: str = Field(description="Media ID")
    mime_type: str
    filename: Optional[str] = None
    caption: Optional[str] = None


class WhatsAppVideoMessage(BaseModel):
    """WhatsApp video message content."""

    id: str = Field(description="Media ID")
    mime_type: str
    sha256: Optional[str] = None
    caption: Optional[str] = None


class WhatsAppContext(BaseModel):
    """Provider context: forwarding/product metadata or an actual reply."""

    from_: Optional[str] = Field(None, alias="from", description="Sender of replied-to message")
    id: Optional[str] = Field(None, description="Reply ID; absent on forwarded messages")
    forwarded: bool = False
    frequently_forwarded: bool = False

    model_config = {"populate_by_name": True}


class WhatsAppReaction(BaseModel):
    """WhatsApp reaction payload."""

    message_id: str = Field(description="ID of message being reacted to")
    emoji: str = Field(description="Reaction emoji, empty string means remove reaction")


class WhatsAppReferral(BaseModel):
    """
    Click-to-WhatsApp referral — the ad the customer tapped to open this chat.

    Meta attaches this to the FIRST message of a CTWA thread (and to Instagram
    click-to-Direct messages). It is the only source of the real Meta ad id;
    the `[ad:<slug>]` prefill only carries our own creative naming.

    Reference: https://developers.facebook.com/docs/whatsapp/cloud-api/guides/set-up-ads-that-click-to-whatsapp

    Deliberately permissive: `extra="allow"` keeps fields Meta adds later (they
    are persisted whole into ad_referrals.raw), and every field is coerced to a
    string rather than validated strictly. A validation error here would fail
    WhatsAppWebhookPayload.model_validate and drop the customer's message
    entirely — the marketing metadata must never be able to do that.
    """

    source_url: Optional[str] = Field(None, description="Ad/post permalink")
    source_id: Optional[str] = Field(None, description="The Meta ad id")
    source_type: Optional[str] = Field(None, description="'ad' or 'post'")
    headline: Optional[str] = None
    body: Optional[str] = None
    media_type: Optional[str] = Field(None, description="image, video, ...")
    ctwa_clid: Optional[str] = Field(None, description="Click id; absent on Status placements")
    image_url: Optional[str] = None
    video_url: Optional[str] = None
    thumbnail_url: Optional[str] = None
    welcome_message: Optional[Any] = Field(
        None, description="Prefilled welcome text; shape varies, kept untyped"
    )
    ref: Optional[str] = Field(None, description="Advertiser-set ref payload")

    model_config = {"extra": "allow"}

    @field_validator(
        "source_url",
        "source_id",
        "source_type",
        "headline",
        "body",
        "media_type",
        "ctwa_clid",
        "image_url",
        "video_url",
        "thumbnail_url",
        "ref",
        mode="before",
    )
    @classmethod
    def coerce_to_string(cls, v: Any) -> Optional[str]:
        """Accept whatever Meta sends (ids have arrived as ints) without failing."""
        if v is None or isinstance(v, str):
            return v
        return str(v)


class WhatsAppMessage(BaseModel):
    """Individual WhatsApp message from webhook."""

    # Meta may send only a business-scoped user id (BSUID) instead of a phone number. Accept it so the
    # envelope validates and the message is kept; nothing is created or sent for a sender with no phone.
    from_: Optional[str] = Field(None, alias="from", description="Sender phone number")
    from_user_id: Optional[str] = Field(None, description="Business-scoped sender id, when no phone is given")
    id: str = Field(description="Message ID")
    timestamp: str
    type: str = Field(description="Message type: text, image, audio, reaction, etc.")
    text: Optional[WhatsAppTextMessage] = None
    image: Optional[WhatsAppImageMessage] = None
    audio: Optional[WhatsAppAudioMessage] = None
    video: Optional[WhatsAppVideoMessage] = None
    document: Optional[WhatsAppDocumentMessage] = None
    # Preserve interactive payloads without making new/unknown Meta shapes fail
    # validation of the entire webhook. The service handles supported replies.
    interactive: Optional[Dict[str, Any]] = None
    button: Optional[Dict[str, Any]] = None
    context: Optional[WhatsAppContext] = Field(None, description="Forwarding, product enquiry or reply context")
    reaction: Optional[WhatsAppReaction] = Field(None, description="Reaction payload - present when type is 'reaction'")
    referral: Optional[WhatsAppReferral] = Field(
        None, description="Click-to-WhatsApp ad referral - present on the first message of an ad thread"
    )

    @field_validator("interactive", "button", mode="before")
    @classmethod
    def preserve_reply_object(cls, value: Any) -> Optional[Dict[str, Any]]:
        # Unknown payloads still become a visible review message; one malformed
        # optional reply must not reject every message in the webhook envelope.
        return value if isinstance(value, dict) else None

    @model_validator(mode="after")
    def sender_identity_required(self):
        if not (self.from_ or self.from_user_id):
            raise ValueError("message has no sender identity")
        return self

    model_config = {"populate_by_name": True}


class WhatsAppPaymentTransaction(BaseModel):
    """WhatsApp payment transaction details."""

    id: Optional[str] = Field(None, description="UPI Transaction ID")
    type: Optional[str] = Field(None, description="Payment type (upi)")
    status: Optional[str] = Field(None, description="Transaction status")
    created_timestamp: Optional[Union[str, int]] = None
    updated_timestamp: Optional[Union[str, int]] = None

    @field_validator("created_timestamp", "updated_timestamp", mode="before")
    @classmethod
    def convert_timestamp_to_string(cls, v):
        """Convert integer timestamps to strings for consistency."""
        if v is not None:
            return str(v)
        return v


class WhatsAppPaymentAmount(BaseModel):
    """WhatsApp payment amount."""

    value: int = Field(description="Amount in paise")
    offset: int = Field(default=100, description="Currency offset")


class WhatsAppPaymentInfo(BaseModel):
    """WhatsApp payment information in status update."""

    reference_id: str = Field(description="Payment reference ID")
    amount: Optional[WhatsAppPaymentAmount] = None
    currency: Optional[str] = "INR"
    transaction: Optional[WhatsAppPaymentTransaction] = None


class WhatsAppStatusError(BaseModel):
    """Error details attached to a failed WhatsApp status update.

    Reference: https://developers.facebook.com/docs/whatsapp/cloud-api/webhooks/payload-examples#message-failed
    """

    code: Optional[int] = Field(None, description="Meta error code (e.g. 131047)")
    title: Optional[str] = Field(None, description="Short error title from Meta")
    message: Optional[str] = Field(None, description="Longer error message from Meta")
    error_data: Optional[Dict[str, Any]] = Field(
        None, description="Extra error context (e.g. {'details': ...})"
    )


class WhatsAppStatusUpdate(BaseModel):
    """WhatsApp message status update."""

    id: str = Field(description="Message ID")
    status: str = Field(description="Status: sent, delivered, read, failed")
    timestamp: str
    recipient_id: str
    biz_opaque_callback_data: Optional[str] = Field(default=None, max_length=512)
    errors: Optional[List[WhatsAppStatusError]] = Field(
        None,
        description="Error details, present when status is 'failed'"
    )
    payment: Optional[WhatsAppPaymentInfo] = Field(
        None,
        description="Payment information for order_details messages"
    )


class WhatsAppMetadata(BaseModel):
    """WhatsApp Business Account metadata."""

    display_phone_number: str
    phone_number_id: str


class WhatsAppValue(BaseModel):
    """WhatsApp webhook value containing messages or statuses."""

    messaging_product: str = "whatsapp"
    metadata: WhatsAppMetadata
    contacts: Optional[List[WhatsAppContact]] = None
    messages: Optional[List[WhatsAppMessage]] = None
    statuses: Optional[List[WhatsAppStatusUpdate]] = None


class WhatsAppChange(BaseModel):
    """WhatsApp webhook change object."""

    value: WhatsAppValue
    field: str = "messages"


class WhatsAppEntry(BaseModel):
    """WhatsApp webhook entry."""

    id: str = Field(description="WhatsApp Business Account ID")
    changes: List[WhatsAppChange]


class WhatsAppWebhookPayload(BaseModel):
    """
    Complete WhatsApp Cloud API webhook payload.

    Reference: https://developers.facebook.com/docs/whatsapp/cloud-api/webhooks/components
    """

    object: str = "whatsapp_business_account"
    entry: List[WhatsAppEntry]

    def get_messages(self) -> List[WhatsAppMessage]:
        """Extract all messages from the webhook payload."""
        messages = []
        for entry in self.entry:
            for change in entry.changes:
                if change.value.messages:
                    messages.extend(change.value.messages)
        return messages

    def get_messages_with_phone_number_id(
        self,
    ) -> List[tuple["WhatsAppMessage", str]]:
        """
        Extract messages paired with the phone_number_id they arrived on.

        A single webhook POST can carry messages for more than one business
        number (multiple entries/changes), so each message must be routed by
        ITS OWN value.metadata.phone_number_id — not a single flattened value.
        """
        pairs: List[tuple["WhatsAppMessage", str]] = []
        for entry in self.entry:
            for change in entry.changes:
                if change.value.messages:
                    phone_number_id = change.value.metadata.phone_number_id
                    for message in change.value.messages:
                        pairs.append((message, phone_number_id))
        return pairs

    def get_statuses(self) -> List[WhatsAppStatusUpdate]:
        """Extract all status updates from the webhook payload."""
        statuses = []
        for entry in self.entry:
            for change in entry.changes:
                if change.value.statuses:
                    statuses.extend(change.value.statuses)
        return statuses

    def get_statuses_with_phone_number_id(self) -> List[tuple["WhatsAppStatusUpdate", str]]:
        """Keep payment receipts bound to their own sender in mixed batches."""
        return [(status, change.value.metadata.phone_number_id)
                for entry in self.entry for change in entry.changes
                for status in (change.value.statuses or [])]

    def get_contact_name(self, wa_id: str) -> Optional[str]:
        """Get contact name by WhatsApp ID."""
        for entry in self.entry:
            for change in entry.changes:
                if change.value.contacts:
                    for contact in change.value.contacts:
                        if contact.wa_id == wa_id:
                            # Handle case where profile is None (e.g., OTP messages)
                            if contact.profile:
                                return contact.profile.name
                            return None
        return None


# ===========================================
# Webhook Verification
# ===========================================


class WebhookVerification(BaseModel):
    """WhatsApp webhook verification query parameters."""

    hub_mode: str = Field(alias="hub.mode")
    hub_challenge: str = Field(alias="hub.challenge")
    hub_verify_token: str = Field(alias="hub.verify_token")

    model_config = {"populate_by_name": True}
