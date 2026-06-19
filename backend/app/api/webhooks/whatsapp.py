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
from uuid import UUID, uuid4

import structlog
from fastapi import APIRouter, BackgroundTasks, HTTPException, Query, Request, status
from fastapi.responses import PlainTextResponse

from sqlalchemy import select

from app.core.config import settings
from app.core.pii_redactor import redact_pii, redact_phone
from app.core.security import verify_meta_webhook_signature
from app.core.database import async_session_maker
from app.integrations.whatsapp_client import WhatsAppClient, WhatsAppAPIError
from app.models import SenderType, MessageType
from app.models.conversation import ConversationStatus
from app.models.message import Message
from app.schemas.message import WhatsAppWebhookPayload
from app.services.whatsapp_service import WhatsAppService
from app.services.ai_service import ai_service
from app.services.summary_service import summary_service
from app.services.message_batch_service import message_batch_service
from app.services.customer_profile_service import customer_profile_service
from app.services.lead_scoring_service import LeadScoringService
from app.services.whatsapp_payment_service import WhatsAppPaymentService
from app.services.deduplication_service import deduplication_service
from app.websocket.manager import connection_manager
from app.websocket.events import NewMessageEvent, MessageReactionEvent, ConversationListUpdateEvent
from app.services.reaction_service import reaction_service
from app.services.settings_service import settings_service

# Directory for storing uploaded/downloaded files
# Path: backend/uploads/ (same as conversations.py uses)
UPLOADS_DIR = Path(__file__).parent.parent.parent.parent / "uploads"
UPLOADS_DIR.mkdir(exist_ok=True)

logger = structlog.get_logger(__name__)

# Feature flag for Smart Context (deprecated - kept for legacy fallback)
USE_SMART_CONTEXT = True

