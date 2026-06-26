"""
CarbonCraft AI System - Dashboard API Endpoints

Provides statistics and analytics for the admin dashboard.
"""

from datetime import datetime, timedelta
from decimal import Decimal
from typing import Optional

import structlog
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models import Conversation, Customer, Message, Order, ConversationStatus, SenderType, LeadStatus, Agent, OrderStatus
from app.api.deps import get_current_agent

# Order statuses to EXCLUDE from revenue calculations
# Only confirmed/completed orders should count as revenue
REVENUE_EXCLUDED_STATUSES = [OrderStatus.PENDING, OrderStatus.CANCELLED, OrderStatus.REFUNDED]

logger = structlog.get_logger(__name__)

router = APIRouter(tags=["Dashboard"])


class DashboardStats(BaseModel):
    """Dashboard statistics response."""
    total_conversations: int
    active_conversations: int
    total_customers: int
    new_leads_today: int
    messages_today: int
    ai_handled_percentage: float
    total_orders: int
    revenue_this_month: str
    # New fields for dashboard restructure
    conversations_today: int
    conversations_last_7_days: int
    revenue_last_7_days: str


class ConversationMetric(BaseModel):
    """Conversation metrics by date."""
    date: str
    total: int
    ai_handled: int
    human_handled: int


class LeadDistribution(BaseModel):
    """Lead status distribution."""
    new: int
    engaged: int
    qualified: int
    converted: int
    lost: int


