"""
CarbonCraft AI System - Lead Scoring API Endpoints

Exposes lead scoring functionality via REST API for:
- Customer score retrieval and breakdown
- Manual score adjustments
- Scoring statistics and leaderboard
- Alert management
- Pattern configuration
"""

from datetime import date, datetime
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import and_, desc, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.models.customer import Customer
from app.models.agent import Agent
from app.api.deps import get_current_agent, require_admin
from app.models.lead_score import LeadScoreAlert, LeadScoreHistory, ScoringPattern
from app.services.lead_scoring_service import LeadScoringService
from app.services.scoring_patterns import seed_scoring_patterns


router = APIRouter(prefix="/scoring", tags=["Lead Scoring"])


# ============================================
# Pydantic Schemas
# ============================================


class ScoreBreakdown(BaseModel):
    """Score component breakdown."""

    engagement: int
    intent: int
    profile: int
    deductions: int


class ScoreEvent(BaseModel):
    """Individual score event."""

    event_type: str
    points: int
    reason: Optional[str]
    created_at: datetime

    class Config:
        from_attributes = True


class CustomerScoreResponse(BaseModel):
    """Customer score details response."""

    customer_id: UUID
    name: Optional[str]
    phone: str
    total_score: int
    status: str
    breakdown: ScoreBreakdown
    last_updated: Optional[datetime]
    recent_events: List[ScoreEvent]


class ManualScoreAdjustment(BaseModel):
    """Request to manually adjust score."""

    points: int = Field(..., ge=-50, le=50, description="Points to add/subtract")
    reason: str = Field(
        ..., min_length=5, max_length=500, description="Reason for adjustment"
    )


class ScoreStatsResponse(BaseModel):
    """Lead scoring statistics."""

    total_leads: int
    hot_leads: int
    warm_leads: int
    interested: int
    cold_leads: int
    inactive: int
    avg_score: float
    conversions_today: int


class LeadAlertResponse(BaseModel):
    """Lead score alert."""

    id: UUID
    customer_id: UUID
    customer_name: Optional[str]
    customer_phone: str
    alert_type: str
    message: str
    priority: str
    current_score: int
    is_read: bool
    created_at: datetime

    class Config:
        from_attributes = True


class ScoringPatternResponse(BaseModel):
    """Scoring pattern configuration."""

    id: UUID
    name: str
    event_type: str
    category: str
    base_points: int
    keywords: Optional[List[str]]
    is_active: bool

    class Config:
        from_attributes = True


class UpdatePatternRequest(BaseModel):
    """Request to update a scoring pattern."""

    base_points: Optional[int] = None
    keywords: Optional[List[str]] = None
    is_active: Optional[bool] = None


class LeaderboardEntry(BaseModel):
    """Entry in lead leaderboard."""

    id: UUID
    name: Optional[str]
    phone: str
    score: int
    status: str
    engagement: int
    intent: int
    profile: int
    last_updated: Optional[datetime]

    class Config:
        from_attributes = True


# ============================================
# Customer Score Endpoints
# ============================================


