"""
CarbonCraft AI System - WhatsApp Webhook Handler

Handles incoming WhatsApp messages via Meta Cloud API webhooks.
Manual-only inbox: messages are saved and broadcast to agents; no AI auto-reply.
"""

import asyncio
import json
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
from app.integrations.whatsapp_client import WhatsAppClient
from app.models import SenderType, MessageType, Brand
from app.models.conversation import ConversationStatus
from app.models.message import Message
from app.schemas.message import WhatsAppWebhookPayload
from app.services.whatsapp_service import WhatsAppService
from app.services.ad_attribution_service import capture_attribution
from app.services.lead_scoring_service import LeadScoringService
from app.services.welcome_service import should_send_first_touch, send_first_touch
from app.services.whatsapp_payment_service import WhatsAppPaymentService
from app.services.message_status_service import process_message_statuses
from app.services.deduplication_service import deduplication_service
from app.websocket.manager import connection_manager
from app.websocket.events import NewMessageEvent, MessageReactionEvent, ConversationListUpdateEvent
from app.services.reaction_service import reaction_service

# Directory for storing uploaded/downloaded files
# Path: backend/uploads/ (same as conversations.py uses)
UPLOADS_DIR = Path(__file__).parent.parent.parent.parent / "uploads"
UPLOADS_DIR.mkdir(exist_ok=True)

logger = structlog.get_logger(__name__)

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
        raise HTTPException(status_code=400, detail="Invalid webhook JSON")

    # A signed delivery must survive schema, queue and worker failures before ACK.
    from app.services import whatsapp_webhook_inbox as inbox
    try:
        receipt_id = await inbox.receive(body)
    except Exception as exc:
        logger.error("Webhook persistence unavailable", error_type=type(exc).__name__)
        raise HTTPException(status_code=503, detail="Webhook storage unavailable")

    try:
        payload = WhatsAppWebhookPayload.model_validate(body)
        await inbox.accept(receipt_id)
        logger.info("Payload validated successfully", receipt_id=receipt_id)
    except Exception as exc:
        from pydantic import ValidationError
        if not isinstance(exc, ValidationError):
            raise HTTPException(status_code=503, detail="Webhook storage unavailable")
        await inbox.mark_rejected(receipt_id)
        await inbox.alert_unreadable(receipt_id, body, fields=[".".join(str(p) for p in e["loc"]) for e in exc.errors(include_input=False)])
        logger.error("Failed to validate webhook payload", receipt_id=receipt_id,
                     fields=[list(e["loc"]) for e in exc.errors(include_input=False)])
        raise HTTPException(status_code=422, detail="Invalid webhook payload")

    # Extract messages (each paired with the phone_number_id it arrived on, so we
    # can route it to the correct brand) and process in background.
    message_pairs = payload.get_messages_with_phone_number_id()
    statuses = payload.get_statuses()

    logger.info(
        "Extracted from payload",
        message_count=len(message_pairs),
        status_count=len(statuses) if statuses else 0,
    )

    has_work = bool(message_pairs) or bool(statuses)
    queued = False
    if has_work and settings.webhook_queue_enabled:
        try:
            from app.queue.client import enqueue
            job = await enqueue("process_whatsapp_webhook_task", None, receipt_id)
            queued = job is not None
            if queued:
                logger.info("=== WHATSAPP WEBHOOK ENQUEUED ===", receipt_id=receipt_id)
        except Exception as exc:
            logger.error("Webhook enqueue failed; using durable fallback",
                         receipt_id=receipt_id, error_type=type(exc).__name__)

    if has_work and not queued:
        from app.queue.tasks import process_whatsapp_webhook_task
        background_tasks.add_task(process_whatsapp_webhook_task, {}, None, receipt_id)
    elif not has_work:
        # Non-message provider notifications are still received and recorded.
        await inbox.finish(receipt_id)

    return {"status": "ok"}


