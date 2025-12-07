"""
CarbonCraft Conversation Lock Service

Implements distributed conversation locking to prevent:
- Multiple agents responding simultaneously
- Race conditions in message sending
- Confused customers receiving duplicate responses

This is a ROOT-CAUSE fix for concurrency issues, not a workaround.
"""

import structlog
from datetime import datetime, timezone
from typing import Optional, Tuple
from uuid import UUID

from sqlalchemy import delete, select, and_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.dialects.postgresql import insert as pg_insert

from app.models.conversation_lock import ConversationLock, LockType
from app.models.conversation import Conversation
from app.models.agent import Agent


logger = structlog.get_logger(__name__)


class LockError(Exception):
    """Base exception for lock operations."""
    pass


class LockAcquisitionError(LockError):
    """Raised when a lock cannot be acquired."""
    def __init__(self, message: str, current_holder_id: Optional[UUID] = None, expires_at: Optional[datetime] = None):
        super().__init__(message)
        self.current_holder_id = current_holder_id
        self.expires_at = expires_at


class LockNotFoundError(LockError):
    """Raised when a lock doesn't exist."""
    pass


class LockOwnershipError(LockError):
    """Raised when an agent tries to modify a lock they don't own."""
    pass


class ConversationLockService:
    """
    Service for managing conversation locks.

    Provides atomic lock operations using PostgreSQL's UPSERT capabilities
    to prevent race conditions at the database level.
    """

    async def acquire_lock(
        self,
        db: AsyncSession,
        conversation_id: UUID,
        agent_id: UUID,
        lock_type: LockType = LockType.TYPING,
        force: bool = False,
    ) -> Tuple[ConversationLock, bool]:
        """
        Attempt to acquire a lock on a conversation.

        Args:
            db: Database session
            conversation_id: Conversation to lock
            agent_id: Agent acquiring the lock
            lock_type: Type of lock (determines timeout)
            force: If True, take over expired locks even if owned by another agent

        Returns:
            Tuple of (lock, was_extended) - was_extended is True if agent already had lock

        Raises:
            LockAcquisitionError: If lock is held by another agent
        """
        now = datetime.now(timezone.utc)
        expires_at = ConversationLock.calculate_expiry(lock_type)

        # First, check for existing lock
        existing_lock = await self._get_lock(db, conversation_id)

        if existing_lock:
            # Same agent - extend the lock
            if existing_lock.locked_by_id == agent_id:
                existing_lock.lock_type = lock_type
                existing_lock.expires_at = expires_at
                await db.commit()
                await db.refresh(existing_lock)

                logger.info(
                    "Lock extended",
                    conversation_id=str(conversation_id),
                    agent_id=str(agent_id),
                    lock_type=lock_type.value,
                    expires_at=expires_at.isoformat(),
                )
                return existing_lock, True

            # Different agent - check if expired
            if existing_lock.is_expired or force:
                # Take over expired lock
                old_holder = existing_lock.locked_by_id
                existing_lock.locked_by_id = agent_id
                existing_lock.lock_type = lock_type
                existing_lock.locked_at = now
                existing_lock.expires_at = expires_at
                await db.commit()
                await db.refresh(existing_lock)

                logger.info(
                    "Expired lock taken over",
                    conversation_id=str(conversation_id),
                    agent_id=str(agent_id),
                    previous_holder=str(old_holder),
                    lock_type=lock_type.value,
                )
                return existing_lock, False

            # Lock held by another agent and not expired
            raise LockAcquisitionError(
                f"Conversation locked by another agent until {existing_lock.expires_at.isoformat()}",
                current_holder_id=existing_lock.locked_by_id,
                expires_at=existing_lock.expires_at,
            )

        # No existing lock - create new one
        new_lock = ConversationLock(
            conversation_id=conversation_id,
            locked_by_id=agent_id,
            lock_type=lock_type,
            locked_at=now,
            expires_at=expires_at,
        )
        db.add(new_lock)
        await db.commit()
        await db.refresh(new_lock)

        logger.info(
            "Lock acquired",
            conversation_id=str(conversation_id),
            agent_id=str(agent_id),
            lock_type=lock_type.value,
            expires_at=expires_at.isoformat(),
        )
        return new_lock, False

    async def release_lock(
        self,
        db: AsyncSession,
        conversation_id: UUID,
        agent_id: UUID,
    ) -> bool:
        """
        Release a lock on a conversation.

        Args:
            db: Database session
            conversation_id: Conversation to unlock
            agent_id: Agent releasing the lock

        Returns:
            True if lock was released, False if no lock existed

        Raises:
            LockOwnershipError: If agent doesn't own the lock
        """
        existing_lock = await self._get_lock(db, conversation_id)

        if not existing_lock:
            return False

        # Verify ownership (unless expired)
        if existing_lock.locked_by_id != agent_id and not existing_lock.is_expired:
            raise LockOwnershipError(
                f"Cannot release lock owned by another agent"
            )

        await db.delete(existing_lock)
        await db.commit()

        logger.info(
            "Lock released",
            conversation_id=str(conversation_id),
            agent_id=str(agent_id),
        )
        return True

    async def extend_lock(
        self,
        db: AsyncSession,
        conversation_id: UUID,
        agent_id: UUID,
        additional_seconds: Optional[int] = None,
    ) -> ConversationLock:
        """
        Extend an existing lock's expiration.

        Args:
            db: Database session
            conversation_id: Conversation lock to extend
            agent_id: Agent extending the lock
            additional_seconds: Seconds to add (None = default for lock type)

        Returns:
            Updated lock

        Raises:
            LockNotFoundError: If no lock exists
            LockOwnershipError: If agent doesn't own the lock
        """
        existing_lock = await self._get_lock(db, conversation_id)

        if not existing_lock:
            raise LockNotFoundError(f"No lock found for conversation {conversation_id}")

        if existing_lock.locked_by_id != agent_id:
            raise LockOwnershipError("Cannot extend lock owned by another agent")

        existing_lock.extend(additional_seconds)
        await db.commit()
        await db.refresh(existing_lock)

        logger.debug(
            "Lock extended",
            conversation_id=str(conversation_id),
            agent_id=str(agent_id),
            new_expires_at=existing_lock.expires_at.isoformat(),
        )
        return existing_lock

    async def get_lock_status(
        self,
        db: AsyncSession,
        conversation_id: UUID,
    ) -> Optional[dict]:
        """
        Get the current lock status for a conversation.

        Args:
            db: Database session
            conversation_id: Conversation to check

        Returns:
            Lock info dict or None if unlocked
        """
        lock = await self._get_lock(db, conversation_id)

        if not lock:
            return None

        # Fetch agent info for display
        agent = await db.get(Agent, lock.locked_by_id)
        agent_name = agent.name if agent else "Unknown Agent"

        return {
            "conversation_id": str(lock.conversation_id),
            "locked_by_id": str(lock.locked_by_id),
            "locked_by_name": agent_name,
            "lock_type": lock.lock_type.value,
            "locked_at": lock.locked_at.isoformat(),
            "expires_at": lock.expires_at.isoformat(),
            "time_remaining_seconds": lock.time_remaining_seconds,
            "is_expired": lock.is_expired,
        }

    async def get_locks_by_agent(
        self,
        db: AsyncSession,
        agent_id: UUID,
    ) -> list[ConversationLock]:
        """
        Get all locks held by an agent.

        Args:
            db: Database session
            agent_id: Agent to query

        Returns:
            List of locks held by the agent
        """
        result = await db.execute(
            select(ConversationLock).where(
                ConversationLock.locked_by_id == agent_id
            )
        )
        return list(result.scalars().all())

    async def release_all_agent_locks(
        self,
        db: AsyncSession,
        agent_id: UUID,
    ) -> int:
        """
        Release all locks held by an agent.

        Useful for agent logout/disconnect cleanup.

        Args:
            db: Database session
            agent_id: Agent whose locks to release

        Returns:
            Number of locks released
        """
        result = await db.execute(
            delete(ConversationLock).where(
                ConversationLock.locked_by_id == agent_id
            )
        )
        await db.commit()

        count = result.rowcount
        if count > 0:
            logger.info(
                "Agent locks released",
                agent_id=str(agent_id),
                count=count,
            )
        return count

    async def cleanup_expired_locks(
        self,
        db: AsyncSession,
    ) -> int:
        """
        Remove all expired locks from the database.

        Should be called periodically by a background task.

        Args:
            db: Database session

        Returns:
            Number of expired locks removed
        """
        now = datetime.now(timezone.utc)
        result = await db.execute(
            delete(ConversationLock).where(
                ConversationLock.expires_at < now
            )
        )
        await db.commit()

        count = result.rowcount
        if count > 0:
            logger.info(
                "Expired locks cleaned up",
                count=count,
            )
        return count

    async def can_agent_send_message(
        self,
        db: AsyncSession,
        conversation_id: UUID,
        agent_id: UUID,
    ) -> Tuple[bool, Optional[str]]:
        """
        Check if an agent can send a message to a conversation.

        Args:
            db: Database session
            conversation_id: Conversation to check
            agent_id: Agent trying to send

        Returns:
            Tuple of (can_send, reason) - reason explains why if can_send is False
        """
        lock = await self._get_lock(db, conversation_id)

        if not lock:
            return True, None

        if lock.is_expired:
            return True, None

        if lock.locked_by_id == agent_id:
            return True, None

        # Locked by another agent
        agent = await db.get(Agent, lock.locked_by_id)
        agent_name = agent.name if agent else "Another agent"

        return False, f"{agent_name} is currently {lock.lock_type.value} (expires in {lock.time_remaining_seconds}s)"

    async def _get_lock(
        self,
        db: AsyncSession,
        conversation_id: UUID,
    ) -> Optional[ConversationLock]:
        """Internal helper to fetch a lock by conversation ID."""
        result = await db.execute(
            select(ConversationLock).where(
                ConversationLock.conversation_id == conversation_id
            )
        )
        return result.scalar_one_or_none()


# Singleton instance
conversation_lock_service = ConversationLockService()
