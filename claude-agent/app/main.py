"""Claude Agent Service - FastAPI Application."""

import asyncio
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

import httpx
import redis.asyncio as redis
import structlog
from fastapi import BackgroundTasks, FastAPI, Header, HTTPException
from pydantic import BaseModel

from .cleanup_worker import CleanupWorker
from .config import settings
from .database import check_database_connection
from .message_queue import MessageQueue
from .cli_session_manager import CLISessionManager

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


@asynccontextmanager
async def lifespan(app: FastAPI):
    """Application lifespan handler."""
    global redis_client, session_manager, message_queue, cleanup_worker

    logger.info("Starting Claude Agent Service...")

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

    logger.info(
        "Claude Agent Service started",
        max_sessions=settings.max_concurrent_sessions,
        idle_timeout_min=settings.session_idle_timeout_minutes,
    )

    yield

    # Shutdown
    logger.info("Shutting down Claude Agent Service...")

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

    # Check if session is currently responding
    is_responding = session_manager.is_session_responding(request.phone)

    if is_responding:
        # Queue message for batching (note: media not queued, only text)
        await message_queue.queue_message(
            phone=request.phone,
            content=request.content,
            whatsapp_msg_id=request.whatsapp_message_id,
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
    )

    return MessageResponse(status="processing", message="Message being processed")


async def process_message(
    phone: str,
    content: str,
    customer_id: UUID,
    conversation_id: UUID,
    customer_name: Optional[str],
    media_url: Optional[str] = None,
):
    """Process message through Claude session."""

    try:
        # Get or create session
        session = await session_manager.get_or_create_session(
            phone=phone,
            customer_id=customer_id,
            conversation_id=conversation_id,
            customer_name=customer_name,
        )

        # Check for queued messages to batch
        queued = await message_queue.get_batched_messages(phone, wait_for_more=True)

        # Prepare message content
        if queued:
            # Include current message and queued ones
            all_messages = [{"content": content, "timestamp": datetime.now(timezone.utc).isoformat()}]
            all_messages.extend(queued)
            final_content = message_queue.format_batch_for_claude(all_messages)
        else:
            final_content = content

        logger.info(
            "Processing message",
            phone=phone[-4:],
            batched_count=len(queued) + 1 if queued else 1,
            session_id=session.session_id[:8] if session.session_id and session.session_id != "pending" else "new",
        )

        # Generate response
        full_response = ""
        async for chunk in session_manager.send_message(phone, final_content, media_url=media_url):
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


async def send_whatsapp_via_backend(
    phone: str,
    message: str,
    conversation_id: UUID,
    customer_id: UUID,
):
    """Send WhatsApp message via backend internal API."""

    url = f"{settings.backend_url}/api/internal/send-whatsapp"

    try:
        async with httpx.AsyncClient(timeout=30.0) as client:
            response = await client.post(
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
            "Failed to send via backend",
            phone=phone[-4:],
            error=str(e),
        )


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
async def get_metrics():
    """Get service metrics."""
    active_count = await session_manager.get_active_session_count() if session_manager else 0

    return MetricsResponse(
        active_sessions=active_count,
        max_sessions=settings.max_concurrent_sessions,
        idle_timeout_minutes=settings.session_idle_timeout_minutes,
    )


@app.get("/")
async def root():
    """Root endpoint."""
    return {
        "service": "CarbonCraft Claude Agent Service",
        "version": "1.0.0",
        "status": "running",
    }