@router.get("/customer/{customer_id}", response_model=CustomerScoreResponse)
async def get_customer_score(
    customer_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Get detailed score breakdown for a customer.

    Returns score components, status, and recent scoring events.
    """
    service = LeadScoringService(db)
    breakdown = await service.get_customer_score_breakdown(customer_id)

    if not breakdown:
        raise HTTPException(status_code=404, detail="Customer not found")

    # Get customer details
    result = await db.execute(select(Customer).where(Customer.id == customer_id))
    customer = result.scalar_one()

    return CustomerScoreResponse(
        customer_id=customer.id,
        name=customer.name,
        phone=customer.phone,
        total_score=breakdown["total_score"],
        status=breakdown["status"],
        breakdown=ScoreBreakdown(**breakdown["breakdown"]),
        last_updated=breakdown["last_updated"],
        recent_events=[
            ScoreEvent(
                event_type=e["event_type"],
                points=e["points"],
                reason=e["reason"],
                created_at=e["created_at"],
            )
            for e in breakdown["recent_events"]
        ],
    )


@router.post("/customer/{customer_id}/adjust")
async def adjust_customer_score(
    customer_id: UUID,
    adjustment: ManualScoreAdjustment,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Manually adjust a customer's lead score.

    Requires a reason and allows adjustments between -50 and +50 points.
    Audit trail: Logs the agent who made the adjustment.
    """
    service = LeadScoringService(db)

    try:
        event = await service.manual_score_adjustment(
            customer_id=customer_id,
            points=adjustment.points,
            reason=adjustment.reason,
            agent_id=current_agent.id,  # Audit trail - capture who made the change
        )

        return {
            "success": True,
            "new_score": event.score_after,
            "change": event.score_change,
            "status": service.get_status_from_score(event.score_after),
        }
    except ValueError as e:
        raise HTTPException(status_code=404, detail=str(e))


@router.get("/history/{customer_id}")
async def get_score_history(
    customer_id: UUID,
    limit: int = Query(50, ge=1, le=200),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Get score history for a customer.

    Returns chronological list of scoring events.
    """
    result = await db.execute(
        select(LeadScoreHistory)
        .where(LeadScoreHistory.customer_id == customer_id)
        .order_by(desc(LeadScoreHistory.created_at))
        .limit(limit)
    )
    events = result.scalars().all()

    return {
        "customer_id": str(customer_id),
        "events": [
            {
                "id": str(e.id),
                "event_type": e.event_type,
                "score_before": e.score_before,
                "score_after": e.score_after,
                "change": e.score_change,
                "reason": e.event_reason,
                "triggered_by": e.triggered_by,
                "created_at": e.created_at.isoformat(),
            }
            for e in events
        ],
    }


# ============================================
# Leaderboard & Stats
# ============================================


@router.get("/stats", response_model=ScoreStatsResponse)
async def get_scoring_stats(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Get overall lead scoring statistics.

    Returns counts by status, average score, and today's conversions.
    """
    # Count by lead_status
    result = await db.execute(
        select(Customer.lead_status, func.count(Customer.id))
        .where(Customer.lead_score > 0)
        .group_by(Customer.lead_status)
    )
    status_counts = dict(result.all())

    # Average score
    result = await db.execute(
        select(func.avg(Customer.lead_score)).where(Customer.lead_score > 0)
    )
    avg_score = result.scalar() or 0

    # Total with score
    result = await db.execute(
        select(func.count(Customer.id)).where(Customer.lead_score > 0)
    )
    total_leads = result.scalar() or 0

    # Conversions today
    today_start = datetime.combine(date.today(), datetime.min.time())
    result = await db.execute(
        select(func.count(Customer.id)).where(
            and_(
                Customer.is_converted == True,
                Customer.converted_at >= today_start,
            )
        )
    )
    conversions_today = result.scalar() or 0

    # Map status counts - handle both enum and string values
    def get_status_count(status_key):
        # Try both enum value and string
        for key in status_counts:
            key_value = key.value if hasattr(key, 'value') else key
            if key_value == status_key:
                return status_counts[key]
        return 0

    return ScoreStatsResponse(
        total_leads=total_leads,
        hot_leads=get_status_count("hot_lead"),
        warm_leads=get_status_count("warm_lead"),
        interested=get_status_count("new_lead"),  # Map "new_lead" to interested
        cold_leads=0,  # Cold is part of new_lead in current schema
        inactive=0,  # Inactive is part of new_lead in current schema
        avg_score=round(float(avg_score), 1),
        conversions_today=conversions_today,
    )


@router.get("/leaderboard")
async def get_lead_leaderboard(
    status: Optional[str] = None,
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Get top leads sorted by score.

    Optionally filter by lead status.
    """
    query = select(Customer).where(Customer.lead_score > 0)

    if status:
        query = query.where(Customer.lead_status == status)

    query = query.order_by(desc(Customer.lead_score)).limit(limit)

    result = await db.execute(query)
    customers = result.scalars().all()

    return {
        "leads": [
            {
                "id": str(c.id),
                "name": c.name,
                "phone": c.phone,
                "score": c.lead_score,
                "status": c.lead_status.value if hasattr(c.lead_status, 'value') else c.lead_status,
                "engagement": c.engagement_score or 0,
                "intent": c.intent_score or 0,
                "profile": c.profile_score or 0,
                "last_updated": c.last_score_update.isoformat()
                if c.last_score_update
                else None,
            }
            for c in customers
        ]
    }


# ============================================
# Alerts
# ============================================


@router.get("/alerts", response_model=List[LeadAlertResponse])
async def get_alerts(
    unread_only: bool = True,
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Get lead score alerts.

    Alerts notify when leads become hot or go cold.
    """
    query = select(LeadScoreAlert).join(Customer)

    if unread_only:
        query = query.where(LeadScoreAlert.is_read == False)

    query = query.order_by(desc(LeadScoreAlert.created_at)).limit(limit)

    result = await db.execute(query)
    alerts = result.scalars().all()

    # Get customer info
    customer_ids = [a.customer_id for a in alerts]
    if customer_ids:
        result = await db.execute(
            select(Customer).where(Customer.id.in_(customer_ids))
        )
        customers = {c.id: c for c in result.scalars().all()}
    else:
        customers = {}

    return [
        LeadAlertResponse(
            id=a.id,
            customer_id=a.customer_id,
            customer_name=customers.get(a.customer_id).name
            if customers.get(a.customer_id)
            else None,
            customer_phone=customers.get(a.customer_id).phone
            if customers.get(a.customer_id)
            else "Unknown",
            alert_type=a.alert_type,
            message=a.message,
            priority=a.priority,
            current_score=a.current_score,
            is_read=a.is_read,
            created_at=a.created_at,
        )
        for a in alerts
    ]


@router.patch("/alerts/{alert_id}/read")
async def mark_alert_read(
    alert_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Mark an alert as read."""
    result = await db.execute(
        select(LeadScoreAlert).where(LeadScoreAlert.id == alert_id)
    )
    alert = result.scalar_one_or_none()

    if not alert:
        raise HTTPException(status_code=404, detail="Alert not found")

    alert.is_read = True
    alert.actioned_at = datetime.utcnow()

    await db.commit()

    return {"success": True}


@router.patch("/alerts/read-all")
async def mark_all_alerts_read(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Mark all alerts as read."""
    await db.execute(
        update(LeadScoreAlert)
        .where(LeadScoreAlert.is_read == False)
        .values(is_read=True, actioned_at=datetime.utcnow())
    )
    await db.commit()

    return {"success": True}


# ============================================
# Patterns Management
# ============================================


@router.get("/patterns", response_model=List[ScoringPatternResponse])
async def get_patterns(
    category: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Get all scoring patterns.

    Patterns define how scores are calculated based on customer behavior.
    """
    query = select(ScoringPattern)

    if category:
        query = query.where(ScoringPattern.category == category)

    query = query.order_by(ScoringPattern.category, desc(ScoringPattern.priority))

    result = await db.execute(query)
    patterns = result.scalars().all()

    return [
        ScoringPatternResponse(
            id=p.id,
            name=p.name,
            event_type=p.event_type,
            category=p.category,
            base_points=p.base_points,
            keywords=p.keywords,
            is_active=p.is_active,
        )
        for p in patterns
    ]


@router.patch("/patterns/{pattern_id}")
async def update_pattern(
    pattern_id: UUID,
    update_data: UpdatePatternRequest,
    db: AsyncSession = Depends(get_db),
    admin: Agent = Depends(require_admin),
):
    """
    Update a scoring pattern (admin only).

    Allows modifying points, keywords, and active status.
    """
    result = await db.execute(
        select(ScoringPattern).where(ScoringPattern.id == pattern_id)
    )
    pattern = result.scalar_one_or_none()

    if not pattern:
        raise HTTPException(status_code=404, detail="Pattern not found")

    if update_data.base_points is not None:
        pattern.base_points = update_data.base_points
    if update_data.keywords is not None:
        pattern.keywords = update_data.keywords
    if update_data.is_active is not None:
        pattern.is_active = update_data.is_active

    pattern.updated_at = datetime.utcnow()
    await db.commit()

    return {"success": True, "pattern_id": str(pattern_id)}


@router.post("/patterns/seed")
async def seed_patterns_endpoint(
    db: AsyncSession = Depends(get_db),
    admin: Agent = Depends(require_admin),
):
    """
    Seed default scoring patterns (admin only).

    Run this once to populate the scoring_patterns table with defaults.
    """
    count = await seed_scoring_patterns(db)
    return {
        "success": True,
        "message": f"Seeded {count} new scoring patterns",
    }


# ============================================
# Decay Job
# ============================================


@router.post("/decay/run")
async def run_decay_job(
    hours_inactive: int = Query(48, ge=12, le=168),
    db: AsyncSession = Depends(get_db),
    admin: Agent = Depends(require_admin),
):
    """
    Manually trigger score decay for inactive leads (admin only).

    Should normally be run via cron job, but can be triggered manually.
    """
    service = LeadScoringService(db)
    affected = await service.apply_time_decay(hours_inactive=hours_inactive)

    return {
        "success": True,
        "affected_customers": affected,
        "hours_threshold": hours_inactive,
    }
