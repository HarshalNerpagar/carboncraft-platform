"""
CarbonCraft Message Batch Service

Redis-backed message batching for handling rapid customer messages.
When customers send multiple messages in quick succession, this service
batches them together and sends a single request to Claude Agent.

Hybrid Debounce Approach:
1. First message: Queue it and start a debounce timer
2. Subsequent messages: Add to queue and reset timer
3. Timer expires: Batch all messages and process
4. Max wait cap: Never wait more than max_wait_seconds from first message
"""

import json
import structlog
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import List, Optional
from uuid import UUID

import redis.asyncio as redis

from app.core.config import settings


logger = structlog.get_logger(__name__)


@dataclass
class QueuedMessage:
    """A single message in the batch queue."""
    content: str
    timestamp: str
    message_type: str
    media_url: Optional[str] = None
    whatsapp_message_id: Optional[str] = None  # Actual Meta WhatsApp message ID for typing indicator


@dataclass
class MessageBatch:
    """A batch of messages ready for processing."""
    conversation_id: str
    phone: str
    customer_id: str
    customer_name: str
    messages: List[QueuedMessage]
    first_message_time: float  # epoch timestamp

    @property
    def formatted_content(self) -> str:
        """Format messages for Claude, similar to claude-agent's format_batch_for_claude."""
        if len(self.messages) == 0:
            return ""

        if len(self.messages) == 1:
            return self.messages[0].content

        # Multiple messages - format clearly for Claude
        formatted_parts = ["Customer sent multiple messages:\n"]

        for i, msg in enumerate(self.messages, 1):
            content = msg.content
            # Note if message had media
            if msg.media_url:
                if i == 1:
                    content += " [+ attached image shown below]"
                else:
                    content += " [+ attached media]"
            formatted_parts.append(f"Message {i}: {content}")

        formatted_parts.append("\nPlease respond to all their questions/points in one reply.")

        return "\n".join(formatted_parts)

    @property
    def first_media_url(self) -> Optional[str]:
        """Get first media URL (Claude can only process one image per turn)."""
        for msg in self.messages:
            if msg.media_url:
                return msg.media_url
        return None

    @property
    def first_whatsapp_message_id(self) -> Optional[str]:
        """Get first WhatsApp message ID for typing indicator."""
        if self.messages:
            return self.messages[0].whatsapp_message_id
        return None


@dataclass
class BatchStatus:
    """Status after adding a message to the batch."""
    queued: bool
    queue_length: int
    should_process_immediately: bool = False
    reason: Optional[str] = None


