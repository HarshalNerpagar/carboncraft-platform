"""Claude Agent Service - FastAPI Application."""

import asyncio
import os
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

import httpx
import redis.asyncio as redis
import structlog
from fastapi import BackgroundTasks, Body, FastAPI, Header, HTTPException
from pydantic import BaseModel
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from .cleanup_worker import CleanupWorker
from .config import settings
from .database import check_database_connection
from .message_queue import MessageQueue
from .cli_session_manager import CLISessionManager
from .queue_consumer_worker import QueueConsumerWorker

# Configure structured logging
structlog.configure(
    processors=[
        structlog.stdlib.filter_by_level,
        structlog.stdlib.add_logger_name,
        structlog.stdlib.add_log_level,
        structlog.processors.TimeStamper(fmt="iso"),
        structlog.processors.StackInfoRenderer(),
        structlog.processors.format_exc_info,
        structlog.processors.UnicodeDecoder(),
        structlog.processors.JSONRenderer(),
    ],
    wrapper_class=structlog.stdlib.BoundLogger,
    context_class=dict,
    logger_factory=structlog.stdlib.LoggerFactory(),
    cache_logger_on_first_use=True,
)

logger = structlog.get_logger(__name__)

# Global instances
redis_client: redis.Redis = None
session_manager: CLISessionManager = None
message_queue: MessageQueue = None
cleanup_worker: CleanupWorker = None
queue_consumer_worker: QueueConsumerWorker = None