# Check if Claude Agent service is enabled (from settings)
USE_CLAUDE_AGENT = settings.use_claude_agent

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

    # Read the RAW body first — the HMAC signature is computed over these exact
    # bytes, so we must not let anything re-serialize the payload before checking.
    raw_body = await request.body()

    # Verify Meta's X-Hub-Signature-256 before doing any work (anti-forgery).
    # Fails closed: an unsigned or wrongly-signed request is rejected outright.
    signature = request.headers.get("X-Hub-Signature-256", "")
    if not verify_meta_webhook_signature(raw_body, signature, settings.whatsapp_app_secret):
        logger.warning(
            "Webhook signature verification failed — rejecting request",
            has_signature=bool(signature),
            client_host=request.client.host if request.client else None,
        )
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Invalid webhook signature",
        )

    # Parse the body we already read (PII redacted in logs for compliance)
    try:
        body = json.loads(raw_body)
        logger.info("Webhook body parsed", body=json.dumps(redact_pii(body), indent=2)[:500])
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
        # Process in background so Meta gets an immediate 200 OK (prevents retries/timeouts)
        background_tasks.add_task(process_incoming_messages, payload=payload, messages=messages)

    if statuses:
        logger.info("=== PROCESSING STATUS UPDATES ===")
        for s in statuses:
            logger.info("Status update", message_id=s.id, status=s.status)

            # Check for payment status updates
            if s.payment:
                logger.info("=== PAYMENT STATUS UPDATE DETECTED ===")
                # Convert pydantic model to dict for processing
                payment_dict = s.payment.model_dump()
                background_tasks.add_task(
                    process_payment_status_update,
                    payment_dict,
                )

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
                phone=redact_phone(phone),
                contact_name=contact_name[0] + "***" if contact_name else None,
                message_type=message.type,
                message_id=message.id,
            )

            # Parse message content
            parsed = service.parse_incoming_message(message)

            # === LAYER 0: HANDLE REACTIONS ===
            # Reactions are processed separately - they update existing messages
            if parsed is None:
                logger.info(
                    "Skipping non-message type",
                    phone=redact_phone(phone),
                    message_type=message.type,
                )
                continue

            # Check if this is a reaction
            if parsed.get("is_reaction"):
                logger.info(
                    "Processing customer reaction",
                    phone=redact_phone(phone),
                    reacted_message_id=parsed.get("reacted_message_id"),
                    emoji=parsed.get("emoji"),
                )
                # Process reaction in database and broadcast via WebSocket
                async with async_session_maker() as db:
                    result = await reaction_service.process_reaction(
                        db=db,
                        reacted_message_whatsapp_id=parsed["reacted_message_id"],
                        emoji=parsed["emoji"],
                    )
                    if result:
                        # Broadcast reaction to conversation subscribers only
                        try:
                            ws_event = MessageReactionEvent.create(
                                message_id=str(result["message_id"]),
                                conversation_id=str(result["conversation_id"]),
                                emoji=result["emoji"],
                                removed=result["removed"],
                            )
                            await connection_manager.send_to_conversation_subscribers(
                                UUID(result["conversation_id"]), ws_event
                            )
                            logger.debug(
                                "WebSocket broadcast sent for reaction",
                                message_id=str(result["message_id"]),
                            )
                        except Exception as e:
                            logger.warning(
                                "Failed to broadcast reaction via WebSocket",
                                error=str(e),
                            )
                # Skip the rest of the message processing loop
                continue

            content = parsed["content"]

            logger.info(
                "Parsed content",
                content_length=len(content) if content else 0,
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
            is_new_customer = False  # Track if this is a first-time customer

            async with async_session_maker() as db:
                # Get or create customer
                logger.info("=== SAVING TO DATABASE ===")
                customer, is_new_customer = await service.get_or_create_customer(
                    db=db,
                    phone=phone,
                    name=contact_name,
                )
                customer_id = customer.id
                logger.info("Customer ready", customer_id=str(customer.id), is_new=is_new_customer)

                # Get or create conversation
                conversation = await service.get_or_create_conversation(
                    db=db,
                    customer_id=customer.id,
                )
                conversation_id = conversation.id

                # Check global AI setting (master switch from Settings page)
                global_ai_enabled = await settings_service.is_ai_enabled(db)
                # Combine with per-conversation setting
                ai_enabled = conversation.ai_handled and global_ai_enabled

                logger.info("AI enabled check",
                           global_ai_enabled=global_ai_enabled,
                           conversation_ai_enabled=conversation.ai_handled,
                           final_ai_enabled=ai_enabled)
                logger.info("Conversation ready",
                           conversation_id=str(conversation.id),
                           ai_enabled=ai_enabled)

                # === DEDUPLICATION CHECK ===
                # Check if this message is a duplicate before processing
                dedup_result = await deduplication_service.check_duplicate(
                    db=db,
                    whatsapp_message_id=message.id,
                    conversation_id=conversation.id,
                    content=content,
                    sender_type=SenderType.CUSTOMER.value,
                )

                if dedup_result.is_duplicate:
                    logger.info(
                        "Duplicate message detected, skipping",
                        whatsapp_message_id=message.id,
                        reason=dedup_result.reason,
                        duplicate_type=dedup_result.duplicate_type,
                        existing_message_id=str(dedup_result.existing_message_id) if dedup_result.existing_message_id else None,
                    )
                    # Skip this message but continue processing others
                    continue

                # === UPDATE CONVERSATION TRACKING FIELDS ===
                # Re-load conversation with FOR UPDATE row lock to prevent race
                # condition with concurrent agent replies. This blocks other
                # transactions from modifying the same row until we commit.
                from app.models.conversation import Conversation as ConversationModel
                lock_result = await db.execute(
                    select(ConversationModel)
                    .where(ConversationModel.id == conversation.id)
                    .with_for_update()
                )
                conv_locked = lock_result.scalar_one_or_none()
                if not conv_locked:
                    logger.error(
                        "Conversation deleted during processing",
                        conversation_id=str(conversation.id),
                    )
                    continue

                now = datetime.now(timezone.utc)
                conv_locked.last_customer_message_at = now

                # Set appropriate status based on AI enabled state
                if ai_enabled:
                    # AI is handling - set to AI_HANDLING
                    if conv_locked.status not in [ConversationStatus.ACTIVE, ConversationStatus.ESCALATED]:
                        conv_locked.status = ConversationStatus.AI_HANDLING
                    logger.info("Conversation status: AI_HANDLING", status=conv_locked.status.value)
                else:
                    # AI is OFF - needs agent attention
                    if conv_locked.status not in [ConversationStatus.ACTIVE, ConversationStatus.ESCALATED]:
                        conv_locked.status = ConversationStatus.WAITING
                    conv_locked.needs_attention = True
                    logger.info("Conversation status: WAITING (AI off)", status=conv_locked.status.value)

                # Extract reply context if customer is replying to a specific message
                reply_to_message_id = None
                if message.context:
                    logger.info(
                        "Message has reply context",
                        replied_to_whatsapp_id=message.context.id,
                    )
                    # Look up our internal message ID from WhatsApp message ID
                    reply_msg_result = await db.execute(
                        select(Message).where(Message.whatsapp_message_id == message.context.id)
                    )
                    reply_msg = reply_msg_result.scalar_one_or_none()
                    if reply_msg:
                        reply_to_message_id = reply_msg.id
                        logger.info(
                            "Found replied-to message",
                            reply_to_message_id=str(reply_to_message_id),
                        )
                    else:
                        logger.warning(
                            "Could not find replied-to message in database",
                            whatsapp_message_id=message.context.id,
                        )

                # Save incoming message
                incoming_msg = await service.save_message(
                    db=db,
                    conversation_id=conversation.id,
                    content=content,
                    sender_type=SenderType.CUSTOMER,
                    message_type=parsed["message_type"],
                    whatsapp_message_id=message.id,
                    media_url=media_url,
                    reply_to_message_id=reply_to_message_id,
                )
                logger.info("Incoming message saved", message_id=str(incoming_msg.id))

                # Register message in deduplication cache for fast future lookups
                await deduplication_service.register_message(
                    whatsapp_message_id=message.id,
                    message_id=incoming_msg.id,
                    conversation_id=conversation.id,
                    content=content,
                    sender_type=SenderType.CUSTOMER.value,
                )

                # CRITICAL FIX: Use commit() instead of flush() to ensure data is actually
                # persisted to database before broadcasting WebSocket event
                # flush() only writes to buffer, commit() makes it permanent
                await db.commit()

                # === BROADCAST VIA WEBSOCKET ===
                # Full message to conversation subscribers + lightweight list update to all
                try:
                    ws_event = NewMessageEvent.create(
                        message_id=str(incoming_msg.id),
                        conversation_id=str(conversation.id),
                        customer_id=str(customer.id),
                        content=content,
                        message_type=parsed["message_type"].value,
                        direction="inbound",
                        sender_name=contact_name or phone,
                        media_url=media_url,
                        created_at=incoming_msg.created_at.isoformat() if incoming_msg.created_at else None,
                        is_ai_generated=False,
                    )
                    ws_list_event = ConversationListUpdateEvent.create(
                        conversation_id=str(conversation.id),
                        last_message_preview=content or "[Media]",
                        last_message_at=incoming_msg.created_at.isoformat() if incoming_msg.created_at else datetime.now(timezone.utc).isoformat(),
                        direction="inbound",
                        sender_name=contact_name or phone,
                        is_ai_generated=False,
                    )
                    await connection_manager.broadcast_new_message(
                        conversation_id=conversation.id,
                        full_event=ws_event,
                        list_event=ws_list_event,
                        assigned_agent_id=conversation.assigned_to_id,
                    )
                    logger.debug(
                        "WebSocket dual broadcast sent for customer message",
                        conversation_id=str(conversation.id),
                        message_id=str(incoming_msg.id),
                    )
                except Exception as e:
                    # Don't fail message processing if WebSocket broadcast fails
                    logger.warning(
                        "Failed to broadcast WebSocket message",
                        error=str(e),
                    )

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

            # NOTE: We intentionally do NOT mark messages as read automatically.
            # This prevents blue ticks from appearing before an agent actually sees the message.
            # Blue ticks should only appear when an agent opens the conversation or replies.

            # === GREETING MESSAGE ===
            # Send welcome message with CarbonCraft image for new customers.
            # Uses greeting_message.txt + greeting_header.png from assets/templates.
            # Independent of AI status — always sends for first-time customers.
            if is_new_customer:
                try:
                    result = await whatsapp.send_greeting_template(to=phone)
                    greeting_msg_id = result.get("messages", [{}])[0].get("id")
                    logger.info("Sent greeting to new customer", phone=phone[-4:], message_id=greeting_msg_id)
                    # Save greeting as outbound message for audit trail
                    import os
                    greeting_path = os.path.join(os.path.dirname(__file__), "..", "..", "assets", "templates", "greeting_message.txt")
                    try:
                        with open(greeting_path, "r", encoding="utf-8") as f:
                            greeting_content = f.read().strip()
                    except FileNotFoundError:
                        greeting_content = "[Greeting message sent]"
                    async with async_session_maker() as save_db:
                        await service.save_message(
                            db=save_db,
                            conversation_id=conversation_id,
                            content=greeting_content,
                            sender_type=SenderType.AI,
                            message_type=MessageType.TEXT,
                            whatsapp_message_id=greeting_msg_id,
                        )
                except Exception as e:
                    logger.error("Failed to send greeting message", error=str(e), phone=phone[-4:])

            # === AI RESPONSE VIA MESSAGE BATCHING ===
            # Instead of immediate AI response, queue message for batching.
            # This handles rapid customer messages by waiting for a brief debounce
            # period before sending all messages as a single batch to Claude.
            # WebSocket broadcasts happen immediately above, so dashboard updates are real-time.
            logger.info("Checking AI enabled status", ai_enabled=ai_enabled, use_smart_context=USE_SMART_CONTEXT, has_media=bool(media_url))
            if ai_enabled and content:
                # Check if batching is enabled
                if message_batch_service.is_enabled:
                    # Add message to batch queue
                    batch_status = await message_batch_service.add_message(
                        conversation_id=conversation_id,
                        phone=phone,
                        content=content,
                        customer_id=customer_id,
                        customer_name=contact_name or "",
                        message_type=parsed["message_type"].value,
                        media_url=media_url,
                        whatsapp_message_id=message.id,  # For typing indicator
                    )
                    if batch_status.queued:
                        logger.info(
                            "Message added to batch queue",
                            queue_length=batch_status.queue_length,
                            has_media=bool(media_url),
                        )
                        # If should process immediately (e.g., content too long), trigger now
                        if batch_status.should_process_immediately:
                            logger.info(
                                "Triggering immediate batch processing",
                                reason=batch_status.reason,
                            )
                    else:
                        # Batching failed, fall back to immediate processing
                        logger.warning(
                            "Batching failed, using immediate processing",
                            reason=batch_status.reason,
                        )
                        task = asyncio.create_task(
                            _generate_and_send_ai_response(
                                phone=phone,
                                content=content,
                                customer_id=customer_id,
                                conversation_id=conversation_id,
                                contact_name=contact_name,
                                message_type=parsed["message_type"].value,
                                media_url=media_url,
                                whatsapp_message_id=message.id,  # For typing indicator
                            )
                        )
                        task.add_done_callback(_log_background_task_error)
                else:
                    # Batching disabled, use immediate processing
                    task = asyncio.create_task(
                        _generate_and_send_ai_response(
                            phone=phone,
                            content=content,
                            customer_id=customer_id,
                            conversation_id=conversation_id,
                            contact_name=contact_name,
                            message_type=parsed["message_type"].value,
                            media_url=media_url,
                            whatsapp_message_id=message.id,  # For typing indicator
                        )
                    )
                    task.add_done_callback(_log_background_task_error)
                    logger.info("AI response generation started in background (batching disabled)", has_media=bool(media_url))
            elif not ai_enabled:
                logger.info("AI handling disabled for this conversation, skipping auto-reply")

        except Exception as e:
            logger.error(
                "=== FAILED TO PROCESS MESSAGE ===",
                message_id=message.id,
                error=str(e),
                traceback=traceback.format_exc(),
            )


async def process_payment_status_update(payment_data: dict) -> None:
    """
    Process payment status update from WhatsApp UPI payments.

    This is called when we receive a payment status update webhook
    for an order_details payment message.
    """
    try:
        logger.info(
            "Processing payment status update",
            payment_data=json.dumps(redact_pii(payment_data), indent=2)[:500],
        )

        reference_id = payment_data.get("reference_id")
        transaction = payment_data.get("transaction", {})
        amount_data = payment_data.get("amount", {})

        if not reference_id:
            logger.warning("Payment update missing reference_id")
            return

        transaction_id = transaction.get("id", "")
        transaction_status = transaction.get("status", "unknown")
        amount_paise = amount_data.get("value", 0)

        # Map WhatsApp status to our status
        status_map = {
            "success": "success",
            "SUCCESS": "success",
            "completed": "success",
            "COMPLETED": "success",
            "failed": "failed",
            "FAILED": "failed",
            "declined": "failed",
            "DECLINED": "failed",
        }

        status = status_map.get(transaction_status, "failed")

        logger.info(
            "Payment status parsed",
            reference_id=reference_id,
            transaction_id=transaction_id,
            status=status,
            amount_paise=amount_paise,
        )

        # Process the payment update
        async with async_session_maker() as db:
            payment_service = WhatsAppPaymentService(db)
            result = await payment_service.process_payment_webhook(
                reference_id=reference_id,
                transaction_id=transaction_id,
                status=status,
                amount_paise=amount_paise,
            )

            logger.info(
                "Payment webhook processed",
                result=result,
            )

    except Exception as e:
        logger.error(
            "Failed to process payment status update",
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


async def _send_to_claude_agent_service(
    phone: str,
    content: str,
    customer_id,
    conversation_id,
    contact_name: str,
    media_url: str = None,
    whatsapp_message_id: str = None,
) -> bool:
    """
    Send message to Claude Agent service for processing.

    The Claude Agent service handles:
    - Claude SDK session management
    - Message batching
    - AI response generation
    - Sending response back via internal API

    Args:
        phone: Customer phone number
        content: Message content
        customer_id: Customer UUID
        conversation_id: Conversation UUID
        contact_name: Customer name
        media_url: Optional media URL
        whatsapp_message_id: Actual Meta WhatsApp message ID (wamid.xxx) for typing indicator

    Returns True if successfully sent, False otherwise.
    """
    import httpx

    try:
        # Normalize phone to 10-digit format
        phone_normalized = ''.join(c for c in phone if c.isdigit())[-10:]

        payload = {
            "phone": phone_normalized,
            "content": content,
            "customer_id": str(customer_id),
            "conversation_id": str(conversation_id),
            "customer_name": contact_name,
            "whatsapp_message_id": f"wa_{datetime.now().timestamp()}",
        }

        # Include media_url if present (for image/video/audio messages)
        if media_url:
            payload["media_url"] = media_url

        # Include actual WhatsApp message ID for typing indicator
        if whatsapp_message_id:
            payload["last_whatsapp_message_id"] = whatsapp_message_id

        async with httpx.AsyncClient(timeout=10.0) as client:
            response = await client.post(
                f"{settings.claude_agent_url}/api/message",
                json=payload,
                headers={"X-API-Key": settings.internal_api_key},
            )

            if response.status_code == 200:
                result = response.json()
                logger.info(
                    "Message sent to Claude Agent service",
                    phone=phone[-4:],
                    status=result.get("status"),
                )
                return True
            else:
                logger.error(
                    "Claude Agent service returned error",
                    status_code=response.status_code,
                    body=response.text[:500],
                )
                return False

    except httpx.TimeoutException:
        logger.warning("Claude Agent service timeout", phone=phone[-4:])
        return False
    except httpx.ConnectError:
        logger.warning("Claude Agent service not available", phone=phone[-4:])
        return False
    except Exception as e:
        logger.error(
            "Failed to send to Claude Agent service",
            error=str(e),
            phone=phone[-4:],
        )
        return False


async def _generate_and_send_ai_response(
    phone: str,
    content: str,
    customer_id,
    conversation_id,
    contact_name: str,
    message_type: str,
    media_url: str = None,
    whatsapp_message_id: str = None,
) -> None:
    """
    Generate AI response and send to WhatsApp in background.

    This runs as a background task to avoid blocking the webhook response.
    WebSocket broadcasts happen before this, so dashboard sees messages instantly.

    Args:
        phone: Customer phone number
        content: Message content
        customer_id: Customer UUID
        conversation_id: Conversation UUID
        contact_name: Customer name
        message_type: Type of message (text, image, etc.)
        media_url: Optional media URL
        whatsapp_message_id: Actual Meta WhatsApp message ID (wamid.xxx) for typing indicator
    """
    try:
        # Check if Claude Agent service is enabled
        if USE_CLAUDE_AGENT and settings.internal_api_key:
            logger.info("=== ROUTING TO CLAUDE AGENT SERVICE ===", has_media=bool(media_url))
            success = await _send_to_claude_agent_service(
                phone=phone,
                content=content,
                customer_id=customer_id,
                conversation_id=conversation_id,
                contact_name=contact_name,
                media_url=media_url,
                whatsapp_message_id=whatsapp_message_id,
            )
            if success:
                # Claude Agent service handles everything from here
                return
            else:
                # CLI-Only Mode: No API fallback - fail gracefully
                # Send a friendly error message instead of calling deprecated ai_service
                logger.error(
                    "Claude Agent failed - no fallback available (CLI-only mode)",
                    phone=redact_phone(phone),
                    conversation_id=str(conversation_id),
                )

                # Send graceful error message to customer
                whatsapp = WhatsAppClient()
                graceful_error = "Thoda technical issue ho gaya. Please ek minute baad try karein ya +91-XXXXXXXXXX pe call kar sakte ho!"
                try:
                    await whatsapp.send_text_message(to=phone, message=graceful_error)
                    logger.info("Sent graceful error message to customer", phone=redact_phone(phone))
                except Exception as send_err:
                    logger.error("Failed to send error message", error=str(send_err))
                return

        # NOTE: The code below is legacy API fallback - should never be reached
        # when Claude Agent is properly configured (USE_CLAUDE_AGENT=True + INTERNAL_API_KEY set)
        # Keeping for development/debug scenarios only
        logger.warning(
            "Reached legacy AI path - Claude Agent not configured",
            use_claude_agent=USE_CLAUDE_AGENT,
            has_internal_api_key=bool(settings.internal_api_key),
        )

        service = WhatsAppService()
        whatsapp = WhatsAppClient()
        ai_response = "Thank you for your message! Main aapko jaldi reply karta hoon."

        # Send AI response if generated
        if ai_response:
            logger.info("=== SENDING AI RESPONSE ===", to=phone[-4:], response=ai_response[:100])

            try:
                result = await whatsapp.send_text_message(to=phone, message=ai_response)
                logger.info("=== AI RESPONSE SENT SUCCESSFULLY ===")

                # Save AI response to database
                async with async_session_maker() as db:
                    customer, _ = await service.get_or_create_customer(db=db, phone=phone)
                    conversation = await service.get_or_create_conversation(db=db, customer_id=customer.id)

                    # Update AI reply timestamp
                    conversation.last_ai_reply_at = datetime.now(timezone.utc)

                    whatsapp_msg_id = result.get("messages", [{}])[0].get("id") if result else None
                    ai_msg = await service.save_message(
                        db=db,
                        conversation_id=conversation.id,
                        content=ai_response,
                        sender_type=SenderType.AI,
                        message_type=MessageType.TEXT,
                        whatsapp_message_id=whatsapp_msg_id,
                    )

                    # Flush to ensure message is in DB before broadcast
                    await db.flush()

                    # Broadcast AI response via WebSocket
                    try:
                        from app.websocket.events import NewMessageEvent
                        ws_event = NewMessageEvent.create(
                            message_id=str(ai_msg.id),
                            conversation_id=str(conversation.id),
                            customer_id=str(customer.id),
                            content=ai_response,
                            message_type="text",
                            direction="outbound",
                            sender_name="AI Assistant",
                            created_at=ai_msg.created_at.isoformat() if ai_msg.created_at else None,
                            is_ai_generated=True,
                        )
                        await connection_manager.broadcast_to_all(ws_event)
                        logger.debug("WebSocket broadcast sent for AI response")
                    except Exception as ws_e:
                        logger.warning("Failed to broadcast AI response via WebSocket", error=str(ws_e))

                    logger.info("AI response saved to database")

            except WhatsAppAPIError as e:
                logger.error("WhatsApp API Error", error=e.message, code=e.error_code, details=e.details)
            except Exception as e:
                logger.error("Failed to send AI response", error=str(e), traceback=traceback.format_exc())

    except Exception as e:
        logger.error(
            "Background AI response generation failed",
            error=str(e),
            phone=phone[-4:],
            traceback=traceback.format_exc(),
        )


async def _send_quick_acknowledgment(
    phone: str,
    message_type: str,
    conversation_id,
) -> None:
    """
    Send a quick acknowledgment for media messages without text content.
    Runs in background to not block webhook response.
    """
    try:
        whatsapp = WhatsAppClient()
        service = WhatsAppService()

        ack_message = f"Received your {message_type}! Main check karke batata hoon. 🙏"

        result = await whatsapp.send_text_message(to=phone, message=ack_message)
        logger.info("Quick acknowledgment sent", message_type=message_type)

        # Save acknowledgment to database
        async with async_session_maker() as db:
            customer, _ = await service.get_or_create_customer(db=db, phone=phone)
            conversation = await service.get_or_create_conversation(db=db, customer_id=customer.id)

            whatsapp_msg_id = result.get("messages", [{}])[0].get("id") if result else None
            await service.save_message(
                db=db,
                conversation_id=conversation.id,
                content=ack_message,
                sender_type=SenderType.AI,
                message_type=MessageType.TEXT,
                whatsapp_message_id=whatsapp_msg_id,
            )

    except Exception as e:
        logger.error(
            "Failed to send quick acknowledgment",
            error=str(e),
            phone=phone[-4:],
        )


def _log_background_task_error(task: asyncio.Task) -> None:
    """
    Callback to log exceptions from background tasks.

    CRITICAL FIX: asyncio.create_task() swallows exceptions silently.
    This callback ensures any exception is logged for debugging.
    """
    try:
        exception = task.exception()
        if exception:
            logger.error(
                "Background task failed",
                task_name=task.get_name(),
                error=str(exception),
                traceback=traceback.format_exception(type(exception), exception, exception.__traceback__),
            )
    except asyncio.CancelledError:
        # Task was cancelled, not an error
        pass
    except asyncio.InvalidStateError:
        # Task not done yet (shouldn't happen in done callback)
        pass


# ===========================================
# Test endpoints have been moved to app/api/dev/testing.py
# They are ONLY loaded in development environment.
# See main.py for conditional router inclusion.
# ===========================================