class MessageBatchService:
    """
    Service for batching rapid customer messages.

    Redis Key Structure:
    - msgbatch:queue:{conversation_id}     # LIST: Queued messages (JSON)
    - msgbatch:timer:{conversation_id}     # STRING: When batch should process (epoch)
    - msgbatch:first:{conversation_id}     # STRING: When first message arrived (epoch)
    - msgbatch:lock:{conversation_id}      # STRING: Processing lock (SETNX)
    - msgbatch:meta:{conversation_id}      # HASH: phone, customer_id, customer_name

    All keys have TTL of 120 seconds for auto-cleanup.
    """

    # Redis key prefixes
    QUEUE_KEY = "msgbatch:queue:{}"
    TIMER_KEY = "msgbatch:timer:{}"
    FIRST_MSG_KEY = "msgbatch:first:{}"
    LOCK_KEY = "msgbatch:lock:{}"
    META_KEY = "msgbatch:meta:{}"
    READY_SET = "msgbatch:ready"  # SET of conversation_ids ready to process

    # Key TTL (2 minutes - auto-cleanup orphaned batches)
    KEY_TTL_SECONDS = 120

    # Lock TTL (30 seconds - prevent stuck locks)
    LOCK_TTL_SECONDS = 30

    # Max content length before immediate processing
    MAX_BATCH_CONTENT_LENGTH = 10000

    def __init__(self):
        self._redis_client: Optional[redis.Redis] = None
        self._redis_available: Optional[bool] = None

    async def _get_redis(self) -> Optional[redis.Redis]:
        """Get Redis client, initializing if needed."""
        if self._redis_available is False:
            return None

        if self._redis_client is None:
            try:
                self._redis_client = redis.from_url(
                    settings.redis_url,
                    encoding="utf-8",
                    decode_responses=True,
                )
                await self._redis_client.ping()
                self._redis_available = True
                logger.info("Redis connected for message batch service")
            except Exception as e:
                logger.warning(
                    "Redis unavailable for message batching, batching disabled",
                    error=str(e),
                )
                self._redis_available = False
                self._redis_client = None
                return None

        return self._redis_client

    @property
    def debounce_seconds(self) -> int:
        """Get debounce time from settings."""
        return getattr(settings, 'message_batch_debounce_seconds', 10)

    @property
    def max_wait_seconds(self) -> int:
        """Get max wait time from settings."""
        return getattr(settings, 'message_batch_max_wait_seconds', 30)

    @property
    def is_enabled(self) -> bool:
        """Check if batching is enabled."""
        return getattr(settings, 'message_batch_enabled', True)

    async def add_message(
        self,
        conversation_id: UUID,
        phone: str,
        content: str,
        customer_id: UUID,
        customer_name: str,
        message_type: str,
        media_url: Optional[str] = None,
        whatsapp_message_id: Optional[str] = None,
    ) -> BatchStatus:
        """
        Add a message to the batch queue.

        Args:
            conversation_id: Conversation UUID
            phone: Customer phone number
            content: Message text content
            customer_id: Customer UUID
            customer_name: Customer name for context
            message_type: Type of message (text, image, etc.)
            media_url: Optional media URL
            whatsapp_message_id: Actual Meta WhatsApp message ID (wamid.xxx) for typing indicator

        Returns:
            BatchStatus with queue information
        """
        if not self.is_enabled:
            return BatchStatus(
                queued=False,
                queue_length=0,
                should_process_immediately=True,
                reason="Batching disabled",
            )

        redis_client = await self._get_redis()
        if not redis_client:
            return BatchStatus(
                queued=False,
                queue_length=0,
                should_process_immediately=True,
                reason="Redis unavailable",
            )

        conv_id_str = str(conversation_id)
        now = datetime.now(timezone.utc).timestamp()

        # Create message data
        message_data = {
            "content": content,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "message_type": message_type,
            "media_url": media_url,
            "whatsapp_message_id": whatsapp_message_id,
        }

        try:
            pipe = redis_client.pipeline()

            # Add message to queue
            queue_key = self.QUEUE_KEY.format(conv_id_str)
            pipe.rpush(queue_key, json.dumps(message_data))
            pipe.expire(queue_key, self.KEY_TTL_SECONDS)

            # Store metadata (phone, customer info)
            meta_key = self.META_KEY.format(conv_id_str)
            pipe.hset(meta_key, mapping={
                "phone": phone,
                "customer_id": str(customer_id),
                "customer_name": customer_name or "",
            })
            pipe.expire(meta_key, self.KEY_TTL_SECONDS)

            # Check if this is the first message (set first message timestamp)
            first_msg_key = self.FIRST_MSG_KEY.format(conv_id_str)

            # Execute pipeline
            await pipe.execute()

            # Set first message timestamp if not already set
            first_msg_time = await redis_client.get(first_msg_key)
            if not first_msg_time:
                await redis_client.setex(first_msg_key, self.KEY_TTL_SECONDS, str(now))
                first_msg_time = now
            else:
                first_msg_time = float(first_msg_time)

            # Calculate when batch should be processed
            # Timer = min(now + debounce, first_msg + max_wait)
            debounce_deadline = now + self.debounce_seconds
            max_wait_deadline = first_msg_time + self.max_wait_seconds
            process_at = min(debounce_deadline, max_wait_deadline)

            # Update timer
            timer_key = self.TIMER_KEY.format(conv_id_str)
            await redis_client.setex(timer_key, self.KEY_TTL_SECONDS, str(process_at))

            # Add to ready set (worker will check timer)
            await redis_client.sadd(self.READY_SET, conv_id_str)

            # Get queue length
            queue_length = await redis_client.llen(queue_key)

            # Check if we should process immediately (content too long)
            total_content = content
            if queue_length > 1:
                # Approximate total content length
                all_messages = await redis_client.lrange(queue_key, 0, -1)
                total_content = "".join(
                    json.loads(m).get("content", "") for m in all_messages
                )

            should_process_now = len(total_content) > self.MAX_BATCH_CONTENT_LENGTH

            logger.info(
                "Message added to batch queue",
                conversation_id=conv_id_str,
                phone=phone[-4:],
                queue_length=queue_length,
                process_at=datetime.fromtimestamp(process_at, tz=timezone.utc).isoformat(),
                first_msg_age=round(now - first_msg_time, 1),
            )

            return BatchStatus(
                queued=True,
                queue_length=queue_length,
                should_process_immediately=should_process_now,
                reason="Content exceeds max length" if should_process_now else None,
            )

        except Exception as e:
            logger.error(
                "Failed to add message to batch queue",
                error=str(e),
                conversation_id=conv_id_str,
            )
            return BatchStatus(
                queued=False,
                queue_length=0,
                should_process_immediately=True,
                reason=f"Error: {str(e)}",
            )

    async def get_ready_conversations(self) -> List[str]:
        """
        Get list of conversation IDs that have batches ready to process.

        A batch is ready when:
        1. Timer has expired (now >= process_at)
        2. OR max wait time exceeded (now >= first_msg + max_wait)
        """
        redis_client = await self._get_redis()
        if not redis_client:
            return []

        try:
            # Get all pending conversations
            pending = await redis_client.smembers(self.READY_SET)
            if not pending:
                return []

            ready = []
            now = datetime.now(timezone.utc).timestamp()

            for conv_id in pending:
                timer_key = self.TIMER_KEY.format(conv_id)
                process_at = await redis_client.get(timer_key)

                if process_at is None:
                    # No timer means orphaned entry, clean up
                    await redis_client.srem(self.READY_SET, conv_id)
                    continue

                if now >= float(process_at):
                    ready.append(conv_id)

            return ready

        except Exception as e:
            logger.error("Failed to get ready conversations", error=str(e))
            return []

    async def acquire_lock(self, conversation_id: str) -> bool:
        """
        Acquire processing lock for a conversation.

        Uses SETNX for distributed locking.
        Returns True if lock acquired, False if already locked.
        """
        redis_client = await self._get_redis()
        if not redis_client:
            return False

        try:
            lock_key = self.LOCK_KEY.format(conversation_id)
            # SETNX with expiry
            acquired = await redis_client.set(
                lock_key,
                datetime.now(timezone.utc).isoformat(),
                nx=True,
                ex=self.LOCK_TTL_SECONDS,
            )
            return bool(acquired)
        except Exception as e:
            logger.error(
                "Failed to acquire batch lock",
                error=str(e),
                conversation_id=conversation_id,
            )
            return False

    async def release_lock(self, conversation_id: str) -> None:
        """Release processing lock for a conversation."""
        redis_client = await self._get_redis()
        if not redis_client:
            return

        try:
            lock_key = self.LOCK_KEY.format(conversation_id)
            await redis_client.delete(lock_key)
        except Exception as e:
            logger.warning(
                "Failed to release batch lock",
                error=str(e),
                conversation_id=conversation_id,
            )

    async def get_batch(self, conversation_id: str) -> Optional[MessageBatch]:
        """
        Get and clear the message batch for a conversation.

        This atomically retrieves all messages and clears the queue.
        Should only be called after acquiring the lock.
        """
        redis_client = await self._get_redis()
        if not redis_client:
            return None

        try:
            queue_key = self.QUEUE_KEY.format(conversation_id)
            meta_key = self.META_KEY.format(conversation_id)
            first_msg_key = self.FIRST_MSG_KEY.format(conversation_id)
            timer_key = self.TIMER_KEY.format(conversation_id)

            # Get all data atomically using pipeline
            pipe = redis_client.pipeline()
            pipe.lrange(queue_key, 0, -1)  # Get all messages
            pipe.hgetall(meta_key)  # Get metadata
            pipe.get(first_msg_key)  # Get first message time
            results = await pipe.execute()

            messages_json = results[0]
            meta = results[1]
            first_msg_time = results[2]

            if not messages_json:
                # No messages in queue
                await self._cleanup_conversation(conversation_id)
                return None

            # Parse messages
            messages = []
            for msg_json in messages_json:
                data = json.loads(msg_json)
                messages.append(QueuedMessage(
                    content=data.get("content", ""),
                    timestamp=data.get("timestamp", ""),
                    message_type=data.get("message_type", "text"),
                    media_url=data.get("media_url"),
                    whatsapp_message_id=data.get("whatsapp_message_id"),
                ))

            # Clear the queue and cleanup
            await self._cleanup_conversation(conversation_id)

            return MessageBatch(
                conversation_id=conversation_id,
                phone=meta.get("phone", ""),
                customer_id=meta.get("customer_id", ""),
                customer_name=meta.get("customer_name", ""),
                messages=messages,
                first_message_time=float(first_msg_time) if first_msg_time else 0,
            )

        except Exception as e:
            logger.error(
                "Failed to get batch",
                error=str(e),
                conversation_id=conversation_id,
            )
            return None

    async def _cleanup_conversation(self, conversation_id: str) -> None:
        """Clean up all Redis keys for a conversation."""
        redis_client = await self._get_redis()
        if not redis_client:
            return

        try:
            pipe = redis_client.pipeline()
            pipe.delete(self.QUEUE_KEY.format(conversation_id))
            pipe.delete(self.META_KEY.format(conversation_id))
            pipe.delete(self.FIRST_MSG_KEY.format(conversation_id))
            pipe.delete(self.TIMER_KEY.format(conversation_id))
            pipe.srem(self.READY_SET, conversation_id)
            await pipe.execute()
        except Exception as e:
            logger.warning(
                "Failed to cleanup conversation batch data",
                error=str(e),
                conversation_id=conversation_id,
            )

    async def is_ai_enabled_for_conversation(self, conversation_id: str) -> bool:
        """
        Check if AI is still enabled for this conversation.

        Used before processing to avoid processing batches for
        conversations where AI has been disabled.
        """
        from app.core.database import async_session_maker
        from app.models.conversation import Conversation
        from sqlalchemy import select

        try:
            async with async_session_maker() as db:
                result = await db.execute(
                    select(Conversation.ai_handled).where(
                        Conversation.id == conversation_id
                    )
                )
                ai_handled = result.scalar_one_or_none()
                return bool(ai_handled)
        except Exception as e:
            logger.warning(
                "Failed to check AI enabled status",
                error=str(e),
                conversation_id=conversation_id,
            )
            # Default to True to avoid dropping messages
            return True

    async def get_stats(self) -> dict:
        """Get statistics about the batch service."""
        redis_client = await self._get_redis()

        stats = {
            "enabled": self.is_enabled,
            "debounce_seconds": self.debounce_seconds,
            "max_wait_seconds": self.max_wait_seconds,
            "redis_available": self._redis_available,
        }

        if redis_client:
            try:
                pending_count = await redis_client.scard(self.READY_SET)
                stats["pending_batches"] = pending_count
            except Exception as e:
                stats["redis_error"] = str(e)

        return stats


# Singleton instance
message_batch_service = MessageBatchService()
