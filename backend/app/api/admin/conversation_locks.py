"""
CarbonCraft Conversation Lock API

Endpoints for managing conversation locks to prevent concurrent agent access.
"""

from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.api.deps import get_current_agent
from app.models.agent import Agent
from app.models.conversation_lock import LockType
from app.services.conversation_lock_service import (
    conversation_lock_service,
    LockAcquisitionError,
    LockNotFoundError,
    LockOwnershipError,
)


router = APIRouter(prefix="/locks", tags=["Conversation Locks"])


# ===========================================
# Request/Response Schemas
# ===========================================

class LockRequest(BaseModel):
    """Request to acquire a conversation lock."""
    lock_type: LockType = Field(
        default=LockType.TYPING,
        description="Type of lock: typing (30s), responding (120s), or editing (60s)"
    )
    force: bool = Field(
        default=False,
        description="Force acquire even if expired lock exists from another agent"
    )


class LockExtendRequest(BaseModel):
    """Request to extend a conversation lock."""
    additional_seconds: Optional[int] = Field(
        default=None,
        ge=5,
        le=300,
        description="Seconds to extend (None = default for lock type)"
    )


class LockResponse(BaseModel):
    """Response containing lock information."""
    conversation_id: str
    locked_by_id: str
    locked_by_name: str
    lock_type: str
    locked_at: str
    expires_at: str
    time_remaining_seconds: int
    is_expired: bool


class LockStatusResponse(BaseModel):
    """Response for lock status check."""
    is_locked: bool
    lock: Optional[LockResponse] = None
    can_send: bool
    reason: Optional[str] = None


class BulkLockStatusResponse(BaseModel):
    """Response for bulk lock status check."""
    locks: dict[str, Optional[LockResponse]]


# ===========================================
# Endpoints
# ===========================================

@router.post("/{conversation_id}/acquire", response_model=LockResponse)
async def acquire_lock(
    conversation_id: str,
    request: LockRequest,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
) -> LockResponse:
    """
    Acquire a lock on a conversation.

    - **lock_type**: Type of lock determines auto-expire time
      - `typing`: 30 seconds (for typing indicator)
      - `responding`: 120 seconds (for composing response)
      - `editing`: 60 seconds (for editing customer info)
    - **force**: Take over expired locks from other agents

    Returns 409 Conflict if conversation is already locked by another agent.
    """
    try:
        conv_id = UUID(conversation_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid conversation ID format"
        )

    try:
        lock, was_extended = await conversation_lock_service.acquire_lock(
            db=db,
            conversation_id=conv_id,
            agent_id=current_agent.id,
            lock_type=request.lock_type,
            force=request.force,
        )

        return LockResponse(
            conversation_id=str(lock.conversation_id),
            locked_by_id=str(lock.locked_by_id),
            locked_by_name=current_agent.name,
            lock_type=lock.lock_type.value,
            locked_at=lock.locked_at.isoformat(),
            expires_at=lock.expires_at.isoformat(),
            time_remaining_seconds=lock.time_remaining_seconds,
            is_expired=lock.is_expired,
        )

    except LockAcquisitionError as e:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail={
                "message": str(e),
                "current_holder_id": str(e.current_holder_id) if e.current_holder_id else None,
                "expires_at": e.expires_at.isoformat() if e.expires_at else None,
            }
        )


@router.delete("/{conversation_id}/release")
async def release_lock(
    conversation_id: str,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
) -> dict:
    """
    Release a lock on a conversation.

    Only the lock owner can release it (unless it's expired).
    """
    try:
        conv_id = UUID(conversation_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid conversation ID format"
        )

    try:
        released = await conversation_lock_service.release_lock(
            db=db,
            conversation_id=conv_id,
            agent_id=current_agent.id,
        )

        if released:
            return {"message": "Lock released", "conversation_id": conversation_id}
        else:
            return {"message": "No lock to release", "conversation_id": conversation_id}

    except LockOwnershipError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot release lock owned by another agent"
        )


