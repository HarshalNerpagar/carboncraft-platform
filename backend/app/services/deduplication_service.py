"""
CarbonCraft Message Deduplication Service

Provides intelligent deduplication for incoming messages to prevent:
- Duplicate webhook deliveries
- Retry-induced duplicates
- Network hiccup duplicates

Uses a multi-layer approach:
1. Database unique constraint on whatsapp_message_id
2. Redis-based recent message cache (fast rejection)
3. Content hash for near-duplicate detection
4. Timestamp-based sliding window
"""

import hashlib
import structlog
from datetime import datetime, timezone, timedelta
from typing import Optional, Tuple
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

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

    Implements multiple deduplication strategies:
    1. Exact match on whatsapp_message_id (primary)
    2. Near-duplicate detection (same content within time window)
    3. Content hash matching (catches identical messages from retries)
    """

    # Time window for near-duplicate detection (seconds)
    NEAR_DUPLICATE_WINDOW_SECONDS = 30

    # Content similarity threshold for near-duplicates
    CONTENT_SIMILARITY_THRESHOLD = 0.95

    def __init__(self):
        # In-memory cache for ultra-fast rejection of recent duplicates
        # In production, this should be Redis
        self._recent_message_ids: dict[str, datetime] = {}
        self._recent_content_hashes: dict[str, tuple[UUID, datetime]] = {}
        self._cache_max_age = timedelta(minutes=5)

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

    def _cleanup_cache(self) -> None:
        """Remove expired entries from in-memory cache."""
        now = datetime.now(timezone.utc)
        cutoff = now - self._cache_max_age

        # Cleanup message IDs
        expired_ids = [
            mid for mid, timestamp in self._recent_message_ids.items()
            if timestamp < cutoff
        ]
        for mid in expired_ids:
            del self._recent_message_ids[mid]

        # Cleanup content hashes
        expired_hashes = [
            h for h, (_, timestamp) in self._recent_content_hashes.items()
            if timestamp < cutoff
        ]
        for h in expired_hashes:
            del self._recent_content_hashes[h]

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
        # Periodic cache cleanup
        self._cleanup_cache()

        now = datetime.now(timezone.utc)

        # 1. Fast path: Check in-memory cache for whatsapp_message_id
        if whatsapp_message_id:
            if whatsapp_message_id in self._recent_message_ids:
                logger.debug(
                    "Duplicate detected in cache",
                    whatsapp_message_id=whatsapp_message_id,
                )
                return DeduplicationResult(
                    is_duplicate=True,
                    reason="Message ID found in recent cache",
                    duplicate_type="exact_cache",
                )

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
                # Add to cache for faster future lookups
                self._recent_message_ids[whatsapp_message_id] = now
                return DeduplicationResult(
                    is_duplicate=True,
                    reason="Message ID already exists in database",
                    existing_message_id=existing_msg.id,
                    duplicate_type="exact_db",
                )

        # 2. Content hash check (catches identical content from retries)
        content_hash = self._compute_content_hash(content, conversation_id, sender_type)

        if content_hash in self._recent_content_hashes:
            cached_id, cached_time = self._recent_content_hashes[content_hash]
            if (now - cached_time).total_seconds() < self.NEAR_DUPLICATE_WINDOW_SECONDS:
                logger.debug(
                    "Near-duplicate detected by content hash",
                    content_hash=content_hash,
                    existing_message_id=str(cached_id),
                )
                return DeduplicationResult(
                    is_duplicate=True,
                    reason="Identical content within time window",
                    existing_message_id=cached_id,
                    duplicate_type="content_hash",
                )

        # 3. Database check for near-duplicates (same content in short window)
        window_start = now - timedelta(seconds=self.NEAR_DUPLICATE_WINDOW_SECONDS)

        # Check for exact content match in recent messages
        content_normalized = content.strip()
        recent_match = await db.execute(
            select(Message).where(
                Message.conversation_id == conversation_id,
                Message.content == content_normalized,
                Message.created_at >= window_start,
            ).limit(1)
        )
        recent_msg = recent_match.scalar_one_or_none()

        if recent_msg:
            logger.info(
                "Near-duplicate detected by content match",
                conversation_id=str(conversation_id),
                existing_message_id=str(recent_msg.id),
                window_seconds=self.NEAR_DUPLICATE_WINDOW_SECONDS,
            )
            return DeduplicationResult(
                is_duplicate=True,
                reason=f"Identical content found within {self.NEAR_DUPLICATE_WINDOW_SECONDS}s window",
                existing_message_id=recent_msg.id,
                duplicate_type="near_duplicate",
            )

        # Not a duplicate - update caches
        if whatsapp_message_id:
            self._recent_message_ids[whatsapp_message_id] = now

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
        now = datetime.now(timezone.utc)

        if whatsapp_message_id:
            self._recent_message_ids[whatsapp_message_id] = now

        content_hash = self._compute_content_hash(content, conversation_id, sender_type)
        self._recent_content_hashes[content_hash] = (message_id, now)

    def get_cache_stats(self) -> dict:
        """Get statistics about the deduplication cache."""
        return {
            "message_ids_cached": len(self._recent_message_ids),
            "content_hashes_cached": len(self._recent_content_hashes),
            "cache_max_age_seconds": self._cache_max_age.total_seconds(),
            "near_duplicate_window_seconds": self.NEAR_DUPLICATE_WINDOW_SECONDS,
        }


# Singleton instance
deduplication_service = MessageDeduplicationService()
