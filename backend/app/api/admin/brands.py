"""
CarbonCraft AI System - Brands API Endpoints

Read-only endpoints exposing the brands (internal business identities) that the
unified inbox is segmented by. Used by the dashboard for the brand filter and the
per-conversation brand chip.
"""

from typing import List, Optional

import structlog
from fastapi import APIRouter, Depends
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_agent
from app.core.database import get_db
from app.models import Agent, Brand

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/brands", tags=["Brands"])


class BrandResponse(BaseModel):
    """Response schema for a single brand."""

    id: str
    slug: str
    name: str
    color: str
    is_active: bool


class BrandsListResponse(BaseModel):
    """Response schema for the list of brands."""

    brands: List[BrandResponse]


@router.get("", response_model=BrandsListResponse)
async def list_brands(
    include_inactive: bool = False,
    db: AsyncSession = Depends(get_db),
    _: Agent = Depends(get_current_agent),
) -> BrandsListResponse:
    """List brands for the inbox filter (active only by default)."""
    query = select(Brand).order_by(Brand.name)
    if not include_inactive:
        query = query.where(Brand.is_active.is_(True))

    result = await db.execute(query)
    brands = result.scalars().all()

    return BrandsListResponse(
        brands=[
            BrandResponse(
                id=str(b.id),
                slug=b.slug,
                name=b.name,
                color=b.color,
                is_active=b.is_active,
            )
            for b in brands
        ]
    )
