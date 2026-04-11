"""
CarbonCraft Message Deduplication Service

Provides intelligent deduplication for incoming messages to prevent:
- Duplicate webhook deliveries (Meta retries use the same message ID)
- Retry-induced duplicates

Uses WhatsApp message ID deduplication (2 layers):
1. Redis cache lookup on whatsapp_message_id (fast path)
2. Database lookup on whatsapp_message_id (fallback if Redis is down)

Content-based dedup (layers 3-4) was DISABLED because it caused false
positives: a customer sending "Yes" twice within 30 seconds would have
the second message silently dropped. Meta webhook retries always reuse
the same message ID, so layers 1-2 are sufficient.
"""

import hashlib
import structlog
from datetime import datetime, timezone, timedelta
from typing import Optional
from uuid import UUID

import redis.asyncio as redis
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.models.message import Message


logger = structlog.get_logger(__name__)


class DeduplicationResult:
    """Result of deduplication check."""

    def __init__(
        self,
        is_duplicate: bool,
        reason: Optional[str] = None,
        existing_message_id: Optional[UUID] = None,
        duplicate_type: Optional[str] = None,
    ):
        self.is_duplicate = is_duplicate
        self.reason = reason
        self.existing_message_id = existing_message_id
        self.duplicate_type = duplicate_type  # 'exact', 'near', 'content_hash'

    def __bool__(self):
        return self.is_duplicate


