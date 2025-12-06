"""
CarbonCraft AI System - Customer Profile Service

Manages persistent customer profiles for smart context management.
Aggregates data from conversations to build comprehensive customer understanding.
Enables personalized AI responses based on customer history.
"""

from collections import Counter
from datetime import datetime
from typing import Dict, List, Optional, Any
from uuid import UUID

import structlog
from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.customer import Customer
from app.models.order import Order, OrderStatus
from app.models.conversation import Conversation
from app.models.rolling_summary import RollingSummary

logger = structlog.get_logger(__name__)


class CustomerProfileService:
    """
    Service for managing customer profiles and providing context for AI.

    Key features:
    - Builds comprehensive customer context (~100 tokens)
    - Aggregates preferences from conversation history
    - Tracks purchase patterns and behavior
    - Updates profiles based on conversation data
    """

    async def get_customer_context(
        self,
        db: AsyncSession,
        customer_id: UUID,
    ) -> Dict[str, Any]:
        """
        Build comprehensive customer context for AI.

        This is the KEY function that provides personalized context.
        Target: ~100 tokens of high-value customer information.

        Args:
            db: Database session
            customer_id: Customer UUID

        Returns:
            Dict with customer context for AI prompt
        """
        # Get customer with eager loading
        result = await db.execute(
            select(Customer).where(Customer.id == customer_id)
        )
        customer = result.scalar_one_or_none()

        if not customer:
            return {"is_new": True, "customer_name": None}

        # Determine if this is a new or returning customer
        is_new = (customer.total_conversations or 0) <= 1

        # Get recent orders for context
        orders_result = await db.execute(
            select(Order)
            .where(Order.customer_id == customer_id)
            .order_by(Order.created_at.desc())
            .limit(5)
        )
        orders = orders_result.scalars().all()

        # Build context object
        context = {
            "is_new": is_new,
            "customer_name": customer.name,
            "lead_score": customer.lead_score,
            "lead_status": customer.lead_status.value if customer.lead_status else "new_lead",

            # Preferences (learned over time)
            "preferences": {
                "language": customer.preferred_language or "hinglish",
                "products": customer.preferred_products or [],
                "budget": customer.budget_range,
                "style": customer.communication_style or "friendly",
            },

            # Purchase history
            "purchase_history": {
                "total_orders": customer.total_orders or 0,
                "total_spent": customer.total_spent or 0,
                "is_repeat_customer": (customer.total_orders or 0) > 0,
                "favorite_product": customer.favorite_card_type,
                "recent_orders": [
                    {
                        "card_type": o.card_type.value if o.card_type else None,
                        "amount": float(o.amount) if o.amount else None,
                        "status": o.status.value if o.status else None,
                    }
                    for o in orders[:3]
                ],
            },

            # Behavioral patterns
            "patterns": {
                "common_objections": customer.common_objections or [],
                "conversion_likelihood": customer.conversion_likelihood,
                "avg_sentiment": customer.avg_sentiment,
            },

            # Location context
            "location": {
                "city": customer.city,
                "state": customer.state,
            },
        }

        logger.debug(
            "Customer context built",
            customer_id=str(customer_id),
            is_new=is_new,
            total_orders=customer.total_orders,
        )

        return context

    async def update_customer_profile(
        self,
        db: AsyncSession,
        customer_id: UUID,
        conversation_id: UUID,
    ) -> None:
        """
        Update customer profile based on conversation data.

        Call this when conversation ends or periodically.
        Aggregates data from rolling summary to update persistent profile.

        Args:
            db: Database session
            customer_id: Customer UUID
            conversation_id: Conversation UUID
        """
        # Get customer
        result = await db.execute(
            select(Customer).where(Customer.id == customer_id)
        )
        customer = result.scalar_one_or_none()

        if not customer:
            logger.warning("Customer not found for profile update", customer_id=str(customer_id))
            return

        # Get rolling summary for this conversation
        summary_result = await db.execute(
            select(RollingSummary).where(
                RollingSummary.conversation_id == conversation_id
            )
        )
        summary = summary_result.scalar_one_or_none()

        if summary:
            # Update preferences from conversation
            await self._update_preferences_from_summary(customer, summary)

            # Update sentiment
            if customer.avg_sentiment is not None:
                # Running average
                customer.avg_sentiment = (customer.avg_sentiment + summary.sentiment_trend) / 2
            else:
                customer.avg_sentiment = summary.sentiment_trend

        # Update conversation count
        conv_count_result = await db.execute(
            select(func.count(Conversation.id)).where(
                Conversation.customer_id == customer_id
            )
        )
        customer.total_conversations = conv_count_result.scalar() or 0

        # Update order stats
        await self._update_order_stats(db, customer)

        # Update conversion likelihood based on behavior
        await self._calculate_conversion_likelihood(db, customer)

        customer.profile_updated_at = datetime.utcnow()
        await db.commit()

        logger.info(
            "Customer profile updated",
            customer_id=str(customer_id),
            total_conversations=customer.total_conversations,
            total_orders=customer.total_orders,
        )

    async def _update_preferences_from_summary(
        self,
        customer: Customer,
        summary: RollingSummary,
    ) -> None:
        """Update customer preferences from rolling summary."""
        # Update interested products
        if summary.interested_products:
            existing = customer.preferred_products or []
            # Merge and deduplicate
            customer.preferred_products = list(set(existing + summary.interested_products))

        # Update budget from preferences
        prefs = summary.customer_preferences or {}
        if prefs.get("budget"):
            customer.budget_range = prefs["budget"]

        # Track objections
        if summary.mentioned_objections:
            existing = customer.common_objections or []
            # Keep track of all objections this customer has raised
            customer.common_objections = list(set(existing + summary.mentioned_objections))

    async def _update_order_stats(
        self,
        db: AsyncSession,
        customer: Customer,
    ) -> None:
        """Update order statistics for customer."""
        # Get all completed orders
        orders_result = await db.execute(
            select(Order).where(
                Order.customer_id == customer.id,
                Order.status.in_([
                    OrderStatus.DELIVERED,
                    OrderStatus.SHIPPED,
                    OrderStatus.IN_PRODUCTION,
                    OrderStatus.ADVANCE_RECEIVED,
                ])
            )
        )
        orders = orders_result.scalars().all()

        customer.total_orders = len(orders)
        customer.total_spent = sum(float(o.amount or 0) for o in orders)

        if orders:
            # Get last order date
            latest_order = max(orders, key=lambda o: o.created_at)
            customer.last_order_date = latest_order.created_at

            # Find favorite card type
            card_types = [o.card_type.value for o in orders if o.card_type]
            if card_types:
                counts = Counter(card_types)
                customer.favorite_card_type = counts.most_common(1)[0][0]

    async def _calculate_conversion_likelihood(
        self,
        db: AsyncSession,
        customer: Customer,
    ) -> None:
        """
        Calculate conversion likelihood based on customer behavior.

        Factors:
        - Lead score (40%)
        - Past conversions (30%)
        - Sentiment (15%)
        - Engagement level (15%)
        """
        score = 0.0

        # Lead score factor (0-40 points)
        if customer.lead_score:
            score += (customer.lead_score / 100) * 0.4

        # Past conversion factor (0-30 points)
        if customer.total_orders and customer.total_orders > 0:
            # Already converted before - high likelihood
            score += 0.3
        elif customer.lead_status and customer.lead_status.value in ["hot_lead", "payment"]:
            score += 0.2

        # Sentiment factor (0-15 points)
        if customer.avg_sentiment:
            score += customer.avg_sentiment * 0.15

        # Engagement factor (0-15 points)
        conversations = customer.total_conversations or 0
        if conversations >= 3:
            score += 0.15
        elif conversations >= 2:
            score += 0.10
        elif conversations >= 1:
            score += 0.05

        customer.conversion_likelihood = min(score, 1.0)

    def format_customer_context_for_prompt(
        self,
        context: Dict[str, Any],
    ) -> str:
        """
        Format customer context for inclusion in AI prompt.

        Target: ~100 tokens of concise, high-value information.

        Args:
            context: Customer context dict

        Returns:
            Formatted string for prompt injection
        """
        if context.get("is_new") and not context.get("customer_name"):
            return "New customer (first conversation)"

        parts = []

        # Name
        if context.get("customer_name"):
            parts.append(f"Name: {context['customer_name']}")

        # Lead status with score
        lead_score = context.get("lead_score", 0)
        if lead_score:
            level = "Hot" if lead_score > 70 else "Warm" if lead_score > 40 else "New"
            parts.append(f"Lead: {level} ({lead_score}/100)")

        # Purchase history
        ph = context.get("purchase_history", {})
        if ph.get("is_repeat_customer"):
            orders = ph.get("total_orders", 0)
            spent = ph.get("total_spent", 0)
            parts.append(f"Repeat customer: {orders} orders, ₹{spent:,.0f} spent")
            if ph.get("favorite_product"):
                parts.append(f"Prefers: {ph['favorite_product']}")

        # Preferences
        prefs = context.get("preferences", {})
        if prefs.get("budget"):
            parts.append(f"Budget: ₹{prefs['budget']}")
        if prefs.get("products"):
            products = prefs["products"][:3]  # Limit to 3
            parts.append(f"Interested in: {', '.join(products)}")

        # Behavioral patterns
        patterns = context.get("patterns", {})
        if patterns.get("common_objections"):
            objections = patterns["common_objections"][:3]  # Limit to 3
            parts.append(f"Past objections: {', '.join(objections)}")

        # Location
        location = context.get("location", {})
        if location.get("city"):
            parts.append(f"Location: {location['city']}")

        # If nothing to show, indicate returning customer
        if not parts:
            return "Returning customer" if not context.get("is_new") else "New customer"

        return "\n".join(parts)

    async def increment_conversation_count(
        self,
        db: AsyncSession,
        customer_id: UUID,
    ) -> None:
        """
        Increment conversation count for customer.

        Call this when a new conversation starts.

        Args:
            db: Database session
            customer_id: Customer UUID
        """
        result = await db.execute(
            select(Customer).where(Customer.id == customer_id)
        )
        customer = result.scalar_one_or_none()

        if customer:
            customer.total_conversations = (customer.total_conversations or 0) + 1
            await db.commit()


# Singleton instance
customer_profile_service = CustomerProfileService()
