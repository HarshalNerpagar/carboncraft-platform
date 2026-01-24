"""
CarbonCraft AI System - Credit Assignment Service

Implements temporal credit assignment for conversion attribution using exponential decay.

Mathematical Model:
==================
credit(t) = conversion_value * e^(-λt)

Where:
- λ (lambda) = 0.1 (decay constant, half-life ≈ 6.93 days)
- t = time difference between message and conversion (in days)
- conversion_value = monetary value of the conversion

Decay Formula Derivation:
========================
The exponential decay function models the diminishing influence of
past interactions on future conversions:

credit(t) = V₀ * e^(-λt)

where:
- V₀ = initial conversion value
- λ = decay rate (0.1 per day)
- t = time elapsed (days)

Half-life calculation:
t₁/₂ = ln(2) / λ = 0.693 / 0.1 ≈ 6.93 days

This means a message sent 7 days before conversion receives ~50% credit.

Example Attribution:
===================
Conversion: ₹2999 order
Messages:
1. Day 0 (10 days ago): credit = 2999 * e^(-0.1*10) = 2999 * 0.368 = ₹1103.63
2. Day 5 (5 days ago):  credit = 2999 * e^(-0.1*5)  = 2999 * 0.606 = ₹1817.39
3. Day 9 (1 day ago):   credit = 2999 * e^(-0.1*1)  = 2999 * 0.905 = ₹2713.40
4. Day 10 (conversion): credit = 2999 * e^(-0.1*0)  = 2999 * 1.000 = ₹2999.00

Total attributed: ₹8,633.42 (can exceed conversion value - this is expected
in multi-touch attribution as all touches receive proportional credit)

Use Cases:
==========
1. Measure AI vs Agent contribution to revenue
2. Identify high-value conversation patterns
3. Optimize conversation stages
4. Agent performance incentives
5. A/B testing of conversation strategies
"""

import math
from datetime import datetime, timezone
from decimal import Decimal, ROUND_HALF_UP
from typing import Dict, List, Optional, Tuple
from uuid import UUID

import structlog
from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.conversation import Conversation
from app.models.conversation_value import ConversationValue, ValueEventType
from app.models.message import Message, SenderType
from app.models.order import Order

logger = structlog.get_logger(__name__)