@router.get("/stats", response_model=DashboardStats)
async def get_dashboard_stats(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Get dashboard statistics.

    Returns key metrics for the dashboard overview.
    """
    # Get total conversations
    total_conv_query = select(func.count()).select_from(Conversation)
    total_conv_result = await db.execute(total_conv_query)
    total_conversations = total_conv_result.scalar() or 0

    # Get active conversations
    active_conv_query = select(func.count()).select_from(Conversation).where(
        Conversation.status == ConversationStatus.ACTIVE
    )
    active_conv_result = await db.execute(active_conv_query)
    active_conversations = active_conv_result.scalar() or 0

    # Get total customers
    total_cust_query = select(func.count()).select_from(Customer)
    total_cust_result = await db.execute(total_cust_query)
    total_customers = total_cust_result.scalar() or 0

    # Get new leads today
    today_start = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)
    new_leads_query = select(func.count()).select_from(Customer).where(
        Customer.created_at >= today_start
    )
    new_leads_result = await db.execute(new_leads_query)
    new_leads_today = new_leads_result.scalar() or 0

    # Get messages today
    messages_today_query = select(func.count()).select_from(Message).where(
        Message.created_at >= today_start
    )
    messages_today_result = await db.execute(messages_today_query)
    messages_today = messages_today_result.scalar() or 0

    # Get AI handled percentage
    total_messages_query = select(func.count()).select_from(Message)
    total_messages_result = await db.execute(total_messages_query)
    total_messages = total_messages_result.scalar() or 0

    ai_messages_query = select(func.count()).select_from(Message).where(
        Message.sender_type == SenderType.AI
    )
    ai_messages_result = await db.execute(ai_messages_query)
    ai_messages = ai_messages_result.scalar() or 0

    ai_handled_percentage = (ai_messages / total_messages * 100) if total_messages > 0 else 0

    # Get total orders
    total_orders_query = select(func.count()).select_from(Order)
    total_orders_result = await db.execute(total_orders_query)
    total_orders = total_orders_result.scalar() or 0

    # Get revenue this month (sum of confirmed/completed order totals)
    # Excludes PENDING, CANCELLED, and REFUNDED orders
    month_start = datetime.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    revenue_query = select(func.sum(Order.amount)).where(
        and_(
            Order.created_at >= month_start,
            Order.status.notin_(REVENUE_EXCLUDED_STATUSES)
        )
    )
    revenue_result = await db.execute(revenue_query)
    revenue = revenue_result.scalar() or 0

    # Format revenue
    if revenue >= 100000:
        revenue_str = f"₹{revenue/100000:.2f}L"
    elif revenue >= 1000:
        revenue_str = f"₹{revenue/1000:.0f}K"
    else:
        revenue_str = f"₹{revenue:.0f}"

    # Get conversations started today
    conversations_today_query = select(func.count()).select_from(Conversation).where(
        Conversation.started_at >= today_start
    )
    conversations_today_result = await db.execute(conversations_today_query)
    conversations_today = conversations_today_result.scalar() or 0

    # Get conversations started in last 7 days
    seven_days_ago = datetime.now() - timedelta(days=7)
    conversations_7d_query = select(func.count()).select_from(Conversation).where(
        Conversation.started_at >= seven_days_ago
    )
    conversations_7d_result = await db.execute(conversations_7d_query)
    conversations_last_7_days = conversations_7d_result.scalar() or 0

    # Get revenue for last 7 days
    revenue_7d_query = select(func.sum(Order.amount)).where(
        and_(
            Order.created_at >= seven_days_ago,
            Order.status.notin_(REVENUE_EXCLUDED_STATUSES)
        )
    )
    revenue_7d_result = await db.execute(revenue_7d_query)
    revenue_7d = revenue_7d_result.scalar() or 0

    # Format 7-day revenue
    if revenue_7d >= 100000:
        revenue_7d_str = f"₹{revenue_7d/100000:.2f}L"
    elif revenue_7d >= 1000:
        revenue_7d_str = f"₹{revenue_7d/1000:.0f}K"
    else:
        revenue_7d_str = f"₹{revenue_7d:.0f}"

    return DashboardStats(
        total_conversations=total_conversations,
        active_conversations=active_conversations,
        total_customers=total_customers,
        new_leads_today=new_leads_today,
        messages_today=messages_today,
        ai_handled_percentage=round(ai_handled_percentage, 1),
        total_orders=total_orders,
        revenue_this_month=revenue_str,
        conversations_today=conversations_today,
        conversations_last_7_days=conversations_last_7_days,
        revenue_last_7_days=revenue_7d_str,
    )


@router.get("/conversations/metrics")
async def get_conversation_metrics(
    days: int = Query(default=7, ge=1, le=30),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Get conversation metrics over time.

    Args:
        days: Number of days to look back (1-30)
    """
    try:
        metrics = []
        today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)

        for i in range(days):
            # Calculate start and end of each day
            day_start = today - timedelta(days=days - 1 - i)
            day_end = day_start + timedelta(days=1)

            # Get total conversations for this day
            total_query = select(func.count()).select_from(Conversation).where(
                and_(
                    Conversation.started_at >= day_start,
                    Conversation.started_at < day_end
                )
            )
            total_result = await db.execute(total_query)
            total = total_result.scalar() or 0

            # Get AI-handled conversations (where ai_handled is True)
            ai_query = select(func.count()).select_from(Conversation).where(
                and_(
                    Conversation.started_at >= day_start,
                    Conversation.started_at < day_end,
                    Conversation.ai_handled == True
                )
            )
            ai_result = await db.execute(ai_query)
            ai_handled = ai_result.scalar() or 0

            # Human handled = total - AI handled
            human_handled = total - ai_handled

            metrics.append(ConversationMetric(
                date=day_start.strftime("%Y-%m-%d"),
                total=total,
                ai_handled=ai_handled,
                human_handled=human_handled,
            ))

        return metrics
    except Exception as e:
        logger.error("Failed to get conversation metrics", error=str(e))
        raise


