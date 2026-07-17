"""
Admin API — Website Analytics (admin-only).

First-party storefront analytics for the dashboard's Website Analytics page:
overview KPI cards (with previous-period deltas), daily timeseries, conversion
funnel (payment step from orders — server truth), breakdowns (pages, sources,
campaigns, geo, devices, per-design conversion) and the live-visitors counter.
"""

from datetime import date
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_db, require_admin
from app.models.agent import Agent
from app.services.website_analytics_service import website_analytics_service

router = APIRouter(prefix="/website-analytics", tags=["Website Analytics"])


@router.get("/overview")
async def website_analytics_overview(
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    brand_id: Optional[UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    return await website_analytics_service.overview(db, start_date, end_date, brand_id)


@router.get("/timeseries")
async def website_analytics_timeseries(
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    brand_id: Optional[UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    return await website_analytics_service.timeseries(db, start_date, end_date, brand_id)


@router.get("/funnel")
async def website_analytics_funnel(
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    brand_id: Optional[UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    return await website_analytics_service.funnel(db, start_date, end_date, brand_id)


@router.get("/breakdowns")
async def website_analytics_breakdowns(
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    brand_id: Optional[UUID] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    return await website_analytics_service.breakdowns(db, start_date, end_date, brand_id)


@router.get("/live")
async def website_analytics_live(
    current_agent: Agent = Depends(require_admin),
):
    return await website_analytics_service.live()
