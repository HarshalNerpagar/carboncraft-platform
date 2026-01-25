"""
CarbonCraft Message Batch Processor Worker

Background worker that processes batched customer messages.
Runs continuously, checking for ready batches every second.

Features:
- Distributed processing with Redis-based locking
- Graceful shutdown handling
- Automatic retry on failures
- Heartbeat logging for monitoring
"""

import asyncio
import structlog
import httpx
from datetime import datetime, timezone
from typing import Optional

from app.core.config import settings
from app.core.database import async_session_maker
from app.services.message_batch_service import message_batch_service, MessageBatch


logger = structlog.get_logger(__name__)


class BatchProcessorWorker:
    """
    Background worker for processing message batches.

    The worker:
    1. Runs every CHECK_INTERVAL seconds
    2. Gets list of ready batches from Redis
    3. Acquires lock for each batch
    4. Processes batch by sending to Claude Agent
    5. Releases lock after processing
    """

    CHECK_INTERVAL = 1.0  # seconds between checks

    def __init__(self):
        self._running = False
        self._task: Optional[asyncio.Task] = None
        self._processed_count = 0
        self._error_count = 0
        self._last_check_time: Optional[datetime] = None

    @property
    def is_running(self) -> bool:
        """Check if worker is running."""
        return self._running

    async def start(self) -> None:
        """Start the batch processor worker."""
        if self._running:
            logger.warning("Batch processor worker already running")
            return

        self._running = True
        self._task = asyncio.create_task(self._run_loop())
        logger.info(
            "Batch processor worker started",
            check_interval=self.CHECK_INTERVAL,
            debounce_seconds=message_batch_service.debounce_seconds,
            max_wait_seconds=message_batch_service.max_wait_seconds,
        )

    async def stop(self) -> None:
        """Stop the batch processor worker gracefully."""
        if not self._running:
            return

        self._running = False

        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None

        logger.info(
            "Batch processor worker stopped",
            processed_count=self._processed_count,
            error_count=self._error_count,
        )

    async def _run_loop(self) -> None:
        """Main processing loop."""
        heartbeat_interval = 300  # Log heartbeat every 5 minutes
        last_heartbeat = 0

        while self._running:
            try:
                self._last_check_time = datetime.now(timezone.utc)

                # Process ready batches
                await self._process_ready_batches()

                # Periodic heartbeat logging
                now = datetime.now(timezone.utc).timestamp()
                if now - last_heartbeat >= heartbeat_interval:
                    last_heartbeat = now
                    stats = await message_batch_service.get_stats()
                    logger.info(
                        "Batch processor heartbeat",
                        processed_total=self._processed_count,
                        errors_total=self._error_count,
                        **stats,
                    )

            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(
                    "Error in batch processor loop",
                    error=str(e),
                )
                self._error_count += 1

            # Wait before next check
            await asyncio.sleep(self.CHECK_INTERVAL)

    async def _process_ready_batches(self) -> None:
        """Process all batches that are ready."""
        try:
            ready_conversations = await message_batch_service.get_ready_conversations()

            if not ready_conversations:
                return

            logger.debug(
                "Found ready batches",
                count=len(ready_conversations),
            )

            for conv_id in ready_conversations:
                try:
                    await self._process_single_batch(conv_id)
                except Exception as e:
                    logger.error(
                        "Failed to process batch",
                        error=str(e),
                        conversation_id=conv_id,
                    )
                    self._error_count += 1

        except Exception as e:
            logger.error("Failed to get ready batches", error=str(e))

    async def _process_single_batch(self, conversation_id: str) -> None:
        """Process a single message batch."""
        # Try to acquire lock
        if not await message_batch_service.acquire_lock(conversation_id):
            logger.debug(
                "Batch already being processed",
                conversation_id=conversation_id,
            )
            return

        try:
            # Check if AI is still enabled
            ai_enabled = await message_batch_service.is_ai_enabled_for_conversation(
                conversation_id
            )

            if not ai_enabled:
                logger.info(
                    "Skipping batch - AI disabled for conversation",
                    conversation_id=conversation_id,
                )
                # Clean up the batch
                await message_batch_service.get_batch(conversation_id)
                return

            # Get the batch
            batch = await message_batch_service.get_batch(conversation_id)

            if not batch or not batch.messages:
                logger.debug(
                    "No messages in batch",
                    conversation_id=conversation_id,
                )
                return

            # Send to Claude Agent
            success = await self._send_batch_to_claude_agent(batch)

            if success:
                self._processed_count += 1
                logger.info(
                    "Batch processed successfully",
                    conversation_id=conversation_id,
                    message_count=len(batch.messages),
                    phone=batch.phone[-4:] if batch.phone else "????",
                )
            else:
                self._error_count += 1
                logger.error(
                    "Failed to send batch to Claude Agent",
                    conversation_id=conversation_id,
                )

        finally:
            # Always release lock
            await message_batch_service.release_lock(conversation_id)

    async def _send_batch_to_claude_agent(self, batch: MessageBatch) -> bool:
        """
        Send batched messages to Claude Agent service.

        The Claude Agent service handles:
        - Claude SDK session management
        - AI response generation
        - Sending response back via internal API
        """
        try:
            # Normalize phone to 10-digit format
            phone_normalized = ''.join(c for c in batch.phone if c.isdigit())[-10:]

            payload = {
                "phone": phone_normalized,
                "content": batch.formatted_content,
                "customer_id": batch.customer_id,
                "conversation_id": batch.conversation_id,
                "customer_name": batch.customer_name,
                "whatsapp_message_id": f"batch_{datetime.now(timezone.utc).timestamp()}",
            }

            # Include first media URL if present
            if batch.first_media_url:
                payload["media_url"] = batch.first_media_url

            # Include first WhatsApp message ID for typing indicator
            if batch.first_whatsapp_message_id:
                payload["last_whatsapp_message_id"] = batch.first_whatsapp_message_id

            async with httpx.AsyncClient(timeout=10.0) as client:
                response = await client.post(
                    f"{settings.claude_agent_url}/api/message",
                    json=payload,
                    headers={"X-API-Key": settings.internal_api_key},
                )

                if response.status_code == 200:
                    result = response.json()
                    logger.info(
                        "Batch sent to Claude Agent service",
                        conversation_id=batch.conversation_id,
                        phone=phone_normalized[-4:],
                        status=result.get("status"),
                        message_count=len(batch.messages),
                    )
                    return True
                else:
                    logger.error(
                        "Claude Agent service returned error",
                        status_code=response.status_code,
                        body=response.text[:500],
                        conversation_id=batch.conversation_id,
                    )
                    return False

        except httpx.TimeoutException:
            logger.warning(
                "Claude Agent service timeout",
                conversation_id=batch.conversation_id,
            )
            return False
        except httpx.ConnectError:
            logger.warning(
                "Claude Agent service not available",
                conversation_id=batch.conversation_id,
            )
            return False
        except Exception as e:
            logger.error(
                "Failed to send batch to Claude Agent",
                error=str(e),
                conversation_id=batch.conversation_id,
            )
            return False

    async def get_status(self) -> dict:
        """Get worker status for monitoring."""
        return {
            "running": self._running,
            "processed_count": self._processed_count,
            "error_count": self._error_count,
            "last_check_time": self._last_check_time.isoformat() if self._last_check_time else None,
            "batch_service_stats": await message_batch_service.get_stats(),
        }


# Singleton instance
batch_processor_worker = BatchProcessorWorker()
