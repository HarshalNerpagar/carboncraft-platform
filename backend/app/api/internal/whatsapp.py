"""
Internal WhatsApp API for Claude Agent service.

This endpoint allows the Claude Agent service to send WhatsApp messages
through the backend, ensuring messages are saved to the database and
broadcast to the dashboard via WebSocket.

SECURITY: Includes sanitization to remove any internal analysis tags
that may have leaked through upstream layers (defense-in-depth).
"""

import re
import structlog
from datetime import datetime, timezone
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from typing import Optional
from uuid import UUID

from app.core.config import settings
from app.core.database import get_db
from app.integrations.whatsapp_client import WhatsAppClient
from app.models.conversation import Conversation
from app.models.message import Message, MessageType, SenderType
from app.services.whatsapp_service import WhatsAppService
from app.websocket.manager import connection_manager as ws_manager
from app.websocket.events import NewMessageEvent, ConversationListUpdateEvent

logger = structlog.get_logger(__name__)


# =============================================================================
# INTERNAL TAG SANITIZATION (Defense-in-Depth - Layer 3)
# =============================================================================
# This is the LAST line of defense before messages reach customers.
# If internal content leaks here, it means all upstream layers failed.

INTERNAL_TAG_PATTERNS = [
    # CRITICAL: Mismatched closing tags (PRIMARY BUG)
    r'<internal_analysis>.*?</analysis>',
    r'<internal_analysis>.*?</thinking>',
    r'<internal_analysis>.*?</internal>',
    r'<internal_analysis>.*?</thought>',
    # Matched pairs
    r'<internal_analysis>.*?</internal_analysis>',
    r'<thought>.*?</thought>',
    r'<observation>.*?</observation>',
    r'<reflection>.*?</reflection>',
    r'<plan>.*?</plan>',
    r'<thinking>.*?</thinking>',
    r'<reasoning>.*?</reasoning>',
    r'<analysis>.*?</analysis>',
    # Standalone/orphan tags
    r'</?(?:internal_analysis|thought|observation|reflection|plan|thinking|reasoning|analysis|internal)>',
]

# =============================================================================
# META-COMMENTARY DETECTION (Defense-in-Depth - Layer 3)
# =============================================================================
# Catches UNTAGGED internal reasoning that bypasses tag-based sanitization.
# Example: "I see the customer reacted. Per my guidelines, I should..."

META_COMMENTARY_INDICATORS = [
    'i see the customer',
    'per my guidelines',
    'this is a clear',
    'disengagement signal',
    'no further action',
    'my last message was',
    'i should:',
    'guidelines, i should',
    'the customer seems',
    'the customer appears',
    'since they said',
    'buying signal',
    'rejection signal',
]


def is_meta_commentary(message: str) -> bool:
    """
    Check if message is Claude's internal reasoning/meta-commentary.

    This is a simple indicator-based check that catches obvious cases.
    More sophisticated detection happens in the claude-agent layer.

    Args:
        message: The message to check

    Returns:
        True if message appears to be meta-commentary
    """
    if not message:
        return False

    lower_msg = message.lower()

    # Count how many indicators are present
    matches = sum(1 for indicator in META_COMMENTARY_INDICATORS if indicator in lower_msg)

    # If 2+ indicators found, it's likely meta-commentary
    return matches >= 2


