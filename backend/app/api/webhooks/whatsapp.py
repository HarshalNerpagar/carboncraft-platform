"""
CarbonCraft AI System - WhatsApp Webhook Handler

Handles incoming WhatsApp messages via Meta Cloud API webhooks.
Uses Smart Context Management System for token-efficient AI responses.
"""

import asyncio
import json
import os
import traceback
from datetime import datetime, timezone
from pathlib import Path
from uuid import uuid4

import structlog
from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request, status
from fastapi.responses import PlainTextResponse

from app.core.config import settings
from app.core.database import async_session_maker
from app.integrations.whatsapp_client import WhatsAppClient, WhatsAppAPIError
from app.models import SenderType, MessageType
from app.models.conversation import ConversationStatus
from app.schemas.message import WhatsAppWebhookPayload
from app.services.whatsapp_service import WhatsAppService
from app.services.ai_service import ai_service
from app.services.summary_service import summary_service
from app.services.customer_profile_service import customer_profile_service
from app.services.lead_scoring_service import LeadScoringService

# Directory for storing uploaded/downloaded files
# Path: backend/uploads/ (same as conversations.py uses)
UPLOADS_DIR = Path(__file__).parent.parent.parent.parent / "uploads"
UPLOADS_DIR.mkdir(exist_ok=True)

logger = structlog.get_logger(__name__)

# Feature flag for Smart Context (set to True to enable)
USE_SMART_CONTEXT = True

router = APIRouter(prefix="/whatsapp", tags=["WhatsApp Webhook"])


@router.get("", response_class=PlainTextResponse)
async def verify_webhook(
    hub_mode: str = Query(alias="hub.mode"),
    hub_challenge: str = Query(alias="hub.challenge"),
    hub_verify_token: str = Query(alias="hub.verify_token"),
) -> str:
    """
    WhatsApp webhook verification endpoint.
    """
    logger.info(
        "=== WEBHOOK VERIFICATION REQUEST ===",
        hub_mode=hub_mode,
        hub_verify_token=hub_verify_token[:10] + "..." if hub_verify_token else None,
    )

    if hub_mode != "subscribe":
        logger.warning("Invalid hub.mode", hub_mode=hub_mode)
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid hub.mode",
        )

    if hub_verify_token != settings.whatsapp_verify_token:
        logger.warning("Invalid verify token",
                      expected=settings.whatsapp_verify_token[:10] + "...",
                      received=hub_verify_token[:10] + "...")
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid verify token",
        )

    logger.info("=== WEBHOOK VERIFIED SUCCESSFULLY ===")
    return hub_challenge


@router.post("", status_code=status.HTTP_200_OK)
async def receive_webhook(
    request: Request,
    background_tasks: BackgroundTasks,
) -> dict:
    """
    Receive incoming WhatsApp messages.
    """
    logger.info("=== WEBHOOK POST RECEIVED ===")

    # Get raw body for logging
    try:
        body = await request.json()
        logger.info("Webhook body parsed", body=json.dumps(body, indent=2)[:500])
    except Exception as e:
        logger.error("Failed to parse webhook body", error=str(e))
        return {"status": "error", "message": "Invalid JSON"}

    # Validate and parse payload
    try:
        payload = WhatsAppWebhookPayload.model_validate(body)
        logger.info("Payload validated successfully")
    except Exception as e:
        logger.error("Failed to validate webhook payload", error=str(e), traceback=traceback.format_exc())
        return {"status": "error", "message": "Invalid payload format"}

    # Extract messages and process in background
    messages = payload.get_messages()
    statuses = payload.get_statuses()

    logger.info(
        "Extracted from payload",
        message_count=len(messages) if messages else 0,
        status_count=len(statuses) if statuses else 0,
    )

    if messages:
        logger.info("=== PROCESSING MESSAGES IN BACKGROUND ===")
        # Process synchronously for debugging (change to background_tasks.add_task for production)
        await process_incoming_messages(payload=payload, messages=messages)

    if statuses:
        logger.info("=== PROCESSING STATUS UPDATES ===")
        for s in statuses:
            logger.info("Status update", message_id=s.id, status=s.status)

    return {"status": "ok"}


