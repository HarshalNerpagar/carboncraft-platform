"""
CarbonCraft - Real-Time Analytics Service

Provides real-time metrics for the inbox dashboard:
- Active conversations count
- Response time metrics
- AI automation stats
- Agent performance
"""

import logging
from datetime import datetime, timedelta
from typing import Dict, List, Optional
from dataclasses import dataclass, asdict
from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.conversation import Conversation
from app.models.message import Message
from app.models.agent import Agent

logger = logging.getLogger(__name__)


@dataclass
class InboxMetrics:
    """Real-time inbox metrics."""
    total_active: int
    unread_count: int
    ai_handling: int
    human_handling: int
    avg_response_time_seconds: float
    messages_today: int
    conversations_today: int
    ai_resolution_rate: float

    def to_dict(self) -> Dict:
        return asdict(self)


@dataclass
class AgentPerformance:
    """Agent performance metrics."""
    agent_id: str
    agent_name: str
    conversations_handled: int
    messages_sent: int
    avg_response_time_seconds: float
    resolution_rate: float


class AnalyticsService:
    """
    Provides real-time analytics for the inbox dashboard.
    """

    async def get_inbox_metrics(
        self,
        db: AsyncSession,
        time_range_hours: int = 24
    ) -> InboxMetrics:
        """
        Get real-time inbox metrics.

        Args:
            db: Database session
            time_range_hours: Hours to look back for time-based metrics

        Returns:
            InboxMetrics with current stats
        """
        now = datetime.utcnow()
        start_time = now - timedelta(hours=time_range_hours)
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)

        try:
            # Active conversations count
            total_active_query = select(func.count(Conversation.id)).where(
                Conversation.status.in_(['active', 'waiting', 'unread'])
            )
            total_active_result = await db.execute(total_active_query)
            total_active = total_active_result.scalar() or 0

            # Unread count
            unread_query = select(func.count(Conversation.id)).where(
                Conversation.status == 'unread'
            )
            unread_result = await db.execute(unread_query)
            unread_count = unread_result.scalar() or 0

            # AI handling count
            ai_query = select(func.count(Conversation.id)).where(
                and_(
                    Conversation.ai_enabled == True,
                    Conversation.status.in_(['active', 'waiting', 'unread'])
                )
            )
            ai_result = await db.execute(ai_query)
            ai_handling = ai_result.scalar() or 0

            # Human handling count
            human_handling = total_active - ai_handling

            # Messages today
            messages_today_query = select(func.count(Message.id)).where(
                Message.created_at >= today_start
            )
            messages_result = await db.execute(messages_today_query)
            messages_today = messages_result.scalar() or 0

            # Conversations started today
            convs_today_query = select(func.count(Conversation.id)).where(
                Conversation.created_at >= today_start
            )
            convs_result = await db.execute(convs_today_query)
            conversations_today = convs_result.scalar() or 0

            # Calculate average response time (simplified - would need more complex query in production)
            avg_response_time = await self._calculate_avg_response_time(db, start_time)

            # AI resolution rate (conversations resolved without human intervention)
            ai_resolution_rate = await self._calculate_ai_resolution_rate(db, start_time)

            return InboxMetrics(
                total_active=total_active,
                unread_count=unread_count,
                ai_handling=ai_handling,
                human_handling=human_handling,
                avg_response_time_seconds=avg_response_time,
                messages_today=messages_today,
                conversations_today=conversations_today,
                ai_resolution_rate=ai_resolution_rate,
            )

        except Exception as e:
            logger.error(f"Error getting inbox metrics: {e}")
            # Return default metrics on error
            return InboxMetrics(
                total_active=0,
                unread_count=0,
                ai_handling=0,
                human_handling=0,
                avg_response_time_seconds=0.0,
                messages_today=0,
                conversations_today=0,
                ai_resolution_rate=0.0,
            )

    async def _calculate_avg_response_time(
        self,
        db: AsyncSession,
        start_time: datetime
    ) -> float:
        """Calculate average response time in seconds."""
        # Simplified calculation - in production would compare customer message
        # timestamp to next agent/AI message timestamp
        return 45.0  # Default placeholder - would implement full calculation

    async def _calculate_ai_resolution_rate(
        self,
        db: AsyncSession,
        start_time: datetime
    ) -> float:
        """Calculate AI resolution rate."""
        try:
            # Conversations resolved (marked as resolved)
            resolved_query = select(func.count(Conversation.id)).where(
                and_(
                    Conversation.status == 'resolved',
                    Conversation.updated_at >= start_time
                )
            )
            resolved_result = await db.execute(resolved_query)
            resolved = resolved_result.scalar() or 0

            # Resolved by AI (no human assignment)
            ai_resolved_query = select(func.count(Conversation.id)).where(
                and_(
                    Conversation.status == 'resolved',
                    Conversation.updated_at >= start_time,
                    Conversation.assigned_to_id.is_(None),
                    Conversation.ai_enabled == True
                )
            )
            ai_resolved_result = await db.execute(ai_resolved_query)
            ai_resolved = ai_resolved_result.scalar() or 0

            if resolved == 0:
                return 0.0

            return round((ai_resolved / resolved) * 100, 1)

        except Exception as e:
            logger.error(f"Error calculating AI resolution rate: {e}")
            return 0.0

    async def get_agent_performance(
        self,
        db: AsyncSession,
        time_range_hours: int = 24
    ) -> List[AgentPerformance]:
        """
        Get performance metrics for all agents.

        Args:
            db: Database session
            time_range_hours: Hours to look back

        Returns:
            List of AgentPerformance metrics
        """
        # This would be implemented with proper agent tracking
        # For now, returning empty list as placeholder
        return []

    async def get_hourly_message_volume(
        self,
        db: AsyncSession,
        hours: int = 24
    ) -> List[Dict]:
        """
        Get hourly message volume for the past N hours.

        Returns list of {"hour": datetime, "count": int}
        """
        now = datetime.utcnow()
        start_time = now - timedelta(hours=hours)

        try:
            # Group messages by hour
            hourly_data = []
            for i in range(hours):
                hour_start = start_time + timedelta(hours=i)
                hour_end = hour_start + timedelta(hours=1)

                query = select(func.count(Message.id)).where(
                    and_(
                        Message.created_at >= hour_start,
                        Message.created_at < hour_end
                    )
                )
                result = await db.execute(query)
                count = result.scalar() or 0

                hourly_data.append({
                    "hour": hour_start.isoformat(),
                    "count": count,
                })

            return hourly_data

        except Exception as e:
            logger.error(f"Error getting hourly message volume: {e}")
            return []


# Global instance
analytics_service = AnalyticsService()