@router.post("/{conversation_id}/extend", response_model=LockResponse)
async def extend_lock(
    conversation_id: str,
    request: LockExtendRequest,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
) -> LockResponse:
    """
    Extend the expiration of an existing lock.

    Call this periodically (heartbeat) to maintain the lock while working.
    """
    try:
        conv_id = UUID(conversation_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid conversation ID format"
        )

    try:
        lock = await conversation_lock_service.extend_lock(
            db=db,
            conversation_id=conv_id,
            agent_id=current_agent.id,
            additional_seconds=request.additional_seconds,
        )

        return LockResponse(
            conversation_id=str(lock.conversation_id),
            locked_by_id=str(lock.locked_by_id),
            locked_by_name=current_agent.name,
            lock_type=lock.lock_type.value,
            locked_at=lock.locked_at.isoformat(),
            expires_at=lock.expires_at.isoformat(),
            time_remaining_seconds=lock.time_remaining_seconds,
            is_expired=lock.is_expired,
        )

    except LockNotFoundError:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="No lock found for this conversation"
        )
    except LockOwnershipError:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Cannot extend lock owned by another agent"
        )


@router.get("/{conversation_id}/status", response_model=LockStatusResponse)
async def get_lock_status(
    conversation_id: str,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
) -> LockStatusResponse:
    """
    Get the lock status for a conversation.

    Also returns whether the current agent can send messages.
    """
    try:
        conv_id = UUID(conversation_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid conversation ID format"
        )

    lock_info = await conversation_lock_service.get_lock_status(db, conv_id)
    can_send, reason = await conversation_lock_service.can_agent_send_message(
        db, conv_id, current_agent.id
    )

    if lock_info:
        return LockStatusResponse(
            is_locked=True,
            lock=LockResponse(**lock_info),
            can_send=can_send,
            reason=reason,
        )
    else:
        return LockStatusResponse(
            is_locked=False,
            lock=None,
            can_send=True,
            reason=None,
        )


@router.get("/bulk-status", response_model=BulkLockStatusResponse)
async def get_bulk_lock_status(
    conversation_ids: str = Query(
        ...,
        description="Comma-separated list of conversation IDs"
    ),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
) -> BulkLockStatusResponse:
    """
    Get lock status for multiple conversations at once.

    Useful for updating the conversation list with lock indicators.
    """
    ids = [id.strip() for id in conversation_ids.split(",") if id.strip()]

    if len(ids) > 50:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Maximum 50 conversation IDs per request"
        )

    locks = {}
    for conv_id_str in ids:
        try:
            conv_id = UUID(conv_id_str)
            lock_info = await conversation_lock_service.get_lock_status(db, conv_id)
            if lock_info:
                locks[conv_id_str] = LockResponse(**lock_info)
            else:
                locks[conv_id_str] = None
        except ValueError:
            locks[conv_id_str] = None  # Invalid UUID

    return BulkLockStatusResponse(locks=locks)


@router.get("/my-locks")
async def get_my_locks(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
) -> list[LockResponse]:
    """
    Get all locks held by the current agent.

    Useful for cleanup and debugging.
    """
    locks = await conversation_lock_service.get_locks_by_agent(db, current_agent.id)

    return [
        LockResponse(
            conversation_id=str(lock.conversation_id),
            locked_by_id=str(lock.locked_by_id),
            locked_by_name=current_agent.name,
            lock_type=lock.lock_type.value,
            locked_at=lock.locked_at.isoformat(),
            expires_at=lock.expires_at.isoformat(),
            time_remaining_seconds=lock.time_remaining_seconds,
            is_expired=lock.is_expired,
        )
        for lock in locks
    ]


@router.delete("/my-locks/release-all")
async def release_all_my_locks(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
) -> dict:
    """
    Release all locks held by the current agent.

    Useful for logout cleanup or recovering from issues.
    """
    count = await conversation_lock_service.release_all_agent_locks(
        db, current_agent.id
    )

    return {
        "message": f"Released {count} locks",
        "count": count,
    }
