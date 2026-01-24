"""
CarbonCraft AI System - Learning Monitoring API

Dashboard API endpoints for learning system monitoring and analytics.
Provides comprehensive insights into the Teacher-Student AI learning system.
"""

from datetime import datetime, timedelta
from typing import List, Optional
from uuid import UUID

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import and_, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_agent, require_admin
from app.core.database import get_db
from app.models import Agent
from app.models.training import (
    AnalysisStatus,
    ConversationAnalysis,
    ConversationOutcome,
    DailyMetrics,
    ExtractedPattern,
    LearningCycle,
    PromptVersion,
    TrainingConversation,
)

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/learning", tags=["Learning Monitoring"])


# ============================================================================
# Response Models
# ============================================================================


class LearningOverviewResponse(BaseModel):
    """Overview of the learning system's current state"""
    # Conversion metrics
    current_conversion_rate: Optional[float] = Field(None, description="Current conversion rate (0-1)")
    previous_conversion_rate: Optional[float] = Field(None, description="Previous week's rate")
    conversion_trend: str = Field("stable", description="up, down, or stable")

    # Active variants
    active_prompt_version: Optional[str] = Field(None, description="Currently active prompt version")
    total_prompt_versions: int = Field(0, description="Total prompt versions created")

    # Pattern statistics
    total_patterns: int = Field(0, description="Total extracted patterns")
    active_patterns: int = Field(0, description="Currently active patterns")
    high_performing_patterns: int = Field(0, description="Patterns with >70% success rate")

    # Learning cycles
    total_cycles: int = Field(0, description="Total learning cycles run")
    last_cycle_date: Optional[str] = Field(None, description="Last cycle completion date")
    last_cycle_status: Optional[str] = Field(None, description="Last cycle status")

    # Training data
    total_conversations_analyzed: int = Field(0, description="Total conversations in training set")
    converted_conversations: int = Field(0, description="Converted conversations")
    lost_conversations: int = Field(0, description="Lost conversations")

    # Performance indicators
    ai_handle_rate: Optional[float] = Field(None, description="% of conversations handled by AI")
    avg_response_quality: Optional[float] = Field(None, description="Average response quality score")

    # Cost tracking
    total_training_cost_usd: float = Field(0.0, description="Total cost of all learning cycles")
    avg_cost_per_cycle: float = Field(0.0, description="Average cost per cycle")


class PromptVariantResponse(BaseModel):
    """Performance data for a prompt variant"""
    id: str
    version: str
    version_type: Optional[str] = None
    is_active: bool
    is_baseline: bool = False

    # Performance metrics
    conversations_handled: int = 0
    conversion_rate: Optional[float] = None
    avg_customer_satisfaction: Optional[float] = None
    avg_response_quality: Optional[float] = None

    # Metadata
    change_summary: Optional[str] = None
    generated_by: Optional[str] = None
    patterns_added_count: int = 0
    patterns_removed_count: int = 0

    # Timeline
    created_at: str
    activated_at: Optional[str] = None
    deactivated_at: Optional[str] = None


class PatternPerformanceResponse(BaseModel):
    """Pattern with performance metrics"""
    id: str
    pattern_type: str
    pattern_name: str
    description: Optional[str] = None

    # Performance metrics
    success_rate: Optional[float] = None
    times_observed: int = 0
    success_count: int = 0

    # Partial reward metrics
    conversion_count: int = 0
    positive_response_count: int = 0
    engagement_rate: float = 0.5
    partial_reward_score: Optional[float] = None

    # Effectiveness
    avg_effectiveness_score: Optional[float] = None

    # Examples
    trigger_phrases: List[str] = []
    response_template: Optional[str] = None
    example_exchange: Optional[dict] = None

    # Status
    is_active: bool = True

    # Timeline
    first_observed_at: Optional[str] = None
    last_observed_at: Optional[str] = None


class LearningCycleHistoryResponse(BaseModel):
    """Historical learning cycle data"""
    id: str
    cycle_number: int
    cycle_type: str
    status: str

    # Input data
    conversations_analyzed: int = 0
    converted_count: int = 0
    lost_count: int = 0

    # Results
    new_patterns_discovered: int = 0
    patterns_reinforced: int = 0
    patterns_deprecated: int = 0

    # Drift detection
    drift_detected: bool = False
    drift_severity: Optional[str] = None

    # Prompt updates
    prompt_updated: bool = False
    old_prompt_version: Optional[str] = None
    new_prompt_version: Optional[str] = None

    # Cost
    total_tokens_used: int = 0
    total_cost_usd: float = 0.0

    # Summary
    cycle_summary: Optional[str] = None
    key_insights: Optional[dict] = None

    # Timeline
    started_at: Optional[str] = None
    completed_at: Optional[str] = None


class PaginatedResponse(BaseModel):
    """Generic paginated response"""
    items: List[dict]
    total: int
    page: int
    page_size: int
    total_pages: int


