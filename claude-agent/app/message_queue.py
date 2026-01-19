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
    ) -> None:
        """Add message to queue for batching."""

        message_data = {
            "content": content,
            "timestamp": datetime.now(timezone.utc).isoformat(),
            "whatsapp_msg_id": whatsapp_msg_id,
        }

        key = f"claude:queue:{phone}"

        # Add to list (LPUSH for newest first)
        await self.redis.lpush(key, json.dumps(message_data))

        # Set TTL (35 minutes)
        await self.redis.expire(key, 2100)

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

    def format_batch_for_claude(self, messages: List[dict]) -> str:
        """Format multiple messages into a single prompt for Claude."""

        if len(messages) == 0:
            return ""

        if len(messages) == 1:
            return messages[0]["content"]

        # Multiple messages - format clearly for Claude
        formatted_parts = ["Customer sent multiple messages:\n"]

        for i, msg in enumerate(messages, 1):
            formatted_parts.append(f"Message {i}: {msg['content']}")

        formatted_parts.append("\nPlease respond to all their questions/points in one reply.")

        return "\n".join(formatted_parts)

    async def clear_queue(self, phone: str) -> int:
        """Clear all queued messages for a phone. Returns count cleared."""
        key = f"claude:queue:{phone}"
        count = await self.redis.llen(key)
        await self.redis.delete(key)
        return count
