"""
CarbonCraft Admin API - Analytics Endpoints (rebuilt)

Founder's-eye business analytics: conversations (WhatsApp + Instagram), sales/revenue,
and (via the shipments endpoints) logistics. Admin-only; brand/channel/date sliceable.
"""

from datetime import date
from typing import Any, Dict, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_admin, get_db
from app.models.agent import Agent
from app.services.analytics_service import analytics_service

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get("/overview")
async def get_overview(
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    brand_id: Optional[UUID] = Query(None),
    channel: Optional[str] = Query(None, description="whatsapp | instagram"),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
) -> Dict[str, Any]:
    """Headline business KPIs with period-over-period deltas. Admin only."""
    return await analytics_service.get_overview(
        db, start_date=start_date, end_date=end_date, brand_id=brand_id, channel=channel
    )


@router.get("/conversations")
async def get_conversations(
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    brand_id: Optional[UUID] = Query(None),
    channel: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
) -> Dict[str, Any]:
    """Per-channel conversation health (WhatsApp + Instagram), activity trend, peak hours. Admin only."""
    return await analytics_service.get_conversations(
        db, start_date=start_date, end_date=end_date, brand_id=brand_id, channel=channel
    )


@router.get("/sales")
async def get_sales(
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    brand_id: Optional[UUID] = Query(None),
    channel: Optional[str] = Query(None),
    trend_months: int = Query(6, ge=1, le=12),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
) -> Dict[str, Any]:
    """Sales & revenue: booked vs collected, funnel, AOV, payment mix, verification queue. Admin only."""
    return await analytics_service.get_sales(
        db, start_date=start_date, end_date=end_date, brand_id=brand_id, channel=channel, trend_months=trend_months
    )
