"""Redis-based message queue for batching customer messages."""

import asyncio
import json
import structlog
from datetime import datetime, timezone
from typing import List, Optional

import redis.asyncio as redis

from .config import settings

logger = structlog.get_logger(__name__)


class MessageQueue:
    """Queue and batch messages while Claude is responding."""

    def __init__(self, redis_client: redis.Redis):
        self.redis = redis_client
        self.batch_wait_ms = settings.message_batch_wait_ms

    async def queue_message(
        self,
        phone: str,
        content: str,
        whatsapp_msg_id: str,
        media_url: Optional[str] = None,
        customer_id: Optional[str] = None,
        conversation_id: Optional[str] = None,
    ) -> None:
        """
        Add message to queue for batching.

        Args:
            phone: Customer phone number
            content: Message text content
            whatsapp_msg_id: WhatsApp message ID for deduplication
            media_url: Optional media URL (e.g., "local:image.jpg")
            customer_id: Customer UUID for context preservation
            conversation_id: Conversation UUID for context preservation
        """

        message_data = {
            "content": content,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "whatsapp_msg_id": whatsapp_msg_id,
            "media_url": media_url,  # Store media reference
            "customer_id": customer_id,  # Preserve customer context
            "conversation_id": conversation_id,  # Preserve conversation context
        }

        key = f"claude:queue:{phone}"

        # Add to list (LPUSH for newest first)
        await self.redis.lpush(key, json.dumps(message_data))

        # Set TTL to session timeout + 10 min buffer (ensures queue outlives session)
        queue_ttl = (settings.session_idle_timeout_minutes + 10) * 60
        await self.redis.expire(key, queue_ttl)

        logger.info(
            "Message queued for batching",
            phone=phone[-4:],
            queue_length=await self.redis.llen(key),
        )

    async def get_batched_messages(
        self,
        phone: str,
        wait_for_more: bool = True,
    ) -> List[dict]:
        """Get all queued messages, optionally waiting for more."""

        key = f"claude:queue:{phone}"
        messages = []

        # Get all current messages (RPOP for oldest first)
        while True:
            msg_json = await self.redis.rpop(key)
            if not msg_json:
                break
            messages.append(json.loads(msg_json))

        if wait_for_more and messages:
            # Wait for potential rapid follow-up messages
            await asyncio.sleep(self.batch_wait_ms / 1000)

            # Check for new messages
            while True:
                msg_json = await self.redis.rpop(key)
                if not msg_json:
                    break
                messages.append(json.loads(msg_json))

        # Sort by timestamp (oldest first)
        messages.sort(key=lambda m: m["timestamp"])

        if messages:
            logger.info(
                "Retrieved batched messages",
                phone=phone[-4:],
                count=len(messages),
            )

        return messages

    async def has_queued_messages(self, phone: str) -> bool:
        """Check if there are queued messages for a phone."""
        key = f"claude:queue:{phone}"
        length = await self.redis.llen(key)
        return length > 0

    def format_batch_for_claude(self, messages: List[dict]) -> tuple[str, Optional[str]]:
        """
        Format multiple messages into a single prompt for Claude.

        Args:
            messages: List of queued message dicts

        Returns:
            Tuple of (formatted_content, first_media_url)
            - formatted_content: Combined text from all messages
            - first_media_url: First media URL found (Claude can only process one image per turn)
        """

        if len(messages) == 0:
            return "", None

        # Extract first media URL from batch (Claude can only process one per turn)
        first_media = None
        for msg in messages:
            if msg.get("media_url"):
                first_media = msg["media_url"]
                break

        if len(messages) == 1:
            return messages[0]["content"], first_media

        # Multiple messages - format clearly for Claude
        formatted_parts = ["Customer sent multiple messages:\n"]

        for i, msg in enumerate(messages, 1):
            content = msg["content"]
            # Note if message had media
            if msg.get("media_url"):
                if msg["media_url"] == first_media:
                    content += " [+ attached image shown below]"
                else:
                    content += " [+ attached image - see first image]"
            formatted_parts.append(f"Message {i}: {content}")

        formatted_parts.append("\nPlease respond to all their questions/points in one reply.")

        return "\n".join(formatted_parts), first_media

    async def clear_queue(self, phone: str) -> int:
        """Clear all queued messages for a phone. Returns count cleared."""
        key = f"claude:queue:{phone}"
        count = await self.redis.llen(key)
        await self.redis.delete(key)
        return count

    async def get_all_queued_phones(self) -> List[str]:
        """
        Get all phone numbers that have queued messages.

        Used by the queue consumer worker to find idle sessions
        with pending messages.

        Returns:
            List of phone numbers with queued messages
        """
        # Scan for all queue keys
        keys = []
        cursor = 0
        while True:
            cursor, batch = await self.redis.scan(cursor, match="claude:queue:*", count=100)
            keys.extend(batch)
            if cursor == 0:
                break

        # Extract phone numbers from keys
        phones = []
        for key in keys:
            # key format: "claude:queue:9876543210"
            if isinstance(key, bytes):
                key = key.decode()
            phone = key.replace("claude:queue:", "")
            phones.append(phone)

        return phones
