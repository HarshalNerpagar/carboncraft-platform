"""
CarbonCraft Conversation Lock Model

Implements distributed conversation locking to prevent:
- Multiple agents responding simultaneously
- Race conditions in message sending
- Confused customers receiving duplicate responses

This is a ROOT-CAUSE fix for concurrency issues, not a workaround.
"""

from datetime import datetime, timezone, timedelta
from typing import Optional
from uuid import UUID, uuid4
import enum

from sqlalchemy import (
    Column,
    String,
    DateTime,
    ForeignKey,
    UniqueConstraint,
    CheckConstraint,
    Enum,
    Index,
)
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import relationship

from app.core.database import Base


class LockType(str, enum.Enum):
    """Types of conversation locks."""
    TYPING = "typing"        # Agent is typing (30s timeout)
    RESPONDING = "responding"  # Agent is sending response (120s timeout)
    EDITING = "editing"      # Agent is editing customer info (60s timeout)


class ConversationLock(Base):
    """
    Represents a lock on a conversation.

    Only one lock can exist per conversation at a time.
    Locks have automatic expiration for safety.
    """

    __tablename__ = "conversation_locks"

    # Primary key
    id = Column(PGUUID(as_uuid=True), primary_key=True, default=uuid4)

    # Which conversation is locked
    conversation_id = Column(
        PGUUID(as_uuid=True),
        ForeignKey("conversations.id", ondelete="CASCADE"),
        nullable=False,
        unique=True,  # Only one lock per conversation
        index=True,
    )

    # Who holds the lock
    locked_by_id = Column(
        PGUUID(as_uuid=True),
        ForeignKey("agents.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )

    # Lock metadata
    lock_type = Column(
        Enum(LockType, values_callable=lambda x: [e.value for e in x]),
        nullable=False,
        default=LockType.TYPING,
    )

    # Timestamps
    locked_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        nullable=False,
    )
    expires_at = Column(
        DateTime(timezone=True),
        nullable=False,
        index=True,  # For efficient cleanup queries
    )

    # Relationships
    conversation = relationship("Conversation", back_populates="lock")
    agent = relationship("Agent")

    # Constraints
    __table_args__ = (
        CheckConstraint(
            "lock_type IN ('typing', 'responding', 'editing')",
            name="valid_lock_type",
        ),
        Index("ix_conversation_locks_expires", "expires_at"),
    )

    # Lock timeout configuration (in seconds)
    LOCK_TIMEOUTS = {
        LockType.TYPING: 30,
        LockType.RESPONDING: 120,
        LockType.EDITING: 60,
    }

    @classmethod
    def get_timeout_seconds(cls, lock_type: LockType) -> int:
        """Get the timeout in seconds for a lock type."""
        return cls.LOCK_TIMEOUTS.get(lock_type, 30)

    @classmethod
    def calculate_expiry(cls, lock_type: LockType) -> datetime:
        """Calculate expiration timestamp for a lock type."""
        timeout = cls.get_timeout_seconds(lock_type)
        return datetime.now(timezone.utc) + timedelta(seconds=timeout)

    @property
    def is_expired(self) -> bool:
        """Check if the lock has expired."""
        return datetime.now(timezone.utc) > self.expires_at

    @property
    def time_remaining_seconds(self) -> int:
        """Get remaining lock time in seconds (0 if expired)."""
        remaining = (self.expires_at - datetime.now(timezone.utc)).total_seconds()
        return max(0, int(remaining))

    def extend(self, additional_seconds: Optional[int] = None) -> None:
        """
        Extend the lock expiration.

        Args:
            additional_seconds: Seconds to add. If None, uses default for lock type.
        """
        if additional_seconds is None:
            additional_seconds = self.get_timeout_seconds(self.lock_type)

        self.expires_at = datetime.now(timezone.utc) + timedelta(seconds=additional_seconds)

    def __repr__(self) -> str:
        return (
            f"<ConversationLock("
            f"conversation_id={self.conversation_id}, "
            f"locked_by={self.locked_by_id}, "
            f"type={self.lock_type.value}, "
            f"expires_in={self.time_remaining_seconds}s"
            f")>"
        )