class MessageDeduplicationService:
    """
    Service for detecting and preventing duplicate messages.

    Deduplication strategy:
    1. Redis cache check on whatsapp_message_id (fast path, distributed)
    2. Database check on whatsapp_message_id (fallback when Redis is down)

    Content-based dedup was disabled -- see module docstring for details.
    """

    # Time window for near-duplicate detection (seconds)
    NEAR_DUPLICATE_WINDOW_SECONDS = 30

    # Redis key prefixes
    REDIS_PREFIX_MSG_ID = "dedup:msg:"
    REDIS_PREFIX_CONTENT = "dedup:content:"

    # Cache TTL (5 minutes)
    CACHE_TTL_SECONDS = 300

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
                logger.info("Redis connected for deduplication service")
            except Exception as e:
                logger.warning(
                    "Redis unavailable for deduplication, falling back to DB only",
                    error=str(e),
                )
                self._redis_available = False
                self._redis_client = None
                return None

        return self._redis_client

    def _compute_content_hash(
        self,
        content: str,
        conversation_id: UUID,
        sender_type: str,
    ) -> str:
        """
        Compute a hash for message content.

        Includes conversation_id and sender_type to avoid
        cross-conversation false positives.
        """
        normalized = content.strip().lower()
        hash_input = f"{conversation_id}:{sender_type}:{normalized}"
        return hashlib.sha256(hash_input.encode()).hexdigest()[:32]

    async def check_duplicate(
        self,
        db: AsyncSession,
        whatsapp_message_id: Optional[str],
        conversation_id: UUID,
        content: str,
        sender_type: str,
    ) -> DeduplicationResult:
        """
        Check if a message is a duplicate.

        Args:
            db: Database session
            whatsapp_message_id: WhatsApp's message ID (primary dedup key)
            conversation_id: Conversation the message belongs to
            content: Message content
            sender_type: Type of sender (customer, ai, agent)

        Returns:
            DeduplicationResult indicating if message is a duplicate
        """
        redis_client = await self._get_redis()

        # 1. Fast path: Check Redis cache for whatsapp_message_id
        if whatsapp_message_id:
            if redis_client:
                try:
                    cached = await redis_client.get(
                        f"{self.REDIS_PREFIX_MSG_ID}{whatsapp_message_id}"
                    )
                    if cached:
                        logger.debug(
                            "Duplicate detected in Redis cache",
                            whatsapp_message_id=whatsapp_message_id,
                        )
                        return DeduplicationResult(
                            is_duplicate=True,
                            reason="Message ID found in Redis cache",
                            duplicate_type="exact_cache",
                        )
                except Exception as e:
                    logger.warning("Redis check failed", error=str(e))

            # Check database for whatsapp_message_id
            existing = await db.execute(
                select(Message).where(
                    Message.whatsapp_message_id == whatsapp_message_id
                ).limit(1)
            )
            existing_msg = existing.scalar_one_or_none()

            if existing_msg:
                logger.info(
                    "Duplicate detected in database",
                    whatsapp_message_id=whatsapp_message_id,
                    existing_message_id=str(existing_msg.id),
                )
                # Add to Redis cache for faster future lookups
                if redis_client:
                    try:
                        await redis_client.setex(
                            f"{self.REDIS_PREFIX_MSG_ID}{whatsapp_message_id}",
                            self.CACHE_TTL_SECONDS,
                            str(existing_msg.id),
                        )
                    except Exception as e:
                        logger.warning("Redis set failed", error=str(e))

                return DeduplicationResult(
                    is_duplicate=True,
                    reason="Message ID already exists in database",
                    existing_message_id=existing_msg.id,
                    duplicate_type="exact_db",
                )

        # DISABLED: Content-based dedup (layers 3-4) causes false positives.
        # Customer sends "Yes" -> "Yes" within 30s, second is silently dropped.
        # WhatsApp message ID dedup (layers 1-2 above) is sufficient to catch
        # Meta webhook retries, which always reuse the same message ID.
        # The _compute_content_hash() and related methods are preserved below
        # in case content-based dedup needs to be re-enabled in the future.

        # Not a duplicate - update Redis cache
        if redis_client and whatsapp_message_id:
            try:
                await redis_client.setex(
                    f"{self.REDIS_PREFIX_MSG_ID}{whatsapp_message_id}",
                    self.CACHE_TTL_SECONDS,
                    "pending",  # Mark as pending until message is saved
                )
            except Exception as e:
                logger.warning("Redis set pending failed", error=str(e))

        return DeduplicationResult(is_duplicate=False)

    async def register_message(
        self,
        whatsapp_message_id: Optional[str],
        message_id: UUID,
        conversation_id: UUID,
        content: str,
        sender_type: str,
    ) -> None:
        """
        Register a new message in the deduplication cache.

        Call this after successfully saving a message to the database.
        """
        redis_client = await self._get_redis()
        if not redis_client:
            return

        now_ts = datetime.now(timezone.utc).timestamp()

        try:
            # Use pipeline for atomic operations
            pipe = redis_client.pipeline()

            if whatsapp_message_id:
                pipe.setex(
                    f"{self.REDIS_PREFIX_MSG_ID}{whatsapp_message_id}",
                    self.CACHE_TTL_SECONDS,
                    str(message_id),
                )

            # DISABLED: Content hash registration is no longer needed since
            # content-based dedup (layers 3-4) has been disabled in check_duplicate().
            # See comment in check_duplicate() for rationale.
            # content_hash = self._compute_content_hash(content, conversation_id, sender_type)
            # pipe.setex(
            #     f"{self.REDIS_PREFIX_CONTENT}{content_hash}",
            #     self.NEAR_DUPLICATE_WINDOW_SECONDS,  # Short TTL for content hash
            #     f"{message_id}:{now_ts}",
            # )

            await pipe.execute()
        except Exception as e:
            logger.warning("Redis register message failed", error=str(e))

    async def get_cache_stats(self) -> dict:
        """Get statistics about the deduplication cache."""
        redis_client = await self._get_redis()

        stats = {
            "backend": "redis" if redis_client else "none",
            "near_duplicate_window_seconds": self.NEAR_DUPLICATE_WINDOW_SECONDS,
            "cache_ttl_seconds": self.CACHE_TTL_SECONDS,
        }

        if redis_client:
            try:
                # Count keys by prefix
                msg_keys = await redis_client.keys(f"{self.REDIS_PREFIX_MSG_ID}*")
                content_keys = await redis_client.keys(f"{self.REDIS_PREFIX_CONTENT}*")
                stats["message_ids_cached"] = len(msg_keys)
                stats["content_hashes_cached"] = len(content_keys)
            except Exception as e:
                logger.warning("Redis stats failed", error=str(e))
                stats["redis_error"] = str(e)

        return stats


# Singleton instance
deduplication_service = MessageDeduplicationService()