# ============================================================================
# GET /admin/learning/overview - Current learning stats
# ============================================================================


@router.get("/overview", response_model=LearningOverviewResponse, summary="Get learning system overview")
async def get_learning_overview(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    """
    Get current learning system statistics and health indicators.

    Returns:
        - Current and previous conversion rates with trend
        - Active prompt version and total versions
        - Pattern statistics (total, active, high-performing)
        - Learning cycle history summary
        - Training data summary
        - Cost tracking
    """
    # Get current conversion rate from recent daily metrics
    recent_metrics = await db.execute(
        select(DailyMetrics)
        .where(DailyMetrics.conversion_rate.isnot(None))
        .order_by(desc(DailyMetrics.date))
        .limit(14)  # Last 2 weeks
    )
    metrics_list = list(recent_metrics.scalars().all())

    current_conversion_rate = None
    previous_conversion_rate = None
    conversion_trend = "stable"

    if metrics_list:
        # Current week average (last 7 days)
        current_week = metrics_list[:7]
        if current_week:
            current_conversion_rate = sum(m.conversion_rate for m in current_week if m.conversion_rate) / len(current_week)

        # Previous week average (days 7-14)
        if len(metrics_list) >= 14:
            previous_week = metrics_list[7:14]
            if previous_week:
                previous_conversion_rate = sum(m.conversion_rate for m in previous_week if m.conversion_rate) / len(previous_week)

        # Determine trend
        if current_conversion_rate and previous_conversion_rate:
            diff = current_conversion_rate - previous_conversion_rate
            if abs(diff) < 0.02:  # Less than 2% change
                conversion_trend = "stable"
            elif diff > 0:
                conversion_trend = "up"
            else:
                conversion_trend = "down"

    # Get active prompt version
    active_prompt_result = await db.execute(
        select(PromptVersion)
        .where(PromptVersion.is_active == True)
        .limit(1)
    )
    active_prompt = active_prompt_result.scalar_one_or_none()

    # Count total prompt versions
    total_prompts_result = await db.execute(
        select(func.count(PromptVersion.id))
    )
    total_prompt_versions = total_prompts_result.scalar() or 0

    # Pattern statistics
    total_patterns_result = await db.execute(
        select(func.count(ExtractedPattern.id))
    )
    total_patterns = total_patterns_result.scalar() or 0

    active_patterns_result = await db.execute(
        select(func.count(ExtractedPattern.id))
        .where(ExtractedPattern.is_active == True)
    )
    active_patterns = active_patterns_result.scalar() or 0

    high_performing_result = await db.execute(
        select(func.count(ExtractedPattern.id))
        .where(
            and_(
                ExtractedPattern.is_active == True,
                ExtractedPattern.success_rate >= 0.7
            )
        )
    )
    high_performing_patterns = high_performing_result.scalar() or 0

    # Learning cycles
    total_cycles_result = await db.execute(
        select(func.count(LearningCycle.id))
    )
    total_cycles = total_cycles_result.scalar() or 0

    last_cycle_result = await db.execute(
        select(LearningCycle)
        .order_by(desc(LearningCycle.created_at))
        .limit(1)
    )
    last_cycle = last_cycle_result.scalar_one_or_none()

    # Training conversations
    total_convs_result = await db.execute(
        select(func.count(TrainingConversation.id))
    )
    total_conversations = total_convs_result.scalar() or 0

    converted_result = await db.execute(
        select(func.count(TrainingConversation.id))
        .where(TrainingConversation.outcome == ConversationOutcome.CONVERTED)
    )
    converted_conversations = converted_result.scalar() or 0

    lost_result = await db.execute(
        select(func.count(TrainingConversation.id))
        .where(TrainingConversation.outcome == ConversationOutcome.LOST)
    )
    lost_conversations = lost_result.scalar() or 0

    # Cost tracking
    cost_result = await db.execute(
        select(
            func.sum(LearningCycle.total_cost_usd),
            func.count(LearningCycle.id)
        )
    )
    cost_row = cost_result.one()
    total_cost = float(cost_row[0] or 0.0)
    cycle_count = cost_row[1] or 0
    avg_cost = total_cost / max(1, cycle_count)

    # AI handle rate from latest daily metrics
    ai_handle_rate = None
    if metrics_list:
        ai_handle_rate = metrics_list[0].ai_handle_rate

    # Response quality from active prompt
    avg_response_quality = None
    if active_prompt:
        avg_response_quality = active_prompt.avg_response_quality

    return LearningOverviewResponse(
        current_conversion_rate=current_conversion_rate,
        previous_conversion_rate=previous_conversion_rate,
        conversion_trend=conversion_trend,
        active_prompt_version=active_prompt.version if active_prompt else None,
        total_prompt_versions=total_prompt_versions,
        total_patterns=total_patterns,
        active_patterns=active_patterns,
        high_performing_patterns=high_performing_patterns,
        total_cycles=total_cycles,
        last_cycle_date=last_cycle.completed_at.isoformat() if last_cycle and last_cycle.completed_at else None,
        last_cycle_status=last_cycle.status if last_cycle else None,
        total_conversations_analyzed=total_conversations,
        converted_conversations=converted_conversations,
        lost_conversations=lost_conversations,
        ai_handle_rate=ai_handle_rate,
        avg_response_quality=avg_response_quality,
        total_training_cost_usd=total_cost,
        avg_cost_per_cycle=avg_cost
    )


# ============================================================================
# GET /admin/learning/variants - All prompt variants with performance
# ============================================================================


@router.get("/variants", response_model=List[PromptVariantResponse], summary="List all prompt variants")
async def get_prompt_variants(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    active_only: bool = Query(False),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    """
    Get all prompt variants with their performance metrics.

    Supports pagination and filtering by active status.

    Args:
        limit: Maximum number of variants to return (1-100)
        offset: Number of variants to skip
        active_only: Only return currently active variants

    Returns:
        List of prompt variants with performance data
    """
    query = select(PromptVersion).order_by(desc(PromptVersion.created_at))

    if active_only:
        query = query.where(PromptVersion.is_active == True)

    query = query.limit(limit).offset(offset)

    result = await db.execute(query)
    variants = result.scalars().all()

    return [
        PromptVariantResponse(
            id=str(v.id),
            version=v.version,
            version_type=v.version_type,
            is_active=v.is_active or False,
            is_baseline=v.is_baseline or False,
            conversations_handled=v.conversations_handled or 0,
            conversion_rate=v.conversion_rate,
            avg_customer_satisfaction=v.avg_customer_satisfaction,
            avg_response_quality=v.avg_response_quality,
            change_summary=v.change_summary,
            generated_by=v.generated_by,
            patterns_added_count=len(v.patterns_added) if v.patterns_added else 0,
            patterns_removed_count=len(v.patterns_removed) if v.patterns_removed else 0,
            created_at=v.created_at.isoformat() if v.created_at else "",
            activated_at=v.activated_at.isoformat() if v.activated_at else None,
            deactivated_at=v.deactivated_at.isoformat() if v.deactivated_at else None
        )
        for v in variants
    ]


# ============================================================================
# GET /admin/learning/patterns - Extracted patterns ranked by impact
# ============================================================================


@router.get("/patterns", response_model=List[PatternPerformanceResponse], summary="List patterns with performance")
async def get_pattern_performance(
    limit: int = Query(50, ge=1, le=200),
    offset: int = Query(0, ge=0),
    pattern_type: Optional[str] = Query(None, description="Filter by pattern type"),
    min_success_rate: Optional[float] = Query(None, ge=0.0, le=1.0, description="Minimum success rate"),
    sort_by: str = Query("success_rate", description="Sort by: success_rate, times_observed, partial_reward_score"),
    active_only: bool = Query(True),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    """
    Get extracted patterns ranked by performance metrics.

    Supports filtering, sorting, and pagination.

    Args:
        limit: Maximum patterns to return (1-200)
        offset: Number to skip for pagination
        pattern_type: Filter by type (e.g., objection_handling, closing, greeting)
        min_success_rate: Only patterns above this success rate
        sort_by: Sort criteria (success_rate, times_observed, partial_reward_score)
        active_only: Only return active patterns

    Returns:
        List of patterns with performance metrics
    """
    query = select(ExtractedPattern)

    # Apply filters
    if active_only:
        query = query.where(ExtractedPattern.is_active == True)

    if pattern_type:
        query = query.where(ExtractedPattern.pattern_type == pattern_type)

    if min_success_rate is not None:
        query = query.where(ExtractedPattern.success_rate >= min_success_rate)

    # Apply sorting
    if sort_by == "times_observed":
        query = query.order_by(desc(ExtractedPattern.times_observed))
    elif sort_by == "partial_reward_score":
        query = query.order_by(desc(ExtractedPattern.partial_reward_score))
    else:  # Default: success_rate
        query = query.order_by(desc(ExtractedPattern.success_rate))

    query = query.limit(limit).offset(offset)

    result = await db.execute(query)
    patterns = result.scalars().all()

    return [
        PatternPerformanceResponse(
            id=str(p.id),
            pattern_type=p.pattern_type,
            pattern_name=p.pattern_name,
            description=p.description,
            success_rate=p.success_rate,
            times_observed=p.times_observed or 0,
            success_count=p.success_count or 0,
            conversion_count=p.conversion_count or 0,
            positive_response_count=p.positive_response_count or 0,
            engagement_rate=p.engagement_rate or 0.5,
            partial_reward_score=p.partial_reward_score,
            avg_effectiveness_score=p.avg_effectiveness_score,
            trigger_phrases=p.trigger_phrases or [],
            response_template=p.response_template,
            example_exchange=p.example_exchange,
            is_active=p.is_active,
            first_observed_at=p.first_observed_at.isoformat() if p.first_observed_at else None,
            last_observed_at=p.last_observed_at.isoformat() if p.last_observed_at else None
        )
        for p in patterns
    ]


# ============================================================================
# GET /admin/learning/cycles - Historical learning cycles
# ============================================================================


@router.get("/cycles", response_model=List[LearningCycleHistoryResponse], summary="List learning cycle history")
async def get_learning_cycles(
    limit: int = Query(20, ge=1, le=100),
    offset: int = Query(0, ge=0),
    cycle_type: Optional[str] = Query(None, description="Filter by type: initial, weekly, manual, triggered"),
    status: Optional[str] = Query(None, description="Filter by status: pending, processing, completed, failed"),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    """
    Get historical learning cycles with their results.

    Supports filtering and pagination.

    Args:
        limit: Maximum cycles to return (1-100)
        offset: Number to skip for pagination
        cycle_type: Filter by cycle type
        status: Filter by completion status

    Returns:
        List of learning cycles with results and metrics
    """
    query = select(LearningCycle).order_by(desc(LearningCycle.created_at))

    if cycle_type:
        query = query.where(LearningCycle.cycle_type == cycle_type)

    if status:
        query = query.where(LearningCycle.status == status)

    query = query.limit(limit).offset(offset)

    result = await db.execute(query)
    cycles = result.scalars().all()

    return [
        LearningCycleHistoryResponse(
            id=str(c.id),
            cycle_number=c.cycle_number,
            cycle_type=c.cycle_type,
            status=c.status,
            conversations_analyzed=c.conversations_analyzed or 0,
            converted_count=c.converted_count or 0,
            lost_count=c.lost_count or 0,
            new_patterns_discovered=c.new_patterns_discovered or 0,
            patterns_reinforced=c.patterns_reinforced or 0,
            patterns_deprecated=c.patterns_deprecated or 0,
            drift_detected=c.drift_detected or False,
            drift_severity=c.drift_severity,
            prompt_updated=c.prompt_updated or False,
            old_prompt_version=c.old_prompt_version,
            new_prompt_version=c.new_prompt_version,
            total_tokens_used=c.total_tokens_used or 0,
            total_cost_usd=c.total_cost_usd or 0.0,
            cycle_summary=c.cycle_summary,
            key_insights=c.key_insights,
            started_at=c.started_at.isoformat() if c.started_at else None,
            completed_at=c.completed_at.isoformat() if c.completed_at else None
        )
        for c in cycles
    ]


# ============================================================================
# GET /admin/learning/patterns/types - Pattern type summary
# ============================================================================


@router.get("/patterns/types", summary="Get pattern type summary")
async def get_pattern_type_summary(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    """
    Get summary statistics grouped by pattern type.

    Returns counts, average success rates, and performance metrics
    for each pattern type (objection_handling, closing, greeting, etc.)
    """
    result = await db.execute(
        select(
            ExtractedPattern.pattern_type,
            func.count(ExtractedPattern.id).label("count"),
            func.avg(ExtractedPattern.success_rate).label("avg_success_rate"),
            func.avg(ExtractedPattern.partial_reward_score).label("avg_partial_reward"),
            func.sum(ExtractedPattern.times_observed).label("total_observations"),
            func.sum(ExtractedPattern.conversion_count).label("total_conversions")
        )
        .where(ExtractedPattern.is_active == True)
        .group_by(ExtractedPattern.pattern_type)
        .order_by(desc("avg_success_rate"))
    )

    summary = []
    for row in result:
        summary.append({
            "pattern_type": row[0],
            "count": row[1] or 0,
            "avg_success_rate": round(row[2] or 0, 3),
            "avg_partial_reward": round(row[3] or 0, 3),
            "total_observations": row[4] or 0,
            "total_conversions": row[5] or 0
        })

    return {
        "pattern_types": summary,
        "total_types": len(summary)
    }


# ============================================================================
# GET /admin/learning/metrics/trend - Conversion rate trend over time
# ============================================================================


@router.get("/metrics/trend", summary="Get conversion rate trend")
async def get_conversion_trend(
    days: int = Query(30, ge=7, le=90, description="Number of days to include"),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    """
    Get daily conversion rate trend over time.

    Useful for visualizing learning system impact on conversion rates.

    Args:
        days: Number of days to include (7-90)

    Returns:
        Daily conversion rates with timestamps
    """
    cutoff_date = datetime.utcnow() - timedelta(days=days)

    result = await db.execute(
        select(DailyMetrics)
        .where(DailyMetrics.date >= cutoff_date)
        .order_by(DailyMetrics.date)
    )
    metrics = result.scalars().all()

    trend_data = [
        {
            "date": m.date.isoformat(),
            "conversion_rate": m.conversion_rate,
            "total_conversations": m.total_conversations or 0,
            "converted": m.converted or 0,
            "lost": m.lost or 0,
            "ai_handled": m.ai_handled or 0,
            "total_order_value": m.total_order_value or 0.0
        }
        for m in metrics
    ]

    return {
        "trend": trend_data,
        "days": len(trend_data),
        "date_range": {
            "start": trend_data[0]["date"] if trend_data else None,
            "end": trend_data[-1]["date"] if trend_data else None
        }
    }


# ============================================================================
# GET /admin/learning/costs/breakdown - Detailed cost breakdown
# ============================================================================


@router.get("/costs/breakdown", summary="Get detailed cost breakdown")
async def get_cost_breakdown(
    limit: int = Query(20, ge=1, le=100),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    """
    Get detailed cost breakdown by learning cycle.

    Shows token usage, cost per conversation, and cost efficiency metrics.

    Args:
        limit: Maximum cycles to include

    Returns:
        Detailed cost breakdown with efficiency metrics
    """
    result = await db.execute(
        select(LearningCycle)
        .where(LearningCycle.total_cost_usd > 0)
        .order_by(desc(LearningCycle.created_at))
        .limit(limit)
    )
    cycles = result.scalars().all()

    breakdown = []
    for cycle in cycles:
        cost_per_conversation = (
            cycle.total_cost_usd / cycle.conversations_analyzed
            if cycle.conversations_analyzed > 0
            else 0.0
        )

        breakdown.append({
            "cycle_number": cycle.cycle_number,
            "cycle_type": cycle.cycle_type,
            "cost_usd": cycle.total_cost_usd or 0.0,
            "tokens_used": cycle.total_tokens_used or 0,
            "conversations_analyzed": cycle.conversations_analyzed or 0,
            "cost_per_conversation": round(cost_per_conversation, 4),
            "patterns_discovered": cycle.new_patterns_discovered or 0,
            "prompt_updated": cycle.prompt_updated or False,
            "date": cycle.created_at.isoformat() if cycle.created_at else None
        })

    # Calculate totals and averages
    total_cost = sum(c["cost_usd"] for c in breakdown)
    total_tokens = sum(c["tokens_used"] for c in breakdown)
    total_conversations = sum(c["conversations_analyzed"] for c in breakdown)

    return {
        "breakdown": breakdown,
        "summary": {
            "total_cost_usd": round(total_cost, 2),
            "total_tokens": total_tokens,
            "total_conversations_analyzed": total_conversations,
            "avg_cost_per_cycle": round(total_cost / max(1, len(breakdown)), 2),
            "avg_cost_per_conversation": round(total_cost / max(1, total_conversations), 4),
            "total_cycles": len(breakdown)
        }
    }


# ============================================================================
# GET /admin/learning/health - System health check
# ============================================================================


@router.get("/health", summary="Get learning system health status")
async def get_learning_system_health(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    """
    Get overall health status of the learning system.

    Checks:
    - Is there an active prompt?
    - Are patterns being extracted?
    - Is conversion rate stable/improving?
    - Are learning cycles running regularly?
    - Is cost within acceptable range?

    Returns health status with warnings and recommendations.
    """
    warnings = []
    recommendations = []
    health_score = 100

    # Check 1: Active prompt exists
    active_prompt_result = await db.execute(
        select(PromptVersion).where(PromptVersion.is_active == True).limit(1)
    )
    active_prompt = active_prompt_result.scalar_one_or_none()

    if not active_prompt:
        warnings.append("No active prompt version")
        recommendations.append("Activate a prompt version or run a learning cycle")
        health_score -= 30

    # Check 2: Recent learning cycle
    recent_cycle_result = await db.execute(
        select(LearningCycle)
        .where(LearningCycle.status == "completed")
        .order_by(desc(LearningCycle.completed_at))
        .limit(1)
    )
    recent_cycle = recent_cycle_result.scalar_one_or_none()

    if recent_cycle and recent_cycle.completed_at:
        days_since_cycle = (datetime.utcnow() - recent_cycle.completed_at.replace(tzinfo=None)).days
        if days_since_cycle > 14:
            warnings.append(f"Last learning cycle was {days_since_cycle} days ago")
            recommendations.append("Run a new learning cycle to keep the system updated")
            health_score -= 15
    else:
        warnings.append("No completed learning cycles")
        recommendations.append("Run your first learning cycle")
        health_score -= 25

    # Check 3: Active patterns
    active_patterns_result = await db.execute(
        select(func.count(ExtractedPattern.id))
        .where(ExtractedPattern.is_active == True)
    )
    active_patterns = active_patterns_result.scalar() or 0

    if active_patterns < 5:
        warnings.append(f"Only {active_patterns} active patterns (minimum 5 recommended)")
        recommendations.append("Import and analyze more conversations to extract patterns")
        health_score -= 10

    # Check 4: Conversion rate trend
    recent_metrics = await db.execute(
        select(DailyMetrics)
        .where(DailyMetrics.conversion_rate.isnot(None))
        .order_by(desc(DailyMetrics.date))
        .limit(7)
    )
    metrics_list = list(recent_metrics.scalars().all())

    if len(metrics_list) >= 7:
        recent_avg = sum(m.conversion_rate for m in metrics_list) / len(metrics_list)
        if recent_avg < 0.15:  # Less than 15% conversion
            warnings.append(f"Low conversion rate: {recent_avg:.1%}")
            recommendations.append("Analyze lost conversations and run targeted learning cycles")
            health_score -= 15

    # Determine overall status
    if health_score >= 90:
        status = "excellent"
    elif health_score >= 70:
        status = "good"
    elif health_score >= 50:
        status = "fair"
    else:
        status = "needs_attention"

    return {
        "status": status,
        "health_score": health_score,
        "warnings": warnings,
        "recommendations": recommendations,
        "checks": {
            "active_prompt": active_prompt is not None,
            "recent_learning_cycle": recent_cycle is not None,
            "sufficient_patterns": active_patterns >= 5,
            "conversion_rate_acceptable": len(metrics_list) > 0
        }
    }


# ============================================================================
# POST /admin/learning/trigger - Manually trigger learning cycle
# ============================================================================


class TriggerLearningCycleRequest(BaseModel):
    """Request to trigger a learning cycle"""
    cycle_type: str = Field("manual", description="Type: manual, triggered, weekly, initial")


@router.post("/trigger", summary="Trigger a learning cycle")
async def trigger_learning_cycle(
    request: TriggerLearningCycleRequest,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    """
    Manually trigger a new learning cycle.

    This will:
    1. Analyze recent conversations
    2. Extract patterns
    3. Update prompts if needed
    4. Generate new prompt version

    Args:
        cycle_type: Type of cycle (manual, triggered, weekly, initial)

    Returns:
        Confirmation of cycle initiation

    Note: This is an async operation. The cycle will run in the background.
    Check the /learning/cycles endpoint for progress.
    """
    from app.services.teacher_ai_service import TeacherAIService  # CLI-based (no API cost)

    teacher = TeacherAIService(db)

    try:
        # Run learning cycle asynchronously
        result = await teacher.run_learning_cycle(
            cycle_type=request.cycle_type,
            min_conversations=10  # Minimum conversations to analyze
        )

        logger.info(
            "Learning cycle triggered",
            cycle_type=request.cycle_type,
            triggered_by=current_agent.email,
            result=result
        )

        return {
            "success": True,
            "message": "Learning cycle started successfully",
            "cycle_id": str(result.get("cycle_id")) if result.get("cycle_id") else None,
            "cycle_type": request.cycle_type,
            "status": "processing"
        }

    except Exception as e:
        logger.error(
            "Failed to trigger learning cycle",
            error=str(e),
            triggered_by=current_agent.email
        )
        raise HTTPException(
            status_code=500,
            detail=f"Failed to trigger learning cycle: {str(e)}"
        )


# ============================================================================
# ULTRATHINK+ Step 7: Hard Negatives Endpoints
# ============================================================================


class HardNegativeResponse(BaseModel):
    """Hard negative for contrastive learning"""
    id: str
    pattern_id: Optional[str] = None
    analysis_id: Optional[str] = None
    negative_response: str
    why_fails: str
    failure_type: Optional[str] = None
    trigger_context: Optional[str] = None
    correct_response: Optional[str] = None
    plausibility_score: float = 0.7
    contrastiveness_score: float = 0.5
    is_active: bool = True
    used_in_training_count: int = 0
    created_at: str


class HardNegativesListResponse(BaseModel):
    """Paginated list of hard negatives"""
    items: List[HardNegativeResponse]
    total: int
    failure_type_stats: dict = {}


@router.get("/hard-negatives", response_model=HardNegativesListResponse, summary="Get hard negatives")
async def get_hard_negatives(
    limit: int = Query(50, ge=1, le=200),
    pattern_type: Optional[str] = Query(None, description="Filter by pattern type"),
    failure_type: Optional[str] = Query(None, description="Filter by failure type"),
    min_plausibility: float = Query(0.0, ge=0.0, le=1.0),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    """
    Get hard negatives for contrastive learning (ULTRATHINK+ Step 7).

    Hard negatives are plausible-but-failing responses used to teach
    the AI what NOT to do.

    Filter options:
    - pattern_type: Filter by the type of pattern (objection_handling, closing, etc.)
    - failure_type: Filter by failure type (timing_error, tone_mismatch, etc.)
    - min_plausibility: Minimum plausibility score

    Returns:
    - List of hard negatives with failure explanations
    - Statistics on failure types
    """
    from app.services.hard_negative_service import HardNegativeService

    service = HardNegativeService(db)

    hard_negatives = await service.get_hard_negatives(
        limit=limit,
        pattern_type=pattern_type,
        failure_type=failure_type,
        min_plausibility=min_plausibility
    )

    failure_type_stats = await service.get_failure_type_stats()

    items = [
        HardNegativeResponse(
            id=str(hn.id),
            pattern_id=str(hn.pattern_id) if hn.pattern_id else None,
            analysis_id=str(hn.analysis_id) if hn.analysis_id else None,
            negative_response=hn.negative_response,
            why_fails=hn.why_fails,
            failure_type=hn.failure_type,
            trigger_context=hn.trigger_context,
            correct_response=hn.correct_response,
            plausibility_score=hn.plausibility_score,
            contrastiveness_score=hn.contrastiveness_score,
            is_active=hn.is_active,
            used_in_training_count=hn.used_in_training_count,
            created_at=hn.created_at.isoformat() if hn.created_at else "",
        )
        for hn in hard_negatives
    ]

    return HardNegativesListResponse(
        items=items,
        total=len(items),
        failure_type_stats=failure_type_stats
    )


@router.get("/hard-negatives/contrastive-pairs", summary="Get contrastive training pairs")
async def get_contrastive_pairs(
    limit: int = Query(10, ge=1, le=50),
    pattern_type: Optional[str] = Query(None),
    failure_type: Optional[str] = Query(None),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    """
    Get contrastive pairs for training.

    Returns pairs of (negative, positive) responses with explanations
    for contrastive learning.
    """
    from app.services.hard_negative_service import HardNegativeService

    service = HardNegativeService(db)
    pairs = await service.get_contrastive_pairs(
        pattern_type=pattern_type,
        failure_type=failure_type,
        limit=limit
    )

    return {"pairs": pairs, "count": len(pairs)}


# ============================================================================
# ULTRATHINK+ Step 8: Reasoning Traces Endpoints
# ============================================================================


class ReasoningTraceResponse(BaseModel):
    """Reasoning trace capturing causal chain"""
    id: str
    pattern_id: Optional[str] = None
    analysis_id: Optional[str] = None
    reasoning_chain: List[dict] = []
    causal_mechanism: str
    psychological_principle: Optional[str] = None
    context_conditions: List[str] = []
    counter_indications: List[str] = []
    confidence_score: float = 0.7
    validated: bool = False
    transferability: Optional[str] = None
    created_at: str


class ReasoningTracesListResponse(BaseModel):
    """Paginated list of reasoning traces"""
    items: List[ReasoningTraceResponse]
    total: int
    principle_stats: dict = {}
    transferability_stats: dict = {}


@router.get("/reasoning-traces", response_model=ReasoningTracesListResponse, summary="Get reasoning traces")
async def get_reasoning_traces(
    limit: int = Query(50, ge=1, le=200),
    pattern_id: Optional[UUID] = Query(None, description="Filter by pattern"),
    principle: Optional[str] = Query(None, description="Filter by psychological principle"),
    validated_only: bool = Query(False, description="Only show validated traces"),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    """
    Get reasoning traces (ULTRATHINK+ Step 8).

    Reasoning traces capture WHY patterns work through causal chains,
    enabling better generalization and explanation.

    Filter options:
    - pattern_id: Filter by specific pattern
    - principle: Filter by psychological principle (reciprocity, scarcity, etc.)
    - validated_only: Only return human-validated traces

    Returns:
    - List of reasoning traces with causal chains
    - Statistics on psychological principles
    """
    from app.services.reasoning_trace_service import ReasoningTraceService

    service = ReasoningTraceService(db)

    traces = await service.get_reasoning_traces(
        limit=limit,
        pattern_id=pattern_id,
        principle=principle,
        validated_only=validated_only
    )

    principle_stats = await service.get_principle_stats()
    transferability_stats = await service.get_transferability_stats()

    items = [
        ReasoningTraceResponse(
            id=str(t.id),
            pattern_id=str(t.pattern_id) if t.pattern_id else None,
            analysis_id=str(t.analysis_id) if t.analysis_id else None,
            reasoning_chain=t.reasoning_chain or [],
            causal_mechanism=t.causal_mechanism,
            psychological_principle=t.psychological_principle,
            context_conditions=t.context_conditions or [],
            counter_indications=t.counter_indications or [],
            confidence_score=t.confidence_score,
            validated=t.validated,
            transferability=t.transferability,
            created_at=t.created_at.isoformat() if t.created_at else "",
        )
        for t in traces
    ]

    return ReasoningTracesListResponse(
        items=items,
        total=len(items),
        principle_stats=principle_stats,
        transferability_stats=transferability_stats
    )


@router.post("/reasoning-traces/{trace_id}/validate", summary="Validate a reasoning trace")
async def validate_reasoning_trace(
    trace_id: UUID,
    validated: bool = Query(True, description="Mark as validated or not"),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    """
    Mark a reasoning trace as validated (human-reviewed).

    Validated traces are prioritized in training and recommendations.
    """
    from app.services.reasoning_trace_service import ReasoningTraceService

    service = ReasoningTraceService(db)
    trace = await service.validate_trace(trace_id, validated)

    if not trace:
        raise HTTPException(status_code=404, detail="Reasoning trace not found")

    return {
        "id": str(trace.id),
        "validated": trace.validated,
        "message": f"Trace {'validated' if validated else 'invalidated'} successfully"
    }


# ============================================================================
# ULTRATHINK+ Regional A/B Testing Endpoints
# ============================================================================


class RegionalPerformanceResponse(BaseModel):
    """Regional performance metrics"""
    region: str
    total_conversations: int = 0
    closed_conversations: int = 0
    close_rate: float = 0.0


class RegionalVariantResponse(BaseModel):
    """Regional variant for A/B testing"""
    id: str
    prompt_version_id: str
    variant_name: str
    regional_segment: Optional[str] = None
    description: Optional[str] = None
    hypothesis: Optional[str] = None
    success_count: int = 0
    failure_count: int = 0
    total_uses: int = 0
    conversion_rate: Optional[float] = None
    is_active: bool = True
    created_at: str


class CreateRegionalVariantRequest(BaseModel):
    """Request to create a regional variant"""
    prompt_version_id: UUID
    variant_name: str
    variant_content: str
    regional_segment: str
    description: Optional[str] = None
    hypothesis: Optional[str] = None


@router.get("/regional/performance", summary="Get regional performance")
async def get_regional_performance(
    days: int = Query(30, ge=1, le=365),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    """
    Get performance metrics by region.

    Returns conversation counts and close rates for each region
    over the specified time period.
    """
    from app.services.regional_ab_service import RegionalABService

    service = RegionalABService(db)
    performance = await service.get_regional_performance(days=days)

    regions = [
        RegionalPerformanceResponse(
            region=region,
            total_conversations=data.get("total_conversations", 0),
            closed_conversations=data.get("closed_conversations", 0),
            close_rate=data.get("close_rate", 0.0),
        )
        for region, data in performance.items()
    ]

    return {
        "regions": regions,
        "total_regions": len(regions),
        "days_analyzed": days
    }


@router.get("/regional/variants", summary="Get regional variants")
async def get_regional_variants(
    region: Optional[str] = Query(None, description="Filter by region"),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    """
    Get prompt variants configured for regional A/B testing.

    If region is specified, returns only variants for that region.
    Otherwise, returns all regional variants.
    """
    from app.services.regional_ab_service import RegionalABService

    service = RegionalABService(db)
    variants = await service.get_regional_variants(region=region)

    items = [
        RegionalVariantResponse(
            id=str(v.id),
            prompt_version_id=str(v.prompt_version_id),
            variant_name=v.variant_name,
            regional_segment=v.regional_segment,
            description=v.description,
            hypothesis=v.hypothesis,
            success_count=v.success_count,
            failure_count=v.failure_count,
            total_uses=v.total_uses,
            conversion_rate=v.conversion_rate,
            is_active=v.is_active,
            created_at=v.created_at.isoformat() if v.created_at else "",
        )
        for v in variants
    ]

    return {"variants": items, "total": len(items)}


@router.post("/regional/variants", response_model=RegionalVariantResponse, summary="Create regional variant")
async def create_regional_variant(
    request: CreateRegionalVariantRequest,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    """
    Create a new regional prompt variant.

    Regional variants allow testing different prompts for different
    customer regions (delhi_ncr, mumbai, bangalore, etc.).
    """
    from app.services.regional_ab_service import RegionalABService

    service = RegionalABService(db)
    variant = await service.create_regional_variant(
        prompt_version_id=request.prompt_version_id,
        variant_name=request.variant_name,
        variant_content=request.variant_content,
        regional_segment=request.regional_segment,
        description=request.description,
        hypothesis=request.hypothesis,
    )

    return RegionalVariantResponse(
        id=str(variant.id),
        prompt_version_id=str(variant.prompt_version_id),
        variant_name=variant.variant_name,
        regional_segment=variant.regional_segment,
        description=variant.description,
        hypothesis=variant.hypothesis,
        success_count=variant.success_count,
        failure_count=variant.failure_count,
        total_uses=variant.total_uses,
        conversion_rate=variant.conversion_rate,
        is_active=variant.is_active,
        created_at=variant.created_at.isoformat() if variant.created_at else "",
    )


@router.get("/regional/regions", summary="Get all regions")
async def get_all_regions(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    """
    Get list of all regions with data in the system.
    """
    from app.services.regional_ab_service import RegionalABService

    service = RegionalABService(db)
    regions = await service.get_all_regions()

    return {"regions": regions, "count": len(regions)}
