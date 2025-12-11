"""
CarbonCraft AI System - Order Validation Service

Validates agent order creation requests with anti-cheat rules.
Ensures agents can only create orders for their assigned conversations.
"""

from datetime import datetime, timedelta, timezone
from decimal import Decimal
from typing import Any, Dict, List, Optional, Tuple
from uuid import UUID

import structlog
from sqlalchemy import and_, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models.agent import Agent, AgentRole
from app.models.conversation import Conversation, ConversationChannel
from app.models.customer import Customer
from app.models.message import Message, SenderType
from app.models.order import Order, OrderCreatedByType, OrderSource, OrderStatus, PaymentStatus

logger = structlog.get_logger(__name__)


class OrderValidationError(Exception):
    """Raised when order validation fails."""

    def __init__(self, message: str, code: str, details: Optional[Dict[str, Any]] = None):
        self.message = message
        self.code = code
        self.details = details or {}
        super().__init__(message)


class OrderValidationService:
    """
    Service for validating agent order creation requests.

    Anti-cheat rules:
    1. Agent must be assigned to or have handled the conversation
    2. Conversation must have sufficient message history
    3. Recent customer engagement required
    4. No duplicate pending orders
    5. Rate limiting per agent
    6. Auto-flagging for suspicious patterns
    """

    # Configuration constants
    MIN_MESSAGES_IN_CONVERSATION = 3
    MIN_CUSTOMER_MESSAGES = 1
    MAX_DAYS_SINCE_LAST_CUSTOMER_MESSAGE = 7
    MAX_ORDERS_PER_AGENT_PER_DAY = 20
    MAX_ORDERS_PER_CONVERSATION = 5
    DUPLICATE_ORDER_COOLDOWN_HOURS = 24

    async def validate_agent_order_creation(
        self,
        db: AsyncSession,
        agent: Agent,
        conversation_id: UUID,
        customer_id: UUID,
    ) -> Tuple[bool, List[str]]:
        """
        Validate if an agent can create an order for a conversation.

        Args:
            db: Database session
            agent: Agent attempting to create the order
            conversation_id: Conversation to create order from
            customer_id: Customer for the order

        Returns:
            Tuple of (is_valid, list of warning flags)

        Raises:
            OrderValidationError: If validation fails
        """
        warnings: List[str] = []

        # Admin bypass - admins can create orders for any customer
        if agent.role == AgentRole.ADMIN:
            logger.info(
                "Admin creating order - bypassing validation",
                agent_id=str(agent.id),
                conversation_id=str(conversation_id),
            )
            return True, []

        # 1. Validate conversation assignment
        await self._validate_conversation_assignment(db, agent, conversation_id)

        # 2. Validate conversation has sufficient history
        conversation_warnings = await self._validate_conversation_history(
            db, conversation_id, customer_id
        )
        warnings.extend(conversation_warnings)

        # 3. Check for duplicate/pending orders
        duplicate_warnings = await self._check_duplicate_orders(
            db, customer_id, conversation_id
        )
        warnings.extend(duplicate_warnings)

        # 4. Check agent rate limits
        rate_limit_warnings = await self._check_agent_rate_limits(db, agent.id)
        warnings.extend(rate_limit_warnings)

        # 5. Check for suspicious patterns
        suspicious_warnings = await self._check_suspicious_patterns(
            db, agent.id, customer_id, conversation_id
        )
        warnings.extend(suspicious_warnings)

        return True, warnings

    async def _validate_conversation_assignment(
        self,
        db: AsyncSession,
        agent: Agent,
        conversation_id: UUID,
    ) -> None:
        """Validate that agent is assigned to or has handled the conversation."""
        result = await db.execute(
            select(Conversation)
            .options(selectinload(Conversation.messages))
            .where(Conversation.id == conversation_id)
        )
        conversation = result.scalar_one_or_none()

        if not conversation:
            raise OrderValidationError(
                message="Conversation not found",
                code="CONVERSATION_NOT_FOUND",
            )

        # Check if agent is currently assigned
        is_assigned = conversation.assigned_to_id == agent.id

        # Check if agent has participated (in handled_by array)
        has_handled = (
            conversation.handled_by
            and str(agent.id) in conversation.handled_by
        )

        # Check if agent has sent messages in this conversation
        agent_messages = [
            m for m in conversation.messages
            if m.sender_type == SenderType.AGENT
        ]
        # Note: We can't easily check which agent sent which message without
        # storing agent_id on messages, so we rely on handled_by

        if not is_assigned and not has_handled:
            raise OrderValidationError(
                message="You are not assigned to this conversation",
                code="NOT_ASSIGNED",
                details={
                    "conversation_id": str(conversation_id),
                    "assigned_to": str(conversation.assigned_to_id) if conversation.assigned_to_id else None,
                },
            )

        logger.info(
            "Agent assignment validated",
            agent_id=str(agent.id),
            conversation_id=str(conversation_id),
            is_assigned=is_assigned,
            has_handled=has_handled,
        )

    async def _validate_conversation_history(
        self,
        db: AsyncSession,
        conversation_id: UUID,
        customer_id: UUID,
    ) -> List[str]:
        """Validate conversation has sufficient message history."""
        warnings = []

        # Get message counts
        result = await db.execute(
            select(
                func.count(Message.id).label("total"),
                func.count(Message.id).filter(Message.sender_type == SenderType.CUSTOMER).label("customer"),
            )
            .where(Message.conversation_id == conversation_id)
        )
        row = result.one()
        total_messages = row.total
        customer_messages = row.customer

        # Check minimum messages
        if total_messages < self.MIN_MESSAGES_IN_CONVERSATION:
            raise OrderValidationError(
                message=f"Conversation needs at least {self.MIN_MESSAGES_IN_CONVERSATION} messages",
                code="INSUFFICIENT_MESSAGES",
                details={
                    "total_messages": total_messages,
                    "required": self.MIN_MESSAGES_IN_CONVERSATION,
                },
            )

        # Check customer engagement
        if customer_messages < self.MIN_CUSTOMER_MESSAGES:
            raise OrderValidationError(
                message="Conversation must have at least one customer message",
                code="NO_CUSTOMER_MESSAGES",
            )

        # Check recency of last customer message
        result = await db.execute(
            select(Conversation.last_customer_message_at)
            .where(Conversation.id == conversation_id)
        )
        last_customer_msg_at = result.scalar_one_or_none()

        if last_customer_msg_at:
            days_since = (datetime.now(timezone.utc) - last_customer_msg_at).days
            if days_since > self.MAX_DAYS_SINCE_LAST_CUSTOMER_MESSAGE:
                warnings.append(f"STALE_CONVERSATION:{days_since}_days")
                logger.warning(
                    "Creating order for stale conversation",
                    conversation_id=str(conversation_id),
                    days_since_last_message=days_since,
                )

        # Low message count warning
        if total_messages < 5:
            warnings.append("LOW_MESSAGE_COUNT")

        return warnings

    async def _check_duplicate_orders(
        self,
        db: AsyncSession,
        customer_id: UUID,
        conversation_id: UUID,
    ) -> List[str]:
        """Check for duplicate or pending orders."""
        warnings = []

        # Check for pending/active orders for this customer
        result = await db.execute(
            select(func.count(Order.id))
            .where(
                Order.customer_id == customer_id,
                Order.status.in_([
                    OrderStatus.PENDING,
                    OrderStatus.CONFIRMED,
                    OrderStatus.ADVANCE_RECEIVED,
                    OrderStatus.DESIGN_PENDING,
                    OrderStatus.DESIGN_APPROVED,
                    OrderStatus.IN_PRODUCTION,
                ]),
            )
        )
        pending_orders = result.scalar_one()

        if pending_orders > 0:
            warnings.append(f"CUSTOMER_HAS_PENDING_ORDERS:{pending_orders}")
            logger.warning(
                "Customer has pending orders",
                customer_id=str(customer_id),
                pending_count=pending_orders,
            )

        # Check orders from this conversation
        result = await db.execute(
            select(func.count(Order.id))
            .where(Order.conversation_id == conversation_id)
        )
        conversation_orders = result.scalar_one()

        if conversation_orders >= self.MAX_ORDERS_PER_CONVERSATION:
            raise OrderValidationError(
                message=f"Maximum orders per conversation ({self.MAX_ORDERS_PER_CONVERSATION}) reached",
                code="MAX_CONVERSATION_ORDERS",
                details={"current_orders": conversation_orders},
            )

        if conversation_orders > 0:
            warnings.append(f"MULTIPLE_ORDERS_SAME_CONVERSATION:{conversation_orders}")

        # Check recent orders for this customer (cooldown)
        cooldown_cutoff = datetime.now(timezone.utc) - timedelta(
            hours=self.DUPLICATE_ORDER_COOLDOWN_HOURS
        )
        result = await db.execute(
            select(func.count(Order.id))
            .where(
                Order.customer_id == customer_id,
                Order.created_at >= cooldown_cutoff,
            )
        )
        recent_orders = result.scalar_one()

        if recent_orders > 0:
            warnings.append(f"RECENT_ORDERS_EXIST:{recent_orders}")

        return warnings

    async def _check_agent_rate_limits(
        self,
        db: AsyncSession,
        agent_id: UUID,
    ) -> List[str]:
        """Check agent daily order creation limits."""
        warnings = []

        # Count orders created by this agent today
        today_start = datetime.now(timezone.utc).replace(
            hour=0, minute=0, second=0, microsecond=0
        )
        result = await db.execute(
            select(func.count(Order.id))
            .where(
                Order.created_by_agent_id == agent_id,
                Order.created_at >= today_start,
            )
        )
        orders_today = result.scalar_one()

        if orders_today >= self.MAX_ORDERS_PER_AGENT_PER_DAY:
            raise OrderValidationError(
                message=f"Daily order limit ({self.MAX_ORDERS_PER_AGENT_PER_DAY}) reached",
                code="DAILY_LIMIT_REACHED",
                details={"orders_today": orders_today},
            )

        if orders_today > 10:
            warnings.append(f"HIGH_DAILY_ORDER_COUNT:{orders_today}")

        return warnings

    async def _check_suspicious_patterns(
        self,
        db: AsyncSession,
        agent_id: UUID,
        customer_id: UUID,
        conversation_id: UUID,
    ) -> List[str]:
        """Check for suspicious patterns that might indicate gaming."""
        warnings = []

        # Check agent's cancellation rate
        week_ago = datetime.now(timezone.utc) - timedelta(days=7)
        result = await db.execute(
            select(
                func.count(Order.id).label("total"),
                func.count(Order.id).filter(
                    Order.status.in_([OrderStatus.CANCELLED, OrderStatus.REFUNDED])
                ).label("cancelled"),
            )
            .where(
                Order.created_by_agent_id == agent_id,
                Order.created_at >= week_ago,
            )
        )
        row = result.one()
        total = row.total
        cancelled = row.cancelled

        if total > 5:
            cancellation_rate = cancelled / total
            if cancellation_rate > 0.3:  # More than 30% cancellation
                warnings.append(f"HIGH_CANCELLATION_RATE:{cancellation_rate:.2%}")
                logger.warning(
                    "Agent has high cancellation rate",
                    agent_id=str(agent_id),
                    rate=cancellation_rate,
                    total=total,
                    cancelled=cancelled,
                )

        # Check for same shipping address from different customers (fraud indicator)
        # This would require more complex queries and is left as a future enhancement

        return warnings

    def should_flag_order(self, warnings: List[str]) -> Tuple[bool, Optional[str]]:
        """
        Determine if an order should be flagged for review based on warnings.

        Args:
            warnings: List of warning codes from validation

        Returns:
            Tuple of (should_flag, flag_reason)
        """
        high_risk_patterns = [
            "HIGH_CANCELLATION_RATE",
            "STALE_CONVERSATION",
            "MULTIPLE_ORDERS_SAME_CONVERSATION",
            "NO_CONVERSATION_LINKED",
        ]

        for warning in warnings:
            for pattern in high_risk_patterns:
                if warning.startswith(pattern):
                    return True, f"Auto-flagged: {warning}"

        # Flag if multiple warnings
        if len(warnings) >= 3:
            return True, f"Multiple risk factors: {', '.join(warnings)}"

        return False, None


# Singleton instance
order_validation_service = OrderValidationService()
