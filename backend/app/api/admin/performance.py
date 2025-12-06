"""
Admin Performance API Endpoints

Endpoints for viewing and managing agent performance metrics.
"""

from datetime import date, timedelta
from typing import Any, Dict, List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import require_admin, get_current_agent, get_db
from app.models import Agent
from app.services.performance_service import performance_service

router = APIRouter(prefix="/performance", tags=["performance"])


# Pydantic models for request/response
class TargetUpdate(BaseModel):
    """Request model for updating targets."""
    agent_id: Optional[str] = None  # None = team default
    daily_conversations_target: Optional[int] = None
    daily_messages_target: Optional[int] = None
    daily_resolutions_target: Optional[int] = None
    target_first_response_seconds: Optional[int] = None
    target_avg_response_seconds: Optional[int] = None
    target_resolution_rate: Optional[float] = None
    target_satisfaction: Optional[float] = None
    daily_conversions_target: Optional[int] = None


class TargetResponse(BaseModel):
    """Response model for targets."""
    id: str
    agent_id: Optional[str]
    daily_conversations_target: int
    daily_messages_target: int
    daily_resolutions_target: int
    target_first_response_seconds: int
    target_avg_response_seconds: int
    target_resolution_rate: float
    target_satisfaction: float
    daily_conversions_target: int
    effective_from: str
    effective_until: Optional[str]


# Admin endpoints (requires admin role)

