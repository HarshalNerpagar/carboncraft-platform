"""
CarbonCraft AI System - Training Metrics Service

Handles daily metrics collection and training session tracking.
Provides historical data for training effectiveness analysis.
"""

import uuid
from datetime import datetime, timedelta
from typing import Any, Dict, List, Optional

import structlog
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.conversation import Conversation, ConversationStatus
from app.models.message import Message, SenderType
from app.models.order import Order
from app.models.training import DailyMetrics, PromptVersion, TrainingSession

logger = structlog.get_logger()


class TrainingMetricsService:
    """Service for collecting and managing training metrics."""

    def __init__(self, db: AsyncSession):
        self.db = db

    async def collect_daily_metrics(
        self,
        target_date: Optional[datetime] = None,
        force_recalculate: bool = False
    ) -> DailyMetrics:
        """
        Collect metrics for a specific day.

        Args:
            target_date: Date to collect metrics for (defaults to yesterday)
            force_recalculate: If True, overwrites existing metrics

        Returns:
            DailyMetrics object with collected data
        """
        if target_date is None:
            # Default to yesterday
            target_date = datetime.now().replace(
                hour=0, minute=0, second=0, microsecond=0
            ) - timedelta(days=1)
        else:
            # Normalize to start of day
            target_date = target_date.replace(hour=0, minute=0, second=0, microsecond=0)

        # Calculate date range
        date_start = target_date
        date_end = target_date + timedelta(days=1)

        # Check if metrics already exist
        existing = await self.db.execute(
            select(DailyMetrics).where(
                func.date(DailyMetrics.date) == target_date.date()
            )
        )
        existing_metrics = existing.scalar_one_or_none()

        if existing_metrics and not force_recalculate:
            logger.info("Daily metrics already exist", date=target_date)
            return existing_metrics

        # Get conversations for this day
        conv_query = select(Conversation).where(
            and_(
                Conversation.started_at >= date_start,
                Conversation.started_at < date_end
            )
        )
        result = await self.db.execute(conv_query)
        conversations = result.scalars().all()

        # Basic counts
        total_conversations = len(conversations)
        ai_handled = sum(1 for c in conversations if c.ai_handled)
        escalated = sum(
            1 for c in conversations
            if c.status == ConversationStatus.ESCALATED or not c.ai_handled
        )

        # Get orders for conversion tracking
        order_query = select(Order).where(
            and_(
                Order.created_at >= date_start,
                Order.created_at < date_end
            )
        )
        order_result = await self.db.execute(order_query)
        orders = order_result.scalars().all()

        converted = len(orders)
        # Estimate lost as conversations without orders that ended
        lost = sum(
            1 for c in conversations
            if c.status == ConversationStatus.CLOSED and c.id not in [o.conversation_id for o in orders if o.conversation_id]
        )

        # Calculate rates
        conversion_rate = (converted / (converted + lost) * 100) if (converted + lost) > 0 else None
        ai_handle_rate = (ai_handled / total_conversations * 100) if total_conversations > 0 else None

        # Revenue metrics
        total_order_value = sum(o.total_amount or 0 for o in orders)
        avg_order_value = total_order_value / len(orders) if orders else None

        # Message metrics
        message_counts = []
        for conv in conversations:
            msg_query = select(func.count()).select_from(Message).where(
                Message.conversation_id == conv.id
            )
            msg_result = await self.db.execute(msg_query)
            message_counts.append(msg_result.scalar() or 0)

        avg_messages = sum(message_counts) / len(message_counts) if message_counts else None

        # Week tracking
        iso_calendar = target_date.isocalendar()
        week_number = iso_calendar[1]
        year = iso_calendar[0]

        # Create or update metrics
        if existing_metrics:
            metrics = existing_metrics
            metrics.total_conversations = total_conversations
            metrics.ai_handled = ai_handled
            metrics.escalated = escalated
            metrics.converted = converted
            metrics.lost = lost
            metrics.conversion_rate = conversion_rate
            metrics.ai_handle_rate = ai_handle_rate
            metrics.total_order_value = total_order_value
            metrics.avg_order_value = avg_order_value
            metrics.avg_messages_per_conversation = avg_messages
            metrics.week_number = week_number
            metrics.year = year
        else:
            metrics = DailyMetrics(
                date=target_date,
                total_conversations=total_conversations,
                ai_handled=ai_handled,
                escalated=escalated,
                converted=converted,
                lost=lost,
                conversion_rate=conversion_rate,
                ai_handle_rate=ai_handle_rate,
                total_order_value=total_order_value,
                avg_order_value=avg_order_value,
                avg_messages_per_conversation=avg_messages,
                week_number=week_number,
                year=year,
            )
            self.db.add(metrics)

        await self.db.commit()
        await self.db.refresh(metrics)

        logger.info(
            "Daily metrics collected",
            date=target_date,
            conversations=total_conversations,
            converted=converted,
            conversion_rate=conversion_rate
        )

        return metrics

    async def get_metrics_range(
        self,
        start_date: datetime,
        end_date: datetime
    ) -> List[DailyMetrics]:
        """Get metrics for a date range."""
        query = select(DailyMetrics).where(
            and_(
                DailyMetrics.date >= start_date,
                DailyMetrics.date <= end_date
            )
        ).order_by(DailyMetrics.date)

        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def get_weekly_summary(
        self,
        year: int,
        week_number: int
    ) -> Dict[str, Any]:
        """Get aggregated metrics for a specific week."""
        query = select(DailyMetrics).where(
            and_(
                DailyMetrics.year == year,
                DailyMetrics.week_number == week_number
            )
        ).order_by(DailyMetrics.date)

        result = await self.db.execute(query)
        metrics_list = list(result.scalars().all())

        if not metrics_list:
            return {"error": "No metrics found for this week"}

        # Aggregate
        total_conversations = sum(m.total_conversations or 0 for m in metrics_list)
        total_converted = sum(m.converted or 0 for m in metrics_list)
        total_lost = sum(m.lost or 0 for m in metrics_list)
        total_revenue = sum(m.total_order_value or 0 for m in metrics_list)

        conversion_rate = (
            total_converted / (total_converted + total_lost) * 100
            if (total_converted + total_lost) > 0 else None
        )

        return {
            "year": year,
            "week_number": week_number,
            "days_tracked": len(metrics_list),
            "total_conversations": total_conversations,
            "converted": total_converted,
            "lost": total_lost,
            "conversion_rate": round(conversion_rate, 2) if conversion_rate else None,
            "total_revenue": total_revenue,
            "avg_daily_conversations": round(total_conversations / len(metrics_list), 1),
            "daily_breakdown": [
                {
                    "date": m.date.isoformat(),
                    "conversations": m.total_conversations,
                    "converted": m.converted,
                    "conversion_rate": m.conversion_rate,
                }
                for m in metrics_list
            ]
        }

    async def get_trend_data(
        self,
        days: int = 30
    ) -> Dict[str, Any]:
        """Get trend data for the last N days."""
        end_date = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        start_date = end_date - timedelta(days=days)

        metrics = await self.get_metrics_range(start_date, end_date)

        if not metrics:
            return {"error": "No metrics found", "days_requested": days}

        # Calculate trends
        conversion_rates = [m.conversion_rate for m in metrics if m.conversion_rate is not None]
        daily_conversations = [m.total_conversations or 0 for m in metrics]

        # Week-over-week comparison
        mid_point = len(metrics) // 2
        first_half = metrics[:mid_point] if mid_point > 0 else []
        second_half = metrics[mid_point:] if mid_point > 0 else metrics

        first_half_conv_rate = (
            sum(m.conversion_rate or 0 for m in first_half) / len(first_half)
            if first_half else None
        )
        second_half_conv_rate = (
            sum(m.conversion_rate or 0 for m in second_half) / len(second_half)
            if second_half else None
        )

        trend_direction = None
        if first_half_conv_rate and second_half_conv_rate:
            diff = second_half_conv_rate - first_half_conv_rate
            if diff > 2:
                trend_direction = "improving"
            elif diff < -2:
                trend_direction = "declining"
            else:
                trend_direction = "stable"

        return {
            "period_days": days,
            "data_points": len(metrics),
            "avg_conversion_rate": (
                round(sum(conversion_rates) / len(conversion_rates), 2)
                if conversion_rates else None
            ),
            "avg_daily_conversations": (
                round(sum(daily_conversations) / len(daily_conversations), 1)
                if daily_conversations else None
            ),
            "trend_direction": trend_direction,
            "first_half_avg": round(first_half_conv_rate, 2) if first_half_conv_rate else None,
            "second_half_avg": round(second_half_conv_rate, 2) if second_half_conv_rate else None,
            "chart_data": [
                {
                    "date": m.date.strftime("%Y-%m-%d"),
                    "conversion_rate": m.conversion_rate,
                    "conversations": m.total_conversations,
                    "converted": m.converted,
                    "revenue": m.total_order_value,
                }
                for m in metrics
            ]
        }

    # Training Session Management

    async def start_training_session(
        self,
        prompt_type: str,
        trainer: str = "admin"
    ) -> TrainingSession:
        """Start a new training session."""
        # Get current metrics snapshot
        end_date = datetime.now()
        start_date = end_date - timedelta(days=7)
        recent_metrics = await self.get_metrics_range(start_date, end_date)

        metrics_before = {}
        if recent_metrics:
            metrics_before = {
                "avg_conversion_rate": round(
                    sum(m.conversion_rate or 0 for m in recent_metrics) / len(recent_metrics), 2
                ),
                "total_conversations": sum(m.total_conversations or 0 for m in recent_metrics),
                "total_converted": sum(m.converted or 0 for m in recent_metrics),
                "total_revenue": sum(m.total_order_value or 0 for m in recent_metrics),
            }

        # Get current active prompt version
        prompt_query = select(PromptVersion).where(PromptVersion.is_active == True)
        prompt_result = await self.db.execute(prompt_query)
        current_prompt = prompt_result.scalar_one_or_none()

        session = TrainingSession(
            session_date=datetime.now(),
            trainer=trainer,
            prompt_used=prompt_type,
            metrics_before=metrics_before,
            old_prompt_version_id=current_prompt.id if current_prompt else None,
            status="in_progress",
        )
        self.db.add(session)
        await self.db.commit()
        await self.db.refresh(session)

        logger.info(
            "Training session started",
            session_id=str(session.id),
            prompt_type=prompt_type
        )

        return session

    async def complete_training_session(
        self,
        session_id: uuid.UUID,
        issues_found: List[Dict[str, Any]],
        changes_made: List[Dict[str, Any]],
        notes: Optional[str] = None,
        new_prompt_version_id: Optional[uuid.UUID] = None,
        duration_minutes: Optional[int] = None,
    ) -> TrainingSession:
        """Complete a training session with results."""
        query = select(TrainingSession).where(TrainingSession.id == session_id)
        result = await self.db.execute(query)
        session = result.scalar_one_or_none()

        if not session:
            raise ValueError(f"Training session {session_id} not found")

        session.issues_found = issues_found
        session.changes_made = changes_made
        session.notes = notes
        session.new_prompt_version_id = new_prompt_version_id
        session.duration_minutes = duration_minutes
        session.status = "completed"

        await self.db.commit()
        await self.db.refresh(session)

        logger.info(
            "Training session completed",
            session_id=str(session_id),
            issues_found=len(issues_found),
            changes_made=len(changes_made)
        )

        return session

    async def get_recent_sessions(
        self,
        limit: int = 10
    ) -> List[TrainingSession]:
        """Get recent training sessions."""
        query = (
            select(TrainingSession)
            .order_by(TrainingSession.session_date.desc())
            .limit(limit)
        )
        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def get_session_by_id(
        self,
        session_id: uuid.UUID
    ) -> Optional[TrainingSession]:
        """Get a specific training session."""
        query = select(TrainingSession).where(TrainingSession.id == session_id)
        result = await self.db.execute(query)
        return result.scalar_one_or_none()

    async def update_session_impact(
        self,
        session_id: uuid.UUID
    ) -> TrainingSession:
        """
        Update a session's impact metrics (called 7 days after session).

        Compares metrics before and after the training session.
        """
        session = await self.get_session_by_id(session_id)
        if not session:
            raise ValueError(f"Training session {session_id} not found")

        # Get metrics from 7 days after the session
        start_date = session.session_date
        end_date = start_date + timedelta(days=7)

        # Only update if enough time has passed
        if datetime.now() < end_date:
            logger.info(
                "Not enough time for impact assessment",
                session_id=str(session_id),
                days_remaining=(end_date - datetime.now()).days
            )
            return session

        recent_metrics = await self.get_metrics_range(start_date, end_date)

        if recent_metrics:
            metrics_after = {
                "avg_conversion_rate": round(
                    sum(m.conversion_rate or 0 for m in recent_metrics) / len(recent_metrics), 2
                ),
                "total_conversations": sum(m.total_conversations or 0 for m in recent_metrics),
                "total_converted": sum(m.converted or 0 for m in recent_metrics),
                "total_revenue": sum(m.total_order_value or 0 for m in recent_metrics),
            }

            session.metrics_after = metrics_after

            # Generate impact assessment
            before = session.metrics_before or {}
            after = metrics_after

            conv_rate_change = (
                (after.get("avg_conversion_rate", 0) - before.get("avg_conversion_rate", 0))
                if before.get("avg_conversion_rate") else None
            )

            if conv_rate_change is not None:
                if conv_rate_change > 5:
                    impact = f"Significant improvement: +{conv_rate_change:.1f}% conversion rate"
                elif conv_rate_change > 0:
                    impact = f"Slight improvement: +{conv_rate_change:.1f}% conversion rate"
                elif conv_rate_change > -5:
                    impact = f"Minimal change: {conv_rate_change:.1f}% conversion rate"
                else:
                    impact = f"Decline: {conv_rate_change:.1f}% conversion rate - review changes"

                session.impact_assessment = impact

        await self.db.commit()
        await self.db.refresh(session)

        logger.info(
            "Session impact updated",
            session_id=str(session_id),
            impact=session.impact_assessment
        )

        return session

    async def get_dashboard_summary(self) -> Dict[str, Any]:
        """Get summary data for the training dashboard."""
        # Get last 7 days metrics
        end_date = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
        start_date = end_date - timedelta(days=7)
        week_metrics = await self.get_metrics_range(start_date, end_date)

        # Get last 30 days trend
        trend_data = await self.get_trend_data(30)

        # Get recent training sessions
        recent_sessions = await self.get_recent_sessions(5)

        # Calculate this week's stats
        this_week_conv = sum(m.total_conversations or 0 for m in week_metrics)
        this_week_converted = sum(m.converted or 0 for m in week_metrics)
        this_week_lost = sum(m.lost or 0 for m in week_metrics)
        this_week_revenue = sum(m.total_order_value or 0 for m in week_metrics)

        conv_rate = (
            this_week_converted / (this_week_converted + this_week_lost) * 100
            if (this_week_converted + this_week_lost) > 0 else None
        )

        return {
            "this_week": {
                "conversations": this_week_conv,
                "converted": this_week_converted,
                "lost": this_week_lost,
                "conversion_rate": round(conv_rate, 2) if conv_rate else None,
                "revenue": this_week_revenue,
            },
            "trend": {
                "direction": trend_data.get("trend_direction"),
                "avg_conversion_rate": trend_data.get("avg_conversion_rate"),
                "period_days": trend_data.get("period_days"),
            },
            "recent_sessions": [
                {
                    "id": str(s.id),
                    "date": s.session_date.isoformat(),
                    "prompt_used": s.prompt_used,
                    "issues_found": len(s.issues_found or []),
                    "status": s.status,
                    "impact": s.impact_assessment,
                }
                for s in recent_sessions
            ],
            "next_recommended_action": self._get_recommended_action(
                conv_rate, trend_data.get("trend_direction"), recent_sessions
            )
        }

    def _get_recommended_action(
        self,
        current_conv_rate: Optional[float],
        trend: Optional[str],
        recent_sessions: List[TrainingSession]
    ) -> Dict[str, str]:
        """Determine the recommended next training action."""
        # If no sessions yet, recommend starting
        if not recent_sessions:
            return {
                "action": "Start Training",
                "prompt": "A_quick_analysis",
                "reason": "No training sessions recorded yet. Start with a quick analysis."
            }

        last_session = recent_sessions[0]
        days_since_last = (datetime.now() - last_session.session_date).days

        # If more than 7 days since last session
        if days_since_last >= 7:
            return {
                "action": "Weekly Review Due",
                "prompt": "A_quick_analysis",
                "reason": f"Last training was {days_since_last} days ago. Time for weekly review."
            }

        # Based on trend
        if trend == "declining":
            return {
                "action": "Investigate Decline",
                "prompt": "B_deep_analysis",
                "reason": "Conversion rate is declining. Deep analysis recommended."
            }

        # Based on current rate
        if current_conv_rate and current_conv_rate < 20:
            return {
                "action": "Improve Conversions",
                "prompt": "C_objection_audit",
                "reason": f"Conversion rate at {current_conv_rate}%. Check objection handling."
            }

        return {
            "action": "Monitor",
            "prompt": None,
            "reason": "Performance is stable. Continue monitoring."
        }
