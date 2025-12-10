"""
CarbonCraft Admin API - Analytics Endpoints

Provides real-time analytics data for the inbox dashboard.
"""

from fastapi import APIRouter, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from typing import Dict, List

from app.core.database import get_db
from app.services.analytics_service import analytics_service
from app.api.deps import get_current_agent
from app.models.agent import Agent

router = APIRouter(prefix="/analytics", tags=["Analytics"])


@router.get("/inbox-metrics")
async def get_inbox_metrics(
    time_range_hours: int = 24,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
) -> Dict:
    """
    Get real-time inbox metrics.

    Returns:
        - total_active: Active conversations
        - unread_count: Unread messages
        - ai_handling: Conversations being handled by AI
        - human_handling: Conversations assigned to humans
        - avg_response_time_seconds: Average response time
        - messages_today: Messages received today
        - conversations_today: New conversations today
        - ai_resolution_rate: Percentage resolved by AI
    """
    metrics = await analytics_service.get_inbox_metrics(db, time_range_hours)
    return metrics.to_dict()


@router.get("/hourly-volume")
async def get_hourly_message_volume(
    hours: int = 24,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
) -> List[Dict]:
    """
    Get hourly message volume for the past N hours.

    Returns list of {"hour": datetime, "count": int}
    """
    return await analytics_service.get_hourly_message_volume(db, hours)


@router.get("/agent-performance")
async def get_agent_performance(
    time_range_hours: int = 24,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
) -> List[Dict]:
    """
    Get performance metrics for all agents.

    Returns list of agent performance data.
    """
    performance = await analytics_service.get_agent_performance(db, time_range_hours)
    return [
        {
            "agent_id": p.agent_id,
            "agent_name": p.agent_name,
            "conversations_handled": p.conversations_handled,
            "messages_sent": p.messages_sent,
            "avg_response_time_seconds": p.avg_response_time_seconds,
            "resolution_rate": p.resolution_rate,
        }
        for p in performance
    ]