@router.get("/overview")
async def get_team_overview(
    start_date: Optional[date] = Query(None, description="Start date for metrics"),
    end_date: Optional[date] = Query(None, description="End date for metrics"),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
) -> Dict[str, Any]:
    """
    Get aggregated performance metrics for all agents.

    Returns team totals, averages, and top performer for the specified date range.
    Admin only.
    """
    return await performance_service.get_team_overview(
        db,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/agents")
async def get_all_agents_performance(
    start_date: Optional[date] = Query(None, description="Start date for metrics"),
    end_date: Optional[date] = Query(None, description="End date for metrics"),
    sort_by: str = Query("conversations", description="Sort by: conversations, messages, satisfaction, response_time, resolution_rate"),
    order: str = Query("desc", description="Sort order: asc or desc"),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
) -> List[Dict[str, Any]]:
    """
    Get performance metrics for all agents.

    Returns list of agents with their metrics, sorted by specified field.
    Admin only.
    """
    return await performance_service.get_all_agents_performance(
        db,
        start_date=start_date,
        end_date=end_date,
        sort_by=sort_by,
        order=order,
    )


@router.get("/agents/{agent_id}")
async def get_agent_performance(
    agent_id: UUID,
    start_date: Optional[date] = Query(None, description="Start date for metrics"),
    end_date: Optional[date] = Query(None, description="End date for metrics"),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
) -> Dict[str, Any]:
    """
    Get detailed performance metrics for a specific agent.

    Admin only.
    """
    return await performance_service.get_agent_performance(
        db,
        agent_id=agent_id,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/agents/{agent_id}/trend")
async def get_agent_trend(
    agent_id: UUID,
    days: int = Query(30, ge=1, le=90, description="Number of days for trend data"),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
) -> List[Dict[str, Any]]:
    """
    Get daily performance trend for a specific agent.

    Admin only.
    """
    return await performance_service.get_agent_trend(
        db,
        agent_id=agent_id,
        days=days,
    )


@router.get("/leaderboard")
async def get_leaderboard(
    metric: str = Query("conversations", description="Metric to rank by: conversations, messages, satisfaction, response_time, resolution_rate"),
    start_date: Optional[date] = Query(None, description="Start date for metrics"),
    end_date: Optional[date] = Query(None, description="End date for metrics"),
    limit: int = Query(10, ge=1, le=50, description="Number of agents to return"),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
) -> List[Dict[str, Any]]:
    """
    Get agent leaderboard ranked by specified metric.

    Admin only.
    """
    return await performance_service.get_leaderboard(
        db,
        metric=metric,
        start_date=start_date,
        end_date=end_date,
        limit=limit,
    )


@router.get("/targets")
async def get_targets(
    agent_id: Optional[UUID] = Query(None, description="Agent ID (None for team defaults)"),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
) -> Dict[str, Any]:
    """
    Get targets for an agent or team defaults.

    Admin only.
    """
    return await performance_service.get_agent_targets(
        db,
        agent_id=agent_id,
    )


@router.post("/targets")
async def set_targets(
    targets: TargetUpdate,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
) -> Dict[str, Any]:
    """
    Set or update targets for an agent or team.

    Pass agent_id=null for team-wide defaults.
    Admin only.
    """
    agent_uuid = UUID(targets.agent_id) if targets.agent_id else None

    target_dict = {}
    if targets.daily_conversations_target is not None:
        target_dict["daily_conversations_target"] = targets.daily_conversations_target
    if targets.daily_messages_target is not None:
        target_dict["daily_messages_target"] = targets.daily_messages_target
    if targets.daily_resolutions_target is not None:
        target_dict["daily_resolutions_target"] = targets.daily_resolutions_target
    if targets.target_first_response_seconds is not None:
        target_dict["target_first_response_seconds"] = targets.target_first_response_seconds
    if targets.target_avg_response_seconds is not None:
        target_dict["target_avg_response_seconds"] = targets.target_avg_response_seconds
    if targets.target_resolution_rate is not None:
        target_dict["target_resolution_rate"] = targets.target_resolution_rate
    if targets.target_satisfaction is not None:
        target_dict["target_satisfaction"] = targets.target_satisfaction
    if targets.daily_conversions_target is not None:
        target_dict["daily_conversions_target"] = targets.daily_conversions_target

    new_target = await performance_service.set_targets(
        db,
        targets=target_dict,
        agent_id=agent_uuid,
    )

    return {
        "message": "Targets updated successfully",
        "target_id": str(new_target.id),
    }


# Agent self-service endpoints (any authenticated agent)

@router.get("/my-performance")
async def get_my_performance(
    start_date: Optional[date] = Query(None, description="Start date for metrics"),
    end_date: Optional[date] = Query(None, description="End date for metrics"),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
) -> Dict[str, Any]:
    """
    Get performance metrics for the current agent.

    Any authenticated agent can access their own metrics.
    """
    return await performance_service.get_agent_performance(
        db,
        agent_id=current_agent.id,
        start_date=start_date,
        end_date=end_date,
    )


@router.get("/my-trend")
async def get_my_trend(
    days: int = Query(30, ge=1, le=90, description="Number of days for trend data"),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
) -> List[Dict[str, Any]]:
    """
    Get daily performance trend for the current agent.

    Any authenticated agent can access their own trend data.
    """
    return await performance_service.get_agent_trend(
        db,
        agent_id=current_agent.id,
        days=days,
    )


@router.get("/my-targets")
async def get_my_targets(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
) -> Dict[str, Any]:
    """
    Get targets for the current agent.

    Any authenticated agent can view their targets.
    """
    return await performance_service.get_agent_targets(
        db,
        agent_id=current_agent.id,
    )


@router.get("/my-ranking")
async def get_my_ranking(
    metric: str = Query("conversations", description="Metric to rank by"),
    start_date: Optional[date] = Query(None, description="Start date for metrics"),
    end_date: Optional[date] = Query(None, description="End date for metrics"),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
) -> Dict[str, Any]:
    """
    Get current agent's ranking among team.

    Returns anonymized ranking (position only, not other agents' data).
    """
    all_agents = await performance_service.get_all_agents_performance(
        db,
        start_date=start_date,
        end_date=end_date,
        sort_by=metric,
        order="desc" if metric != "response_time" else "asc",
    )

    my_rank = None
    total_agents = len(all_agents)

    for agent in all_agents:
        if agent.get("agent", {}).get("id") == str(current_agent.id):
            my_rank = agent.get("rank")
            my_metrics = {
                "conversations_handled": agent.get("conversations_handled", 0),
                "messages_sent": agent.get("messages_sent", 0),
                "resolution_rate": agent.get("resolution_rate", 0),
                "avg_satisfaction": agent.get("avg_satisfaction", 0),
                "avg_response_time_formatted": agent.get("avg_response_time_formatted", "0s"),
            }
            break

    return {
        "rank": my_rank,
        "total_agents": total_agents,
        "metric": metric,
        "my_metrics": my_metrics if my_rank else {},
        "percentile": round((total_agents - my_rank + 1) / total_agents * 100, 1) if my_rank else 0,
    }