def sanitize_for_whatsapp(message: str, phone: str = "unknown") -> str:
    """
    Remove internal analysis tags AND detect meta-commentary before sending to customer.

    This is the BACKEND SAFETY NET - the last line of defense.
    If this function catches anything, it means upstream layers failed.

    Handles two types of leakage:
    1. Tagged internal content (e.g., <internal_analysis>...</internal_analysis>)
    2. Untagged meta-commentary (e.g., "I see the customer reacted...")

    Args:
        message: The message to sanitize
        phone: Phone number for logging context (last 4 digits)

    Returns:
        Sanitized message safe for customer delivery, or empty string if blocked
    """
    if not message:
        return message

    original_length = len(message)
    result = message

    # Step 1: Remove tagged internal content
    for pattern in INTERNAL_TAG_PATTERNS:
        result = re.sub(pattern, '', result, flags=re.DOTALL | re.IGNORECASE)

    # Clean up whitespace
    result = re.sub(r'\n{3,}', '\n\n', result).strip()

    removed_chars = original_length - len(result)
    if removed_chars > 0:
        logger.error(
            "CRITICAL: Backend sanitization caught leaked internal tags",
            phone=phone,
            original_length=original_length,
            final_length=len(result),
            removed_chars=removed_chars,
            message="This indicates upstream layers (scratchpad processor, CLI manager) failed!",
        )

    # Step 2: Check for untagged meta-commentary
    if is_meta_commentary(result):
        logger.error(
            "CRITICAL: Backend caught meta-commentary leak - BLOCKING MESSAGE",
            phone=phone,
            preview=result[:100],
            message_length=len(result),
        )
        # Return empty string to block the message entirely
        return ""

    return result

router = APIRouter()


class SendWhatsAppRequest(BaseModel):
    """Request to send a WhatsApp message."""
    phone: str
    message: str
    conversation_id: UUID
    customer_id: UUID
    is_ai_generated: bool = True


class SendWhatsAppResponse(BaseModel):
    """Response after sending a WhatsApp message."""
    status: str
    whatsapp_message_id: Optional[str] = None
    message_id: Optional[str] = None


class TypingIndicatorRequest(BaseModel):
    """Request to show typing indicator."""
    whatsapp_message_id: str


class TypingIndicatorResponse(BaseModel):
    """Response after sending typing indicator."""
    status: str
    error: Optional[str] = None


async def verify_internal_api_key(x_api_key: str = Header(..., alias="X-API-Key")):
    """Verify the internal API key for inter-service communication."""
    if not settings.internal_api_key:
        logger.error("Internal API key not configured")
        raise HTTPException(status_code=500, detail="Internal API key not configured")

    if x_api_key != settings.internal_api_key:
        logger.warning("Invalid internal API key attempt")
        raise HTTPException(status_code=403, detail="Invalid API key")

    return True


