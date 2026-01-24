"""
CarbonCraft AI System - Training API

Admin endpoints for the Teacher-Student AI learning system:
- Import WhatsApp conversations for training
- Run analysis and pattern extraction
- Trigger learning cycles
- View patterns and prompt versions
- Track costs
"""

from datetime import datetime, timedelta
from typing import List, Optional
from uuid import UUID
import uuid as uuid_module

import structlog
from fastapi import APIRouter, BackgroundTasks, Depends, File, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_agent, require_admin
from app.core.database import get_db, async_session_maker
from app.models import Agent
from app.services.progress_emitter import ProgressEmitter, get_active_emitter
from app.models.training import (
    AnalysisStatus,
    ConversationAnalysis,
    ConversationOutcome,
    ExtractedPattern,
    LearningCycle,
    LearningCycleStatus,
    PromptVersion,
    TrainingConversation,
)
from app.services.teacher_ai_service import TeacherAIService  # CLI-based (no API cost)
from app.services.training_export_service import TrainingExportService
from app.services.training_import_service import TrainingImportService
from app.services.training_metrics_service import TrainingMetricsService
from app.models.training import DailyMetrics, TrainingSession

logger = structlog.get_logger(__name__)

router = APIRouter(prefix="/training", tags=["Training"])


def parse_uuid(value: str, name: str = "ID") -> uuid_module.UUID:
    """
    Parse and validate a UUID string.

    Args:
        value: String value to parse as UUID
        name: Name of the field for error messages

    Returns:
        UUID object

    Raises:
        HTTPException: If the string is not a valid UUID
    """
    try:
        return uuid_module.UUID(value)
    except (ValueError, AttributeError):
        raise HTTPException(
            status_code=400,
            detail=f"Invalid {name} format: {value}. Must be a valid UUID."
        )


# ============================================================================
# Request/Response Models
# ============================================================================

class OutcomeMapping(BaseModel):
    """Mapping of phone numbers to outcomes"""
    phone: str = Field(..., description="Customer phone number")
    outcome: str = Field(..., description="Outcome: converted, lost, pending, support")
    order_value: Optional[float] = Field(None, description="Order value if converted")


class SetOutcomesRequest(BaseModel):
    """Request to set outcomes for imported conversations"""
    # Support both formats:
    # 1. mappings: List of phone/outcome pairs (original format)
    # 2. outcomes: Dict of conversation_id -> outcome (frontend format)
    mappings: Optional[List[OutcomeMapping]] = None
    outcomes: Optional[dict] = None  # {conversation_id: outcome}


class LearningCycleRequest(BaseModel):
    """Request to run a learning cycle"""
    cycle_type: str = Field(default="manual", description="Type: initial, weekly, manual, triggered")
    batch_id: Optional[str] = Field(None, description="Specific batch ID to process")
    conversation_id: Optional[str] = Field(None, description="Specific conversation ID for testing (single conversation)")


class PatternResponse(BaseModel):
    """Response model for a pattern"""
    id: str
    type: str
    name: str
    description: Optional[str]
    triggers: List[str]
    response: Optional[str]
    success_rate: Optional[float]
    times_observed: int
    last_observed: Optional[str]


class PromptVersionResponse(BaseModel):
    """Response model for a prompt version"""
    id: str
    version: str
    type: Optional[str] = None
    is_active: bool
    changes_summary: Optional[str] = None  # Frontend expects 'changes_summary'
    system_prompt: Optional[str] = None
    stage_prompts: dict = {}
    usage_count: int = 0
    performance_score: Optional[float] = None
    generated_by: Optional[str] = None
    created_at: str
    activated_at: Optional[str] = None


class LearningCycleResponse(BaseModel):
    """Response model for a learning cycle"""
    id: str
    cycle_number: int
    type: str
    status: str
    conversations_analyzed: int
    patterns_extracted: int  # Renamed from patterns_discovered to match frontend
    prompt_optimized: bool  # Renamed from prompt_updated to match frontend
    new_prompt_version: Optional[str] = None
    cost_usd: float
    summary: Optional[str]
    improvements_made: List[str] = []
    metrics_before: Optional[dict] = None
    metrics_after: Optional[dict] = None
    started_at: Optional[str] = None
    created_at: Optional[str]
    completed_at: Optional[str]


class CostSummaryResponse(BaseModel):
    """Response model for cost summary"""
    total_cost_usd: float
    total_tokens: int
    total_cycles: int
    avg_cost_per_cycle: float


# ============================================================================
# Stats Endpoint
# ============================================================================