# Global semaphore for Teacher AI endpoint throttling
# Limits concurrent Claude CLI calls to prevent overwhelming the system
TEACHER_AI_CONCURRENCY = int(os.getenv("TEACHER_AI_CONCURRENCY", "3"))
_teacher_ai_semaphore: asyncio.Semaphore = None


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan handler."""
    global redis_client, session_manager, message_queue, cleanup_worker, queue_consumer_worker, _teacher_ai_semaphore

    logger.info("Starting Claude Agent Service...")

    # Initialize Teacher AI concurrency semaphore
    _teacher_ai_semaphore = asyncio.Semaphore(TEACHER_AI_CONCURRENCY)
    logger.info(f"Teacher AI concurrency limit: {TEACHER_AI_CONCURRENCY}")

    # Initialize Redis
    redis_client = redis.from_url(
        settings.redis_url,
        encoding="utf-8",
        decode_responses=True,
    )

    # Test Redis connection
    try:
        await redis_client.ping()
        logger.info("Redis connected")
    except Exception as e:
        logger.error("Redis connection failed", error=str(e))
        raise

    # Initialize CLI-based session manager (uses Claude Max subscription)
    session_manager = CLISessionManager(redis_client=redis_client)

    message_queue = MessageQueue(redis_client=redis_client)

    cleanup_worker = CleanupWorker(session_manager=session_manager)

    # Start cleanup worker
    await cleanup_worker.start()

    # Initialize queue consumer worker (processes queued messages for idle sessions)
    queue_consumer_worker = QueueConsumerWorker(
        session_manager=session_manager,
        message_queue=message_queue,
        process_callback=process_queued_messages_callback,
        check_interval=5.0,  # Check every 5 seconds
    )
    await queue_consumer_worker.start()

    logger.info(
        "Claude Agent Service started",
        max_sessions=settings.max_concurrent_sessions,
        idle_timeout_min=settings.session_idle_timeout_minutes,
    )

    yield

    # Shutdown
    logger.info("Shutting down Claude Agent Service...")

    await queue_consumer_worker.stop()
    await cleanup_worker.stop()
    await cleanup_worker.force_cleanup_all()
    await redis_client.close()

    logger.info("Claude Agent Service stopped")


app = FastAPI(
    title="CarbonCraft Claude Agent Service",
    description="Manages Claude CLI sessions for WhatsApp conversations (uses Claude Max subscription)",
    version="2.0.0",
    lifespan=lifespan,
)


# --- Request/Response Models ---

class IncomingMessage(BaseModel):
    """Incoming message from WhatsApp webhook."""
    phone: str
    content: str
    customer_id: UUID
    conversation_id: UUID
    customer_name: Optional[str] = None
    whatsapp_message_id: str
    media_url: Optional[str] = None  # For images/videos/audio - format: "local:filename.jpg"
    last_whatsapp_message_id: Optional[str] = None  # Actual Meta WhatsApp message ID for typing indicator


class MessageResponse(BaseModel):
    """Response for message handling."""
    status: str
    message: Optional[str] = None


class SessionStatus(BaseModel):
    """Session status response."""
    phone: str
    active: bool
    session_id: Optional[str] = None
    turn_count: Optional[int] = None
    responding: bool = False


class HealthResponse(BaseModel):
    """Health check response."""
    status: str
    active_sessions: int
    redis_connected: bool
    database_connected: bool


class MetricsResponse(BaseModel):
    """Metrics response."""
    active_sessions: int
    max_sessions: int
    idle_timeout_minutes: int


# --- API Key Verification ---

async def verify_api_key(x_api_key: str = Header(..., alias="X-API-Key")):
    """Verify internal API key."""
    if x_api_key != settings.internal_api_key:
        logger.warning("Invalid API key attempt")
        raise HTTPException(status_code=403, detail="Invalid API key")
    return True


# --- Endpoints ---

@app.post("/api/message", response_model=MessageResponse)
async def handle_message(
    request: IncomingMessage,
    background_tasks: BackgroundTasks,
    x_api_key: str = Header(..., alias="X-API-Key"),
):
    """Handle incoming WhatsApp message."""
    await verify_api_key(x_api_key)

    logger.info(
        "Received message",
        phone=request.phone[-4:],
        content_length=len(request.content),
        has_media=bool(request.media_url),
    )

    # Check if session is currently responding (using distributed Redis lock)
    is_responding = await session_manager.is_session_responding_distributed(request.phone)

    if is_responding:
        # Queue message for batching (now includes media + customer context)
        await message_queue.queue_message(
            phone=request.phone,
            content=request.content,
            whatsapp_msg_id=request.whatsapp_message_id,
            media_url=request.media_url,
            customer_id=str(request.customer_id),  # Preserve customer context
            conversation_id=str(request.conversation_id),  # Preserve conversation context
        )
        return MessageResponse(status="queued", message="Message queued for batching")

    # Process immediately in background
    background_tasks.add_task(
        process_message,
        request.phone,
        request.content,
        request.customer_id,
        request.conversation_id,
        request.customer_name,
        request.media_url,
        request.last_whatsapp_message_id,
    )

    return MessageResponse(status="processing", message="Message being processed")


async def process_message(
    phone: str,
    content: str,
    customer_id: UUID,
    conversation_id: UUID,
    customer_name: Optional[str],
    media_url: Optional[str] = None,
    last_whatsapp_message_id: Optional[str] = None,
):
    """Process message through Claude session."""

    try:
        # Send typing indicator BEFORE AI processing starts
        # This shows "typing..." animation to the customer while AI generates response
        if last_whatsapp_message_id:
            # Fire-and-forget - don't wait for result, don't block processing
            asyncio.create_task(
                send_typing_indicator_via_backend(last_whatsapp_message_id)
            )

        # Get or create session
        session = await session_manager.get_or_create_session(
            phone=phone,
            customer_id=customer_id,
            conversation_id=conversation_id,
            customer_name=customer_name,
        )

        # Check for queued messages to batch
        queued = await message_queue.get_batched_messages(phone, wait_for_more=True)

        # Prepare message content (now handles media_url in batch)
        effective_media_url = media_url
        if queued:
            # Include current message and queued ones
            all_messages = [{
                "content": content,
                "timestamp": datetime.now(timezone.utc).isoformat(),
                "media_url": media_url,  # Include current message's media
            }]
            all_messages.extend(queued)
            # format_batch_for_claude now returns (content, first_media_url)
            final_content, batch_media_url = message_queue.format_batch_for_claude(all_messages)
            # Use batch media if current message has no media
            effective_media_url = media_url or batch_media_url
        else:
            final_content = content

        logger.info(
            "Processing message",
            phone=phone[-4:],
            batched_count=len(queued) + 1 if queued else 1,
            has_media=bool(effective_media_url),
            session_id=session.session_id[:8] if session.session_id and session.session_id != "pending" else "new",
        )

        # Generate response
        full_response = ""
        async for chunk in session_manager.send_message(phone, final_content, media_url=effective_media_url):
            full_response += chunk

        # Send response via backend
        if full_response.strip():
            await send_whatsapp_via_backend(
                phone=phone,
                message=full_response.strip(),
                conversation_id=conversation_id,
                customer_id=customer_id,
            )
        else:
            logger.warning("Empty response from Claude", phone=phone[-4:])

    except Exception as e:
        logger.error(
            "Error processing message",
            phone=phone[-4:],
            error=str(e),
            error_type=type(e).__name__,
        )

        # Send fallback response
        await send_whatsapp_via_backend(
            phone=phone,
            message="Sorry, thoda technical issue aa gaya. Ek minute mein phir try karo ya +91-XXXXXXXXXX pe call kar sakte ho!",
            conversation_id=conversation_id,
            customer_id=customer_id,
        )

        # Cleanup problematic session
        try:
            await session_manager.cleanup_session(phone)
        except:
            pass


async def process_queued_messages_callback(
    phone: str,
    content: str,
    media_url: Optional[str],
    session,
):
    """
    Callback for queue consumer worker to process queued messages.

    This is called when the worker detects queued messages for an idle session.
    Similar to process_message but uses session directly without customer_id lookup.
    """
    try:
        logger.info(
            "Processing queued messages via worker",
            phone=phone[-4:],
            content_length=len(content),
            has_media=bool(media_url),
        )

        # Generate response
        full_response = ""
        async for chunk in session_manager.send_message(
            phone=phone,
            message=content,
            customer_name=session.customer_name,
            media_url=media_url,
        ):
            full_response += chunk

        # Send response via backend
        if full_response.strip() and session.conversation_id and session.customer_id:
            await send_whatsapp_via_backend(
                phone=phone,
                message=full_response.strip(),
                conversation_id=session.conversation_id,
                customer_id=session.customer_id,
            )
        elif full_response.strip():
            # Log but don't fail if we don't have conversation_id
            logger.warning(
                "Response generated but missing conversation context",
                phone=phone[-4:],
                response_length=len(full_response),
            )
        else:
            logger.warning("Empty response from Claude for queued messages", phone=phone[-4:])

    except Exception as e:
        logger.error(
            "Error processing queued messages",
            phone=phone[-4:],
            error=str(e),
            error_type=type(e).__name__,
        )


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(multiplier=1, min=1, max=10),
    retry=retry_if_exception_type((httpx.ConnectError, httpx.TimeoutException)),
    reraise=True,
)
async def _send_whatsapp_request(
    url: str,
    phone: str,
    message: str,
    conversation_id: UUID,
    customer_id: UUID,
) -> httpx.Response:
    """Internal retry-able request to backend."""
    async with httpx.AsyncClient(timeout=30.0) as client:
        return await client.post(
            url,
            json={
                "phone": phone,
                "message": message,
                "conversation_id": str(conversation_id),
                "customer_id": str(customer_id),
                "is_ai_generated": True,
            },
            headers={"X-API-Key": settings.internal_api_key},
        )


async def send_whatsapp_via_backend(
    phone: str,
    message: str,
    conversation_id: UUID,
    customer_id: UUID,
):
    """Send WhatsApp message via backend internal API with retry logic."""

    url = f"{settings.backend_url}/api/internal/send-whatsapp"

    try:
        response = await _send_whatsapp_request(
            url, phone, message, conversation_id, customer_id
        )

        if response.status_code != 200:
            logger.error(
                "Backend send failed",
                status=response.status_code,
                body=response.text[:500],
            )
        else:
            logger.info(
                "WhatsApp message sent",
                phone=phone[-4:],
                message_length=len(message),
            )

    except Exception as e:
        logger.error(
            "Failed to send via backend after retries",
            phone=phone[-4:],
            error=str(e),
            error_type=type(e).__name__,
        )


async def send_typing_indicator_via_backend(
    whatsapp_message_id: str,
) -> bool:
    """
    Send typing indicator via backend internal API.

    This shows "typing..." animation to the customer while AI is
    generating a response. Non-blocking and failure-tolerant.

    Args:
        whatsapp_message_id: The actual Meta WhatsApp message ID (wamid.xxx)

    Returns:
        True if successful, False otherwise
    """
    url = f"{settings.backend_url}/api/internal/typing-indicator"

    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.post(
                url,
                json={"whatsapp_message_id": whatsapp_message_id},
                headers={"X-API-Key": settings.internal_api_key},
            )
            if response.status_code == 200:
                logger.debug(
                    "Typing indicator sent",
                    message_id=whatsapp_message_id[:20] if whatsapp_message_id else None,
                )
                return True
            else:
                logger.debug(
                    "Typing indicator request failed",
                    status=response.status_code,
                )
                return False
    except Exception as e:
        # Non-critical - don't log as error
        logger.debug(
            "Typing indicator request failed",
            error=str(e),
        )
        return False


@app.get("/api/session/{phone}", response_model=SessionStatus)
async def get_session_status(
    phone: str,
    x_api_key: str = Header(..., alias="X-API-Key"),
):
    """Get status of a specific session."""
    await verify_api_key(x_api_key)

    sessions = session_manager.get_all_sessions()
    for session in sessions:
        if session.phone == phone:
            return SessionStatus(
                phone=phone,
                active=True,
                session_id=session.session_id if session.session_id != "pending" else None,
                turn_count=session.turn_count,
                responding=session.is_responding,
            )

    return SessionStatus(phone=phone, active=False)


@app.delete("/api/session/{phone}")
async def close_session(
    phone: str,
    x_api_key: str = Header(..., alias="X-API-Key"),
):
    """Close a specific session."""
    await verify_api_key(x_api_key)

    await session_manager.cleanup_session(phone)
    return {"status": "closed", "phone": phone}


@app.get("/health", response_model=HealthResponse)
async def health_check():
    """Health check endpoint."""

    redis_ok = False
    db_ok = False

    try:
        await redis_client.ping()
        redis_ok = True
    except:
        pass

    db_ok = await check_database_connection()

    status = "healthy" if (redis_ok and db_ok) else "degraded"

    active_count = await session_manager.get_active_session_count() if session_manager else 0

    return HealthResponse(
        status=status,
        active_sessions=active_count,
        redis_connected=redis_ok,
        database_connected=db_ok,
    )


@app.get("/metrics", response_model=MetricsResponse)
async def get_metrics(x_api_key: str = Header(..., alias="X-API-Key")):
    """Get service metrics. Requires API key authentication."""
    await verify_api_key(x_api_key)

    active_count = await session_manager.get_active_session_count() if session_manager else 0

    return MetricsResponse(
        active_sessions=active_count,
        max_sessions=settings.max_concurrent_sessions,
        idle_timeout_minutes=settings.session_idle_timeout_minutes,
    )


@app.get("/metrics/teacher-ai")
async def get_teacher_ai_metrics(x_api_key: str = Header(..., alias="X-API-Key")):
    """
    Get Teacher AI specific metrics including concurrency status.
    Requires API key authentication.

    Returns:
        - limit: Maximum concurrent Claude CLI calls allowed
        - available: Number of available slots
        - in_use: Number of slots currently in use
    """
    await verify_api_key(x_api_key)

    if _teacher_ai_semaphore is None:
        return {"error": "Service not ready"}

    available = _teacher_ai_semaphore._value
    in_use = TEACHER_AI_CONCURRENCY - available

    return {
        "teacher_ai_concurrency": {
            "limit": TEACHER_AI_CONCURRENCY,
            "available": available,
            "in_use": in_use,
        },
        "active_sessions": await session_manager.get_active_session_count() if session_manager else 0,
    }


@app.get("/")
async def root():
    """Root endpoint."""
    return {
        "service": "CarbonCraft Claude Agent Service",
        "version": "1.0.0",
        "status": "running",
    }


@app.post("/api/teacher-ai/prompt")
async def teacher_ai_prompt(
    prompt: str = Body(...),
    system_prompt: Optional[str] = Body(None),
    model: str = Body("opus"),
    output_format: str = Body("json"),
    x_api_key: str = Header(..., alias="X-API-Key"),
):
    """
    Proxy endpoint for Teacher AI to use Claude CLI.

    This allows the backend to call Claude CLI indirectly via HTTP,
    since claude-agent has working authentication.

    Uses async subprocess to avoid blocking the event loop during
    long-running ULTRATHINK analysis (up to 15 minutes).

    Throttled by TEACHER_AI_CONCURRENCY semaphore to prevent overwhelming
    the Claude CLI with too many concurrent requests.
    """
    import json as json_lib

    # Validate API key (must match INTERNAL_API_KEY)
    expected_key = os.getenv("INTERNAL_API_KEY")
    if not expected_key or x_api_key != expected_key:
        raise HTTPException(status_code=401, detail="Invalid API key")

    # Check if we can acquire the semaphore (non-blocking check for observability)
    if _teacher_ai_semaphore is None:
        raise HTTPException(status_code=503, detail="Service not ready")

    # Log queue status
    available = _teacher_ai_semaphore._value
    logger.info(
        "Teacher AI request received",
        available_slots=available,
        max_slots=TEACHER_AI_CONCURRENCY,
        model=model
    )

    # Acquire semaphore (blocks if too many concurrent requests)
    async with _teacher_ai_semaphore:
        # Build Claude CLI command
        cmd = ["claude", "--model", model, "--print", "--no-session-persistence"]

        if system_prompt:
            cmd.extend(["--system-prompt", system_prompt])

        if output_format == "json":
            cmd.extend(["--output-format", "json"])

        cmd.append(prompt)

        try:
            # Execute Claude CLI using async subprocess (non-blocking)
            # This allows the event loop to handle other requests during long analysis
            process = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )

            try:
                # Wait for completion with 15-minute timeout for ULTRATHINK analysis
                stdout, stderr = await asyncio.wait_for(
                    process.communicate(),
                    timeout=900
                )
            except asyncio.TimeoutError:
                # Kill the process if it times out
                process.kill()
                await process.wait()
                return {
                    "success": False,
                    "error": "Claude CLI timed out after 900s"
                }

            if process.returncode != 0:
                return {
                    "success": False,
                    "error": f"Claude CLI failed: {stderr.decode()[:500]}"
                }

            response_text = stdout.decode().strip()

            # Try to parse as JSON if requested
            if output_format == "json":
                try:
                    # Strip markdown code block wrapping if present
                    json_text = response_text
                    if json_text.startswith("```json"):
                        # Remove ```json from start
                        json_text = json_text[7:]
                    elif json_text.startswith("```"):
                        # Remove ``` from start
                        json_text = json_text[3:]

                    # Remove trailing ```
                    if json_text.endswith("```"):
                        json_text = json_text[:-3]

                    json_text = json_text.strip()

                    response_data = json_lib.loads(json_text)

                    # DEBUG: Log parsed JSON structure
                    logger.debug(
                        "Teacher AI JSON parsed",
                        chars=len(json_text),
                        has_ultrathink="ultrathink_analysis" in response_data
                    )

                    return {
                        "success": True,
                        "response": response_data,
                        "raw_text": response_text
                    }
                except json_lib.JSONDecodeError as e:
                    # Return raw text if JSON parsing fails
                    return {
                        "success": True,
                        "response": response_text,
                        "parse_error": str(e)
                    }

            return {
                "success": True,
                "response": response_text
            }

        except Exception as e:
            logger.error("Teacher AI prompt failed", error=str(e))
            return {
                "success": False,
                "error": str(e)
            }
