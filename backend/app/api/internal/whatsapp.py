"""
Internal WhatsApp API for Claude Agent service.

This endpoint allows the Claude Agent service to send WhatsApp messages
through the backend, ensuring messages are saved to the database and
broadcast to the dashboard via WebSocket.
"""

import structlog
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from typing import Optional
from uuid import UUID

from app.core.config import settings
from app.core.database import get_db
from app.integrations.whatsapp_client import WhatsAppClient
from app.models.message import Message, MessageType, SenderType
from app.services.whatsapp_service import WhatsAppService
from app.websocket.manager import connection_manager as ws_manager

logger = structlog.get_logger(__name__)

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

    try:
        # Normalize phone number
        phone = ''.join(c for c in request.phone if c.isdigit())[-10:]
        whatsapp_phone = f"91{phone}"  # Add India country code

        # Send via WhatsApp API
        whatsapp_client = WhatsAppClient()
        result = await whatsapp_client.send_text_message(
            to=whatsapp_phone,
            message=request.message,
        )

        whatsapp_msg_id = None
        if result and "messages" in result:
            whatsapp_msg_id = result["messages"][0].get("id")

        # Save message to database
        whatsapp_service = WhatsAppService()
        saved_message = await whatsapp_service.save_message(
            db=db,
            conversation_id=request.conversation_id,
            content=request.message,
            sender_type=SenderType.AI,
            message_type=MessageType.TEXT,
            whatsapp_message_id=whatsapp_msg_id,
        )

        # Broadcast to WebSocket for dashboard real-time update
        try:
            await ws_manager.broadcast_message(
                conversation_id=str(request.conversation_id),
                message_data={
                    "type": "new_message",
                    "message": {
                        "id": str(saved_message.id),
                        "conversation_id": str(request.conversation_id),
                        "content": request.message,
                        "sender_type": "ai",
                        "message_type": "text",
                        "created_at": saved_message.created_at.isoformat() if saved_message.created_at else None,
                        "is_ai_generated": request.is_ai_generated,
                    },
                },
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
