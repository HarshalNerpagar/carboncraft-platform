"""
CarbonCraft AI System - Quick Replies API Endpoints

Endpoints for managing quick reply message templates.
All authenticated agents can view, create, update, and delete.
"""

from typing import Dict, List, Optional
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models import Agent, QuickReply
from app.api.deps import get_current_agent

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/quick-replies", tags=["Quick Replies"])


# ===========================================
# Constants
# ===========================================

VALID_CATEGORIES = [
    "greeting",
    "pricing",
    "order",
    "delivery",
    "design",
    "nfc",
    "safety",
    "default",
]


# ===========================================
# Request/Response Schemas
# ===========================================

class QuickReplyCreate(BaseModel):
    """Request schema for creating a quick reply."""
    text: str = Field(..., min_length=1, max_length=2000, description="Message content")
    category: str = Field(..., min_length=1, max_length=50, description="Category (pricing, greeting, order, etc.)")
    display_order: Optional[int] = Field(0, ge=0, description="Display order within category")


class QuickReplyUpdate(BaseModel):
    """Request schema for updating a quick reply."""
    text: Optional[str] = Field(None, min_length=1, max_length=2000)
    category: Optional[str] = Field(None, min_length=1, max_length=50)
    display_order: Optional[int] = Field(None, ge=0)


class QuickReplyResponse(BaseModel):
    """Response schema for a single quick reply."""
    id: str
    text: str
    category: str
    display_order: int
    is_active: bool
    created_at: Optional[str]
    updated_at: Optional[str]


class QuickRepliesListResponse(BaseModel):
    """Response schema for list of quick replies."""
    quick_replies: List[QuickReplyResponse]
    categories: List[str]


class QuickRepliesByCategoryResponse(BaseModel):
    """Response schema for quick replies grouped by category."""
    categories: Dict[str, List[QuickReplyResponse]]


# ===========================================
# API Endpoints
# ===========================================

@router.get("", response_model=QuickRepliesListResponse)
async def list_quick_replies(
    category: Optional[str] = None,
    include_inactive: bool = False,
    current_agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """
    List all quick replies.

    All agents can access. Filter by category optionally.
    By default, only returns active quick replies.
    """
    query = select(QuickReply).order_by(QuickReply.category, QuickReply.display_order)

    if category:
        query = query.where(QuickReply.category == category)

    if not include_inactive:
        query = query.where(QuickReply.is_active == True)

    result = await db.execute(query)
    quick_replies = result.scalars().all()

    # Get unique categories
    categories = sorted(set(qr.category for qr in quick_replies))

    return QuickRepliesListResponse(
        quick_replies=[QuickReplyResponse(**qr.to_dict()) for qr in quick_replies],
        categories=categories,
    )


@router.get("/by-category", response_model=QuickRepliesByCategoryResponse)
async def list_quick_replies_by_category(
    current_agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """
    List all active quick replies grouped by category.

    Useful for the Quick Replies modal in the inbox.
    """
    query = (
        select(QuickReply)
        .where(QuickReply.is_active == True)
        .order_by(QuickReply.category, QuickReply.display_order)
    )

    result = await db.execute(query)
    quick_replies = result.scalars().all()

    # Group by category
    categories: Dict[str, List[QuickReplyResponse]] = {}
    for qr in quick_replies:
        if qr.category not in categories:
            categories[qr.category] = []
        categories[qr.category].append(QuickReplyResponse(**qr.to_dict()))

    return QuickRepliesByCategoryResponse(categories=categories)


@router.get("/categories")
async def list_categories(
    current_agent: Agent = Depends(get_current_agent),
):
    """
    List all valid quick reply categories.
    """
    return {"categories": VALID_CATEGORIES}


@router.post("", response_model=QuickReplyResponse, status_code=status.HTTP_201_CREATED)
async def create_quick_reply(
    request: QuickReplyCreate,
    current_agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """
    Create a new quick reply.

    All agents can create.
    """
    if request.category not in VALID_CATEGORIES:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Invalid category. Must be one of: {', '.join(VALID_CATEGORIES)}",
        )

    quick_reply = QuickReply(
        text=request.text,
        category=request.category,
        display_order=request.display_order or 0,
        created_by_id=current_agent.id,
    )

    db.add(quick_reply)
    await db.commit()
    await db.refresh(quick_reply)

    logger.info(
        "Quick reply created",
        quick_reply_id=str(quick_reply.id),
        category=quick_reply.category,
        created_by=current_agent.email,
    )

    return QuickReplyResponse(**quick_reply.to_dict())


@router.put("/{quick_reply_id}", response_model=QuickReplyResponse)
async def update_quick_reply(
    quick_reply_id: str,
    request: QuickReplyUpdate,
    current_agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """
    Update a quick reply.

    All agents can update.
    """
    try:
        qr_uuid = UUID(quick_reply_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid quick reply ID format",
        )

    quick_reply = await db.get(QuickReply, qr_uuid)
    if not quick_reply:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Quick reply not found",
        )

    # Update fields if provided
    if request.text is not None:
        quick_reply.text = request.text
    if request.category is not None:
        if request.category not in VALID_CATEGORIES:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail=f"Invalid category. Must be one of: {', '.join(VALID_CATEGORIES)}",
            )
        quick_reply.category = request.category
    if request.display_order is not None:
        quick_reply.display_order = request.display_order

    await db.commit()
    await db.refresh(quick_reply)

    logger.info(
        "Quick reply updated",
        quick_reply_id=str(quick_reply.id),
        updated_by=current_agent.email,
    )

    return QuickReplyResponse(**quick_reply.to_dict())


@router.delete("/{quick_reply_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_quick_reply(
    quick_reply_id: str,
    current_agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """
    Delete (soft-delete) a quick reply.

    All agents can delete.
    """
    try:
        qr_uuid = UUID(quick_reply_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid quick reply ID format",
        )

    quick_reply = await db.get(QuickReply, qr_uuid)
    if not quick_reply:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Quick reply not found",
        )

    if not quick_reply.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Quick reply is already deleted",
        )

    # Soft delete
    quick_reply.is_active = False
    await db.commit()

    logger.info(
        "Quick reply deleted (soft)",
        quick_reply_id=str(quick_reply.id),
        deleted_by=current_agent.email,
    )


@router.post("/{quick_reply_id}/restore", response_model=QuickReplyResponse)
async def restore_quick_reply(
    quick_reply_id: str,
    current_agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """
    Restore a soft-deleted quick reply.

    All agents can restore.
    """
    try:
        qr_uuid = UUID(quick_reply_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid quick reply ID format",
        )

    quick_reply = await db.get(QuickReply, qr_uuid)
    if not quick_reply:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Quick reply not found",
        )

    if quick_reply.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Quick reply is already active",
        )

    # Restore
    quick_reply.is_active = True
    await db.commit()
    await db.refresh(quick_reply)

    logger.info(
        "Quick reply restored",
        quick_reply_id=str(quick_reply.id),
        restored_by=current_agent.email,
    )

    return QuickReplyResponse(**quick_reply.to_dict())
