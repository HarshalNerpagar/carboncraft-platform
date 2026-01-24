"""
CarbonCraft AI System - LLM Judge Admin API

Endpoints for managing LLM-as-a-Judge conversation quality scoring.

Routes:
- POST /admin/llm-judge/score/{conversation_id} - Score a single conversation
- POST /admin/llm-judge/score-batch - Score multiple conversations
- GET /admin/llm-judge/score/{conversation_id} - Get score for a conversation
- GET /admin/llm-judge/averages - Get average scores by date range
- GET /admin/llm-judge/leaderboard - Get top/bottom scored conversations
"""

from datetime import datetime, timedelta
from typing import List, Optional
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_agent, get_db
from app.models import Agent, AgentRole, Conversation, RubricScore
from app.services.llm_judge_service import llm_judge_service

router = APIRouter()


# ============================================================================
# REQUEST/RESPONSE SCHEMAS
# ============================================================================

class ScoreConversationRequest(BaseModel):
    """Request to score a single conversation."""
    force_rescore: bool = Field(
        default=False,
        description="Re-score even if already scored"
    )


class BatchScoreRequest(BaseModel):
    """Request to score multiple conversations."""
    conversation_ids: List[UUID] = Field(
        ...,
        description="List of conversation IDs to score",
        min_items=1,
        max_items=50
    )
    force_rescore: bool = Field(
        default=False,
        description="Re-score even if already scored"
    )
    max_concurrent: int = Field(
        default=3,
        ge=1,
        le=10,
        description="Maximum concurrent scoring operations"
    )


class RubricScoreResponse(BaseModel):
    """Response with rubric score details."""
    id: UUID
    conversation_id: UUID
    helpfulness_score: int
    product_knowledge_score: int
    objection_handling_score: int
    closing_effectiveness_score: int
    overall_score: float
    rationale: str
    judge_model: str
    scored_at: datetime

    class Config:
        from_attributes = True


class BatchScoreResponse(BaseModel):
    """Response for batch scoring operation."""
    total_requested: int
    total_scored: int
    scores: List[RubricScoreResponse]


class AverageScoresResponse(BaseModel):
    """Response with average scores for a date range."""
    start_date: datetime
    end_date: datetime
    total_scored: int
    avg_helpfulness: float
    avg_product_knowledge: float
    avg_objection_handling: float
    avg_closing: float
    avg_overall: float


class LeaderboardEntry(BaseModel):
    """Single entry in the leaderboard."""
    conversation_id: UUID
    customer_phone: Optional[str]
    overall_score: float
    helpfulness_score: int
    product_knowledge_score: int
    objection_handling_score: int
    closing_effectiveness_score: int
    scored_at: datetime


class LeaderboardResponse(BaseModel):
    """Response with top and bottom scored conversations."""
    top_conversations: List[LeaderboardEntry]
    bottom_conversations: List[LeaderboardEntry]


# ============================================================================
# ENDPOINTS
# ============================================================================

@router.post(
    "/score/{conversation_id}",
    response_model=RubricScoreResponse,
    summary="Score a single conversation",
    description="Use Claude CLI to score a conversation on 4 quality dimensions"
)
async def score_conversation(
    conversation_id: UUID,
    request: ScoreConversationRequest = ScoreConversationRequest(),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent)
):
    """Score a single conversation using LLM-as-a-Judge."""

    # Verify conversation exists
    result = await db.execute(
        select(Conversation).where(Conversation.id == conversation_id)
    )
    conversation = result.scalar_one_or_none()

    if not conversation:
        raise HTTPException(status_code=404, detail="Conversation not found")

    # Score the conversation
    score = await llm_judge_service.score_conversation(
        db=db,
        conversation_id=conversation_id,
        force_rescore=request.force_rescore
    )

    if not score:
        raise HTTPException(
            status_code=500,
            detail="Failed to score conversation - check logs for details"
        )

    return score


@router.post(
    "/score-batch",
    response_model=BatchScoreResponse,
    summary="Score multiple conversations",
    description="Batch score conversations with concurrency control"
)
async def score_batch(
    request: BatchScoreRequest,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent)
):
    """Score multiple conversations in batch."""

    # Score all conversations
    scores = await llm_judge_service.score_conversations_batch(
        db=db,
        conversation_ids=request.conversation_ids,
        force_rescore=request.force_rescore,
        max_concurrent=request.max_concurrent
    )

    return BatchScoreResponse(
        total_requested=len(request.conversation_ids),
        total_scored=len(scores),
        scores=scores
    )


