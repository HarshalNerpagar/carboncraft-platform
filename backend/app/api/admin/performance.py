"""
Admin Performance API Endpoints

Endpoints for viewing and managing agent performance metrics. All KPIs accept
optional brand_id + channel filters and a date range. Admin endpoints require the
admin role; the /my-* endpoints expose the current agent's own metrics only.
"""

from datetime import date
from typing import Any, Dict, List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_admin, get_current_agent, get_db
from app.models import Agent
from app.services.performance_service import performance_service

router = APIRouter(prefix="/performance", tags=["performance"])


class TargetUpdate(BaseModel):
    """Request model for updating targets (None agent_id = team default)."""
    agent_id: Optional[str] = None
    daily_conversations_target: Optional[int] = None
    daily_messages_target: Optional[int] = None
    daily_resolutions_target: Optional[int] = None
    target_first_response_seconds: Optional[int] = None
    target_avg_response_seconds: Optional[int] = None
    target_resolution_rate: Optional[float] = None
    target_satisfaction: Optional[float] = None
    daily_conversions_target: Optional[int] = None


# --------------------------------------------------------------------------- #
# Admin endpoints
# --------------------------------------------------------------------------- #
@router.get("/overview")
async def get_team_overview(
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    brand_id: Optional[UUID] = Query(None, description="Filter by brand"),
    channel: Optional[str] = Query(None, description="Filter by channel: whatsapp | instagram"),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
) -> Dict[str, Any]:
    """Team KPI overview (conversion & advance-led) for the date range. Admin only."""
    return await performance_service.get_team_overview(
        db, start_date=start_date, end_date=end_date, brand_id=brand_id, channel=channel
    )


@router.get("/agents")
async def get_all_agents_performance(
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    sort_by: str = Query("advance_collected", description="advance_collected|revenue|conversions|conversion_rate|conversations|messages|score|response_time"),
    order: str = Query("desc", description="asc | desc"),
    brand_id: Optional[UUID] = Query(None),
    channel: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
) -> List[Dict[str, Any]]:
    """Per-agent KPI rows, sorted + ranked. Admin only."""
    return await performance_service.get_all_agents_performance(
        db, start_date=start_date, end_date=end_date, sort_by=sort_by, order=order,
        brand_id=brand_id, channel=channel,
    )


@router.get("/agents/{agent_id}")
async def get_agent_performance(
    agent_id: UUID,
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    brand_id: Optional[UUID] = Query(None),
    channel: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
) -> Dict[str, Any]:
    """Full drill-down profile for one agent (KPIs + funnel + brand/channel mix + targets). Admin only."""
    return await performance_service.get_agent_performance(
        db, agent_id=agent_id, start_date=start_date, end_date=end_date,
        brand_id=brand_id, channel=channel,
    )


@router.get("/agents/{agent_id}/trend")
async def get_agent_trend(
    agent_id: UUID,
    days: int = Query(30, ge=1, le=180),
    brand_id: Optional[UUID] = Query(None),
    channel: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
) -> List[Dict[str, Any]]:
    """Daily KPI trend for one agent. Admin only."""
    return await performance_service.get_agent_trend(
        db, agent_id=agent_id, days=days, brand_id=brand_id, channel=channel
    )


@router.get("/leaderboard")
async def get_leaderboard(
    metric: str = Query("advance_collected"),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    limit: int = Query(10, ge=1, le=50),
    brand_id: Optional[UUID] = Query(None),
    channel: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
) -> List[Dict[str, Any]]:
    """Top agents ranked by a metric. Admin only."""
    return await performance_service.get_leaderboard(
        db, metric=metric, start_date=start_date, end_date=end_date, limit=limit,
        brand_id=brand_id, channel=channel,
    )


@router.get("/backlog")
async def get_waiting_backlog(
    brand_id: Optional[UUID] = Query(None),
    channel: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
) -> Dict[str, Any]:
    """Count + age of conversations where a customer is waiting unanswered. Admin only."""
    return await performance_service.get_waiting_backlog(db, brand_id=brand_id, channel=channel)


@router.get("/targets")
async def get_targets(
    agent_id: Optional[UUID] = Query(None, description="Agent ID (None = team defaults)"),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
) -> Dict[str, Any]:
    """Targets for an agent or the team default. Admin only."""
    return await performance_service.get_agent_targets(db, agent_id=agent_id)


@router.post("/targets")
async def set_targets(
    targets: TargetUpdate,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
) -> Dict[str, Any]:
    """Upsert targets for an agent (agent_id=null = team defaults). Admin only."""
    agent_uuid = UUID(targets.agent_id) if targets.agent_id else None
    target_dict = {
        k: v for k, v in targets.model_dump().items()
        if k != "agent_id" and v is not None
    }
    new_target = await performance_service.set_targets(db, targets=target_dict, agent_id=agent_uuid)
    return {"message": "Targets updated successfully", "target_id": str(new_target.id)}


# --------------------------------------------------------------------------- #
# Agent self-service endpoints (own data only)
# --------------------------------------------------------------------------- #
@router.get("/my-performance")
async def get_my_performance(
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    brand_id: Optional[UUID] = Query(None),
    channel: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
) -> Dict[str, Any]:
    """The current agent's own KPI profile."""
    return await performance_service.get_agent_performance(
        db, agent_id=current_agent.id, start_date=start_date, end_date=end_date,
        brand_id=brand_id, channel=channel,
    )


@router.get("/my-trend")
async def get_my_trend(
    days: int = Query(30, ge=1, le=180),
    brand_id: Optional[UUID] = Query(None),
    channel: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
) -> List[Dict[str, Any]]:
    """The current agent's own daily trend."""
    return await performance_service.get_agent_trend(
        db, agent_id=current_agent.id, days=days, brand_id=brand_id, channel=channel
    )


@router.get("/my-targets")
async def get_my_targets(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
) -> Dict[str, Any]:
    """The current agent's targets (or team default)."""
    return await performance_service.get_agent_targets(db, agent_id=current_agent.id)


@router.get("/my-ranking")
async def get_my_ranking(
    metric: str = Query("advance_collected"),
    start_date: Optional[date] = Query(None),
    end_date: Optional[date] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
) -> Dict[str, Any]:
    """The current agent's rank + percentile among the team (no peers' data leaked)."""
    all_agents = await performance_service.get_all_agents_performance(
        db, start_date=start_date, end_date=end_date, sort_by=metric,
        order="asc" if metric == "response_time" else "desc",
    )
    total_agents = len(all_agents)
    my_rank = None
    my_metrics: Dict[str, Any] = {}
    for a in all_agents:
        if a["agent"]["id"] == str(current_agent.id):
            my_rank = a["rank"]
            my_metrics = {
                "conversations_handled": a["conversations_handled"],
                "messages_sent": a["messages_sent"],
                "conversion_rate": a["conversion_rate"],
                "advance_collected": a["advance_collected"],
                "score": a["score"],
                "tier": a["tier"],
            }
            break
    return {
        "rank": my_rank,
        "total_agents": total_agents,
        "metric": metric,
        "my_metrics": my_metrics,
        "percentile": round((total_agents - my_rank + 1) / total_agents * 100, 1) if my_rank else 0,
    }
