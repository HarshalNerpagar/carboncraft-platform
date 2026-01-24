"""
Queue Consumer Worker for Claude Agent.

Background worker that monitors for queued messages on idle sessions
and processes them to prevent message loss.

This solves the issue where messages queued during an active response
would be stuck indefinitely if no new messages arrived to trigger consumption.
"""

import asyncio
from typing import Optional, Callable, Awaitable

import structlog

from .message_queue import MessageQueue
from .cli_session_manager import CLISessionManager

logger = structlog.get_logger(__name__)


class QueueConsumerWorker:
    """
    Background worker to drain queued messages when sessions become idle.

    Runs a periodic loop that:
    1. Finds all phones with queued messages
    2. Checks if the corresponding session is no longer responding
    3. If not responding, processes the queued messages

    This prevents the "stuck queue" problem where messages sent during
    an active response would never be processed.
    """

    def __init__(
        self,
        session_manager: CLISessionManager,
        message_queue: MessageQueue,
        process_callback: Callable[..., Awaitable[None]],
        check_interval: float = 5.0,
    ):
        """
        Initialize the queue consumer worker.

        Args:
            session_manager: Session manager for lock checking
            message_queue: Message queue for retrieving messages
            process_callback: Async callback to process batched messages.
                             Signature: (phone, content, media_url, session) -> None
            check_interval: Seconds between queue checks (default 5s)
        """
        self.session_manager = session_manager
        self.message_queue = message_queue
        self.process_callback = process_callback
        self.check_interval = check_interval
        self._running = False
        self._task: Optional[asyncio.Task] = None

    async def start(self):
        """Start the worker."""
        if self._running:
            logger.warning("Queue consumer worker already running")
            return

        self._running = True
        self._task = asyncio.create_task(self._consume_loop())
        logger.info("Queue consumer worker started", check_interval=self.check_interval)

    async def stop(self):
        """Stop the worker gracefully."""
        if not self._running:
            return

        self._running = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
        logger.info("Queue consumer worker stopped")

    async def _consume_loop(self):
        """Main loop to check for queued messages on idle sessions."""
        while self._running:
            try:
                await self._check_and_process_queues()
            except Exception as e:
                logger.error(
                    "Queue consumer error",
                    error=str(e),
                )

            await asyncio.sleep(self.check_interval)

    async def _check_and_process_queues(self):
        """Check all queues and process messages for idle sessions."""
        # Get all phones with queued messages
        phones = await self.message_queue.get_all_queued_phones()

        if not phones:
            return

        logger.debug("Checking queues for idle sessions", queue_count=len(phones))

        for phone in phones:
            try:
                # Check if session is NOT responding (using distributed lock)
                is_responding = await self.session_manager.is_session_responding_distributed(phone)

                if not is_responding:
                    # Session is idle - process queued messages
                    await self._process_queued_for_phone(phone)

            except Exception as e:
                logger.error(
                    "Error processing queue for phone",
                    phone=phone[-4:],
                    error=str(e),
                )

    async def _process_queued_for_phone(self, phone: str):
        """
        Process queued messages for a specific phone.

        Retrieves all queued messages, formats them, and triggers
        the processing callback with full customer context.
        """
        # Get queued messages (don't wait for more - we want to process now)
        queued = await self.message_queue.get_batched_messages(phone, wait_for_more=False)

        if not queued:
            return

        logger.info(
            "Processing queued messages for idle session",
            phone=phone[-4:],
            message_count=len(queued),
        )

        # Extract customer context from first queued message (all should have same context)
        first_msg = queued[0]
        customer_id = first_msg.get("customer_id")
        conversation_id = first_msg.get("conversation_id")

        # Format the batch
        content, media_url = self.message_queue.format_batch_for_claude(queued)

        if not content:
            logger.warning("Empty content from queued messages", phone=phone[-4:])
            return

        # Get or restore session with customer context
        from uuid import UUID
        session = await self.session_manager.get_or_create_session(
            phone=phone,
            customer_id=UUID(customer_id) if customer_id else None,
            conversation_id=UUID(conversation_id) if conversation_id else None,
        )

        # Trigger processing via callback
        # This creates an async task so we don't block the worker loop
        asyncio.create_task(
            self._safe_process(phone, content, media_url, session)
        )

    async def _safe_process(self, phone: str, content: str, media_url: Optional[str], session):
        """
        Safely process queued messages with error handling.

        Wraps the process callback to catch and log any errors.
        """
        try:
            await self.process_callback(
                phone=phone,
                content=content,
                media_url=media_url,
                session=session,
            )
            logger.info(
                "Successfully processed queued messages",
                phone=phone[-4:],
            )
        except Exception as e:
            logger.error(
                "Failed to process queued messages",
                phone=phone[-4:],
                error=str(e),
            )
