"""
Agent Performance Service

Calculates and manages agent performance metrics.
"""

from datetime import date, datetime, timedelta
from typing import Any, Dict, List, Optional
from uuid import UUID

import structlog
from sqlalchemy import and_, case, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Agent,
    AgentPerformanceSnapshot,
    AgentTarget,
    Conversation,
    ConversationRating,
    ConversationStatus,
    Message,
    Order,
    SenderType,
)

logger = structlog.get_logger(__name__)


class PerformanceService:
    """Service for calculating and managing agent performance metrics."""

    async def get_team_overview(
        self,
        db: AsyncSession,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
    ) -> Dict[str, Any]:
        """
        Get aggregated performance metrics for all agents.

        Returns team totals and averages for the specified date range.
        """
        if not start_date:
            start_date = date.today()
        if not end_date:
            end_date = date.today()

        start_datetime = datetime.combine(start_date, datetime.min.time())
        end_datetime = datetime.combine(end_date, datetime.max.time())

        # Get all active agents
        agents_result = await db.execute(
            select(Agent).where(Agent.is_active == True)
        )
        agents = agents_result.scalars().all()
        agent_ids = [a.id for a in agents]

        if not agent_ids:
            return self._empty_overview()

        # Total conversations assigned to agents in date range
        total_convos = await db.execute(
            select(func.count(Conversation.id)).where(
                and_(
                    Conversation.assigned_to_id.in_(agent_ids),
                    Conversation.assigned_at >= start_datetime,
                    Conversation.assigned_at <= end_datetime,
                )
            )
        )
        total_conversations = total_convos.scalar() or 0

        # Total resolved conversations
        resolved_convos = await db.execute(
            select(func.count(Conversation.id)).where(
                and_(
                    Conversation.assigned_to_id.in_(agent_ids),
                    Conversation.status == ConversationStatus.CLOSED,
                    Conversation.ended_at >= start_datetime,
                    Conversation.ended_at <= end_datetime,
                )
            )
        )
        total_resolved = resolved_convos.scalar() or 0

        # Total messages sent by agents
        total_msgs = await db.execute(
            select(func.count(Message.id)).where(
                and_(
                    Message.sender_type == SenderType.AGENT,
                    Message.created_at >= start_datetime,
                    Message.created_at <= end_datetime,
                )
            )
        )
        total_messages = total_msgs.scalar() or 0

        # Average response time (from agent messages)
        # Calculate based on conversations with agent replies
        avg_response = await self._calculate_avg_response_time(
            db, agent_ids, start_datetime, end_datetime
        )

        # Average satisfaction score
        avg_satisfaction = await db.execute(
            select(func.avg(ConversationRating.rating)).where(
                and_(
                    ConversationRating.agent_id.in_(agent_ids),
                    ConversationRating.rated_at >= start_datetime,
                    ConversationRating.rated_at <= end_datetime,
                )
            )
        )
        avg_sat = avg_satisfaction.scalar() or 0

        # Total ratings count
        ratings_count = await db.execute(
            select(func.count(ConversationRating.id)).where(
                and_(
                    ConversationRating.agent_id.in_(agent_ids),
                    ConversationRating.rated_at >= start_datetime,
                    ConversationRating.rated_at <= end_datetime,
                )
            )
        )
        total_ratings = ratings_count.scalar() or 0

        # Calculate resolution rate
        resolution_rate = (total_resolved / total_conversations * 100) if total_conversations > 0 else 0

        # Get top performer
        top_performer = await self._get_top_performer(db, agent_ids, start_datetime, end_datetime)

        return {
            "period": {
                "start_date": start_date.isoformat(),
                "end_date": end_date.isoformat(),
            },
            "team_size": len(agents),
            "total_conversations": total_conversations,
            "total_resolved": total_resolved,
            "total_messages": total_messages,
            "resolution_rate": round(resolution_rate, 1),
            "avg_response_time_seconds": avg_response,
            "avg_response_time_formatted": self._format_time(avg_response),
            "avg_satisfaction": round(avg_sat, 2) if avg_sat else 0,
            "total_ratings": total_ratings,
            "top_performer": top_performer,
        }

    async def get_all_agents_performance(
        self,
        db: AsyncSession,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        sort_by: str = "conversations",
        order: str = "desc",
    ) -> List[Dict[str, Any]]:
        """
        Get performance metrics for all agents.

        Returns list of agents with their metrics.
        """
        if not start_date:
            start_date = date.today()
        if not end_date:
            end_date = date.today()

        start_datetime = datetime.combine(start_date, datetime.min.time())
        end_datetime = datetime.combine(end_date, datetime.max.time())

        # Get all active agents
        agents_result = await db.execute(
            select(Agent).where(Agent.is_active == True)
        )
        agents = agents_result.scalars().all()

        agent_metrics = []
        for agent in agents:
            metrics = await self.get_agent_performance(
                db, agent.id, start_date, end_date
            )
            metrics["agent"] = {
                "id": str(agent.id),
                "name": agent.name,
                "email": agent.email,
                "role": agent.role.value,
                "is_online": agent.is_online,
                "avatar_url": agent.avatar_url,
                "performance_tier": agent.performance_tier,
            }
            agent_metrics.append(metrics)

        # Sort by specified field
        sort_key = {
            "conversations": lambda x: x.get("conversations_handled", 0),
            "messages": lambda x: x.get("messages_sent", 0),
            "satisfaction": lambda x: x.get("avg_satisfaction", 0),
            "response_time": lambda x: x.get("avg_response_time_seconds", float("inf")),
            "resolution_rate": lambda x: x.get("resolution_rate", 0),
        }.get(sort_by, lambda x: x.get("conversations_handled", 0))

        reverse = order.lower() == "desc"
        if sort_by == "response_time":
            reverse = not reverse  # Lower is better for response time

        agent_metrics.sort(key=sort_key, reverse=reverse)

        # Add rank
        for i, metrics in enumerate(agent_metrics, 1):
            metrics["rank"] = i

        return agent_metrics

    async def get_agent_performance(
        self,
        db: AsyncSession,
        agent_id: UUID,
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
    ) -> Dict[str, Any]:
        """
        Get detailed performance metrics for a specific agent.
        """
        if not start_date:
            start_date = date.today()
        if not end_date:
            end_date = date.today()

        start_datetime = datetime.combine(start_date, datetime.min.time())
        end_datetime = datetime.combine(end_date, datetime.max.time())

        # Conversations handled
        convos_handled = await db.execute(
            select(func.count(Conversation.id)).where(
                and_(
                    Conversation.assigned_to_id == agent_id,
                    Conversation.assigned_at >= start_datetime,
                    Conversation.assigned_at <= end_datetime,
                )
            )
        )
        conversations_handled = convos_handled.scalar() or 0

        # Conversations resolved
        convos_resolved = await db.execute(
            select(func.count(Conversation.id)).where(
                and_(
                    Conversation.assigned_to_id == agent_id,
                    Conversation.status == ConversationStatus.CLOSED,
                    Conversation.ended_at >= start_datetime,
                    Conversation.ended_at <= end_datetime,
                )
            )
        )
        conversations_resolved = convos_resolved.scalar() or 0

        # Active conversations
        active_convos = await db.execute(
            select(func.count(Conversation.id)).where(
                and_(
                    Conversation.assigned_to_id == agent_id,
                    Conversation.status.in_([
                        ConversationStatus.ACTIVE,
                        ConversationStatus.AI_HANDLING,
                        ConversationStatus.WAITING,
                    ]),
                )
            )
        )
        active_conversations = active_convos.scalar() or 0

        # Messages sent
        msgs_sent = await db.execute(
            select(func.count(Message.id)).where(
                and_(
                    Message.sender_type == SenderType.AGENT,
                    Message.created_at >= start_datetime,
                    Message.created_at <= end_datetime,
                    Message.conversation_id.in_(
                        select(Conversation.id).where(
                            Conversation.assigned_to_id == agent_id
                        )
                    ),
                )
            )
        )
        messages_sent = msgs_sent.scalar() or 0

        # Average response time
        avg_response = await self._calculate_avg_response_time(
            db, [agent_id], start_datetime, end_datetime
        )

        # First response time (from assignment to first agent message)
        avg_first_response = await self._calculate_avg_first_response_time(
            db, agent_id, start_datetime, end_datetime
        )

        # Average satisfaction
        avg_sat = await db.execute(
            select(func.avg(ConversationRating.rating)).where(
                and_(
                    ConversationRating.agent_id == agent_id,
                    ConversationRating.rated_at >= start_datetime,
                    ConversationRating.rated_at <= end_datetime,
                )
            )
        )
        avg_satisfaction = avg_sat.scalar() or 0

        # Ratings count
        ratings_count = await db.execute(
            select(func.count(ConversationRating.id)).where(
                and_(
                    ConversationRating.agent_id == agent_id,
                    ConversationRating.rated_at >= start_datetime,
                    ConversationRating.rated_at <= end_datetime,
                )
            )
        )
        total_ratings = ratings_count.scalar() or 0

        # AI handoffs (conversations taken over from AI)
        ai_handoffs = await db.execute(
            select(func.count(Conversation.id)).where(
                and_(
                    Conversation.assigned_to_id == agent_id,
                    Conversation.ai_handled == True,
                    Conversation.assigned_at >= start_datetime,
                    Conversation.assigned_at <= end_datetime,
                )
            )
        )
        ai_handoffs_taken = ai_handoffs.scalar() or 0

        # Resolution rate
        resolution_rate = (conversations_resolved / conversations_handled * 100) if conversations_handled > 0 else 0

        # Get targets for comparison
        targets = await self.get_agent_targets(db, agent_id)

        # Calculate target achievement
        target_achievement = self._calculate_target_achievement(
            conversations_handled=conversations_handled,
            messages_sent=messages_sent,
            avg_response_time=avg_response,
            resolution_rate=resolution_rate,
            avg_satisfaction=avg_satisfaction,
            targets=targets,
        )

        return {
            "agent_id": str(agent_id),
            "period": {
                "start_date": start_date.isoformat(),
                "end_date": end_date.isoformat(),
            },
            "conversations_handled": conversations_handled,
            "conversations_resolved": conversations_resolved,
            "active_conversations": active_conversations,
            "messages_sent": messages_sent,
            "avg_response_time_seconds": avg_response,
            "avg_response_time_formatted": self._format_time(avg_response),
            "avg_first_response_time_seconds": avg_first_response,
            "avg_first_response_time_formatted": self._format_time(avg_first_response),
            "resolution_rate": round(resolution_rate, 1),
            "avg_satisfaction": round(avg_satisfaction, 2) if avg_satisfaction else 0,
            "total_ratings": total_ratings,
            "ai_handoffs_taken": ai_handoffs_taken,
            "targets": targets,
            "target_achievement": target_achievement,
        }

    async def get_agent_trend(
        self,
        db: AsyncSession,
        agent_id: UUID,
        days: int = 30,
    ) -> List[Dict[str, Any]]:
        """
        Get daily performance trend for an agent.
        """
        end_date = date.today()
        start_date = end_date - timedelta(days=days - 1)

        trend = []
        current_date = start_date

        while current_date <= end_date:
            day_start = datetime.combine(current_date, datetime.min.time())
            day_end = datetime.combine(current_date, datetime.max.time())

            # Conversations for the day
            convos = await db.execute(
                select(func.count(Conversation.id)).where(
                    and_(
                        Conversation.assigned_to_id == agent_id,
                        Conversation.assigned_at >= day_start,
                        Conversation.assigned_at <= day_end,
                    )
                )
            )
            conversations = convos.scalar() or 0

            # Messages sent
            msgs = await db.execute(
                select(func.count(Message.id)).where(
                    and_(
                        Message.sender_type == SenderType.AGENT,
                        Message.created_at >= day_start,
                        Message.created_at <= day_end,
                        Message.conversation_id.in_(
                            select(Conversation.id).where(
                                Conversation.assigned_to_id == agent_id
                            )
                        ),
                    )
                )
            )
            messages = msgs.scalar() or 0

            # Resolved
            resolved = await db.execute(
                select(func.count(Conversation.id)).where(
                    and_(
                        Conversation.assigned_to_id == agent_id,
                        Conversation.status == ConversationStatus.CLOSED,
                        Conversation.ended_at >= day_start,
                        Conversation.ended_at <= day_end,
                    )
                )
            )
            resolved_count = resolved.scalar() or 0

            trend.append({
                "date": current_date.isoformat(),
                "conversations": conversations,
                "messages_sent": messages,
                "resolved": resolved_count,
            })

            current_date += timedelta(days=1)

        return trend

    async def get_leaderboard(
        self,
        db: AsyncSession,
        metric: str = "conversations",
        start_date: Optional[date] = None,
        end_date: Optional[date] = None,
        limit: int = 10,
    ) -> List[Dict[str, Any]]:
        """
        Get agent leaderboard ranked by specified metric.
        """
        agents = await self.get_all_agents_performance(
            db,
            start_date=start_date,
            end_date=end_date,
            sort_by=metric,
            order="desc" if metric != "response_time" else "asc",
        )

        return agents[:limit]

    async def get_agent_targets(
        self,
        db: AsyncSession,
        agent_id: Optional[UUID] = None,
    ) -> Dict[str, Any]:
        """
        Get targets for an agent (or team defaults if no agent-specific targets).
        """
        today = date.today()

        # First try agent-specific targets
        if agent_id:
            result = await db.execute(
                select(AgentTarget).where(
                    and_(
                        AgentTarget.agent_id == agent_id,
                        AgentTarget.effective_from <= today,
                        (AgentTarget.effective_until.is_(None)) | (AgentTarget.effective_until >= today),
                    )
                ).order_by(AgentTarget.effective_from.desc()).limit(1)
            )
            target = result.scalar_one_or_none()
            if target:
                return self._target_to_dict(target)

        # Fall back to team defaults (agent_id is NULL)
        result = await db.execute(
            select(AgentTarget).where(
                and_(
                    AgentTarget.agent_id.is_(None),
                    AgentTarget.effective_from <= today,
                    (AgentTarget.effective_until.is_(None)) | (AgentTarget.effective_until >= today),
                )
            ).order_by(AgentTarget.effective_from.desc()).limit(1)
        )
        target = result.scalar_one_or_none()

        if target:
            return self._target_to_dict(target)

        # Return default values if no targets found
        return {
            "daily_conversations_target": 20,
            "daily_messages_target": 100,
            "daily_resolutions_target": 15,
            "target_first_response_seconds": 120,
            "target_avg_response_seconds": 300,
            "target_resolution_rate": 0.85,
            "target_satisfaction": 4.0,
            "daily_conversions_target": 3,
        }

    async def set_targets(
        self,
        db: AsyncSession,
        targets: Dict[str, Any],
        agent_id: Optional[UUID] = None,
    ) -> AgentTarget:
        """
        Set or update targets for an agent or team.
        """
        today = date.today()

        # Expire existing targets
        if agent_id:
            await db.execute(
                AgentTarget.__table__.update().where(
                    and_(
                        AgentTarget.agent_id == agent_id,
                        AgentTarget.effective_until.is_(None),
                    )
                ).values(effective_until=today - timedelta(days=1))
            )
        else:
            await db.execute(
                AgentTarget.__table__.update().where(
                    and_(
                        AgentTarget.agent_id.is_(None),
                        AgentTarget.effective_until.is_(None),
                    )
                ).values(effective_until=today - timedelta(days=1))
            )

        # Create new targets
        new_target = AgentTarget(
            agent_id=agent_id,
            daily_conversations_target=targets.get("daily_conversations_target", 20),
            daily_messages_target=targets.get("daily_messages_target", 100),
            daily_resolutions_target=targets.get("daily_resolutions_target", 15),
            target_first_response_seconds=targets.get("target_first_response_seconds", 120),
            target_avg_response_seconds=targets.get("target_avg_response_seconds", 300),
            target_resolution_rate=targets.get("target_resolution_rate", 0.85),
            target_satisfaction=targets.get("target_satisfaction", 4.0),
            daily_conversions_target=targets.get("daily_conversions_target", 3),
            effective_from=today,
        )

        db.add(new_target)
        await db.commit()
        await db.refresh(new_target)

        return new_target

    # Private helper methods

    async def _calculate_avg_response_time(
        self,
        db: AsyncSession,
        agent_ids: List[UUID],
        start_datetime: datetime,
        end_datetime: datetime,
    ) -> int:
        """Calculate average response time in seconds."""
        # Get conversations with agent replies
        result = await db.execute(
            select(
                func.avg(
                    func.extract(
                        "epoch",
                        Conversation.last_agent_reply_at - Conversation.last_customer_message_at
                    )
                )
            ).where(
                and_(
                    Conversation.assigned_to_id.in_(agent_ids),
                    Conversation.last_agent_reply_at.isnot(None),
                    Conversation.last_customer_message_at.isnot(None),
                    Conversation.last_agent_reply_at >= start_datetime,
                    Conversation.last_agent_reply_at <= end_datetime,
                    Conversation.last_agent_reply_at > Conversation.last_customer_message_at,
                )
            )
        )
        avg_seconds = result.scalar()
        return int(avg_seconds) if avg_seconds and avg_seconds > 0 else 0

    async def _calculate_avg_first_response_time(
        self,
        db: AsyncSession,
        agent_id: UUID,
        start_datetime: datetime,
        end_datetime: datetime,
    ) -> int:
        """Calculate average first response time in seconds."""
        result = await db.execute(
            select(
                func.avg(
                    func.extract(
                        "epoch",
                        Conversation.first_agent_response_at - Conversation.assigned_at
                    )
                )
            ).where(
                and_(
                    Conversation.assigned_to_id == agent_id,
                    Conversation.first_agent_response_at.isnot(None),
                    Conversation.assigned_at.isnot(None),
                    Conversation.first_agent_response_at >= start_datetime,
                    Conversation.first_agent_response_at <= end_datetime,
                    Conversation.first_agent_response_at > Conversation.assigned_at,
                )
            )
        )
        avg_seconds = result.scalar()
        return int(avg_seconds) if avg_seconds and avg_seconds > 0 else 0

    async def _get_top_performer(
        self,
        db: AsyncSession,
        agent_ids: List[UUID],
        start_datetime: datetime,
        end_datetime: datetime,
    ) -> Optional[Dict[str, Any]]:
        """Get the top performing agent by conversations handled."""
        result = await db.execute(
            select(
                Conversation.assigned_to_id,
                func.count(Conversation.id).label("count"),
            )
            .where(
                and_(
                    Conversation.assigned_to_id.in_(agent_ids),
                    Conversation.assigned_at >= start_datetime,
                    Conversation.assigned_at <= end_datetime,
                )
            )
            .group_by(Conversation.assigned_to_id)
            .order_by(func.count(Conversation.id).desc())
            .limit(1)
        )
        top = result.first()

        if not top:
            return None

        agent_result = await db.execute(
            select(Agent).where(Agent.id == top.assigned_to_id)
        )
        agent = agent_result.scalar_one_or_none()

        if not agent:
            return None

        return {
            "id": str(agent.id),
            "name": agent.name,
            "conversations": top.count,
        }

    def _format_time(self, seconds: int) -> str:
        """Format seconds into human-readable time."""
        if seconds == 0:
            return "0s"
        if seconds < 60:
            return f"{seconds}s"
        if seconds < 3600:
            minutes = seconds // 60
            remaining_seconds = seconds % 60
            if remaining_seconds:
                return f"{minutes}m {remaining_seconds}s"
            return f"{minutes}m"
        hours = seconds // 3600
        minutes = (seconds % 3600) // 60
        if minutes:
            return f"{hours}h {minutes}m"
        return f"{hours}h"

    def _target_to_dict(self, target: AgentTarget) -> Dict[str, Any]:
        """Convert AgentTarget to dictionary."""
        return {
            "id": str(target.id),
            "agent_id": str(target.agent_id) if target.agent_id else None,
            "daily_conversations_target": target.daily_conversations_target,
            "daily_messages_target": target.daily_messages_target,
            "daily_resolutions_target": target.daily_resolutions_target,
            "target_first_response_seconds": target.target_first_response_seconds,
            "target_avg_response_seconds": target.target_avg_response_seconds,
            "target_resolution_rate": target.target_resolution_rate,
            "target_satisfaction": target.target_satisfaction,
            "daily_conversions_target": target.daily_conversions_target,
            "effective_from": target.effective_from.isoformat(),
            "effective_until": target.effective_until.isoformat() if target.effective_until else None,
        }

    def _calculate_target_achievement(
        self,
        conversations_handled: int,
        messages_sent: int,
        avg_response_time: int,
        resolution_rate: float,
        avg_satisfaction: float,
        targets: Dict[str, Any],
    ) -> Dict[str, float]:
        """Calculate achievement percentage for each metric."""
        def safe_percentage(actual, target, inverse=False):
            if target == 0:
                return 100 if actual == 0 else 0
            if inverse:
                # For metrics where lower is better (response time)
                return min(100, (target / actual) * 100) if actual > 0 else 100
            return min(100, (actual / target) * 100)

        return {
            "conversations": round(safe_percentage(
                conversations_handled,
                targets.get("daily_conversations_target", 20)
            ), 1),
            "messages": round(safe_percentage(
                messages_sent,
                targets.get("daily_messages_target", 100)
            ), 1),
            "response_time": round(safe_percentage(
                avg_response_time,
                targets.get("target_avg_response_seconds", 300),
                inverse=True
            ), 1),
            "resolution_rate": round(safe_percentage(
                resolution_rate,
                targets.get("target_resolution_rate", 0.85) * 100
            ), 1),
            "satisfaction": round(safe_percentage(
                avg_satisfaction,
                targets.get("target_satisfaction", 4.0)
            ) if avg_satisfaction > 0 else 0, 1),
        }

    def _empty_overview(self) -> Dict[str, Any]:
        """Return empty overview when no data available."""
        return {
            "period": {
                "start_date": date.today().isoformat(),
                "end_date": date.today().isoformat(),
            },
            "team_size": 0,
            "total_conversations": 0,
            "total_resolved": 0,
            "total_messages": 0,
            "resolution_rate": 0,
            "avg_response_time_seconds": 0,
            "avg_response_time_formatted": "0s",
            "avg_satisfaction": 0,
            "total_ratings": 0,
            "top_performer": None,
        }


# Singleton instance
performance_service = PerformanceService()