@router.post("/send-whatsapp", response_model=SendWhatsAppResponse)
async def send_whatsapp_message(
    request: SendWhatsAppRequest,
    _: bool = Depends(verify_internal_api_key),
    db=Depends(get_db),
):
    """
    Send a WhatsApp message on behalf of Claude Agent service.

    This endpoint:
    1. Sends the message via WhatsApp Cloud API
    2. Saves the message to the database
    3. Broadcasts to WebSocket for dashboard real-time update
    """
    logger.info(
        "Internal send-whatsapp request",
        phone=request.phone[-4:],
        message_length=len(request.message),
        conversation_id=str(request.conversation_id)[:8],
    )

    # Check if a human agent has a lock — if so, suppress AI response
    try:
        from app.services.conversation_lock_service import conversation_lock_service

        lock_status = await conversation_lock_service.get_lock_status(db, request.conversation_id)
        if lock_status and not lock_status.get("is_expired", True):
            logger.info(
                "AI response suppressed - agent has conversation lock",
                conversation_id=str(request.conversation_id),
                locked_by=lock_status.get("locked_by_name"),
            )
            return SendWhatsAppResponse(
                status="suppressed_by_lock",
                whatsapp_message_id=None,
                message_id=None,
            )
    except Exception as e:
        logger.warning(f"Lock check failed, proceeding with AI send: {e}")
        # Don't block AI on lock service errors

    try:
        # Normalize phone number
        phone = ''.join(c for c in request.phone if c.isdigit())[-10:]
        whatsapp_phone = f"91{phone}"  # Add India country code

        # CRITICAL: Sanitize message before sending to customer (Layer 3 defense)
        # This catches any internal tags that leaked through upstream layers
        sanitized_message = sanitize_for_whatsapp(request.message, phone[-4:])

        # Validate we have content after sanitization
        if not sanitized_message.strip():
            logger.error(
                "Message was empty after sanitization",
                phone=phone[-4:],
                original_length=len(request.message),
            )
            raise HTTPException(
                status_code=400,
                detail="Message content was empty after sanitization",
            )

        # Send via WhatsApp API (using SANITIZED message)
        whatsapp_client = WhatsAppClient()
        result = await whatsapp_client.send_text_message(
            to=whatsapp_phone,
            message=sanitized_message,
        )

        whatsapp_msg_id = None
        if result and "messages" in result:
            whatsapp_msg_id = result["messages"][0].get("id")

        # Save message to database (using SANITIZED message)
        whatsapp_service = WhatsAppService()
        saved_message = await whatsapp_service.save_message(
            db=db,
            conversation_id=request.conversation_id,
            content=sanitized_message,
            sender_type=SenderType.AI,
            message_type=MessageType.TEXT,
            whatsapp_message_id=whatsapp_msg_id,
        )

        # Broadcast to WebSocket: full to subscribers, lightweight to all
        try:
            ws_event = NewMessageEvent.create(
                message_id=str(saved_message.id),
                conversation_id=str(request.conversation_id),
                customer_id=str(request.customer_id),
                content=sanitized_message,
                message_type="text",
                direction="outgoing",
                sender_name="AI Assistant",
                created_at=saved_message.created_at.isoformat() if saved_message.created_at else None,
                is_ai_generated=request.is_ai_generated,
            )

            # Look up assigned agent for this conversation
            conv_result = await db.execute(
                select(Conversation.assigned_to_id).where(Conversation.id == request.conversation_id)
            )
            assigned_agent_id = conv_result.scalar_one_or_none()

            ws_list_event = ConversationListUpdateEvent.create(
                conversation_id=str(request.conversation_id),
                last_message_preview=sanitized_message[:80] if sanitized_message else "",
                last_message_at=saved_message.created_at.isoformat() if saved_message.created_at else datetime.now(timezone.utc).isoformat(),
                direction="outgoing",
                sender_name="AI Assistant",
                is_ai_generated=request.is_ai_generated,
            )
            await ws_manager.broadcast_new_message(
                conversation_id=request.conversation_id,
                full_event=ws_event,
                list_event=ws_list_event,
                assigned_agent_id=assigned_agent_id,
            )
        except Exception as ws_error:
            logger.warning(
                "WebSocket broadcast failed",
                error=str(ws_error),
                conversation_id=str(request.conversation_id)[:8],
            )

        logger.info(
            "WhatsApp message sent successfully",
            phone=request.phone[-4:],
            whatsapp_message_id=whatsapp_msg_id[:8] if whatsapp_msg_id else None,
            message_id=str(saved_message.id)[:8] if saved_message else None,
        )

        return SendWhatsAppResponse(
            status="sent",
            whatsapp_message_id=whatsapp_msg_id,
            message_id=str(saved_message.id) if saved_message else None,
        )

    except Exception as e:
        logger.error(
            "Failed to send WhatsApp message",
            phone=request.phone[-4:],
            error=str(e),
            error_type=type(e).__name__,
        )
        raise HTTPException(
            status_code=500,
            detail=f"Failed to send message: {str(e)}",
        )


@router.post("/typing-indicator", response_model=TypingIndicatorResponse)
async def send_typing_indicator(
    request: TypingIndicatorRequest,
    _: bool = Depends(verify_internal_api_key),
):
    """
    Send typing indicator on behalf of Claude Agent service.

    This shows "typing..." animation to the customer while
    AI is generating a response. Also marks the message as read
    (blue checkmarks).

    The typing indicator lasts up to 25 seconds or until a
    response message is sent.
    """
    logger.info(
        "Internal typing indicator request",
        message_id=request.whatsapp_message_id[:20] if request.whatsapp_message_id else None,
    )

    try:
        whatsapp_client = WhatsAppClient()
        success = await whatsapp_client.send_typing_indicator(
            whatsapp_message_id=request.whatsapp_message_id,
        )

        return TypingIndicatorResponse(
            status="sent" if success else "failed",
        )

    except Exception as e:
        logger.warning(
            "Typing indicator failed",
            message_id=request.whatsapp_message_id[:20] if request.whatsapp_message_id else None,
            error=str(e),
        )
        return TypingIndicatorResponse(
            status="failed",
            error=str(e),
        )