async def process_incoming_messages(
    payload: WhatsAppWebhookPayload,
    messages: list,
) -> None:
    """
    Process incoming messages and save to database.
    """
    logger.info("=== STARTING MESSAGE PROCESSING ===", message_count=len(messages))

    service = WhatsAppService()
    whatsapp = WhatsAppClient()

    for i, message in enumerate(messages):
        logger.info(f"=== PROCESSING MESSAGE {i+1}/{len(messages)} ===")

        try:
            # Get sender's phone number and name
            phone = message.from_
            contact_name = payload.get_contact_name(phone)

            logger.info(
                "Message details",
                phone=phone,
                contact_name=contact_name,
                message_type=message.type,
                message_id=message.id,
            )

            # Parse message content
            parsed = service.parse_incoming_message(message)
            content = parsed["content"]

            logger.info(
                "Parsed content",
                content=content,
                message_type=str(parsed["message_type"]),
            )

            # Fetch and download media if applicable
            media_url = None
            media_id = parsed.get("media_id")
            if media_id:
                logger.info("=== FETCHING MEDIA ===", media_id=media_id)
                try:
                    # First get the temporary download URL
                    temp_media_url = await whatsapp.get_media_url(media_id)
                    logger.info("Media URL fetched", media_url=temp_media_url[:50] if temp_media_url else None)

                    if temp_media_url:
                        # Download the media immediately (URLs expire!)
                        media_bytes = await whatsapp.download_media(temp_media_url)

                        if media_bytes:
                            # Determine file extension based on message type
                            ext_map = {
                                MessageType.IMAGE: ".jpg",
                                MessageType.AUDIO: ".ogg",
                                MessageType.VIDEO: ".mp4",
                                MessageType.DOCUMENT: ".bin",
                            }
                            file_ext = ext_map.get(parsed["message_type"], ".bin")

                            # Save locally with unique filename
                            unique_filename = f"{uuid4().hex}{file_ext}"
                            local_file_path = UPLOADS_DIR / unique_filename

                            with open(local_file_path, "wb") as f:
                                f.write(media_bytes)

                            # Store local reference instead of temporary WhatsApp URL
                            media_url = f"local:{unique_filename}"
                            logger.info("Media saved locally",
                                       filename=unique_filename,
                                       size=len(media_bytes),
                                       path=str(local_file_path))
                        else:
                            logger.error("Failed to download media bytes")
                except Exception as e:
                    logger.error("Failed to fetch/download media", error=str(e))

            # === SAVE TO DATABASE ===
            # Capture values needed outside the session
            ai_enabled = True  # Default
            customer_id = None
            conversation_id = None

            async with async_session_maker() as db:
                # Get or create customer
                logger.info("=== SAVING TO DATABASE ===")
                customer = await service.get_or_create_customer(
                    db=db,
                    phone=phone,
                    name=contact_name,
                )
                customer_id = customer.id
                logger.info("Customer ready", customer_id=str(customer.id))

                # Get or create conversation
                conversation = await service.get_or_create_conversation(
                    db=db,
                    customer_id=customer.id,
                )
                conversation_id = conversation.id
                # Capture ai_handled value while session is active
                ai_enabled = conversation.ai_handled
                logger.info("Conversation ready",
                           conversation_id=str(conversation.id),
                           ai_enabled=ai_enabled)

                # === UPDATE CONVERSATION TRACKING FIELDS ===
                now = datetime.now(timezone.utc)
                conversation.last_customer_message_at = now

                # Set appropriate status based on AI enabled state
                if ai_enabled:
                    # AI is handling - set to AI_HANDLING
                    if conversation.status not in [ConversationStatus.ACTIVE, ConversationStatus.ESCALATED]:
                        conversation.status = ConversationStatus.AI_HANDLING
                    logger.info("Conversation status: AI_HANDLING", status=conversation.status.value)
                else:
                    # AI is OFF - needs agent attention
                    if conversation.status not in [ConversationStatus.ACTIVE, ConversationStatus.ESCALATED]:
                        conversation.status = ConversationStatus.WAITING
                    conversation.needs_attention = True
                    logger.info("Conversation status: WAITING (AI off)", status=conversation.status.value)

                # Save incoming message
                incoming_msg = await service.save_message(
                    db=db,
                    conversation_id=conversation.id,
                    content=content,
                    sender_type=SenderType.CUSTOMER,
                    message_type=parsed["message_type"],
                    whatsapp_message_id=message.id,
                    media_url=media_url,
                )
                logger.info("Incoming message saved", message_id=str(incoming_msg.id))

                # === LEAD SCORING ===
                # Process message for lead score updates
                try:
                    scoring_service = LeadScoringService(db)
                    score_events = await scoring_service.process_message(
                        customer=customer,
                        message=incoming_msg,
                        conversation=conversation,
                    )
                    if score_events:
                        logger.info(
                            "Lead score updated",
                            customer_id=str(customer.id),
                            events=len(score_events),
                            new_score=customer.lead_score,
                            status=customer.lead_status.value if hasattr(customer.lead_status, 'value') else customer.lead_status,
                        )
                except Exception as e:
                    # Don't fail message handling if scoring fails
                    logger.error("Lead scoring failed", error=str(e))

            # Mark message as read
            logger.info("Marking message as read...")
            try:
                await whatsapp.mark_as_read(message.id)
                logger.info("Message marked as read")
            except Exception as e:
                logger.warning("Failed to mark as read", error=str(e))

            # === AI RESPONSE WITH SMART CONTEXT ===
            # Only generate AI response if ai_handled is enabled for this conversation
            logger.info("Checking AI enabled status", ai_enabled=ai_enabled, use_smart_context=USE_SMART_CONTEXT)
            if not ai_enabled:
                logger.info("AI handling disabled for this conversation, skipping auto-reply")
                ai_response = None
            elif content and not content.startswith("["):
                if USE_SMART_CONTEXT:
                    logger.info("=== GENERATING AI RESPONSE WITH SMART CONTEXT ===")
                    try:
                        # Use Smart Context Management System (56% token reduction)
                        async with async_session_maker() as ai_db:
                            ai_response = await ai_service.generate_response_with_smart_context(
                                db=ai_db,
                                user_message=content,
                                customer_id=customer_id,
                                conversation_id=conversation_id,
                                customer_name=contact_name,
                            )
                        logger.info("AI response generated with smart context", response=ai_response[:100] if ai_response else None)

                        # Trigger background summary update if needed
                        asyncio.create_task(
                            _update_summary_background(conversation_id, customer_id)
                        )
                    except Exception as e:
                        logger.error("Smart context AI generation failed, trying legacy", error=str(e), traceback=traceback.format_exc())
                        # Fallback to legacy method
                        try:
                            async with async_session_maker() as ai_db:
                                ai_response = await ai_service.generate_response_with_memory(
                                    db=ai_db,
                                    user_message=content,
                                    customer_id=customer_id,
                                    conversation_id=conversation_id,
                                    customer_name=contact_name,
                                )
                        except Exception as e2:
                            logger.error("Legacy AI also failed", error=str(e2))
                            ai_response = "Thank you for your message! Main aapko jaldi reply karta hoon. 🙏"
                else:
                    logger.info("=== GENERATING AI RESPONSE WITH LEGACY MEMORY ===")
                    try:
                        # Legacy memory-aware response generation
                        async with async_session_maker() as ai_db:
                            ai_response = await ai_service.generate_response_with_memory(
                                db=ai_db,
                                user_message=content,
                                customer_id=customer_id,
                                conversation_id=conversation_id,
                                customer_name=contact_name,
                            )
                        logger.info("AI response generated with legacy memory", response=ai_response[:100] if ai_response else None)
                    except Exception as e:
                        logger.error("AI generation failed, using fallback", error=str(e), traceback=traceback.format_exc())
                        ai_response = "Thank you for your message! Main aapko jaldi reply karta hoon. 🙏"
            else:
                ai_response = f"Received your {parsed['message_type'].value}! Main check karke batata hoon. 🙏"

            # Only send AI response if one was generated
            if ai_response:
                logger.info("=== SENDING AI RESPONSE ===", to=phone, response=ai_response[:100])

                try:
                    result = await whatsapp.send_text_message(to=phone, message=ai_response)
                    logger.info("=== AI RESPONSE SENT SUCCESSFULLY ===", result=result)

                    # Save AI response to database and update tracking
                    async with async_session_maker() as db:
                        # Need to get conversation again in new session
                        customer = await service.get_or_create_customer(db=db, phone=phone)
                        conversation = await service.get_or_create_conversation(db=db, customer_id=customer.id)

                        # Update AI reply timestamp
                        conversation.last_ai_reply_at = datetime.now(timezone.utc)

                        whatsapp_msg_id = result.get("messages", [{}])[0].get("id") if result else None
                        await service.save_message(
                            db=db,
                            conversation_id=conversation.id,
                            content=ai_response,
                            sender_type=SenderType.AI,
                            message_type=MessageType.TEXT,
                            whatsapp_message_id=whatsapp_msg_id,
                        )
                        logger.info("AI response saved to database")

                except WhatsAppAPIError as e:
                    logger.error("WhatsApp API Error", error=e.message, code=e.error_code, details=e.details)
                except Exception as e:
                    logger.error("Failed to send response", error=str(e), traceback=traceback.format_exc())
            else:
                logger.info("No AI response to send (AI disabled for conversation)")

        except Exception as e:
            logger.error(
                "=== FAILED TO PROCESS MESSAGE ===",
                message_id=message.id,
                error=str(e),
                traceback=traceback.format_exc(),
            )