@router.get("/leads/distribution", response_model=LeadDistribution)
async def get_lead_distribution(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Get lead status distribution.

    Returns counts for each lead status.
    Maps database LeadStatus to frontend categories:
    - new: NEW_LEAD
    - engaged: WARM_LEAD
    - qualified: HOT_LEAD, PAYMENT
    - converted: CUSTOMER, CLOSED_WON
    - lost: CLOSED_LOST
    """
    try:
        # New leads (NEW_LEAD)
        new_query = select(func.count()).select_from(Customer).where(
            Customer.lead_status == LeadStatus.NEW_LEAD
        )
        new_result = await db.execute(new_query)
        new_count = new_result.scalar() or 0

        # Engaged leads (WARM_LEAD)
        engaged_query = select(func.count()).select_from(Customer).where(
            Customer.lead_status == LeadStatus.WARM_LEAD
        )
        engaged_result = await db.execute(engaged_query)
        engaged_count = engaged_result.scalar() or 0

        # Qualified leads (HOT_LEAD + PAYMENT)
        qualified_query = select(func.count()).select_from(Customer).where(
            Customer.lead_status.in_([LeadStatus.HOT_LEAD, LeadStatus.PAYMENT])
        )
        qualified_result = await db.execute(qualified_query)
        qualified_count = qualified_result.scalar() or 0

        # Converted (CUSTOMER + CLOSED_WON)
        converted_query = select(func.count()).select_from(Customer).where(
            Customer.lead_status.in_([LeadStatus.CUSTOMER, LeadStatus.CLOSED_WON])
        )
        converted_result = await db.execute(converted_query)
        converted_count = converted_result.scalar() or 0

        # Lost (CLOSED_LOST)
        lost_query = select(func.count()).select_from(Customer).where(
            Customer.lead_status == LeadStatus.CLOSED_LOST
        )
        lost_result = await db.execute(lost_query)
        lost_count = lost_result.scalar() or 0

        return LeadDistribution(
            new=new_count,
            engaged=engaged_count,
            qualified=qualified_count,
            converted=converted_count,
            lost=lost_count,
        )
    except Exception as e:
        logger.error("Failed to get lead distribution", error=str(e))
        raise


class LifecycleStageCounts(BaseModel):
    """Lifecycle stage counts for inbox sidebar."""
    new_lead: int
    warm_lead: int
    hot_lead: int
    payment: int
    in_production: int
    shipped: int
    delivered: int
    cancelled: int


@router.get("/lifecycle/counts", response_model=LifecycleStageCounts)
async def get_lifecycle_counts(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Get counts for each lifecycle stage.

    Combines customer lead status with order status for a complete picture.
    """
    try:
        # Customer lifecycle stages (lead status)
        new_lead_query = select(func.count()).select_from(Customer).where(
            Customer.lead_status == LeadStatus.NEW_LEAD
        )
        new_lead = (await db.execute(new_lead_query)).scalar() or 0

        warm_lead_query = select(func.count()).select_from(Customer).where(
            Customer.lead_status == LeadStatus.WARM_LEAD
        )
        warm_lead = (await db.execute(warm_lead_query)).scalar() or 0

        hot_lead_query = select(func.count()).select_from(Customer).where(
            Customer.lead_status == LeadStatus.HOT_LEAD
        )
        hot_lead = (await db.execute(hot_lead_query)).scalar() or 0

        payment_query = select(func.count()).select_from(Customer).where(
            Customer.lead_status == LeadStatus.PAYMENT
        )
        payment = (await db.execute(payment_query)).scalar() or 0

        # Order lifecycle stages
        in_production_query = select(func.count()).select_from(Order).where(
            Order.status == OrderStatus.IN_PRODUCTION
        )
        in_production = (await db.execute(in_production_query)).scalar() or 0

        shipped_query = select(func.count()).select_from(Order).where(
            Order.status == OrderStatus.SHIPPED
        )
        shipped = (await db.execute(shipped_query)).scalar() or 0

        delivered_query = select(func.count()).select_from(Order).where(
            Order.status == OrderStatus.DELIVERED
        )
        delivered = (await db.execute(delivered_query)).scalar() or 0

        cancelled_query = select(func.count()).select_from(Order).where(
            Order.status == OrderStatus.CANCELLED
        )
        cancelled = (await db.execute(cancelled_query)).scalar() or 0

        return LifecycleStageCounts(
            new_lead=new_lead,
            warm_lead=warm_lead,
            hot_lead=hot_lead,
            payment=payment,
            in_production=in_production,
            shipped=shipped,
            delivered=delivered,
            cancelled=cancelled,
        )
    except Exception as e:
        logger.error("Failed to get lifecycle counts", error=str(e))
        raise


class OrderStatusCounts(BaseModel):
    """Order status counts for orders page."""
    total: int
    pending: int
    confirmed: int
    in_production: int
    shipped: int
    delivered: int
    cancelled: int
    total_revenue: float
    needs_verification: int = 0


@router.get("/orders/stats", response_model=OrderStatusCounts)
async def get_order_stats(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Get order status counts and total revenue.
    """
    try:
        # Total orders
        total_query = select(func.count()).select_from(Order)
        total = (await db.execute(total_query)).scalar() or 0

        # Pending orders — exclude QR orders awaiting payment verification (they
        # have their own queue/stat below).
        pending_query = select(func.count()).select_from(Order).where(
            Order.status == OrderStatus.PENDING,
            Order.awaiting_payment_verification.is_(False),
        )
        pending = (await db.execute(pending_query)).scalar() or 0

        # QR/UPI orders awaiting supervisor payment verification.
        needs_verification_query = select(func.count()).select_from(Order).where(
            Order.awaiting_payment_verification.is_(True),
            Order.status.notin_([OrderStatus.CANCELLED, OrderStatus.REFUNDED]),
        )
        needs_verification = (await db.execute(needs_verification_query)).scalar() or 0

        # Confirmed orders
        confirmed_query = select(func.count()).select_from(Order).where(
            Order.status == OrderStatus.CONFIRMED
        )
        confirmed = (await db.execute(confirmed_query)).scalar() or 0

        # In production orders
        in_production_query = select(func.count()).select_from(Order).where(
            Order.status == OrderStatus.IN_PRODUCTION
        )
        in_production = (await db.execute(in_production_query)).scalar() or 0

        # Shipped orders
        shipped_query = select(func.count()).select_from(Order).where(
            Order.status == OrderStatus.SHIPPED
        )
        shipped = (await db.execute(shipped_query)).scalar() or 0

        # Delivered orders
        delivered_query = select(func.count()).select_from(Order).where(
            Order.status == OrderStatus.DELIVERED
        )
        delivered = (await db.execute(delivered_query)).scalar() or 0

        # Cancelled orders
        cancelled_query = select(func.count()).select_from(Order).where(
            Order.status == OrderStatus.CANCELLED
        )
        cancelled = (await db.execute(cancelled_query)).scalar() or 0

        # Total revenue (sum of confirmed/completed order amounts)
        # Excludes PENDING, CANCELLED, and REFUNDED orders
        revenue_query = select(func.coalesce(func.sum(Order.amount), 0)).where(
            Order.status.notin_(REVENUE_EXCLUDED_STATUSES)
        )
        total_revenue = float((await db.execute(revenue_query)).scalar() or 0)

        return OrderStatusCounts(
            total=total,
            pending=pending,
            confirmed=confirmed,
            in_production=in_production,
            shipped=shipped,
            delivered=delivered,
            cancelled=cancelled,
            total_revenue=total_revenue,
            needs_verification=needs_verification,
        )
    except Exception as e:
        logger.error("Failed to get order stats", error=str(e))
        raise


class CardTypeStats(BaseModel):
    """Card type performance stats."""
    card_type: str
    display_name: str
    count: int
    revenue: float
    percentage: float


class RevenueTrendItem(BaseModel):
    """Revenue trend item."""
    month: str
    revenue: float


@router.get("/card-types/performance")
async def get_card_type_performance(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Get card type performance statistics.

    Returns count, revenue, and percentage for each card type.
    """
    try:
        # Get all orders grouped by card_type
        query = select(
            Order.card_type,
            func.count().label('count'),
            func.coalesce(func.sum(Order.amount), 0).label('revenue')
        ).group_by(Order.card_type)

        result = await db.execute(query)
        rows = result.fetchall()

        # Calculate totals
        total_orders = sum(row.count for row in rows) or 1
        total_revenue = sum(float(row.revenue) for row in rows)

        # Card type display names
        display_names = {
            'matte_black': 'Matte Black',
            'glossy': 'Glossy',
            'gold': 'Gold',
            'rose_gold': 'Rose Gold',
            'custom': 'Custom',
        }

        # Build response
        card_stats = []
        for row in rows:
            percentage = (row.count / total_orders * 100) if total_orders > 0 else 0
            card_stats.append(CardTypeStats(
                card_type=row.card_type,
                display_name=display_names.get(row.card_type, row.card_type.replace('_', ' ').title()),
                count=row.count,
                revenue=float(row.revenue),
                percentage=round(percentage, 1),
            ))

        # Sort by count descending
        card_stats.sort(key=lambda x: x.count, reverse=True)

        return {
            "items": card_stats,
            "total_orders": total_orders,
            "total_revenue": total_revenue,
        }
    except Exception as e:
        logger.error("Failed to get card type performance", error=str(e))
        raise


@router.get("/revenue/trend")
async def get_revenue_trend(
    months: int = Query(default=6, ge=1, le=12),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Get revenue trend over months.

    Args:
        months: Number of months to look back (1-12)
    """
    try:
        trend = []
        today = datetime.now()

        for i in range(months):
            # Calculate month boundaries (going backwards from current month)
            # i=0 is oldest month, i=months-1 is current month
            month_offset = months - 1 - i

            # Calculate the first day of the target month
            target_year = today.year
            target_month = today.month - month_offset

            # Handle year boundary
            while target_month <= 0:
                target_month += 12
                target_year -= 1

            month_start = datetime(target_year, target_month, 1)

            # Calculate the first day of the next month
            next_month = target_month + 1
            next_year = target_year
            if next_month > 12:
                next_month = 1
                next_year += 1
            month_end = datetime(next_year, next_month, 1)

            # Query revenue for this month from orders
            # Excludes PENDING, CANCELLED, and REFUNDED orders
            revenue_query = select(func.coalesce(func.sum(Order.amount), 0)).where(
                and_(
                    Order.created_at >= month_start,
                    Order.created_at < month_end,
                    Order.status.notin_(REVENUE_EXCLUDED_STATUSES)
                )
            )
            revenue_result = await db.execute(revenue_query)
            revenue = float(revenue_result.scalar() or 0)

            trend.append(RevenueTrendItem(
                month=month_start.strftime("%b"),
                revenue=revenue,
            ))

        return trend
    except Exception as e:
        logger.error("Failed to get revenue trend", error=str(e))
        raise


# ===========================================
# Agent Performance Stats
# ===========================================


class AgentPerformanceStats(BaseModel):
    """Agent performance statistics."""
    conversations_today: int
    conversations_this_week: int
    conversations_this_month: int
    messages_sent_today: int
    messages_sent_this_week: int
    avg_response_time_minutes: float
    active_conversations: int
    resolved_today: int
    resolved_this_week: int
    customer_satisfaction: float  # placeholder for future implementation
    ai_handoffs: int  # conversations taken over from AI


class AgentActivityItem(BaseModel):
    """Recent agent activity item."""
    type: str  # 'message_sent', 'conversation_resolved', 'conversation_assigned'
    description: str
    timestamp: str
    conversation_id: Optional[str] = None
    customer_name: Optional[str] = None


class DailyPerformance(BaseModel):
    """Daily performance metrics."""
    date: str
    conversations: int
    messages_sent: int
    avg_response_time: float


@router.get("/agent/stats")
async def get_agent_stats(
    current_agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """
    Get performance statistics for the current agent.
    """
    try:
        agent_id = current_agent.id
        now = datetime.now()
        today_start = now.replace(hour=0, minute=0, second=0, microsecond=0)
        week_start = today_start - timedelta(days=today_start.weekday())
        month_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)

        # Conversations handled today (where agent is in handled_by or assigned)
        conv_today_query = select(func.count()).select_from(Conversation).where(
            and_(
                Conversation.assigned_to_id == agent_id,
                Conversation.assigned_at >= today_start
            )
        )
        conv_today = (await db.execute(conv_today_query)).scalar() or 0

        # Also count conversations where this agent replied today
        conv_replied_today_query = select(func.count(func.distinct(Message.conversation_id))).join(
            Conversation, Message.conversation_id == Conversation.id
        ).where(
            and_(
                Message.sender_type == SenderType.AGENT,
                Message.created_at >= today_start,
                Conversation.assigned_to_id == agent_id
            )
        )
        conv_replied_today = (await db.execute(conv_replied_today_query)).scalar() or 0
        conversations_today = max(conv_today, conv_replied_today)

        # Conversations this week
        conv_week_query = select(func.count()).select_from(Conversation).where(
            and_(
                Conversation.assigned_to_id == agent_id,
                Conversation.assigned_at >= week_start
            )
        )
        conversations_this_week = (await db.execute(conv_week_query)).scalar() or 0

        # Conversations this month
        conv_month_query = select(func.count()).select_from(Conversation).where(
            and_(
                Conversation.assigned_to_id == agent_id,
                Conversation.assigned_at >= month_start
            )
        )
        conversations_this_month = (await db.execute(conv_month_query)).scalar() or 0

        # Messages sent today by this agent (in conversations assigned to them)
        msgs_today_query = select(func.count()).select_from(Message).join(
            Conversation, Message.conversation_id == Conversation.id
        ).where(
            and_(
                Message.sender_type == SenderType.AGENT,
                Message.created_at >= today_start,
                Conversation.assigned_to_id == agent_id
            )
        )
        messages_sent_today = (await db.execute(msgs_today_query)).scalar() or 0

        # Messages sent this week by this agent (in conversations assigned to them)
        msgs_week_query = select(func.count()).select_from(Message).join(
            Conversation, Message.conversation_id == Conversation.id
        ).where(
            and_(
                Message.sender_type == SenderType.AGENT,
                Message.created_at >= week_start,
                Conversation.assigned_to_id == agent_id
            )
        )
        messages_sent_this_week = (await db.execute(msgs_week_query)).scalar() or 0

        # Active conversations currently assigned
        active_conv_query = select(func.count()).select_from(Conversation).where(
            and_(
                Conversation.assigned_to_id == agent_id,
                Conversation.status.in_([ConversationStatus.ACTIVE, ConversationStatus.AI_HANDLING, ConversationStatus.WAITING])
            )
        )
        active_conversations = (await db.execute(active_conv_query)).scalar() or 0

        # Resolved today
        resolved_today_query = select(func.count()).select_from(Conversation).where(
            and_(
                Conversation.assigned_to_id == agent_id,
                Conversation.status == ConversationStatus.CLOSED,
                Conversation.ended_at >= today_start
            )
        )
        resolved_today = (await db.execute(resolved_today_query)).scalar() or 0

        # Resolved this week
        resolved_week_query = select(func.count()).select_from(Conversation).where(
            and_(
                Conversation.assigned_to_id == agent_id,
                Conversation.status == ConversationStatus.CLOSED,
                Conversation.ended_at >= week_start
            )
        )
        resolved_this_week = (await db.execute(resolved_week_query)).scalar() or 0

        # AI handoffs (conversations where AI was enabled but agent replied)
        # This counts conversations where both AI and agent have sent messages
        ai_handoffs_query = select(func.count(func.distinct(Conversation.id))).select_from(
            Conversation
        ).join(
            Message, Message.conversation_id == Conversation.id
        ).where(
            and_(
                Conversation.assigned_to_id == agent_id,
                Message.sender_type == SenderType.AGENT
            )
        )
        ai_handoffs = (await db.execute(ai_handoffs_query)).scalar() or 0

        # Calculate average response time (using last_agent_reply_at - last_customer_message_at)
        # For conversations assigned to this agent
        avg_response_query = select(
            func.avg(
                func.extract('epoch', Conversation.last_agent_reply_at) -
                func.extract('epoch', Conversation.last_customer_message_at)
            )
        ).where(
            and_(
                Conversation.assigned_to_id == agent_id,
                Conversation.last_agent_reply_at.isnot(None),
                Conversation.last_customer_message_at.isnot(None),
                Conversation.last_agent_reply_at > Conversation.last_customer_message_at
            )
        )
        avg_response_result = await db.execute(avg_response_query)
        avg_response_seconds = avg_response_result.scalar() or 0
        avg_response_minutes = round(avg_response_seconds / 60, 1) if avg_response_seconds else 0

        return AgentPerformanceStats(
            conversations_today=conversations_today,
            conversations_this_week=conversations_this_week,
            conversations_this_month=conversations_this_month,
            messages_sent_today=messages_sent_today,
            messages_sent_this_week=messages_sent_this_week,
            avg_response_time_minutes=avg_response_minutes,
            active_conversations=active_conversations,
            resolved_today=resolved_today,
            resolved_this_week=resolved_this_week,
            customer_satisfaction=4.5,  # Placeholder
            ai_handoffs=ai_handoffs,
        )
    except Exception as e:
        logger.error("Failed to get agent stats", error=str(e))
        raise


@router.get("/agent/activity")
async def get_agent_activity(
    limit: int = Query(default=10, ge=1, le=50),
    current_agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """
    Get recent activity for the current agent.
    """
    try:
        from sqlalchemy.orm import selectinload

        agent_id = current_agent.id

        # Get recent messages sent by this agent (in conversations assigned to them)
        messages_query = select(Message).options(
            selectinload(Message.conversation).selectinload(Conversation.customer)
        ).join(
            Conversation, Message.conversation_id == Conversation.id
        ).where(
            and_(
                Message.sender_type == SenderType.AGENT,
                Conversation.assigned_to_id == agent_id
            )
        ).order_by(Message.created_at.desc()).limit(limit)

        result = await db.execute(messages_query)
        messages = result.scalars().all()

        activities = []
        for msg in messages:
            customer_name = msg.conversation.customer.name if msg.conversation and msg.conversation.customer else "Unknown"
            activities.append(AgentActivityItem(
                type="message_sent",
                description=f"Sent message to {customer_name}",
                timestamp=msg.created_at.isoformat(),
                conversation_id=str(msg.conversation_id),
                customer_name=customer_name,
            ))

        return {"activities": activities}
    except Exception as e:
        logger.error("Failed to get agent activity", error=str(e))
        raise


@router.get("/agent/performance-trend")
async def get_agent_performance_trend(
    days: int = Query(default=7, ge=1, le=30),
    current_agent: Agent = Depends(get_current_agent),
    db: AsyncSession = Depends(get_db),
):
    """
    Get daily performance trend for the current agent.
    """
    try:
        agent_id = current_agent.id
        trend = []
        today = datetime.now().replace(hour=0, minute=0, second=0, microsecond=0)

        for i in range(days):
            day_start = today - timedelta(days=days - 1 - i)
            day_end = day_start + timedelta(days=1)

            # Messages sent this day by this agent (in conversations assigned to them)
            msgs_query = select(func.count()).select_from(Message).join(
                Conversation, Message.conversation_id == Conversation.id
            ).where(
                and_(
                    Message.sender_type == SenderType.AGENT,
                    Message.created_at >= day_start,
                    Message.created_at < day_end,
                    Conversation.assigned_to_id == agent_id
                )
            )
            messages_sent = (await db.execute(msgs_query)).scalar() or 0

            # Conversations assigned to this agent this day
            conv_query = select(func.count()).select_from(Conversation).where(
                and_(
                    Conversation.assigned_to_id == agent_id,
                    Conversation.assigned_at >= day_start,
                    Conversation.assigned_at < day_end
                )
            )
            conversations = (await db.execute(conv_query)).scalar() or 0

            trend.append(DailyPerformance(
                date=day_start.strftime("%Y-%m-%d"),
                conversations=conversations,
                messages_sent=messages_sent,
                avg_response_time=0,  # Would need more complex query
            ))

        return trend
    except Exception as e:
        logger.error("Failed to get agent performance trend", error=str(e))
        raise