@router.get(
    "/score/{conversation_id}",
    response_model=Optional[RubricScoreResponse],
    summary="Get score for a conversation",
    description="Retrieve existing LLM judge score for a conversation"
)
async def get_conversation_score(
    conversation_id: UUID,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent)
):
    """Get existing score for a conversation."""

    score = await llm_judge_service.get_conversation_score(
        db=db,
        conversation_id=conversation_id
    )

    if not score:
        raise HTTPException(
            status_code=404,
            detail="No score found for this conversation"
        )

    return score


@router.get(
    "/averages",
    response_model=AverageScoresResponse,
    summary="Get average scores",
    description="Calculate average scores across all dimensions for a date range"
)
async def get_average_scores(
    start_date: Optional[datetime] = Query(
        None,
        description="Start of date range (defaults to 7 days ago)"
    ),
    end_date: Optional[datetime] = Query(
        None,
        description="End of date range (defaults to now)"
    ),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent)
):
    """Get average scores for a date range."""

    # Default to last 7 days
    if not end_date:
        end_date = datetime.utcnow()
    if not start_date:
        start_date = end_date - timedelta(days=7)

    averages = await llm_judge_service.get_average_scores_by_date_range(
        db=db,
        start_date=start_date,
        end_date=end_date
    )

    return AverageScoresResponse(
        start_date=start_date,
        end_date=end_date,
        **averages
    )


@router.get(
    "/leaderboard",
    response_model=LeaderboardResponse,
    summary="Get quality leaderboard",
    description="Get top and bottom scored conversations for quality analysis"
)
async def get_leaderboard(
    limit: int = Query(10, ge=1, le=50, description="Number of entries per category"),
    days: int = Query(7, ge=1, le=90, description="Days to look back"),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent)
):
    """Get leaderboard of top and bottom scored conversations."""

    from sqlalchemy import desc, asc, func

    cutoff_date = datetime.utcnow() - timedelta(days=days)

    # Get top scores
    top_result = await db.execute(
        select(
            RubricScore,
            Conversation
        )
        .join(Conversation, RubricScore.conversation_id == Conversation.id)
        .where(RubricScore.scored_at >= cutoff_date)
        .order_by(
            desc(
                (RubricScore.helpfulness_score +
                 RubricScore.product_knowledge_score +
                 RubricScore.objection_handling_score +
                 RubricScore.closing_effectiveness_score) / 4.0
            )
        )
        .limit(limit)
    )

    top_entries = []
    for score, conv in top_result.all():
        from app.models import Customer
        customer_result = await db.execute(
            select(Customer).where(Customer.id == conv.customer_id)
        )
        customer = customer_result.scalar_one_or_none()

        top_entries.append(LeaderboardEntry(
            conversation_id=score.conversation_id,
            customer_phone=customer.phone if customer else None,
            overall_score=score.overall_score,
            helpfulness_score=score.helpfulness_score,
            product_knowledge_score=score.product_knowledge_score,
            objection_handling_score=score.objection_handling_score,
            closing_effectiveness_score=score.closing_effectiveness_score,
            scored_at=score.scored_at
        ))

    # Get bottom scores
    bottom_result = await db.execute(
        select(
            RubricScore,
            Conversation
        )
        .join(Conversation, RubricScore.conversation_id == Conversation.id)
        .where(RubricScore.scored_at >= cutoff_date)
        .order_by(
            asc(
                (RubricScore.helpfulness_score +
                 RubricScore.product_knowledge_score +
                 RubricScore.objection_handling_score +
                 RubricScore.closing_effectiveness_score) / 4.0
            )
        )
        .limit(limit)
    )

    bottom_entries = []
    for score, conv in bottom_result.all():
        from app.models import Customer
        customer_result = await db.execute(
            select(Customer).where(Customer.id == conv.customer_id)
        )
        customer = customer_result.scalar_one_or_none()

        bottom_entries.append(LeaderboardEntry(
            conversation_id=score.conversation_id,
            customer_phone=customer.phone if customer else None,
            overall_score=score.overall_score,
            helpfulness_score=score.helpfulness_score,
            product_knowledge_score=score.product_knowledge_score,
            objection_handling_score=score.objection_handling_score,
            closing_effectiveness_score=score.closing_effectiveness_score,
            scored_at=score.scored_at
        ))

    return LeaderboardResponse(
        top_conversations=top_entries,
        bottom_conversations=bottom_entries
    )