async def _update_summary_background(conversation_id, customer_id) -> None:
    """
    Background task to update rolling summary and customer profile.

    This runs after each message to keep summaries up to date
    without blocking the response.
    """
    try:
        async with async_session_maker() as db:
            # Check if summary needs update
            if await summary_service.should_update_summary(db, conversation_id):
                logger.info(
                    "Background summary update triggered",
                    conversation_id=str(conversation_id),
                )
                await summary_service.generate_rolling_summary(db, conversation_id)

                # Also update customer profile after summary update
                await customer_profile_service.update_customer_profile(
                    db=db,
                    customer_id=customer_id,
                    conversation_id=conversation_id,
                )
                logger.info(
                    "Background profile update completed",
                    customer_id=str(customer_id),
                )
    except Exception as e:
        # Don't let background task errors affect main flow
        logger.error(
            "Background summary/profile update failed",
            error=str(e),
            conversation_id=str(conversation_id),
        )


@router.post("/test", status_code=status.HTTP_200_OK)
async def test_ai_response(phone: str = "918149804558", message: str = "Test message") -> dict:
    """
    Test endpoint to test AI responses and optionally send via WhatsApp.

    Usage: POST /api/v1/webhooks/whatsapp/test?phone=918149804558&message=Hello

    Note: This endpoint is disabled in production for security.
    """
    # Disable test endpoint in production
    if settings.is_production:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Endpoint not found",
        )

    logger.info("=== TEST ENDPOINT CALLED ===", phone=phone, message=message)

    whatsapp = WhatsAppClient()

    try:
        # Generate AI response
        logger.info("Generating AI response...")
        ai_response = await ai_service.generate_response(
            user_message=message,
            customer_name="Test User",
        )
        logger.info("AI response generated", response=ai_response)

        # Send via WhatsApp
        result = await whatsapp.send_text_message(to=phone, message=ai_response)
        logger.info("Test message sent", result=result)

        return {
            "status": "ok",
            "user_message": message,
            "ai_response": ai_response,
            "whatsapp_result": result
        }
    except WhatsAppAPIError as e:
        logger.error("WhatsApp API Error", error=e.message)
        return {"status": "error", "error": e.message, "details": e.details}
    except Exception as e:
        logger.error("Error", error=str(e))
        import traceback
        return {"status": "error", "error": str(e), "traceback": traceback.format_exc()}
