"""
CarbonCraft AI System - Lead Scoring Service

Core engine for calculating and updating lead scores based on
customer messages, behavior patterns, and engagement signals.

Score Ranges:
- 80-100: Hot Lead
- 60-79: Warm Lead
- 40-59: Interested
- 20-39: Cold Lead
- 0-19: Inactive
"""

import re
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Dict, List, Optional, Tuple
from uuid import UUID

import structlog
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

logger = structlog.get_logger(__name__)

from app.models.conversation import Conversation
from app.models.customer import Customer, LeadStatus
from app.models.lead_score import (
    LeadScoreAlert,
    LeadScoreHistory,
    ScoreEventType,
    ScoringPattern,
)
from app.models.message import Message, MessageType


class LeadScoringService:
    """
    Lead Scoring Engine for CarbonCraft.

    Calculates lead scores based on:
    - Engagement signals (card photos, design inquiries)
    - Purchase intent (payment/delivery questions)
    - Customer profile (returning, referral, bulk)
    - Negative signals (price objections, delays)
    """

    MAX_SCORE = 100
    MIN_SCORE = 0

    # Score thresholds for status
    HOT_THRESHOLD = 80
    WARM_THRESHOLD = 60
    INTERESTED_THRESHOLD = 40
    COLD_THRESHOLD = 20

    def __init__(self, db: AsyncSession):
        self.db = db
        self._patterns_cache: Optional[List[ScoringPattern]] = None
        self._patterns_cache_time: Optional[datetime] = None

    async def get_patterns(self, force_refresh: bool = False) -> List[ScoringPattern]:
        """
        Get active scoring patterns with caching.

        Args:
            force_refresh: Force refresh of cache

        Returns:
            List of active ScoringPattern objects
        """
        cache_duration = timedelta(minutes=5)

        if (
            not force_refresh
            and self._patterns_cache is not None
            and self._patterns_cache_time
            and datetime.utcnow() - self._patterns_cache_time < cache_duration
        ):
            logger.debug("Using cached patterns", count=len(self._patterns_cache))
            return self._patterns_cache

        result = await self.db.execute(
            select(ScoringPattern)
            .where(ScoringPattern.is_active == True)
            .order_by(ScoringPattern.priority.desc())
        )
        self._patterns_cache = list(result.scalars().all())
        self._patterns_cache_time = datetime.utcnow()
        logger.info("Loaded scoring patterns from DB", count=len(self._patterns_cache))
        return self._patterns_cache

    def get_status_from_score(self, score: int) -> str:
        """
        Convert numeric score to lead status label.

        Args:
            score: Numeric lead score (0-100)

        Returns:
            Lead status string
        """
        if score >= self.HOT_THRESHOLD:
            return LeadStatus.HOT_LEAD.value
        elif score >= self.WARM_THRESHOLD:
            return LeadStatus.WARM_LEAD.value
        elif score >= self.INTERESTED_THRESHOLD:
            return LeadStatus.NEW_LEAD.value  # "Interested" maps to NEW_LEAD
        elif score >= self.COLD_THRESHOLD:
            return LeadStatus.NEW_LEAD.value  # "Cold" maps to NEW_LEAD
        else:
            return LeadStatus.NEW_LEAD.value  # "Inactive" maps to NEW_LEAD

    async def analyze_message(
        self,
        message_content: str,
        has_media: bool = False,
        media_type: Optional[str] = None,
    ) -> List[Tuple[ScoringPattern, str]]:
        """
        Analyze a message and return matching scoring patterns.

        Args:
            message_content: The text content of the message
            has_media: Whether the message contains media
            media_type: Type of media (image, document, audio, video)

        Returns:
            List of (pattern, matched_keyword) tuples
        """
        patterns = await self.get_patterns()
        matches: List[Tuple[ScoringPattern, str]] = []

        content_lower = message_content.lower() if message_content else ""
        logger.info(
            "Analyzing message for scoring",
            content_preview=content_lower[:100] if content_lower else "(empty)",
            has_media=has_media,
            media_type=media_type,
            patterns_count=len(patterns),
        )

        for pattern in patterns:
            # Skip if requires media but none provided
            if pattern.requires_media and not has_media:
                continue

            # Check media type for card photos
            if pattern.event_type == ScoreEventType.SENT_CARD_PHOTO.value:
                if has_media and media_type in ["image", "document"]:
                    matches.append((pattern, "media_upload"))
                continue

            # Check for shared custom design (requires media + design keywords)
            if pattern.event_type == ScoreEventType.SHARED_CUSTOM_DESIGN.value:
                if has_media and media_type in ["image", "document"]:
                    # Check if message mentions design/logo
                    if pattern.keywords:
                        for keyword in pattern.keywords:
                            if keyword.lower() in content_lower:
                                matches.append((pattern, keyword))
                                break
                continue

            # Skip if has keywords but content too short
            if pattern.keywords and pattern.min_message_length > 0:
                if len(message_content) < pattern.min_message_length:
                    continue

            # Check keywords
            if pattern.keywords:
                for keyword in pattern.keywords:
                    if keyword.lower() in content_lower:
                        logger.info(
                            "Pattern matched!",
                            pattern_name=pattern.name,
                            pattern_type=pattern.event_type,
                            matched_keyword=keyword,
                            points=pattern.base_points,
                        )
                        matches.append((pattern, keyword))
                        break  # Only match once per pattern

            # Check regex pattern
            if pattern.regex_pattern:
                try:
                    if re.search(pattern.regex_pattern, content_lower):
                        matches.append((pattern, "regex_match"))
                except re.error:
                    pass  # Invalid regex, skip

        return matches

    async def check_cooldown(
        self,
        customer_id: UUID,
        event_type: str,
        cooldown_hours: int,
    ) -> bool:
        """
        Check if event is within cooldown period.

        Args:
            customer_id: Customer UUID
            event_type: Type of scoring event
            cooldown_hours: Cooldown period in hours

        Returns:
            True if in cooldown (should skip), False otherwise
        """
        if cooldown_hours <= 0:
            return False

        cutoff = datetime.utcnow() - timedelta(hours=cooldown_hours)

        result = await self.db.execute(
            select(func.count(LeadScoreHistory.id)).where(
                and_(
                    LeadScoreHistory.customer_id == customer_id,
                    LeadScoreHistory.event_type == event_type,
                    LeadScoreHistory.created_at > cutoff,
                )
            )
        )
        count = result.scalar() or 0
        return count > 0

    async def check_max_occurrences(
        self,
        customer_id: UUID,
        event_type: str,
        max_occurrences: int,
    ) -> bool:
        """
        Check if event has reached max occurrences.

        Args:
            customer_id: Customer UUID
            event_type: Type of scoring event
            max_occurrences: Maximum allowed occurrences

        Returns:
            True if at max (should skip), False otherwise
        """
        if max_occurrences <= 0:
            return False

        result = await self.db.execute(
            select(func.count(LeadScoreHistory.id)).where(
                and_(
                    LeadScoreHistory.customer_id == customer_id,
                    LeadScoreHistory.event_type == event_type,
                )
            )
        )
        count = result.scalar() or 0
        return count >= max_occurrences

    async def apply_score_event(
        self,
        customer: Customer,
        event_type: str,
        points: int,
        reason: str,
        conversation_id: Optional[UUID] = None,
        event_data: Optional[Dict] = None,
        triggered_by: str = "system",
        agent_id: Optional[UUID] = None,
    ) -> LeadScoreHistory:
        """
        Apply a scoring event to a customer.
        Updates customer score and creates history record.

        Args:
            customer: Customer object
            event_type: Type of scoring event
            points: Points to add/subtract
            reason: Human-readable reason
            conversation_id: Optional conversation UUID
            event_data: Optional additional data
            triggered_by: Who triggered (system, agent, automation)
            agent_id: Optional agent UUID

        Returns:
            LeadScoreHistory record
        """
        score_before = customer.lead_score or 0

        # Calculate new score with bounds
        new_score = max(self.MIN_SCORE, min(self.MAX_SCORE, score_before + points))
        score_change = new_score - score_before

        # Update customer score
        customer.lead_score = new_score
        customer.lead_status = self.get_status_from_score(new_score)
        customer.last_score_update = datetime.utcnow()

        # Update category scores based on pattern category
        patterns = await self.get_patterns()
        pattern = next(
            (p for p in patterns if p.event_type == event_type),
            None,
        )

        if pattern:
            if pattern.category == "engagement":
                customer.engagement_score = min(
                    30, (customer.engagement_score or 0) + max(0, points)
                )
            elif pattern.category == "intent":
                customer.intent_score = min(
                    40, (customer.intent_score or 0) + max(0, points)
                )
            elif pattern.category == "profile":
                customer.profile_score = min(
                    20, (customer.profile_score or 0) + max(0, points)
                )
            elif pattern.category == "negative":
                customer.negative_score = (customer.negative_score or 0) + abs(points)

        # Create history record
        history = LeadScoreHistory(
            customer_id=customer.id,
            conversation_id=conversation_id,
            score_before=score_before,
            score_after=new_score,
            score_change=score_change,
            event_type=event_type,
            event_reason=reason,
            event_data=event_data,
            triggered_by=triggered_by,
            agent_id=agent_id,
        )
        self.db.add(history)

        # Check if we need to create an alert
        await self._check_and_create_alerts(
            customer, score_before, new_score, conversation_id
        )

        return history

    async def _check_and_create_alerts(
        self,
        customer: Customer,
        score_before: int,
        score_after: int,
        conversation_id: Optional[UUID],
    ) -> None:
        """
        Create alerts based on score changes.

        Args:
            customer: Customer object
            score_before: Previous score
            score_after: New score
            conversation_id: Optional conversation UUID
        """
        alert_type = None
        message = None
        priority = "medium"

        customer_name = customer.name or customer.phone

        # Became hot lead
        if score_before < self.HOT_THRESHOLD and score_after >= self.HOT_THRESHOLD:
            alert_type = "hot_lead"
            message = f"{customer_name} is now a HOT LEAD! Score: {score_after}"
            priority = "high"

        # Going cold (dropped significantly)
        elif score_before >= self.WARM_THRESHOLD and score_after < self.COLD_THRESHOLD:
            alert_type = "going_cold"
            message = f"{customer_name} is going cold. Score dropped to {score_after}"
            priority = "medium"

        # Re-engaged (was cold, now interested+)
        elif (
            score_before < self.COLD_THRESHOLD
            and score_after >= self.INTERESTED_THRESHOLD
        ):
            alert_type = "reengaged"
            message = f"{customer_name} re-engaged! Score: {score_after}"
            priority = "medium"

        if alert_type:
            alert = LeadScoreAlert(
                customer_id=customer.id,
                conversation_id=conversation_id,
                alert_type=alert_type,
                message=message,
                priority=priority,
                current_score=score_after,
                previous_score=score_before,
                expires_at=datetime.utcnow() + timedelta(hours=24),
            )
            self.db.add(alert)

    async def process_message(
        self,
        customer: Customer,
        message: Message,
        conversation: Conversation,
    ) -> List[LeadScoreHistory]:
        """
        Process a new message and update lead score.
        Main entry point for real-time scoring.

        Args:
            customer: Customer object
            message: Message object
            conversation: Conversation object

        Returns:
            List of scoring events created
        """
        events: List[LeadScoreHistory] = []

        # Analyze message content
        # Convert enum to string value for comparison
        msg_type_value = message.message_type.value if hasattr(message.message_type, 'value') else str(message.message_type)
        has_media = msg_type_value in ["image", "document", "audio", "video"]
        logger.info(
            "Processing message for lead scoring",
            customer_id=str(customer.id),
            message_id=str(message.id),
            content_length=len(message.content or ""),
            message_type=msg_type_value,
            has_media=has_media,
            current_score=customer.lead_score,
        )
        matches = await self.analyze_message(
            message.content or "",
            has_media=has_media,
            media_type=msg_type_value,
        )
        logger.info("Message analysis complete", matches_found=len(matches))

        for pattern, matched_keyword in matches:
            # Check cooldown
            if pattern.cooldown_hours > 0:
                in_cooldown = await self.check_cooldown(
                    customer.id, pattern.event_type, pattern.cooldown_hours
                )
                if in_cooldown:
                    continue

            # Check max occurrences
            if pattern.max_occurrences > 0:
                at_max = await self.check_max_occurrences(
                    customer.id, pattern.event_type, pattern.max_occurrences
                )
                if at_max:
                    continue

            # Apply the score
            event = await self.apply_score_event(
                customer=customer,
                event_type=pattern.event_type,
                points=pattern.base_points,
                reason=f"Matched pattern: {pattern.name} (keyword: {matched_keyword})",
                conversation_id=conversation.id,
                event_data={
                    "message_id": str(message.id),
                    "matched_keyword": matched_keyword,
                    "pattern_name": pattern.name,
                },
            )
            events.append(event)

        # Check for quick response bonus
        await self._check_quick_response(customer, conversation, events)

        await self.db.commit()
        return events

    async def _check_quick_response(
        self,
        customer: Customer,
        conversation: Conversation,
        events: List[LeadScoreHistory],
    ) -> None:
        """
        Check if customer responded quickly and award bonus.

        Args:
            customer: Customer object
            conversation: Conversation object
            events: List to append new events to
        """
        # Get last agent/AI message time
        result = await self.db.execute(
            select(Message)
            .where(
                and_(
                    Message.conversation_id == conversation.id,
                    Message.sender_type.in_(["ai", "agent"]),
                )
            )
            .order_by(Message.created_at.desc())
            .limit(1)
        )
        last_response = result.scalar_one_or_none()

        if last_response:
            # Get customer's latest message after the response
            result = await self.db.execute(
                select(Message)
                .where(
                    and_(
                        Message.conversation_id == conversation.id,
                        Message.sender_type == "customer",
                        Message.created_at > last_response.created_at,
                    )
                )
                .order_by(Message.created_at.asc())
                .limit(1)
            )
            customer_response = result.scalar_one_or_none()

            if customer_response:
                response_time = (
                    customer_response.created_at - last_response.created_at
                ).total_seconds()

                # Quick response = within 5 minutes (300 seconds)
                if response_time <= 300:
                    # Check cooldown
                    in_cooldown = await self.check_cooldown(
                        customer.id, ScoreEventType.QUICK_RESPONSE.value, 1
                    )
                    if not in_cooldown:
                        event = await self.apply_score_event(
                            customer=customer,
                            event_type=ScoreEventType.QUICK_RESPONSE.value,
                            points=5,
                            reason=f"Quick response ({int(response_time)}s)",
                            conversation_id=conversation.id,
                        )
                        events.append(event)

    async def apply_time_decay(self, hours_inactive: int = 48) -> int:
        """
        Apply time decay to inactive leads.
        Should be run periodically (e.g., daily cron job).

        Args:
            hours_inactive: Hours of inactivity threshold

        Returns:
            Number of customers affected
        """
        cutoff = datetime.utcnow() - timedelta(hours=hours_inactive)

        # Get customers with no recent activity
        result = await self.db.execute(
            select(Customer).where(
                and_(
                    Customer.lead_score > 0,
                    Customer.is_converted == False,
                    or_(
                        Customer.last_score_update < cutoff,
                        Customer.last_score_update == None,
                    ),
                )
            )
        )
        inactive_customers = list(result.scalars().all())

        decay_count = 0
        for customer in inactive_customers:
            # Apply decay based on current score
            if customer.lead_score >= self.HOT_THRESHOLD:
                decay_points = -10
            elif customer.lead_score >= self.WARM_THRESHOLD:
                decay_points = -7
            elif customer.lead_score >= self.INTERESTED_THRESHOLD:
                decay_points = -5
            else:
                decay_points = -3

            await self.apply_score_event(
                customer=customer,
                event_type=ScoreEventType.TIME_DECAY.value,
                points=decay_points,
                reason=f"No activity for {hours_inactive}+ hours",
                triggered_by="automation",
            )
            decay_count += 1

        await self.db.commit()
        return decay_count

    async def manual_score_adjustment(
        self,
        customer_id: UUID,
        points: int,
        reason: str,
        agent_id: UUID,
    ) -> LeadScoreHistory:
        """
        Allow agents to manually adjust scores.

        Args:
            customer_id: Customer UUID
            points: Points to add/subtract (-50 to +50)
            reason: Reason for adjustment
            agent_id: Agent making the adjustment

        Returns:
            LeadScoreHistory record

        Raises:
            ValueError: If customer not found
        """
        result = await self.db.execute(
            select(Customer).where(Customer.id == customer_id)
        )
        customer = result.scalar_one_or_none()

        if not customer:
            raise ValueError("Customer not found")

        event_type = (
            ScoreEventType.MANUAL_BOOST.value
            if points > 0
            else ScoreEventType.MANUAL_DECREASE.value
        )

        event = await self.apply_score_event(
            customer=customer,
            event_type=event_type,
            points=points,
            reason=reason,
            triggered_by="agent",
            agent_id=agent_id,
        )

        await self.db.commit()
        return event

    async def get_customer_score_breakdown(
        self, customer_id: UUID
    ) -> Optional[Dict]:
        """
        Get detailed score breakdown for a customer.

        Args:
            customer_id: Customer UUID

        Returns:
            Dictionary with score breakdown or None if not found
        """
        result = await self.db.execute(
            select(Customer).where(Customer.id == customer_id)
        )
        customer = result.scalar_one_or_none()

        if not customer:
            return None

        # Get recent events
        result = await self.db.execute(
            select(LeadScoreHistory)
            .where(LeadScoreHistory.customer_id == customer_id)
            .order_by(LeadScoreHistory.created_at.desc())
            .limit(20)
        )
        recent_events = list(result.scalars().all())

        return {
            "total_score": customer.lead_score,
            "status": customer.lead_status.value if hasattr(customer.lead_status, 'value') else customer.lead_status,
            "breakdown": {
                "engagement": customer.engagement_score or 0,
                "intent": customer.intent_score or 0,
                "profile": customer.profile_score or 0,
                "deductions": customer.negative_score or 0,
            },
            "last_updated": customer.last_score_update,
            "recent_events": [
                {
                    "event_type": e.event_type,
                    "points": e.score_change,
                    "reason": e.event_reason,
                    "created_at": e.created_at,
                }
                for e in recent_events
            ],
        }


async def score_order_event(
    db: AsyncSession,
    customer_id: UUID,
    event_type: str,
    order_value: Optional[Decimal] = None,
) -> None:
    """
    Score customer when order events occur.
    Standalone function for order integration.

    Args:
        db: Database session
        customer_id: Customer UUID
        event_type: "order_created" or "payment_received"
        order_value: Optional order value for conversion tracking
    """
    result = await db.execute(select(Customer).where(Customer.id == customer_id))
    customer = result.scalar_one_or_none()

    if not customer:
        return

    service = LeadScoringService(db)

    if event_type == "order_created":
        await service.apply_score_event(
            customer=customer,
            event_type=ScoreEventType.ORDER_CREATED.value,
            points=30,
            reason="Order created",
            triggered_by="system",
        )

        # Mark as converted
        customer.is_converted = True
        customer.converted_at = datetime.utcnow()
        if order_value:
            customer.conversion_value = float(order_value)

    elif event_type == "payment_received":
        await service.apply_score_event(
            customer=customer,
            event_type=ScoreEventType.PAYMENT_RECEIVED.value,
            points=20,
            reason="Payment received",
            triggered_by="system",
        )

    await db.commit()