async def process_incoming_messages(
    payload: WhatsAppWebhookPayload,
    message_pairs: list,
) -> None:
    """
    Process incoming messages and save to database.

    Each item in message_pairs is a (message, phone_number_id) tuple. The
    phone_number_id identifies which brand's WhatsApp number the message arrived
    on; we resolve it to a Channel and tag the conversation accordingly. Messages
    for an unknown/inactive number remain in the durable inbox for review/retry
    and are never misattributed.
    """
    logger.info("=== STARTING MESSAGE PROCESSING ===", message_count=len(message_pairs))

    service = WhatsAppService()
    failed_count = 0

    for i, (message, phone_number_id) in enumerate(message_pairs):
        logger.info(f"=== PROCESSING MESSAGE {i+1}/{len(message_pairs)} ===")

        try:
            if not message.from_:
                # A business-scoped id with no phone: no customer, chat or reply is created for it (fail-closed).
                # Counting it as failed keeps the payload in the inbox through its bounded retries, and the existing
                # exhausted-retries ErrorLog row (WA_INBOUND_EXHAUSTED) then asks a person to look. No customer text is logged.
                logger.error("Inbound message has no phone number; kept in the inbox for review", message_type=message.type)
                failed_count += 1
                continue
            # Get sender's phone number and name
            phone = message.from_
            contact_name = payload.get_contact_name(phone)
            greet_ctx = None  # set if an auto-greeting should be delivered post-commit
            qualification_session_id = None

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

            # === RESOLVE BRAND/CHANNEL (fail-closed) ===
            # Match the inbound number to a connected account. An unknown/inactive
            # phone_number_id is a misconfiguration (e.g. a new number whose channel
            # row isn't seeded yet): retain for recovery and alert rather than
            # misattribute the customer to the wrong brand.
            async with async_session_maker() as db:
                channel = await service.get_channel_by_phone_number_id(db, phone_number_id)
                channel_phone_number_id = channel.phone_number_id if channel else None
                channel_access_token = channel.access_token if channel else None

            if channel is None:
                logger.error(
                    "Inbound WhatsApp message for UNKNOWN phone_number_id — retaining "
                    "(fail-closed). Seed an active channel row to enable this number.",
                    phone_number_id=phone_number_id,
                    phone=redact_phone(phone),
                    message_id=message.id,
                )
                raise RuntimeError("inbound_channel_unknown")

            # Payment approval: the approver's taps and texts are consumed here and never
            # reach customer, conversation, media or Mira handling.
            from app.services.payment_approval import intercept
            if await intercept(message, parsed, channel):
                continue

            # Owed-item alerts: every message from a staff number (Done taps and any text) is consumed
            # here and never reaches customer, conversation, media or Mira handling.
            from app.services.customer_pilot_owed_alerts import intercept as staff_intercept
            if await staff_intercept(message, parsed, channel):
                continue

            # A saved sibling/retransmission must not need another CDN download.
            # The second dedup check below runs under the conversation lock.
            async with async_session_maker() as db:
                if (await db.execute(select(Message.id).where(
                    Message.whatsapp_message_id == message.id).limit(1))).scalar_one_or_none():
                    continue

            # Channel-bound WhatsApp client: media is fetched using THIS brand's
            # identity (token falls back to the shared one when the channel has none).
            whatsapp = WhatsAppClient(
                phone_number_id=channel_phone_number_id,
                access_token=channel_access_token,
            )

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

                    if not temp_media_url:
                        raise RuntimeError("inbound_media_url_unavailable")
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
                            raise RuntimeError("inbound_media_download_empty")
                except Exception as e:
                    logger.error("Failed to fetch/download media", error_type=type(e).__name__)
                    raise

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

                # Re-resolve the channel inside this session so it is bound to the
                # transaction, then get/create the brand-tagged conversation.
                channel = await service.get_channel_by_phone_number_id(db, phone_number_id)
                if channel is None:
                    logger.error(
                        "Channel disappeared mid-flight — retaining for recovery",
                        phone_number_id=phone_number_id,
                    )
                    raise RuntimeError("inbound_channel_inactive")

                conversation = await service.get_or_create_conversation(
                    db=db,
                    customer_id=customer.id,
                    channel_account=channel,
                )
                conversation_id = conversation.id

                logger.info("Conversation ready", conversation_id=str(conversation.id))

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
                    raise RuntimeError("inbound_conversation_missing")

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

                now = datetime.now(timezone.utc)
                conv_locked.last_customer_message_at = now

                # Manual-only inbox: every inbound message needs agent attention
                if conv_locked.status not in [ConversationStatus.ACTIVE, ConversationStatus.ESCALATED]:
                    conv_locked.status = ConversationStatus.WAITING
                conv_locked.needs_attention = True
                logger.info("Conversation status: WAITING", status=conv_locked.status.value)

                # Decide first-touch WITHIN the lock (so concurrent messages can't
                # double-send); the actual send happens after commit. Does not clear
                # needs_attention — a human still handles the conversation.
                brand = (
                    await db.execute(select(Brand).where(Brand.id == channel.brand_id))
                ).scalar_one_or_none()
                if should_send_first_touch(channel, brand, conv_locked, now):
                    conv_locked.last_greeted_at = now
                    greet_ctx = (conversation.id, channel.id, customer.id)

                # Extract reply context if customer is replying to a specific message
                reply_to_message_id = None
                reply_msg = None
                if message.context and message.context.id:
                    logger.info(
                        "Message has reply context",
                        replied_to_whatsapp_id=message.context.id,
                    )
                    # Look up our internal message ID from WhatsApp message ID
                    reply_msg_result = await db.execute(
                        select(Message).where(Message.whatsapp_message_id == message.context.id,
                                              Message.conversation_id == conversation.id)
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
                    reply_to_whatsapp_id=message.context.id if message.context else None,
                    provider_timestamp=message.timestamp,
                    commit=False,
                )
                from app.services.customer_pilot import record_inbound as pilot_record_inbound
                pilot_owned = await pilot_record_inbound(
                    db, conv_locked, channel, brand, customer, incoming_msg,
                    provider_timestamp=message.timestamp,
                    interactive_reply_id=(message.interactive or {}).get("button_reply", {}).get("id") if message.type == "interactive" else None,
                )
                qualification_session_id = None
                if not pilot_owned:
                    from app.services.qualification_live import record_inbound
                    qualification_session_id = await record_inbound(
                        db, conv_locked, channel, brand, customer, incoming_msg,
                        reply_id=parsed.get("reply_id"),
                        context_id=message.context.id if message.context else None,
                        provider_timestamp=message.timestamp,
                    )
                if pilot_owned or qualification_session_id is not None:
                    greet_ctx = None
                # Message and durable flow event commit together before any queue/HTTP work.
                await db.commit()
                logger.info("Incoming message saved", message_id=str(incoming_msg.id))

                # Register message in deduplication cache for fast future lookups
                await deduplication_service.register_message(
                    whatsapp_message_id=message.id,
                    message_id=incoming_msg.id,
                    conversation_id=conversation.id,
                    content=content,
                    sender_type=SenderType.CUSTOMER.value,
                )

                # === AD ATTRIBUTION ===
                # Record where this customer came from: Meta's click-to-WhatsApp
                # referral (the real ad id) and/or the [ad:<slug>] prefill in the
                # body. Runs on the same session as the message so the touch and
                # the message land in one commit.
                #
                # This is the ONE place a broad `except Exception` is correct.
                # Message ingestion is the customer-facing path: losing a
                # customer's message because a marketing field would not parse is
                # a far worse bug than losing one attribution row — and the raw
                # payload stays recoverable from Meta. The rollback clears the
                # failed statement so the message's own commit below still runs
                # (the message row itself is already persisted by save_message).
                try:
                    await capture_attribution(
                        db,
                        conversation=conversation,
                        customer=customer,
                        message=incoming_msg,
                        brand_id=channel.brand_id,
                        channel=channel.channel_type.value,
                        wamid=message.id,
                        referral=message.referral.model_dump() if message.referral else None,
                        content=content,
                        received_at=incoming_msg.created_at,
                    )
                except Exception as e:
                    await db.rollback()
                    logger.error(
                        "Ad attribution capture failed",
                        wamid=message.id,
                        error=str(e),
                    )

                # IG Lead Bridge: a chat that arrived over an Instagram handoff link
                # carries "(ref XXXXX)"; link it so the order traces to its reel.
                try:
                    from app.services.ig_bridge import link_whatsapp_ref
                    await link_whatsapp_ref(db, content, customer, conversation)
                except Exception as e:
                    await db.rollback()
                    logger.error("IG handoff link failed", wamid=message.id, error_type=type(e).__name__)

                if qualification_session_id is not None:
                    from app.services.qualification_live import finalize_enrollment_cohort
                    await finalize_enrollment_cohort(db, qualification_session_id, conversation_id)

                # CRITICAL FIX: Use commit() instead of flush() to ensure data is actually
                # persisted to database before broadcasting WebSocket event
                # flush() only writes to buffer, commit() makes it permanent
                await db.commit()

                # === BROADCAST VIA WEBSOCKET ===
                # Full message to conversation subscribers + lightweight list update to all
                try:
                    from app.services.message_media import quoted_message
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
                        reply_to_message_id=str(reply_to_message_id) if reply_to_message_id else None,
                        reply_to_message=quoted_message(reply_msg),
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
            #
            # Manual inbox: a human handles every conversation. The only automated
            # send is an optional first-touch greeting (if the channel enables it),
            # delivered after the inbound is committed. It is NOT a human reply —
            # the conversation stays flagged for an agent.
            if qualification_session_id is not None:
                from app.services.qualification_live import enqueue_session
                await enqueue_session(qualification_session_id)
            elif greet_ctx is not None:
                await send_first_touch(*greet_ctx)

        except Exception as e:
            failed_count += 1
            logger.error(
                "=== FAILED TO PROCESS MESSAGE ===",
                message_id=message.id,
                error=str(e),
                traceback=traceback.format_exc(),
            )

    if failed_count:
        # Successful siblings remain committed. Retrying the batch deduplicates
        # them and processes only the failed deliveries.
        raise RuntimeError(f"inbound_messages_failed:{failed_count}")


async def process_payment_status_update(payment_data: dict, phone_number_id: str | None = None) -> None:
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
        transaction = payment_data.get("transaction") or {}
        amount_data = payment_data.get("amount") or {}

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

        status = status_map.get(str(transaction_status).lower(), "unknown")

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
                currency=payment_data.get("currency"),
                amount_offset=amount_data.get("offset", 100),
                phone_number_id=phone_number_id,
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
        # Let the durable queue retry transient accounting failures. Successful
        # receipts and notification attempts are idempotent on replay.
        raise


# NOTE: All AI auto-reply helpers (Claude Agent dispatch, AI response
# generation, summary/profile background updates, quick acknowledgments) were
# removed when the WhatsApp tool was converted to a manual-only inbox.


# ===========================================
# Test endpoints have been moved to app/api/dev/testing.py
# They are ONLY loaded in development environment.
# See main.py for conditional router inclusion.
# ===========================================