@router.get("/stats", summary="Get training system stats")
async def get_training_stats(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    """Get overall training system statistics."""
    # Count conversations
    total_conv = await db.execute(
        select(func.count(TrainingConversation.id))
    )
    total_conversations = total_conv.scalar() or 0

    # Count pending analysis
    pending = await db.execute(
        select(func.count(TrainingConversation.id))
        .where(TrainingConversation.analysis_status == AnalysisStatus.PENDING)
    )
    pending_analysis = pending.scalar() or 0

    # Count completed analysis
    completed = await db.execute(
        select(func.count(TrainingConversation.id))
        .where(TrainingConversation.analysis_status == AnalysisStatus.COMPLETED)
    )
    completed_analysis = completed.scalar() or 0

    # Count patterns
    patterns = await db.execute(
        select(func.count(ExtractedPattern.id))
        .where(ExtractedPattern.is_active == True)
    )
    total_patterns = patterns.scalar() or 0

    # Get active prompt version
    active_prompt = await db.execute(
        select(PromptVersion.version)
        .where(PromptVersion.is_active == True)
        .limit(1)
    )
    active_prompt_version = active_prompt.scalar()

    # Get last learning cycle date
    last_cycle = await db.execute(
        select(LearningCycle.completed_at)
        .order_by(desc(LearningCycle.completed_at))
        .limit(1)
    )
    last_learning_cycle = last_cycle.scalar()

    return {
        "total_conversations": total_conversations,
        "pending_analysis": pending_analysis,
        "completed_analysis": completed_analysis,
        "total_patterns": total_patterns,
        "active_prompt_version": active_prompt_version,
        "last_learning_cycle": last_learning_cycle.isoformat() if last_learning_cycle else None,
    }


@router.get("/progress", summary="Get training progress by status")
async def get_training_progress(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Get detailed training progress metrics grouped by analysis status.

    Returns:
    - Count per status (PENDING, PROCESSING, COMPLETED, FAILED)
    - Oldest PROCESSING timestamp (to detect stuck jobs)
    - Average processing time for current PROCESSING jobs
    - Active worker IDs currently processing
    """
    from sqlalchemy import text

    # IMPORTANT: Use UPPERCASE to match PostgreSQL enum values
    result = await db.execute(text('''
        SELECT
            analysis_status,
            COUNT(*) as count,
            MIN(processing_started_at) as oldest_processing,
            AVG(EXTRACT(EPOCH FROM (NOW() - processing_started_at)))
                FILTER (WHERE analysis_status = 'PROCESSING') as avg_processing_seconds,
            ARRAY_AGG(DISTINCT processing_worker_id)
                FILTER (WHERE processing_worker_id IS NOT NULL) as workers
        FROM training_conversations
        GROUP BY analysis_status
    '''))

    statuses = {}
    all_workers = set()

    for row in result.fetchall():
        status = row[0]
        workers = row[4] if row[4] else []
        all_workers.update([w for w in workers if w])

        statuses[status] = {
            "count": row[1],
            "oldest_processing": row[2].isoformat() if row[2] else None,
            "avg_processing_seconds": round(row[3], 2) if row[3] else None,
        }

    return {
        "statuses": statuses,
        "active_workers": list(all_workers),
        "total_workers": len(all_workers),
    }


# ============================================================================
# Conversations Endpoints
# ============================================================================

@router.get("/conversations", summary="Get all training conversations")
async def get_training_conversations(
    limit: int = 20,
    status: Optional[str] = None,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Get all training conversations for testing or review."""
    query = select(TrainingConversation).order_by(desc(TrainingConversation.created_at))

    if status:
        try:
            status_enum = AnalysisStatus(status.upper())
            query = query.where(TrainingConversation.analysis_status == status_enum)
        except ValueError:
            pass

    query = query.limit(limit)
    result = await db.execute(query)
    conversations = result.scalars().all()

    return [
        {
            "id": str(c.id),
            "batch_id": str(c.import_batch_id) if c.import_batch_id else None,
            "raw_text": c.raw_content[:500] + "..." if len(c.raw_content) > 500 else c.raw_content,
            "customer_phone": c.customer_phone,
            "message_count": c.message_count,
            "date_range_start": c.first_message_at.isoformat() if c.first_message_at else None,
            "date_range_end": c.last_message_at.isoformat() if c.last_message_at else None,
            "marked_outcome": c.outcome.value if c.outcome else None,
            "analysis_status": c.analysis_status.value,
            "created_at": c.created_at.isoformat(),
        }
        for c in conversations
    ]


# ============================================================================
# Import Endpoints
# ============================================================================

# File size limits for import
MAX_FILE_SIZE = 5 * 1024 * 1024  # 5MB per file
MAX_TOTAL_SIZE = 50 * 1024 * 1024  # 50MB total


@router.post("/import", summary="Import WhatsApp chat exports")
async def import_conversations(
    files: List[UploadFile] = File(...),
    background_tasks: BackgroundTasks = None,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    """
    Import WhatsApp chat export files (.txt) for training.

    Files should be exported from WhatsApp using the "Export Chat" feature.
    After importing, use the set-outcomes endpoint to mark which conversations
    resulted in conversions.

    Limits:
    - Maximum file size: 5MB per file
    - Maximum total size: 50MB for all files combined
    """
    if not files:
        raise HTTPException(status_code=400, detail="No files provided")

    # Validate file sizes before reading
    total_size = 0
    for file in files:
        # Get file size by reading to end and resetting
        file.file.seek(0, 2)  # Seek to end
        file_size = file.file.tell()
        file.file.seek(0)  # Reset to beginning

        if file_size > MAX_FILE_SIZE:
            raise HTTPException(
                status_code=400,
                detail=f"File '{file.filename}' exceeds maximum size of 5MB ({file_size / 1024 / 1024:.1f}MB)"
            )
        total_size += file_size

    if total_size > MAX_TOTAL_SIZE:
        raise HTTPException(
            status_code=400,
            detail=f"Total upload size exceeds 50MB limit ({total_size / 1024 / 1024:.1f}MB)"
        )

    # Read all files
    file_contents = []
    for file in files:
        if not file.filename or not file.filename.endswith('.txt'):
            continue
        content = await file.read()
        try:
            decoded = content.decode('utf-8')
        except UnicodeDecodeError:
            # Try other encodings
            try:
                decoded = content.decode('utf-16')
            except UnicodeDecodeError:
                decoded = content.decode('latin-1')
        file_contents.append((file.filename, decoded))

    if not file_contents:
        raise HTTPException(status_code=400, detail="No valid .txt files provided")

    teacher = TeacherAIService(db)
    batch_id = await teacher.import_conversations(
        file_contents=file_contents,
        outcomes={},
        order_values={}
    )

    logger.info(
        "Conversations imported",
        batch_id=batch_id,
        file_count=len(file_contents),
        agent_id=str(current_agent.id)
    )

    return {
        "batch_id": batch_id,
        "files_imported": len(file_contents),
        "message": (
            "Files imported successfully. "
            f"Use POST /training/batch/{batch_id}/set-outcomes to set conversion outcomes, "
            f"then POST /training/batch/{batch_id}/analyze to start analysis."
        )
    }


@router.get("/batch/{batch_id}/conversations", summary="Get batch conversations")
async def get_batch_conversations(
    batch_id: str,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    """Get all conversations in a batch."""
    batch_uuid = parse_uuid(batch_id, "batch_id")
    result = await db.execute(
        select(TrainingConversation)
        .where(TrainingConversation.import_batch_id == batch_uuid)
        .order_by(TrainingConversation.created_at)
    )
    conversations = result.scalars().all()

    return [
        {
            "id": str(c.id),
            "batch_id": str(c.import_batch_id) if c.import_batch_id else None,
            "raw_text": c.raw_content[:500] + "..." if len(c.raw_content) > 500 else c.raw_content,
            "customer_phone": c.customer_phone,
            "message_count": c.message_count,
            "date_range_start": c.first_message_at.isoformat() if c.first_message_at else None,
            "date_range_end": c.last_message_at.isoformat() if c.last_message_at else None,
            "marked_outcome": c.outcome.value if c.outcome else None,
            "analysis_status": c.analysis_status.value,
            "created_at": c.created_at.isoformat(),
        }
        for c in conversations
    ]


@router.post("/batch/{batch_id}/set-outcomes", summary="Set outcomes for conversations")
async def set_batch_outcomes(
    batch_id: str,
    request: SetOutcomesRequest,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    """
    Set outcomes for imported conversations in a batch.

    Mark which conversations resulted in conversions (with optional order value)
    and which were lost.

    Supports two formats:
    1. mappings: List of {phone, outcome, order_value} - match by phone number
    2. outcomes: Dict {conversation_id: outcome} - match by conversation ID
    """
    batch_uuid = parse_uuid(batch_id, "batch_id")
    result = await db.execute(
        select(TrainingConversation)
        .where(TrainingConversation.import_batch_id == batch_uuid)
    )
    conversations = list(result.scalars().all())

    if not conversations:
        raise HTTPException(status_code=404, detail="Batch not found")

    updated = 0

    # Map frontend outcome values to backend enum values
    outcome_mapping = {
        "converted": "converted",
        "not_converted": "lost",
        "pending": "pending",
        "escalated": "support",
        "spam": "lost",  # Treat spam as lost
        # Also accept backend values directly
        "lost": "lost",
        "support": "support",
    }

    # Handle format 2: outcomes dict keyed by conversation ID (frontend format)
    if request.outcomes:
        for conv in conversations:
            conv_id_str = str(conv.id)
            if conv_id_str in request.outcomes:
                outcome_value = request.outcomes[conv_id_str]
                # Map frontend value to backend enum value
                mapped_value = outcome_mapping.get(outcome_value, outcome_value)
                try:
                    conv.outcome = ConversationOutcome(mapped_value)
                    updated += 1
                except ValueError:
                    logger.warning(f"Invalid outcome value: {outcome_value} -> {mapped_value}")

    # Handle format 1: mappings list with phone numbers
    elif request.mappings:
        outcomes = {m.phone: m.outcome for m in request.mappings}
        order_values = {m.phone: m.order_value for m in request.mappings if m.order_value}

        for conv in conversations:
            # Check for matching phone number (handle different formats)
            for phone, outcome in outcomes.items():
                if phone in conv.customer_phone or conv.customer_phone in phone:
                    mapped_value = outcome_mapping.get(outcome, outcome)
                    try:
                        conv.outcome = ConversationOutcome(mapped_value)
                        updated += 1
                    except ValueError:
                        logger.warning(f"Invalid outcome value: {outcome} -> {mapped_value}")
                    break

            for phone, value in order_values.items():
                if phone in conv.customer_phone or conv.customer_phone in phone:
                    conv.order_value = value
                    break

    await db.commit()

    logger.info(
        "Outcomes set",
        batch_id=batch_id,
        updated=updated,
        total=len(conversations),
        agent_id=str(current_agent.id)
    )

    # Return in the format the frontend expects
    return {
        "updated_count": updated,
        "outcomes": request.outcomes or {}
    }


# ============================================================================
# Analysis Endpoints
# ============================================================================

@router.post("/batch/{batch_id}/analyze", summary="Analyze a batch of conversations")
async def analyze_batch(
    batch_id: str,
    background_tasks: BackgroundTasks,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    """
    Start analysis of a conversation batch.

    This runs in the background and performs:
    1. Summarization (using Haiku for cost efficiency)
    2. Deep analysis (using Sonnet for good quality at lower cost)
    3. Pattern extraction

    Check status with GET /training/batch/{batch_id}/status
    """
    # Verify batch exists
    batch_uuid = parse_uuid(batch_id, "batch_id")
    result = await db.execute(
        select(TrainingConversation)
        .where(TrainingConversation.import_batch_id == batch_uuid)
        .limit(1)
    )
    if not result.scalar_one_or_none():
        raise HTTPException(status_code=404, detail="Batch not found")

    # Run in background
    async def run_analysis():
        async with async_session_maker() as session:
            teacher = TeacherAIService(session)
            await teacher.summarize_conversations_batch(batch_id)
            await teacher.analyze_conversations_batch(batch_id)
            await teacher.extract_patterns_from_analyses()

    background_tasks.add_task(run_analysis)

    logger.info(
        "Analysis started",
        batch_id=batch_id,
        agent_id=str(current_agent.id)
    )

    return {
        "status": "started",
        "batch_id": batch_id,
        "message": f"Analysis started for batch {batch_id}. Check GET /training/batch/{batch_id}/status for progress."
    }


@router.get("/batch/{batch_id}/status", summary="Get batch analysis status")
async def get_batch_status(
    batch_id: str,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Get the current status of batch analysis"""
    batch_uuid = parse_uuid(batch_id, "batch_id")
    result = await db.execute(
        select(TrainingConversation)
        .where(TrainingConversation.import_batch_id == batch_uuid)
    )
    conversations = list(result.scalars().all())

    if not conversations:
        raise HTTPException(status_code=404, detail="Batch not found")

    status_counts = {}
    for conv in conversations:
        status = conv.analysis_status.value
        status_counts[status] = status_counts.get(status, 0) + 1

    outcome_counts = {}
    for conv in conversations:
        outcome = conv.outcome.value
        outcome_counts[outcome] = outcome_counts.get(outcome, 0) + 1

    return {
        "batch_id": batch_id,
        "total": len(conversations),
        "analysis_status": status_counts,
        "outcomes": outcome_counts,
        "is_complete": all(
            c.analysis_status in [AnalysisStatus.COMPLETED, AnalysisStatus.FAILED]
            for c in conversations
        )
    }


# ============================================================================
# Learning Cycle Endpoints
# ============================================================================

# Cooldown period between learning cycles (in minutes)
LEARNING_CYCLE_COOLDOWN_MINUTES = 10


@router.post("/learning-cycle/run", summary="Run a learning cycle")
async def run_learning_cycle(
    background_tasks: BackgroundTasks,
    request: LearningCycleRequest = LearningCycleRequest(),
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    """
    Run a complete learning cycle.

    This performs:
    1. Summarize pending conversations
    2. Analyze with Teacher AI (Claude Sonnet for analysis, Opus for optimization)
    3. Extract patterns
    4. Detect drift
    5. Optimize Student prompt if needed

    Rate limiting:
    - Only one learning cycle can run at a time
    - Minimum 10 minutes between cycles

    For real-time progress updates, use GET /training/learning-cycle/stream
    """
    # Check for already running cycles
    running_result = await db.execute(
        select(LearningCycle)
        .where(LearningCycle.status.in_(["pending", "running"]))
        .limit(1)
    )
    running_cycle = running_result.scalar_one_or_none()

    if running_cycle:
        raise HTTPException(
            status_code=429,
            detail=f"Learning cycle #{running_cycle.cycle_number} is already running. "
            f"Please wait for it to complete before starting a new one."
        )

    # Check cooldown (minimum 10 minutes between cycles)
    recent_result = await db.execute(
        select(LearningCycle)
        .where(LearningCycle.status == "completed")
        .order_by(desc(LearningCycle.completed_at))
        .limit(1)
    )
    recent_cycle = recent_result.scalar_one_or_none()

    if recent_cycle and recent_cycle.completed_at:
        # Handle timezone-aware vs naive datetime comparison
        now = datetime.utcnow()
        completed_at = recent_cycle.completed_at
        # Make comparison work regardless of timezone awareness
        if completed_at.tzinfo is not None:
            completed_at = completed_at.replace(tzinfo=None)
        time_since_last = (now - completed_at).total_seconds() / 60
        if time_since_last < LEARNING_CYCLE_COOLDOWN_MINUTES:
            remaining = int(LEARNING_CYCLE_COOLDOWN_MINUTES - time_since_last)
            raise HTTPException(
                status_code=429,
                detail=f"Please wait {remaining} minutes before running another learning cycle. "
                f"Last cycle completed at {recent_cycle.completed_at.isoformat()}."
            )

    # Create a unique cycle ID for progress tracking
    import uuid
    cycle_id = str(uuid.uuid4())

    # Pre-create the progress emitter so it's available immediately
    emitter = ProgressEmitter(cycle_id)

    async def run_cycle():
        async with async_session_maker() as session:
            teacher = TeacherAIService(session)
            await teacher.run_learning_cycle(
                cycle_type=request.cycle_type,
                batch_id=request.batch_id,
                conversation_id=request.conversation_id,
                progress_emitter=emitter
            )

    background_tasks.add_task(run_cycle)

    logger.info(
        "Learning cycle started",
        cycle_type=request.cycle_type,
        batch_id=request.batch_id,
        cycle_id=cycle_id,
        agent_id=str(current_agent.id)
    )

    return {
        "status": "started",
        "cycle_id": cycle_id,
        "message": "Learning cycle started. Use GET /training/learning-cycle/stream for real-time progress."
    }


@router.get("/learning-cycle/stream", summary="Stream learning cycle progress")
async def stream_learning_cycle_progress(
    cycle_id: Optional[str] = None,
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Stream real-time progress updates for a learning cycle using Server-Sent Events (SSE).

    If cycle_id is not provided, streams from the most recent active cycle.

    Returns a stream of events in the format:
    ```
    data: {"step": "analyzing", "message": "Analyzing with Claude Opus...", "progress": 50}
    ```
    """
    # Get emitter - either by specific ID or find active one
    if cycle_id:
        emitter = ProgressEmitter.get(cycle_id)
    else:
        emitter = get_active_emitter()

    if not emitter:
        raise HTTPException(
            status_code=404,
            detail="No active learning cycle found. Start one with POST /training/learning-cycle/run"
        )

    async def event_stream():
        """Generate SSE events"""
        async for event in emitter.stream():
            yield event.to_sse()

    return StreamingResponse(
        event_stream(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",  # Disable nginx buffering
        }
    )


@router.get("/learning-cycle/progress", summary="Get current progress (non-streaming)")
async def get_learning_cycle_progress(
    cycle_id: Optional[str] = None,
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Get the current progress of a learning cycle (non-streaming alternative to SSE).

    Returns all events so far and whether the cycle is complete.
    """
    if cycle_id:
        emitter = ProgressEmitter.get(cycle_id)
    else:
        emitter = get_active_emitter()

    if not emitter:
        return {
            "active": False,
            "events": [],
            "message": "No active learning cycle"
        }

    return {
        "active": not emitter.is_complete,
        "cycle_id": emitter.cycle_id,
        "events": emitter.get_all_events(),
        "is_complete": emitter.is_complete
    }


@router.get("/learning-cycles", summary="List learning cycles")
async def list_learning_cycles(
    limit: int = 10,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
) -> List[LearningCycleResponse]:
    """List recent learning cycles with their results"""
    result = await db.execute(
        select(LearningCycle)
        .order_by(desc(LearningCycle.created_at))
        .limit(limit)
    )
    cycles = result.scalars().all()

    return [
        LearningCycleResponse(
            id=str(c.id),
            cycle_number=c.cycle_number,
            type=c.cycle_type,
            status=c.status,
            conversations_analyzed=c.conversations_analyzed or 0,
            patterns_extracted=c.new_patterns_discovered or 0,
            prompt_optimized=c.prompt_updated or False,
            new_prompt_version=c.new_prompt_version,
            cost_usd=c.total_cost_usd or 0.0,
            summary=c.cycle_summary,
            improvements_made=c.key_insights.get("improvements", []) if c.key_insights else [],
            metrics_before=c.key_insights.get("metrics_before") if c.key_insights else None,
            metrics_after=c.key_insights.get("metrics_after") if c.key_insights else None,
            started_at=c.started_at.isoformat() if c.started_at else None,
            created_at=c.created_at.isoformat() if c.created_at else None,
            completed_at=c.completed_at.isoformat() if c.completed_at else None
        )
        for c in cycles
    ]


@router.get("/learning-cycles/{cycle_id}", summary="Get learning cycle details")
async def get_learning_cycle(
    cycle_id: str,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Get detailed information about a specific learning cycle"""
    result = await db.execute(
        select(LearningCycle).where(LearningCycle.id == cycle_id)
    )
    cycle = result.scalar_one_or_none()

    if not cycle:
        raise HTTPException(status_code=404, detail="Learning cycle not found")

    return {
        "id": str(cycle.id),
        "cycle_number": cycle.cycle_number,
        "type": cycle.cycle_type,
        "status": cycle.status,
        "conversations_analyzed": cycle.conversations_analyzed,
        "converted_count": cycle.converted_count,
        "lost_count": cycle.lost_count,
        "total_messages": cycle.total_messages,
        "new_patterns_discovered": cycle.new_patterns_discovered,
        "patterns_reinforced": cycle.patterns_reinforced,
        "patterns_deprecated": cycle.patterns_deprecated,
        "drift_detected": cycle.drift_detected,
        "drift_severity": cycle.drift_severity,
        "drift_details": cycle.drift_details,
        "prompt_updated": cycle.prompt_updated,
        "old_prompt_version": cycle.old_prompt_version,
        "new_prompt_version": cycle.new_prompt_version,
        "update_reasoning": cycle.update_reasoning,
        "total_tokens_used": cycle.total_tokens_used,
        "total_cost_usd": cycle.total_cost_usd,
        "summary": cycle.cycle_summary,
        "key_insights": cycle.key_insights,
        "started_at": cycle.started_at.isoformat() if cycle.started_at else None,
        "completed_at": cycle.completed_at.isoformat() if cycle.completed_at else None
    }


# ============================================================================
# Pattern Endpoints
# ============================================================================

@router.get("/patterns", summary="List extracted patterns")
async def list_patterns(
    pattern_type: Optional[str] = None,
    min_success_rate: float = 0.0,
    active_only: bool = True,
    limit: int = 50,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
) -> List[PatternResponse]:
    """
    List extracted patterns from conversation analysis.

    Patterns are extracted by the Teacher AI and used to improve
    the Student AI's responses.
    """
    query = select(ExtractedPattern)

    if active_only:
        query = query.where(ExtractedPattern.is_active == True)

    if pattern_type:
        query = query.where(ExtractedPattern.pattern_type == pattern_type)

    if min_success_rate > 0:
        query = query.where(ExtractedPattern.success_rate >= min_success_rate)

    query = query.order_by(desc(ExtractedPattern.success_rate)).limit(limit)

    result = await db.execute(query)
    patterns = result.scalars().all()

    return [
        PatternResponse(
            id=str(p.id),
            type=p.pattern_type,
            name=p.pattern_name,
            description=p.description,
            triggers=p.trigger_phrases or [],
            response=p.response_template,
            success_rate=p.success_rate,
            times_observed=p.times_observed or 0,
            last_observed=p.last_observed_at.isoformat() if p.last_observed_at else None
        )
        for p in patterns
    ]


@router.get("/patterns/summary", summary="Get pattern type summary")
async def get_pattern_summary(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Get summary of pattern types and counts"""
    result = await db.execute(
        select(
            ExtractedPattern.pattern_type,
            func.count(ExtractedPattern.id).label("count"),
            func.avg(ExtractedPattern.success_rate).label("avg_success_rate")
        )
        .where(ExtractedPattern.is_active == True)
        .group_by(ExtractedPattern.pattern_type)
    )

    summary = []
    for row in result:
        summary.append({
            "type": row[0],
            "count": row[1],
            "avg_success_rate": round(row[2] or 0, 2)
        })

    return {"pattern_types": summary}


@router.get("/patterns/{pattern_id}", summary="Get pattern details")
async def get_pattern(
    pattern_id: str,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Get detailed information about a specific pattern"""
    result = await db.execute(
        select(ExtractedPattern).where(ExtractedPattern.id == pattern_id)
    )
    pattern = result.scalar_one_or_none()

    if not pattern:
        raise HTTPException(status_code=404, detail="Pattern not found")

    return {
        "id": str(pattern.id),
        "type": pattern.pattern_type,
        "name": pattern.pattern_name,
        "description": pattern.description,
        "trigger_phrases": pattern.trigger_phrases,
        "trigger_intents": pattern.trigger_intents,
        "response_template": pattern.response_template,
        "response_variations": pattern.response_variations,
        "example_exchange": pattern.example_exchange,
        "times_observed": pattern.times_observed,
        "success_count": pattern.success_count,
        "success_rate": pattern.success_rate,
        "avg_effectiveness_score": pattern.avg_effectiveness_score,
        "is_active": pattern.is_active,
        "first_observed_at": pattern.first_observed_at.isoformat() if pattern.first_observed_at else None,
        "last_observed_at": pattern.last_observed_at.isoformat() if pattern.last_observed_at else None
    }


class PatternUpdateRequest(BaseModel):
    """Request to update a pattern"""
    is_active: Optional[bool] = None


@router.patch("/patterns/{pattern_id}", summary="Update pattern")
async def update_pattern(
    pattern_id: str,
    request: PatternUpdateRequest,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    """Update a pattern (e.g., toggle active status)"""
    result = await db.execute(
        select(ExtractedPattern).where(ExtractedPattern.id == pattern_id)
    )
    pattern = result.scalar_one_or_none()

    if not pattern:
        raise HTTPException(status_code=404, detail="Pattern not found")

    if request.is_active is not None:
        pattern.is_active = request.is_active

    await db.commit()
    await db.refresh(pattern)

    return {
        "id": str(pattern.id),
        "pattern_type": pattern.pattern_type,
        "pattern_name": pattern.pattern_name,
        "description": pattern.description,
        "examples": pattern.response_variations or [],
        "frequency": pattern.times_observed or 0,
        "success_correlation": pattern.success_rate or 0,
        "source_conversation_ids": pattern.source_conversation_ids or [],
        "is_active": pattern.is_active,
        "created_at": pattern.created_at.isoformat(),
        "updated_at": pattern.updated_at.isoformat() if pattern.updated_at else None
    }


# ============================================================================
# Prompt Version Endpoints
# ============================================================================

@router.get("/prompts", summary="List prompt versions")
async def list_prompt_versions(
    limit: int = 10,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
) -> List[PromptVersionResponse]:
    """List all prompt versions with their performance metrics"""
    result = await db.execute(
        select(PromptVersion)
        .order_by(desc(PromptVersion.created_at))
        .limit(limit)
    )
    versions = result.scalars().all()

    return [
        PromptVersionResponse(
            id=str(v.id),
            version=v.version,
            type=v.version_type,
            is_active=v.is_active or False,
            changes_summary=v.change_summary,
            system_prompt=v.system_prompt,
            stage_prompts={},
            usage_count=v.conversations_handled or 0,
            performance_score=v.conversion_rate,
            generated_by=v.generated_by,
            created_at=v.created_at.isoformat() if v.created_at else "",
            activated_at=v.activated_at.isoformat() if v.activated_at else None
        )
        for v in versions
    ]


@router.get("/prompts/current", summary="Get current active prompt")
async def get_current_prompt(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Get the currently active prompt used by the Student AI"""
    result = await db.execute(
        select(PromptVersion)
        .where(PromptVersion.is_active == True)
        .limit(1)
    )
    prompt = result.scalar_one_or_none()

    if not prompt:
        return {"message": "No active prompt version. Using default system prompt."}

    return {
        "id": str(prompt.id),
        "version": prompt.version,
        "type": prompt.version_type,
        "system_prompt": prompt.system_prompt,
        "knowledge_context": prompt.knowledge_context,
        "response_guidelines": prompt.response_guidelines,
        "changes_summary": prompt.change_summary,  # Frontend expects 'changes_summary'
        "generation_reasoning": prompt.generation_reasoning,
        "generated_by": prompt.generated_by,
        "is_active": prompt.is_active,
        "usage_count": prompt.conversations_handled or 0,
        "performance_score": prompt.conversion_rate,
        "stage_prompts": {},
        "activated_at": prompt.activated_at.isoformat() if prompt.activated_at else None,
        "created_at": prompt.created_at.isoformat() if prompt.created_at else None
    }


@router.get("/prompts/{version}", summary="Get specific prompt version")
async def get_prompt_version(
    version: str,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Get a specific prompt version by version number"""
    result = await db.execute(
        select(PromptVersion).where(PromptVersion.version == version)
    )
    prompt = result.scalar_one_or_none()

    if not prompt:
        raise HTTPException(status_code=404, detail="Prompt version not found")

    return {
        "id": str(prompt.id),
        "version": prompt.version,
        "type": prompt.version_type,
        "system_prompt": prompt.system_prompt,
        "knowledge_context": prompt.knowledge_context,
        "response_guidelines": prompt.response_guidelines,
        "change_summary": prompt.change_summary,
        "generation_reasoning": prompt.generation_reasoning,
        "generated_by": prompt.generated_by,
        "is_active": prompt.is_active,
        "patterns_added": prompt.patterns_added,
        "patterns_removed": prompt.patterns_removed,
        "conversations_handled": prompt.conversations_handled,
        "conversion_rate": prompt.conversion_rate,
        "activated_at": prompt.activated_at.isoformat() if prompt.activated_at else None,
        "deactivated_at": prompt.deactivated_at.isoformat() if prompt.deactivated_at else None,
        "created_at": prompt.created_at.isoformat() if prompt.created_at else None
    }


@router.post("/prompts/optimize", summary="Trigger prompt optimization")
async def trigger_prompt_optimization(
    force: bool = False,
    background_tasks: BackgroundTasks = None,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    """
    Manually trigger prompt optimization by the Teacher AI.

    Set force=true to generate a new prompt even if the Teacher AI
    determines no changes are needed.
    """
    async def optimize():
        async with async_session_maker() as session:
            teacher = TeacherAIService(session)
            await teacher.optimize_student_prompt(force_update=force)

    background_tasks.add_task(optimize)

    logger.info(
        "Prompt optimization triggered",
        force=force,
        agent_id=str(current_agent.id)
    )

    return {
        "status": "started",
        "message": "Prompt optimization started. Check GET /training/prompts for new versions."
    }


@router.post("/prompts/{version}/activate", summary="Activate a prompt version")
async def activate_prompt_version(
    version: str,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    """
    Activate a specific prompt version (rollback capability).

    Deactivates the current active prompt and activates the specified version.
    Use this to revert to a previous prompt version if the new one performs poorly.
    """
    # Find the requested version
    result = await db.execute(
        select(PromptVersion)
        .where(PromptVersion.version == version)
    )
    target_prompt = result.scalar_one_or_none()

    if not target_prompt:
        raise HTTPException(status_code=404, detail=f"Prompt version {version} not found")

    # Get current active prompt
    active_result = await db.execute(
        select(PromptVersion)
        .where(PromptVersion.is_active == True)
        .limit(1)
    )
    current_active = active_result.scalar_one_or_none()

    # If target is already active, nothing to do
    if target_prompt.is_active:
        return {
            "message": f"Prompt version {version} is already active",
            "version": version,
            "activated_at": target_prompt.activated_at.isoformat() if target_prompt.activated_at else None
        }

    # Deactivate current active prompt
    if current_active:
        current_active.is_active = False
        current_active.deactivated_at = datetime.utcnow()
        logger.info(f"Deactivated prompt version {current_active.version}")

    # Activate the target prompt
    target_prompt.is_active = True
    target_prompt.activated_at = datetime.utcnow()

    await db.commit()
    await db.refresh(target_prompt)

    logger.info(
        "Prompt version activated (rollback)",
        new_version=version,
        previous_version=current_active.version if current_active else None,
        agent_id=str(current_agent.id)
    )

    return {
        "message": f"Activated prompt version {version}",
        "version": version,
        "previous_version": current_active.version if current_active else None,
        "change_summary": target_prompt.change_summary,
        "activated_at": target_prompt.activated_at.isoformat()
    }


class UpdatePromptRequest(BaseModel):
    """Request to update a prompt's system_prompt text."""
    system_prompt: str = Field(..., min_length=100, description="The new system prompt text")
    changes_summary: Optional[str] = Field(None, description="Summary of changes made")


@router.put("/prompts/{prompt_id}", summary="Update prompt content")
async def update_prompt(
    prompt_id: str,
    request: UpdatePromptRequest,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    """
    Update the system prompt content manually.

    This allows admins to manually edit the prompt text without running
    a full optimization cycle. Creates a new version with the changes.

    Note: Only admins can update prompts.
    """
    import uuid as uuid_module

    # Find the prompt
    try:
        prompt_uuid = uuid_module.UUID(prompt_id)
    except ValueError:
        raise HTTPException(status_code=400, detail="Invalid prompt ID format")

    result = await db.execute(
        select(PromptVersion)
        .where(PromptVersion.id == prompt_uuid)
    )
    prompt = result.scalar_one_or_none()

    if not prompt:
        raise HTTPException(status_code=404, detail=f"Prompt {prompt_id} not found")

    # Update the prompt
    prompt.system_prompt = request.system_prompt
    if request.changes_summary:
        prompt.change_summary = request.changes_summary
    prompt.updated_at = datetime.utcnow()

    await db.commit()
    await db.refresh(prompt)

    logger.info(
        "Prompt updated manually",
        prompt_id=prompt_id,
        version=prompt.version,
        agent_id=str(current_agent.id)
    )

    # Return full prompt data in expected format
    return {
        "id": str(prompt.id),
        "version": prompt.version,
        "system_prompt": prompt.system_prompt,
        "stage_prompts": {},
        "changes_summary": prompt.change_summary,
        "performance_score": prompt.conversion_rate,
        "is_active": prompt.is_active,
        "usage_count": prompt.conversations_handled or 0,
        "created_at": prompt.created_at.isoformat() if prompt.created_at else None,
        "activated_at": prompt.activated_at.isoformat() if prompt.activated_at else None,
    }


@router.post("/prompts/create", summary="Create new prompt version manually")
async def create_prompt_manually(
    request: UpdatePromptRequest,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    """
    Create a new prompt version manually.

    This allows admins to create a new prompt version with custom text.
    The new version will NOT be automatically activated - use the activate
    endpoint to make it active.
    """
    # Get current active prompt to determine version
    result = await db.execute(
        select(PromptVersion)
        .order_by(desc(PromptVersion.created_at))
        .limit(1)
    )
    latest = result.scalar_one_or_none()

    # Increment version
    if latest:
        parts = latest.version.split('.')
        major, minor, patch = int(parts[0]), int(parts[1]), int(parts[2])
        new_version = f"{major}.{minor}.{patch + 1}"
    else:
        new_version = "1.0.0"

    # Create new prompt
    new_prompt = PromptVersion(
        version=new_version,
        version_type="manual",
        system_prompt=request.system_prompt,
        change_summary=request.changes_summary or "Manual edit by admin",
        generated_by="admin_manual",
        is_active=False,  # Not active by default
    )

    db.add(new_prompt)
    await db.commit()
    await db.refresh(new_prompt)

    logger.info(
        "New prompt version created manually",
        version=new_version,
        agent_id=str(current_agent.id)
    )

    return {
        "message": f"Created new prompt v{new_version}",
        "prompt_id": str(new_prompt.id),
        "version": new_version,
        "is_active": new_prompt.is_active,
        "hint": "Use POST /prompts/{version}/activate to make this prompt active"
    }


@router.post("/prompts/{version}/compare", summary="Compare prompt versions")
async def compare_prompt_versions(
    version: str,
    compare_to: str = "current",
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Compare two prompt versions to see what changed.

    Args:
        version: The version to view
        compare_to: Either "current" for active version, or another version number
    """
    # Get the specified version
    result = await db.execute(
        select(PromptVersion)
        .where(PromptVersion.version == version)
    )
    prompt = result.scalar_one_or_none()

    if not prompt:
        raise HTTPException(status_code=404, detail=f"Prompt version {version} not found")

    # Get comparison version
    if compare_to == "current":
        compare_result = await db.execute(
            select(PromptVersion)
            .where(PromptVersion.is_active == True)
            .limit(1)
        )
        compare_prompt = compare_result.scalar_one_or_none()
    else:
        compare_result = await db.execute(
            select(PromptVersion)
            .where(PromptVersion.version == compare_to)
        )
        compare_prompt = compare_result.scalar_one_or_none()

    if not compare_prompt:
        compare_info = None
    else:
        compare_info = {
            "version": compare_prompt.version,
            "type": compare_prompt.version_type,
            "change_summary": compare_prompt.change_summary,
            "conversations_handled": compare_prompt.conversations_handled,
            "conversion_rate": compare_prompt.conversion_rate,
            "prompt_length": len(compare_prompt.system_prompt) if compare_prompt.system_prompt else 0
        }

    return {
        "version": version,
        "details": {
            "version": prompt.version,
            "type": prompt.version_type,
            "is_active": prompt.is_active,
            "change_summary": prompt.change_summary,
            "generation_reasoning": prompt.generation_reasoning,
            "conversations_handled": prompt.conversations_handled,
            "conversion_rate": prompt.conversion_rate,
            "prompt_length": len(prompt.system_prompt) if prompt.system_prompt else 0,
            "created_at": prompt.created_at.isoformat() if prompt.created_at else None,
            "activated_at": prompt.activated_at.isoformat() if prompt.activated_at else None
        },
        "compare_to": compare_info
    }


# ============================================================================
# Cost Tracking Endpoints
# ============================================================================

@router.get("/costs", summary="Get training cost summary")
async def get_training_costs(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
) -> CostSummaryResponse:
    """Get summary of training costs across all learning cycles"""
    result = await db.execute(
        select(
            func.sum(LearningCycle.total_cost_usd),
            func.sum(LearningCycle.total_tokens_used),
            func.count(LearningCycle.id)
        )
    )
    row = result.one()
    total_cost = row[0] or 0.0
    total_tokens = row[1] or 0
    cycle_count = row[2] or 0

    return CostSummaryResponse(
        total_cost_usd=float(total_cost),
        total_tokens=int(total_tokens),
        total_cycles=cycle_count,
        avg_cost_per_cycle=float(total_cost) / max(1, cycle_count)
    )


@router.get("/costs/breakdown", summary="Get detailed cost breakdown")
async def get_cost_breakdown(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Get detailed cost breakdown by learning cycle"""
    result = await db.execute(
        select(LearningCycle)
        .where(LearningCycle.total_cost_usd > 0)
        .order_by(desc(LearningCycle.created_at))
        .limit(20)
    )
    cycles = result.scalars().all()

    breakdown = []
    for cycle in cycles:
        breakdown.append({
            "cycle_number": cycle.cycle_number,
            "type": cycle.cycle_type,
            "cost_usd": cycle.total_cost_usd,
            "tokens_used": cycle.total_tokens_used,
            "conversations_analyzed": cycle.conversations_analyzed,
            "patterns_discovered": cycle.new_patterns_discovered,
            "prompt_updated": cycle.prompt_updated,
            "date": cycle.created_at.isoformat() if cycle.created_at else None
        })

    # Calculate totals
    total_cost = sum(c["cost_usd"] or 0 for c in breakdown)
    total_tokens = sum(c["tokens_used"] or 0 for c in breakdown)

    return {
        "cycles": breakdown,
        "total_cost_usd": total_cost,
        "total_tokens": total_tokens,
        "avg_cost_per_cycle": total_cost / max(1, len(breakdown)),
        "avg_cost_per_conversation": total_cost / max(1, sum(c["conversations_analyzed"] or 0 for c in breakdown))
    }


# ============================================================================
# Analysis Results Endpoints
# ============================================================================

@router.get("/analyses", summary="List conversation analyses")
async def list_analyses(
    limit: int = 20,
    outcome: Optional[str] = None,
    min_handling_quality: Optional[float] = None,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """List conversation analyses with filtering options"""
    query = (
        select(ConversationAnalysis, TrainingConversation)
        .join(TrainingConversation)
    )

    if outcome:
        query = query.where(TrainingConversation.outcome == outcome)

    if min_handling_quality is not None:
        query = query.where(ConversationAnalysis.handling_quality >= min_handling_quality)

    query = query.order_by(desc(ConversationAnalysis.created_at)).limit(limit)

    result = await db.execute(query)
    rows = result.all()

    analyses = []
    for analysis, conv in rows:
        analyses.append({
            "id": str(analysis.id),
            "conversation_id": str(analysis.conversation_id),
            "customer_phone": conv.customer_phone,
            "outcome": conv.outcome.value,
            "order_value": conv.order_value,
            "customer_intent": analysis.customer_intent,
            "handling_quality": analysis.handling_quality,
            "trust_score": analysis.trust_score,
            "objection_success_rate": analysis.objection_success_rate,
            "winning_patterns_count": len(analysis.winning_patterns or []),
            "losing_patterns_count": len(analysis.losing_patterns or []),
            "created_at": analysis.created_at.isoformat() if analysis.created_at else None
        })

    return {"analyses": analyses}


@router.get("/analyses/{analysis_id}", summary="Get analysis details")
async def get_analysis(
    analysis_id: str,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Get detailed analysis for a specific conversation"""
    result = await db.execute(
        select(ConversationAnalysis, TrainingConversation)
        .join(TrainingConversation)
        .where(ConversationAnalysis.id == analysis_id)
    )
    row = result.one_or_none()

    if not row:
        raise HTTPException(status_code=404, detail="Analysis not found")

    analysis, conv = row

    return {
        "id": str(analysis.id),
        "conversation": {
            "id": str(conv.id),
            "customer_phone": conv.customer_phone,
            "outcome": conv.outcome.value,
            "order_value": conv.order_value,
            "message_count": conv.message_count,
            "duration_days": conv.duration_days,
            "summary": conv.summary
        },
        "customer_profile": {
            "intent": analysis.customer_intent,
            "budget": analysis.customer_budget,
            "budget_flexibility": analysis.budget_flexibility,
            "urgency": analysis.urgency_level,
            "language": analysis.language_preference,
            "style": analysis.communication_style
        },
        "journey": {
            "stages": analysis.journey_stages,
            "touchpoints": analysis.touchpoints_count,
            "days_to_convert": analysis.days_to_convert
        },
        "objections": analysis.objections,
        "objection_success_rate": analysis.objection_success_rate,
        "patterns": {
            "winning": analysis.winning_patterns,
            "losing": analysis.losing_patterns
        },
        "psychology": {
            "customer_psychology": analysis.customer_psychology,
            "trust_progression": analysis.trust_progression,
            "decision_factors": analysis.decision_factors
        },
        "training_recommendations": analysis.training_recommendations,
        "knowledge_base_additions": analysis.knowledge_base_additions,
        "scores": {
            "price_sensitivity": analysis.price_sensitivity,
            "urgency": analysis.urgency_score,
            "trust": analysis.trust_score,
            "engagement": analysis.engagement_score,
            "handling_quality": analysis.handling_quality
        },
        "outcome_analysis": {
            "conversion_reason": analysis.conversion_reason,
            "key_turning_point": analysis.key_turning_point,
            "missed_opportunities": analysis.missed_opportunities,
            "conversion_blockers": analysis.conversion_blockers,
            "conversion_drivers": analysis.conversion_drivers
        },
        "tokens_used": analysis.analysis_tokens_used,
        "created_at": analysis.created_at.isoformat() if analysis.created_at else None
    }


# ============================================================================
# Training Export Endpoints (Manual Training Mode)
# ============================================================================

class ExportConversationsRequest(BaseModel):
    """Request params for exporting conversations."""
    converted_only: bool = True
    min_messages: int = 5
    limit: int = 100


@router.get("/export/conversations", summary="Export conversations for training")
async def export_conversations(
    converted_only: bool = True,
    min_messages: int = 5,
    limit: int = 100,
    format: str = "json",
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Export conversations for manual training with Claude Projects.

    Args:
        converted_only: Only include successful conversions
        min_messages: Minimum message count
        limit: Maximum conversations to export
        format: 'json' or 'zip'
    """
    service = TrainingExportService(db)
    conversations = await service.export_conversations_for_training(
        converted_only=converted_only,
        min_messages=min_messages,
        limit=limit
    )

    if format == "zip":
        zip_file = await service.export_as_claude_project_files(conversations)
        timestamp = datetime.now().strftime("%Y%m%d")
        return StreamingResponse(
            zip_file,
            media_type="application/zip",
            headers={
                "Content-Disposition": f"attachment; filename=conversations_{timestamp}.zip"
            }
        )

    return {
        "conversations": conversations,
        "count": len(conversations),
        "converted_only": converted_only
    }


@router.get("/export/system-prompt", summary="Export current system prompt")
async def export_system_prompt(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Export the current active system prompt with metadata."""
    service = TrainingExportService(db)
    prompt = await service.export_current_system_prompt()
    return prompt


@router.get("/export/patterns-summary", summary="Export patterns summary")
async def export_patterns_summary(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Export patterns summary as markdown."""
    service = TrainingExportService(db)
    summary = await service.export_patterns_summary()
    return {"content": summary}


@router.get("/export/analysis-prompts/list", summary="List all available analysis prompts")
async def list_analysis_prompts(
    include_legacy: bool = False,
    current_agent: Agent = Depends(get_current_agent),
):
    """
    List all available analysis prompts with metadata.

    New prompts (A-J):
    - quick_analysis: Fast weekly insights (5 min)
    - deep_analysis: Thorough pattern analysis (15 min)
    - objection_audit: Price/trust/time objection focus (10 min)
    - tone_calibration: Fix tone mismatches (10 min)
    - closing_analysis: Improve close rate (10 min)
    - full_rewrite: Complete prompt regeneration (15 min)
    - incremental_update: Quick targeted fix (5 min)
    - ab_test: Generate two approaches to test (10 min)
    - validation: Pre-deploy prompt validation (5 min)
    - performance_review: Weekly performance review (10 min)
    """
    from app.services.training_export_service import AnalysisPromptGenerator
    prompts = AnalysisPromptGenerator.list_prompts(include_legacy=include_legacy)
    return {
        "prompts": prompts,
        "count": len(prompts),
        "recommended_workflow": [
            "A_quick_analysis",
            "→ Based on issues: B/C/D/E",
            "→ Generate: F or G",
            "→ Validate: I",
            "→ Review: J"
        ]
    }


@router.get("/export/analysis-prompt/{prompt_type}", summary="Get specific analysis prompt")
async def get_analysis_prompt_by_type(
    prompt_type: str,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Get a specific analysis prompt by type with current prompt injected.

    Available prompt types:
    - quick_analysis (A): Fast weekly insights
    - deep_analysis (B): Thorough pattern analysis
    - objection_audit (C): Price/trust/time objection focus
    - tone_calibration (D): Fix tone mismatches
    - closing_analysis (E): Improve close rate
    - full_rewrite (F): Complete prompt regeneration
    - incremental_update (G): Quick targeted fix
    - ab_test (H): Generate two approaches to test
    - validation (I): Pre-deploy prompt validation
    - performance_review (J): Weekly performance review

    Legacy types (for backwards compatibility):
    - full_analysis, price_focus, trust_focus, closing_focus, language_patterns
    """
    service = TrainingExportService(db)
    try:
        prompt_data = await service.generate_analysis_prompt(prompt_type=prompt_type)
        return prompt_data
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/export/analysis-prompt", summary="Get analysis prompt template (legacy)")
async def get_analysis_prompt(
    focus: str = "full_analysis",
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Get ready-to-paste analysis prompt for Claude Projects.

    DEPRECATED: Use /export/analysis-prompt/{prompt_type} instead.

    Legacy focus options:
    - full_analysis: Complete analysis (use deep_analysis instead)
    - price_focus: Price objection deep-dive (use objection_audit instead)
    - trust_focus: Trust building patterns (use objection_audit instead)
    - closing_focus: Closing techniques (use closing_analysis instead)
    - language_patterns: Language optimization (use tone_calibration instead)
    """
    service = TrainingExportService(db)
    prompt_data = await service.generate_analysis_prompt(prompt_type=focus)
    return {
        "prompt": prompt_data.get("prompt", ""),
        "focus": focus,
        "instructions": "Copy this prompt and paste into your Claude Project chat",
        "deprecated": True,
        "use_instead": f"/export/analysis-prompt/{focus}"
    }


@router.get("/export/recommended-prompt", summary="Get recommended prompt for issue type")
async def get_recommended_prompt(
    issue_type: str,
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Get recommended prompt type based on the issue you're facing.

    Issue types:
    - price: High price objection failures
    - trust: Trust/scam concerns
    - tone: Tone mismatches
    - closing: Good conversations but no sales
    - loop: AI getting stuck in loops
    - confusion: Customer confusion
    - general: General weekly check
    - major: Major prompt overhaul needed
    - quick: Single quick fix
    - test: A/B testing needed
    - validate: Pre-deployment validation
    - review: Weekly performance review
    """
    from app.services.training_export_service import AnalysisPromptGenerator
    recommended = AnalysisPromptGenerator.get_recommended_prompt(issue_type)
    prompt_info = AnalysisPromptGenerator.get_prompt(recommended)

    return {
        "issue_type": issue_type,
        "recommended_prompt": recommended,
        "prompt_info": {
            "name": prompt_info.get("name"),
            "time": prompt_info.get("time"),
            "description": prompt_info.get("description"),
            "when_to_use": prompt_info.get("when_to_use")
        }
    }


@router.get("/export/training-package", summary="Download complete training package")
async def download_training_package(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Download complete training package as ZIP.

    Package includes:
    - /conversations/*.txt - Individual conversation files
    - current_prompt.txt - Active system prompt
    - patterns_summary.txt - Extracted patterns
    - /analysis_prompts/ - Ready-to-use prompts
    - project_instructions.txt - Claude Project setup guide
    - README.txt - Quick start guide
    """
    service = TrainingExportService(db)
    zip_file = await service.create_training_package()

    timestamp = datetime.now().strftime("%Y%m%d")
    filename = f"CarbonCraft_Training_Package_{timestamp}.zip"

    return StreamingResponse(
        zip_file,
        media_type="application/zip",
        headers={"Content-Disposition": f"attachment; filename={filename}"}
    )


# ============================================================================
# Training Import Endpoints (Manual Training Mode)
# ============================================================================

class ValidatePromptRequest(BaseModel):
    """Request to validate a system prompt."""
    prompt_text: str = Field(..., min_length=100)


class ImportPromptRequest(BaseModel):
    """Request to import a new system prompt."""
    prompt_text: str = Field(..., min_length=100)
    version: str = Field(..., pattern=r"^\d+\.\d+\.\d+$")
    notes: str = ""


@router.post("/import/validate-prompt", summary="Validate system prompt before import")
async def validate_prompt(
    request: ValidatePromptRequest,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Validate a system prompt before importing.

    Checks:
    - Token count (<3000 recommended)
    - Required sections present
    - No encoding issues
    - Valid structure
    """
    service = TrainingImportService(db)
    result = service.validate_prompt_format(request.prompt_text)
    return result.model_dump()


@router.post("/import/system-prompt", summary="Import and save new system prompt")
async def import_system_prompt(
    request: ImportPromptRequest,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(require_admin),
):
    """
    Import and save a new system prompt from Claude analysis.

    The new prompt will be automatically activated.
    Previous active prompt will be deactivated.

    Note: Only admins can import prompts.
    """
    service = TrainingImportService(db)
    try:
        result = await service.import_new_system_prompt(
            prompt_text=request.prompt_text,
            version=request.version,
            source="manual_claude_max",
            notes=request.notes
        )
        return result
    except ValueError as e:
        raise HTTPException(status_code=400, detail=str(e))


@router.get("/import/suggest-version", summary="Get suggested next version number")
async def suggest_next_version(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """Get suggested next version number based on current version."""
    service = TrainingImportService(db)
    result = await service.suggest_next_version()
    return result


class ParseClaudeOutputRequest(BaseModel):
    """Request to parse Claude's analysis output."""
    claude_output: str = Field(..., min_length=100)


@router.post("/import/parse-output", summary="Parse Claude's analysis output")
async def parse_claude_output(
    request: ParseClaudeOutputRequest,
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Parse Claude's analysis output to extract components.

    Extracts:
    - System prompt (if found)
    - Patterns
    - Insights
    - Recommendations
    """
    service = TrainingImportService(db)
    parsed = service.parse_claude_output(request.claude_output)
    return parsed.model_dump()


# ============================================================================
# Training Mode Status Endpoint
# ============================================================================

@router.get("/mode/status", summary="Get training mode status")
async def get_training_mode_status(
    db: AsyncSession = Depends(get_db),
    current_agent: Agent = Depends(get_current_agent),
):
    """
    Get current training mode status and statistics.

    Shows:
    - Active mode (manual/auto)
    - Available data for training
    - Last training session info
    """
    export_service = TrainingExportService(db)
    import_service = TrainingImportService(db)

    # Count conversations
    conv_result = await db.execute(
        select(func.count(TrainingConversation.id))
    )
    total_conversations = conv_result.scalar() or 0

    # Count converted
    converted_result = await db.execute(
        select(func.count(TrainingConversation.id))
        .where(TrainingConversation.outcome == ConversationOutcome.CONVERTED)
    )
    converted_conversations = converted_result.scalar() or 0

    # Count all conversations with any outcome (available for training)
    # All conversations are useful for training - both successful and unsuccessful
    available_result = await db.execute(
        select(func.count(TrainingConversation.id))
        .where(TrainingConversation.message_count >= 5)  # Minimum useful conversation length
    )
    available_for_training = available_result.scalar() or 0

    # Get current prompt
    current_prompt = await export_service.export_current_system_prompt()

    # Get version history
    version_history = await import_service.get_version_history(limit=5)

    # Get last learning cycle
    cycle_result = await db.execute(
        select(LearningCycle)
        .order_by(desc(LearningCycle.created_at))
        .limit(1)
    )
    last_cycle = cycle_result.scalar_one_or_none()

    return {
        "active_mode": "manual",  # Currently only manual mode supported
        "auto_mode_available": False,  # Future feature
        "conversations": {
            "total": total_conversations,
            "converted": converted_conversations,
            "available_for_training": available_for_training
        },
        "current_prompt": {
            "version": current_prompt.get("version"),
            "token_count": current_prompt.get("token_count"),
            "conversations_handled": current_prompt.get("conversations_handled", 0)
        },
        "recent_versions": [
            {
                "version": v["version"],
                "is_active": v["is_active"],
                "created_at": v["created_at"]
            }
            for v in version_history
        ],
        "last_training": {
            "cycle_number": last_cycle.cycle_number if last_cycle else None,
            "type": last_cycle.cycle_type if last_cycle else None,
            "status": last_cycle.status if last_cycle else None,
            "completed_at": last_cycle.completed_at.isoformat() if last_cycle and last_cycle.completed_at else None
        } if last_cycle else None
    }


# ============================================================================
# Metrics Tracking Endpoints
# ============================================================================


class CollectMetricsRequest(BaseModel):
    """Request to collect metrics for a specific date"""
    target_date: Optional[datetime] = Field(None, description="Date to collect metrics for")
    force_recalculate: bool = Field(False, description="Force recalculation if metrics exist")


class StartSessionRequest(BaseModel):
    """Request to start a training session"""
    prompt_type: str = Field(..., description="Analysis prompt type to use")
    trainer: str = Field(default="admin", description="Trainer name")


class CompleteSessionRequest(BaseModel):
    """Request to complete a training session"""
    issues_found: List[dict] = Field(default_factory=list)
    changes_made: List[dict] = Field(default_factory=list)
    notes: Optional[str] = None
    new_prompt_version_id: Optional[str] = None
    duration_minutes: Optional[int] = None


@router.get("/metrics/dashboard")
async def get_metrics_dashboard(
    db: AsyncSession = Depends(get_db),
):
    """Get training dashboard summary with metrics and recommendations."""
    metrics_service = TrainingMetricsService(db)
    return await metrics_service.get_dashboard_summary()


@router.post("/metrics/collect")
async def collect_daily_metrics(
    request: CollectMetricsRequest,
    db: AsyncSession = Depends(get_db),
):
    """Collect metrics for a specific day."""
    metrics_service = TrainingMetricsService(db)
    metrics = await metrics_service.collect_daily_metrics(
        target_date=request.target_date,
        force_recalculate=request.force_recalculate
    )
    return {
        "id": str(metrics.id),
        "date": metrics.date.isoformat(),
        "total_conversations": metrics.total_conversations,
        "converted": metrics.converted,
        "lost": metrics.lost,
        "conversion_rate": metrics.conversion_rate,
        "total_order_value": metrics.total_order_value,
    }


@router.get("/metrics/trend")
async def get_metrics_trend(
    days: int = 30,
    db: AsyncSession = Depends(get_db),
):
    """Get trend data for the last N days."""
    metrics_service = TrainingMetricsService(db)
    return await metrics_service.get_trend_data(days)


@router.get("/metrics/weekly/{year}/{week}")
async def get_weekly_metrics(
    year: int,
    week: int,
    db: AsyncSession = Depends(get_db),
):
    """Get aggregated metrics for a specific week."""
    metrics_service = TrainingMetricsService(db)
    return await metrics_service.get_weekly_summary(year, week)


@router.post("/metrics/backfill")
async def backfill_metrics(
    days: int = 30,
    background_tasks: BackgroundTasks = None,
    db: AsyncSession = Depends(get_db),
):
    """Backfill metrics for the last N days."""
    metrics_service = TrainingMetricsService(db)

    results = []
    for i in range(days):
        target_date = datetime.now() - timedelta(days=i + 1)
        try:
            metrics = await metrics_service.collect_daily_metrics(
                target_date=target_date,
                force_recalculate=False  # Don't overwrite existing
            )
            results.append({
                "date": target_date.strftime("%Y-%m-%d"),
                "status": "collected",
                "conversations": metrics.total_conversations
            })
        except Exception as e:
            results.append({
                "date": target_date.strftime("%Y-%m-%d"),
                "status": "error",
                "error": str(e)
            })

    return {
        "days_processed": len(results),
        "results": results
    }


# Training Session Endpoints

@router.post("/sessions/start")
async def start_training_session(
    request: StartSessionRequest,
    db: AsyncSession = Depends(get_db),
):
    """Start a new training session."""
    metrics_service = TrainingMetricsService(db)
    session = await metrics_service.start_training_session(
        prompt_type=request.prompt_type,
        trainer=request.trainer
    )
    return {
        "id": str(session.id),
        "session_date": session.session_date.isoformat(),
        "prompt_used": session.prompt_used,
        "metrics_before": session.metrics_before,
        "status": session.status
    }


@router.post("/sessions/{session_id}/complete")
async def complete_training_session(
    session_id: str,
    request: CompleteSessionRequest,
    db: AsyncSession = Depends(get_db),
):
    """Complete a training session with results."""
    metrics_service = TrainingMetricsService(db)

    new_version_id = None
    if request.new_prompt_version_id:
        new_version_id = parse_uuid(request.new_prompt_version_id, "new_prompt_version_id")

    session = await metrics_service.complete_training_session(
        session_id=parse_uuid(session_id, "session_id"),
        issues_found=request.issues_found,
        changes_made=request.changes_made,
        notes=request.notes,
        new_prompt_version_id=new_version_id,
        duration_minutes=request.duration_minutes
    )
    return {
        "id": str(session.id),
        "status": session.status,
        "issues_found": len(session.issues_found or []),
        "changes_made": len(session.changes_made or [])
    }


@router.get("/sessions")
async def list_training_sessions(
    limit: int = 10,
    db: AsyncSession = Depends(get_db),
):
    """List recent training sessions."""
    metrics_service = TrainingMetricsService(db)
    sessions = await metrics_service.get_recent_sessions(limit)
    return {
        "sessions": [
            {
                "id": str(s.id),
                "session_date": s.session_date.isoformat(),
                "prompt_used": s.prompt_used,
                "trainer": s.trainer,
                "conversations_reviewed": s.conversations_reviewed,
                "issues_found": len(s.issues_found or []),
                "changes_made": len(s.changes_made or []),
                "status": s.status,
                "impact_assessment": s.impact_assessment,
                "duration_minutes": s.duration_minutes,
            }
            for s in sessions
        ]
    }


@router.get("/sessions/{session_id}")
async def get_training_session(
    session_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Get details of a specific training session."""
    metrics_service = TrainingMetricsService(db)
    session = await metrics_service.get_session_by_id(
        parse_uuid(session_id, "session_id")
    )
    if not session:
        raise HTTPException(status_code=404, detail="Training session not found")

    return {
        "id": str(session.id),
        "session_date": session.session_date.isoformat(),
        "prompt_used": session.prompt_used,
        "trainer": session.trainer,
        "conversations_reviewed": session.conversations_reviewed,
        "date_range_start": session.date_range_start.isoformat() if session.date_range_start else None,
        "date_range_end": session.date_range_end.isoformat() if session.date_range_end else None,
        "metrics_before": session.metrics_before,
        "metrics_after": session.metrics_after,
        "issues_found": session.issues_found,
        "changes_made": session.changes_made,
        "notes": session.notes,
        "impact_assessment": session.impact_assessment,
        "status": session.status,
        "duration_minutes": session.duration_minutes,
    }


@router.post("/sessions/{session_id}/update-impact")
async def update_session_impact(
    session_id: str,
    db: AsyncSession = Depends(get_db),
):
    """Update a session's impact metrics (typically called 7 days later)."""
    metrics_service = TrainingMetricsService(db)
    session = await metrics_service.update_session_impact(
        parse_uuid(session_id, "session_id")
    )
    return {
        "id": str(session.id),
        "metrics_before": session.metrics_before,
        "metrics_after": session.metrics_after,
        "impact_assessment": session.impact_assessment
    }
