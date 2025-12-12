"""
CarbonCraft AI System - Tags API Endpoints

Endpoints for managing conversation tags.
All authenticated agents can create, edit, and delete tags.
"""

import re
from typing import List, Optional
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, field_validator
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models import Agent, Tag
from app.api.deps import get_current_agent

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/tags", tags=["Tags"])


# ===========================================
# Request/Response Schemas
# ===========================================

class TagCreate(BaseModel):
    """Request schema for creating a new tag."""
    name: str = Field(..., min_length=1, max_length=50, description="Tag identifier (slug)")
    label: str = Field(..., min_length=1, max_length=100, description="Display label")
    emoji: Optional[str] = Field(None, max_length=10, description="Optional emoji")
    color: str = Field("gray", max_length=20, description="Color for UI display")

    @field_validator("name")
    @classmethod
    def validate_name(cls, v: str) -> str:
        # Convert to lowercase and replace spaces with underscores
        v = v.lower().strip().replace(" ", "_")
        # Only allow alphanumeric and underscores
        if not re.match(r"^[a-z0-9_]+$", v):
            raise ValueError("Name must contain only lowercase letters, numbers, and underscores")
        return v


class TagUpdate(BaseModel):
    """Request schema for updating a tag."""
    label: Optional[str] = Field(None, min_length=1, max_length=100)
    emoji: Optional[str] = Field(None, max_length=10)
    color: Optional[str] = Field(None, max_length=20)


class TagResponse(BaseModel):
    """Response schema for a single tag."""
    id: str
    name: str
    label: str
    emoji: Optional[str]
    color: str
    is_active: bool
    created_at: Optional[str]


class TagsListResponse(BaseModel):
    """Response schema for list of tags."""
    tags: List[TagResponse]


# ===========================================
# API Endpoints
# ===========================================

@router.get("", response_model=TagsListResponse)
async def list_tags(
    include_inactive: bool = False,
    current_agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """
    List all available tags.

    By default, only returns active tags. Admins can include inactive tags.
    """
    query = select(Tag).order_by(Tag.label)

    if not include_inactive:
        query = query.where(Tag.is_active == True)

    result = await db.execute(query)
    tags = result.scalars().all()

    return TagsListResponse(
        tags=[TagResponse(**tag.to_dict()) for tag in tags]
    )


@router.post("", response_model=TagResponse, status_code=status.HTTP_201_CREATED)
async def create_tag(
    request: TagCreate,
    current_agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """
    Create a new tag.

    All agents can create. Tag name must be unique.
    """
    # Check if tag with same name already exists
    existing = await db.execute(
        select(Tag).where(Tag.name == request.name)
    )
    if existing.scalar_one_or_none():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Tag with name '{request.name}' already exists",
        )

    # Create new tag
    tag = Tag(
        name=request.name,
        label=request.label,
        emoji=request.emoji,
        color=request.color,
        created_by_id=current_agent.id,
    )

    db.add(tag)
    await db.commit()
    await db.refresh(tag)

    logger.info(
        "Tag created",
        tag_id=str(tag.id),
        name=tag.name,
        created_by=current_agent.email,
    )

    return TagResponse(**tag.to_dict())


@router.put("/{tag_id}", response_model=TagResponse)
async def update_tag(
    tag_id: str,
    request: TagUpdate,
    current_agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """
    Update a tag's label, emoji, or color.

    All agents can update. Tag name cannot be changed.
    """
    try:
        tag_uuid = UUID(tag_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid tag ID format",
        )

    tag = await db.get(Tag, tag_uuid)
    if not tag:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tag not found",
        )

    # Update fields if provided
    if request.label is not None:
        tag.label = request.label
    if request.emoji is not None:
        tag.emoji = request.emoji
    if request.color is not None:
        tag.color = request.color

    await db.commit()
    await db.refresh(tag)

    logger.info(
        "Tag updated",
        tag_id=str(tag.id),
        name=tag.name,
        updated_by=current_agent.email,
    )

    return TagResponse(**tag.to_dict())


@router.delete("/{tag_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_tag(
    tag_id: str,
    current_agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """
    Delete (soft-delete) a tag.

    All agents can delete. Sets is_active=False rather than removing the record,
    so existing conversations keep their tag references.
    """
    try:
        tag_uuid = UUID(tag_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid tag ID format",
        )

    tag = await db.get(Tag, tag_uuid)
    if not tag:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tag not found",
        )

    if not tag.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tag is already deleted",
        )

    # Soft delete
    tag.is_active = False
    await db.commit()

    logger.info(
        "Tag deleted (soft)",
        tag_id=str(tag.id),
        name=tag.name,
        deleted_by=current_agent.email,
    )


@router.post("/{tag_id}/restore", response_model=TagResponse)
async def restore_tag(
    tag_id: str,
    current_agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """
    Restore a soft-deleted tag.

    All agents can restore.
    """
    try:
        tag_uuid = UUID(tag_id)
    except ValueError:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid tag ID format",
        )

    tag = await db.get(Tag, tag_uuid)
    if not tag:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tag not found",
        )

    if tag.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Tag is already active",
        )

    # Restore
    tag.is_active = True
    await db.commit()
    await db.refresh(tag)

    logger.info(
        "Tag restored",
        tag_id=str(tag.id),
        name=tag.name,
        restored_by=current_agent.email,
    )

    return TagResponse(**tag.to_dict())