class CreditAssignmentService:
    """
    Temporal Credit Assignment Service.

    Implements exponential decay credit assignment to measure the
    contribution of each message to conversions.
    """

    # Decay constant: λ = 0.1 per day (half-life ≈ 6.93 days)
    DEFAULT_LAMBDA = Decimal("0.1")

    # Minimum credit threshold (avoid tiny attributions)
    MIN_CREDIT_THRESHOLD = Decimal("0.01")

    def __init__(self, db: AsyncSession):
        """
        Initialize the credit assignment service.

        Args:
            db: Async database session
        """
        self.db = db

    def calculate_decay_factor(
        self,
        time_delta_days: Decimal,
        lambda_value: Optional[Decimal] = None,
    ) -> Decimal:
        """
        Calculate exponential decay factor: e^(-λt)

        Mathematical Formula:
        decay_factor = e^(-λt)

        Args:
            time_delta_days: Time difference in days (t)
            lambda_value: Decay constant (λ), defaults to 0.1

        Returns:
            Decay factor (0 to 1)

        Example:
            >>> service.calculate_decay_factor(Decimal("0"), Decimal("0.1"))
            Decimal("1.0000")  # Day of conversion: 100% credit

            >>> service.calculate_decay_factor(Decimal("7"), Decimal("0.1"))
            Decimal("0.4966")  # 7 days ago: ~50% credit

            >>> service.calculate_decay_factor(Decimal("30"), Decimal("0.1"))
            Decimal("0.0498")  # 30 days ago: ~5% credit
        """
        if lambda_value is None:
            lambda_value = self.DEFAULT_LAMBDA

        # Prevent negative time
        if time_delta_days < 0:
            time_delta_days = Decimal("0")

        # Calculate e^(-λt)
        # Convert to float for math.exp, then back to Decimal
        exponent = float(-lambda_value * time_delta_days)
        decay = math.exp(exponent)

        # Round to 8 decimal places for precision
        return Decimal(str(decay)).quantize(Decimal("0.00000001"), rounding=ROUND_HALF_UP)

    def calculate_attributed_credit(
        self,
        conversion_value: Decimal,
        time_delta_days: Decimal,
        lambda_value: Optional[Decimal] = None,
    ) -> Tuple[Decimal, Decimal]:
        """
        Calculate attributed credit using exponential decay.

        Formula:
        credit(t) = conversion_value * e^(-λt)

        Args:
            conversion_value: Total conversion value (₹)
            time_delta_days: Time difference in days
            lambda_value: Decay constant (default: 0.1)

        Returns:
            Tuple of (attributed_credit, decay_factor)

        Example:
            >>> service.calculate_attributed_credit(
            ...     Decimal("2999"),  # Order value
            ...     Decimal("7"),     # 7 days ago
            ...     Decimal("0.1")    # Lambda
            ... )
            (Decimal("1489.13"), Decimal("0.4966"))
        """
        if lambda_value is None:
            lambda_value = self.DEFAULT_LAMBDA

        # Calculate decay factor
        decay_factor = self.calculate_decay_factor(time_delta_days, lambda_value)

        # Calculate attributed credit
        attributed_credit = conversion_value * decay_factor

        # Round to 4 decimal places (₹0.0001 precision)
        attributed_credit = attributed_credit.quantize(
            Decimal("0.0001"),
            rounding=ROUND_HALF_UP,
        )

        return attributed_credit, decay_factor

    async def assign_credit_to_conversation(
        self,
        conversation_id: UUID,
        order_id: UUID,
        event_type: ValueEventType = ValueEventType.ORDER_CREATED,
        conversion_value: Optional[Decimal] = None,
        conversion_timestamp: Optional[datetime] = None,
        lambda_value: Optional[Decimal] = None,
    ) -> List[ConversationValue]:
        """
        Assign credit to all messages in a conversation for a conversion event.

        This is the primary method for attribution. It:
        1. Fetches all messages in the conversation before conversion
        2. Calculates time delta for each message
        3. Applies exponential decay formula
        4. Stores attribution records in database

        Args:
            conversation_id: Conversation that led to conversion
            order_id: Order that represents the conversion
            event_type: Type of value event (order, payment, delivery)
            conversion_value: Value to attribute (defaults to order amount)
            conversion_timestamp: When conversion occurred (defaults to now)
            lambda_value: Decay constant (defaults to 0.1)

        Returns:
            List of created ConversationValue records

        Raises:
            ValueError: If conversation or order not found

        Example:
            >>> # Customer places ₹2999 order after 3-message conversation
            >>> await service.assign_credit_to_conversation(
            ...     conversation_id=UUID("..."),
            ...     order_id=UUID("..."),
            ...     event_type=ValueEventType.ORDER_CREATED,
            ... )
            [
                ConversationValue(message_id=msg1, credit=1103.63),  # 10 days ago
                ConversationValue(message_id=msg2, credit=1817.39),  # 5 days ago
                ConversationValue(message_id=msg3, credit=2713.40),  # 1 day ago
            ]
        """
        if lambda_value is None:
            lambda_value = self.DEFAULT_LAMBDA

        if conversion_timestamp is None:
            conversion_timestamp = datetime.now(timezone.utc)

        # Fetch order to get conversion value
        order_result = await self.db.execute(
            select(Order).where(Order.id == order_id)
        )
        order = order_result.scalar_one_or_none()
        if not order:
            raise ValueError(f"Order {order_id} not found")

        # Use order amount if conversion_value not provided
        if conversion_value is None:
            conversion_value = order.amount

        # Fetch conversation
        conv_result = await self.db.execute(
            select(Conversation).where(Conversation.id == conversation_id)
        )
        conversation = conv_result.scalar_one_or_none()
        if not conversation:
            raise ValueError(f"Conversation {conversation_id} not found")

        # Fetch all messages before conversion
        messages_result = await self.db.execute(
            select(Message)
            .where(
                and_(
                    Message.conversation_id == conversation_id,
                    Message.created_at <= conversion_timestamp,
                )
            )
            .order_by(Message.created_at)
        )
        messages = list(messages_result.scalars().all())

        if not messages:
            logger.warning(
                "No messages found for credit assignment",
                conversation_id=str(conversation_id),
                order_id=str(order_id),
            )
            return []

        total_touches = len(messages)

        logger.info(
            "Starting credit assignment",
            conversation_id=str(conversation_id),
            order_id=str(order_id),
            event_type=event_type.value,
            conversion_value=str(conversion_value),
            total_messages=total_touches,
            lambda_value=str(lambda_value),
        )

        # Create attribution records
        attribution_records: List[ConversationValue] = []

        for idx, message in enumerate(messages, start=1):
            # Calculate time delta in days
            time_delta = conversion_timestamp - message.created_at
            time_delta_days = Decimal(str(time_delta.total_seconds() / 86400))

            # Calculate attributed credit
            attributed_credit, decay_factor = self.calculate_attributed_credit(
                conversion_value=conversion_value,
                time_delta_days=time_delta_days,
                lambda_value=lambda_value,
            )

            # Skip if credit is below threshold (avoid noise)
            if attributed_credit < self.MIN_CREDIT_THRESHOLD:
                logger.debug(
                    "Skipping low credit attribution",
                    message_id=str(message.id),
                    credit=str(attributed_credit),
                    threshold=str(self.MIN_CREDIT_THRESHOLD),
                )
                continue

            # Create attribution record
            value_record = ConversationValue(
                conversation_id=conversation_id,
                message_id=message.id,
                order_id=order_id,
                event_type=event_type,
                conversion_value=conversion_value,
                attributed_credit=attributed_credit,
                time_delta_days=time_delta_days,
                decay_lambda=lambda_value,
                decay_factor=decay_factor,
                total_touches=total_touches,
                touch_index=idx,
                message_sender_type=message.sender_type.value,
                conversion_timestamp=conversion_timestamp,
            )

            self.db.add(value_record)
            attribution_records.append(value_record)

            logger.debug(
                "Attributed credit to message",
                message_id=str(message.id),
                sender=message.sender_type.value,
                time_delta_days=str(time_delta_days),
                decay_factor=str(decay_factor),
                attributed_credit=str(attributed_credit),
                touch_index=idx,
            )

        # Commit all records
        await self.db.commit()

        # Calculate total attribution (for logging)
        total_attributed = sum(
            (r.attributed_credit for r in attribution_records),
            Decimal("0"),
        )

        logger.info(
            "Credit assignment complete",
            conversation_id=str(conversation_id),
            order_id=str(order_id),
            records_created=len(attribution_records),
            total_attributed=str(total_attributed),
            conversion_value=str(conversion_value),
            attribution_ratio=str(total_attributed / conversion_value if conversion_value else 0),
        )

        return attribution_records

    async def get_conversation_total_credit(
        self,
        conversation_id: UUID,
        event_type: Optional[ValueEventType] = None,
    ) -> Decimal:
        """
        Get total attributed credit for a conversation.

        Args:
            conversation_id: Conversation to query
            event_type: Filter by event type (optional)

        Returns:
            Total attributed credit (sum of all credits)

        Example:
            >>> await service.get_conversation_total_credit(conv_id)
            Decimal("8633.42")  # Total credit across all conversions
        """
        query = select(func.sum(ConversationValue.attributed_credit)).where(
            ConversationValue.conversation_id == conversation_id
        )

        if event_type:
            query = query.where(ConversationValue.event_type == event_type)

        result = await self.db.execute(query)
        total = result.scalar() or Decimal("0")

        return total

    async def get_agent_total_credit(
        self,
        sender_type: SenderType,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> Decimal:
        """
        Get total attributed credit for a sender type (AI vs Agent).

        Useful for measuring AI/Agent contribution to revenue.

        Args:
            sender_type: SenderType.AI or SenderType.AGENT
            start_date: Filter from date (optional)
            end_date: Filter to date (optional)

        Returns:
            Total attributed credit

        Example:
            >>> # Total AI contribution this month
            >>> await service.get_agent_total_credit(
            ...     sender_type=SenderType.AI,
            ...     start_date=datetime(2025, 1, 1),
            ...     end_date=datetime(2025, 1, 31),
            ... )
            Decimal("125430.50")
        """
        query = select(func.sum(ConversationValue.attributed_credit)).where(
            ConversationValue.message_sender_type == sender_type.value
        )

        if start_date:
            query = query.where(ConversationValue.conversion_timestamp >= start_date)
        if end_date:
            query = query.where(ConversationValue.conversion_timestamp <= end_date)

        result = await self.db.execute(query)
        total = result.scalar() or Decimal("0")

        return total

    async def get_message_credit_breakdown(
        self,
        conversation_id: UUID,
        order_id: UUID,
    ) -> List[Dict]:
        """
        Get detailed credit breakdown for a specific conversation-order pair.

        Returns structured data for analysis and visualization.

        Args:
            conversation_id: Conversation to analyze
            order_id: Specific order

        Returns:
            List of credit attribution records with details

        Example:
            >>> breakdown = await service.get_message_credit_breakdown(conv_id, order_id)
            >>> breakdown
            [
                {
                    'message_id': 'uuid1',
                    'sender_type': 'customer',
                    'touch_index': 1,
                    'time_delta_days': 10.5,
                    'decay_factor': 0.3499,
                    'attributed_credit': 1049.70,
                    'credit_percentage': 15.2,
                },
                ...
            ]
        """
        result = await self.db.execute(
            select(ConversationValue)
            .where(
                and_(
                    ConversationValue.conversation_id == conversation_id,
                    ConversationValue.order_id == order_id,
                )
            )
            .order_by(ConversationValue.touch_index)
        )
        records = list(result.scalars().all())

        # Calculate total for percentage
        total_credit = sum((r.attributed_credit for r in records), Decimal("0"))

        breakdown = []
        for record in records:
            percentage = (
                (record.attributed_credit / total_credit * 100)
                if total_credit > 0
                else Decimal("0")
            )

            breakdown.append({
                "message_id": str(record.message_id) if record.message_id else None,
                "sender_type": record.message_sender_type,
                "touch_index": record.touch_index,
                "time_delta_days": float(record.time_delta_days),
                "decay_factor": float(record.decay_factor),
                "attributed_credit": float(record.attributed_credit),
                "credit_percentage": float(percentage.quantize(Decimal("0.01"))),
                "conversion_value": float(record.conversion_value),
            })

        return breakdown

    async def analyze_conversion_pattern(
        self,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> Dict:
        """
        Analyze conversion patterns across all attributed conversations.

        Provides insights into:
        - Average time to conversion
        - Credit distribution by sender type
        - Most valuable conversation stages

        Args:
            start_date: Filter from date
            end_date: Filter to date

        Returns:
            Dictionary with analysis metrics

        Example:
            >>> analysis = await service.analyze_conversion_pattern(
            ...     start_date=datetime(2025, 1, 1),
            ...     end_date=datetime(2025, 1, 31),
            ... )
            >>> analysis
            {
                'total_conversions': 45,
                'total_value': 134955.00,
                'avg_time_to_conversion_days': 5.2,
                'ai_credit': 98234.50,
                'agent_credit': 36720.50,
                'customer_credit': 0.00,
                'ai_percentage': 72.8,
                'agent_percentage': 27.2,
            }
        """
        query = select(ConversationValue)

        if start_date:
            query = query.where(ConversationValue.conversion_timestamp >= start_date)
        if end_date:
            query = query.where(ConversationValue.conversion_timestamp <= end_date)

        result = await self.db.execute(query)
        records = list(result.scalars().all())

        if not records:
            return {
                "total_conversions": 0,
                "total_value": 0.0,
                "avg_time_to_conversion_days": 0.0,
                "ai_credit": 0.0,
                "agent_credit": 0.0,
                "customer_credit": 0.0,
                "ai_percentage": 0.0,
                "agent_percentage": 0.0,
            }

        # Calculate metrics
        unique_conversions = len(set(r.order_id for r in records))
        total_value = sum((r.conversion_value for r in records), Decimal("0"))
        avg_time = sum((r.time_delta_days for r in records), Decimal("0")) / len(records)

        # Credit by sender type
        ai_credit = sum(
            (r.attributed_credit for r in records if r.message_sender_type == "ai"),
            Decimal("0"),
        )
        agent_credit = sum(
            (r.attributed_credit for r in records if r.message_sender_type == "agent"),
            Decimal("0"),
        )
        customer_credit = sum(
            (r.attributed_credit for r in records if r.message_sender_type == "customer"),
            Decimal("0"),
        )

        total_credit = ai_credit + agent_credit + customer_credit

        ai_percentage = (ai_credit / total_credit * 100) if total_credit > 0 else Decimal("0")
        agent_percentage = (agent_credit / total_credit * 100) if total_credit > 0 else Decimal("0")

        return {
            "total_conversions": unique_conversions,
            "total_value": float(total_value),
            "avg_time_to_conversion_days": float(avg_time.quantize(Decimal("0.1"))),
            "ai_credit": float(ai_credit),
            "agent_credit": float(agent_credit),
            "customer_credit": float(customer_credit),
            "ai_percentage": float(ai_percentage.quantize(Decimal("0.1"))),
            "agent_percentage": float(agent_percentage.quantize(Decimal("0.1"))),
        }
