#!/usr/bin/env python3
"""
CarbonCraft Automated Weekly Learning Cycle

DEPRECATION NOTICE:
-------------------
This script is being deprecated in favor of the unified training_orchestrator.py.
Use the orchestrator for new deployments:

    python scripts/training_orchestrator.py weekly --days 7

This script is maintained for backwards compatibility but will be removed
in a future release. The orchestrator provides:
- Full coverage (paginated pattern extraction - no 100-analysis cap)
- Window-based conversion attribution
- Automatic retry queue for failed analyses
- Unified CLI for backfill/weekly/daily/retry modes

Runs every Sunday night to:
1. Sync production conversations to training data
2. Analyze conversations with Teacher AI
3. Extract and consolidate patterns
4. Optimize Student AI prompt
5. Deploy new prompt variant for A/B testing
6. Track learning cycle metrics

This is the complete automation for the self-learning system.

Usage:
    # Run manually (test)
    docker exec -it carboncraft_backend python scripts/weekly_learning_cycle.py --dry-run

    # Run for real
    docker exec -it carboncraft_backend python scripts/weekly_learning_cycle.py

    # Run specific week's data only
    docker exec -it carboncraft_backend python scripts/weekly_learning_cycle.py --days 7

Cron Schedule (Sunday 11 PM):
    0 23 * * 0 docker exec carboncraft_backend python scripts/weekly_learning_cycle.py >> /app/logs/learning_cycle.log 2>&1

Requirements:
- Claude Code CLI installed and configured
- Database with production conversations
- Teacher AI service operational

Author: CarbonCraft AI Team
Cost: $0 (Claude CLI only)
"""

import argparse
import asyncio
import secrets
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from uuid import uuid4, UUID

import structlog
from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.core.database import async_session_maker
from app.models import Conversation, Message
from app.models.training import (
    AnalysisStatus,
    ConversationAnalysis,
    ConversationOutcome,
    ExtractedPattern,
    LearningCycle,
    PromptVersion,
    TrainingConversation,
)
from app.services.teacher_ai_service import TeacherAIService
from app.services.claude_cli_wrapper import get_claude_opus
from app.services.error_tracking_service import ErrorTrackingService
from app.services.exceptions import DatabaseLockError, AnalysisTimeoutError
from app.models.order import Order, OrderStatus

logger = structlog.get_logger(__name__)


# ============================================================================
# WINDOW-BASED CONVERSION ATTRIBUTION
# ============================================================================

async def determine_outcome_with_window(
    db: AsyncSession,
    customer_id: Optional[uuid4],
    first_msg_time: datetime,
    last_msg_time: datetime,
    conversation_status: str,
    window_days: int = 7
) -> Dict:
    """
    Determine conversation outcome using window-based attribution.

    A conversation is credited as CONVERTED only if an order was created
    within the attribution window (default 7 days) after the conversation.

    Args:
        db: Database session
        customer_id: UUID of the customer
        first_msg_time: Timestamp of first message
        last_msg_time: Timestamp of last message
        conversation_status: Current status of conversation
        window_days: Days after last message to look for orders

    Returns:
        Dict with outcome, order_id, order_value, order_created_at
    """
    from uuid import UUID

    if not customer_id:
        # No customer linked - check status
        if conversation_status in ['closed', 'resolved']:
            return {
                "outcome": ConversationOutcome.LOST,
                "order_id": None,
                "order_value": None,
                "order_created_at": None,
                "window_days": window_days
            }
        return {
            "outcome": ConversationOutcome.PENDING,
            "order_id": None,
            "order_value": None,
            "order_created_at": None,
            "window_days": window_days
        }

    # Calculate attribution window
    window_end = last_msg_time + timedelta(days=window_days)

    # Look for orders created within the window
    # Exclude cancelled, refunded, and pending orders
    excluded_statuses = [
        OrderStatus.CANCELLED.value,
        OrderStatus.REFUNDED.value,
        OrderStatus.PENDING.value
    ]

    order_result = await db.execute(
        select(Order)
        .where(
            and_(
                Order.customer_id == customer_id,
                Order.created_at >= first_msg_time,
                Order.created_at <= window_end,
                Order.status.notin_(excluded_statuses)
            )
        )
        .order_by(Order.created_at)
        .limit(1)
    )
    order = order_result.scalar_one_or_none()

    if order:
        return {
            "outcome": ConversationOutcome.CONVERTED,
            "order_id": order.id,
            "order_value": float(order.amount) if order.amount else None,
            "order_created_at": order.created_at,
            "window_days": window_days
        }
    elif conversation_status in ['closed', 'resolved']:
        return {
            "outcome": ConversationOutcome.LOST,
            "order_id": None,
            "order_value": None,
            "order_created_at": None,
            "window_days": window_days
        }
    else:
        return {
            "outcome": ConversationOutcome.PENDING,
            "order_id": None,
            "order_value": None,
            "order_created_at": None,
            "window_days": window_days
        }


# ============================================================================
# CONFIGURATION
# ============================================================================

DEFAULT_DAYS_BACK = 7  # Analyze last 7 days of conversations
MIN_MESSAGES = 3  # Minimum messages to consider a conversation
MIN_CONFIDENCE = 0.6  # Minimum confidence for pattern extraction
MAX_CONVERSATIONS_PER_CYCLE = None  # No limit - process all conversations
PARALLEL_ANALYSIS_WORKERS = 20  # Pre-production training: maximize throughput (validated with 30-worker stress test)


# ============================================================================
# STEP 1: SYNC PRODUCTION CONVERSATIONS
# ============================================================================

async def sync_production_conversations(
    db: AsyncSession,
    days_back: int = DEFAULT_DAYS_BACK,
    dry_run: bool = False
) -> List[TrainingConversation]:
    """
    Sync recent production conversations to training data.

    Args:
        db: Database session
        days_back: How many days back to sync
        dry_run: If True, just report what would be synced

    Returns:
        List of TrainingConversation records created/updated
    """
    print("\n[1/6] SYNCING PRODUCTION CONVERSATIONS")
    print("=" * 80)

    # Calculate date range
    end_date = datetime.utcnow()
    start_date = end_date - timedelta(days=days_back)

    print(f"Date range: {start_date.date()} to {end_date.date()}")

    # Get conversations from last N days with at least MIN_MESSAGES messages
    # Eagerly load customer relationship to avoid lazy loading errors
    query = (
        select(Conversation)
        .options(selectinload(Conversation.customer))
        .where(
            and_(
                Conversation.started_at >= start_date,
                Conversation.started_at <= end_date
            )
        )
        .order_by(Conversation.started_at.desc())
    )

    # Apply limit only if set
    if MAX_CONVERSATIONS_PER_CYCLE:
        query = query.limit(MAX_CONVERSATIONS_PER_CYCLE)

    result = await db.execute(query)
    conversations = list(result.scalars().all())

    print(f"Found {len(conversations)} conversations in date range")

    # Filter conversations with enough messages
    valid_conversations = []
    for conv in conversations:
        # Count messages
        msg_result = await db.execute(
            select(func.count(Message.id))
            .where(Message.conversation_id == conv.id)
        )
        msg_count = msg_result.scalar() or 0

        if msg_count >= MIN_MESSAGES:
            valid_conversations.append((conv, msg_count))

    print(f"Found {len(valid_conversations)} conversations with {MIN_MESSAGES}+ messages")

    if dry_run:
        print("\n[DRY RUN] Would sync the following conversations:")
        for i, (conv, msg_count) in enumerate(valid_conversations[:10], 1):
            print(f"  {i}. {conv.id} | {msg_count} messages | {conv.status.value}")
        if len(valid_conversations) > 10:
            print(f"  ... and {len(valid_conversations) - 10} more")
        return []

    # Sync to TrainingConversation
    training_conversations = []
    synced_count = 0
    updated_count = 0

    # Generate import_batch_id for this sync
    import_batch_id = uuid4()

    for conv, msg_count in valid_conversations:
        # Get all messages for this conversation
        messages_result = await db.execute(
            select(Message)
            .where(Message.conversation_id == conv.id)
            .order_by(Message.created_at)
        )
        messages = list(messages_result.scalars().all())

        if not messages:
            continue  # Skip conversations with no messages

        # Get customer phone (normalized)
        customer_phone = None
        if conv.customer:
            customer_phone = conv.customer.phone

        # Check if similar conversation already exists (by phone + date range)
        # Match within 1 day window since conversations can span multiple days
        last_msg_time = messages[-1].created_at
        window_start = last_msg_time - timedelta(days=1)
        window_end = last_msg_time + timedelta(days=1)

        existing_result = await db.execute(
            select(TrainingConversation)
            .where(TrainingConversation.customer_phone == customer_phone)
            .where(TrainingConversation.last_message_at >= window_start)
            .where(TrainingConversation.last_message_at <= window_end)
        )
        existing = existing_result.scalar_one_or_none()

        # Format conversation content
        raw_content = "\n".join([
            f"{'Customer' if m.sender_type.value == 'customer' else 'AI'}: {m.content}"
            for m in messages
        ])

        # Count message types
        customer_count = sum(1 for m in messages if m.sender_type.value == 'customer')
        business_count = sum(1 for m in messages if m.sender_type.value != 'customer')

        # Calculate duration
        first_msg_time = messages[0].created_at
        duration_days = (last_msg_time - first_msg_time).days if first_msg_time and last_msg_time else 0

        # Determine outcome with window-based attribution
        attribution = await determine_outcome_with_window(
            db=db,
            customer_id=conv.customer_id if conv.customer else None,
            first_msg_time=first_msg_time,
            last_msg_time=last_msg_time,
            conversation_status=conv.status.value
        )
        outcome = attribution["outcome"]
        order_value = attribution["order_value"]
        order_id = attribution["order_id"]
        order_created_at = attribution["order_created_at"]
        conversion_window_days = attribution["window_days"]

        if existing:
            # Update existing (in case outcome changed or more messages added)
            existing.raw_content = raw_content[:50000]  # Limit size
            existing.message_count = msg_count
            existing.customer_message_count = customer_count
            existing.business_message_count = business_count
            existing.outcome = outcome
            existing.order_value = order_value
            existing.last_message_at = last_msg_time
            existing.duration_days = duration_days
            # Window-based attribution fields
            existing.order_id = order_id
            existing.order_created_at = order_created_at
            existing.conversion_window_days = conversion_window_days
            existing.attributed_value = order_value
            updated_count += 1
            training_conversations.append(existing)
        else:
            # Create new
            training_conv = TrainingConversation(
                id=uuid4(),
                customer_phone=customer_phone,
                import_batch_id=import_batch_id,
                source_file=f"production_sync_{datetime.utcnow().strftime('%Y%m%d')}",
                raw_content=raw_content[:50000],
                message_count=msg_count,
                customer_message_count=customer_count,
                business_message_count=business_count,
                first_message_at=first_msg_time,
                last_message_at=last_msg_time,
                duration_days=duration_days,
                outcome=outcome,
                order_value=order_value,
                # Window-based attribution fields
                order_id=order_id,
                order_created_at=order_created_at,
                conversion_window_days=conversion_window_days,
                attributed_value=order_value,
                analysis_status=AnalysisStatus.PENDING,
                created_at=datetime.utcnow()
            )
            db.add(training_conv)
            synced_count += 1
            training_conversations.append(training_conv)

    await db.commit()

    # Refresh to get IDs
    for tc in training_conversations:
        await db.refresh(tc)

    print(f"✓ Synced {synced_count} new, updated {updated_count} existing")
    print(f"  Total training conversations: {len(training_conversations)}")

    return training_conversations


# ============================================================================
# STEP 2: ANALYZE CONVERSATIONS
# ============================================================================

async def analyze_conversations(
    db: AsyncSession,
    conversations: List[TrainingConversation],
    dry_run: bool = False
) -> List[ConversationAnalysis]:
    """
    Analyze conversations with Teacher AI.

    Args:
        db: Database session
        conversations: List of conversations to analyze
        dry_run: If True, skip actual analysis

    Returns:
        List of ConversationAnalysis records
    """
    print("\n[2/6] ANALYZING CONVERSATIONS WITH TEACHER AI")
    print("=" * 80)

    # Filter to only unanalyzed AND without existing analysis
    # (prevents duplicate key errors from interrupted runs)
    unanalyzed = []
    for c in conversations:
        if c.analysis_status == AnalysisStatus.PENDING:
            # Check if analysis already exists
            existing_analysis = await db.execute(
                select(ConversationAnalysis).where(
                    ConversationAnalysis.conversation_id == c.id
                )
            )
            if not existing_analysis.scalar_one_or_none():
                unanalyzed.append(c)
            else:
                # Skip - already analyzed (mark as completed to avoid reprocessing)
                c.analysis_status = AnalysisStatus.COMPLETED
                await db.commit()

    print(f"Conversations to analyze: {len(unanalyzed)}")

    if not unanalyzed:
        print("No unanalyzed conversations found")
        return []

    if dry_run:
        print("[DRY RUN] Would analyze conversations with Teacher AI")
        return []

    # Generate correlation ID for this batch
    correlation_id = secrets.token_hex(8)

    logger.info(
        "Starting parallel analysis",
        correlation_id=correlation_id,
        total_conversations=len(unanalyzed),
        workers=PARALLEL_ANALYSIS_WORKERS
    )
    print(f"Parallel processing with {PARALLEL_ANALYSIS_WORKERS} workers (correlation: {correlation_id})...")

    # Parallel processing with semaphore to limit concurrency
    semaphore = asyncio.Semaphore(PARALLEL_ANALYSIS_WORKERS)
    analyses = []
    errors = []

    async def analyze_one(conv, index):
        """Analyze with timeout protection (15 minutes - matches ULTRATHINK)."""
        async with semaphore:
            try:
                # Per-worker timeout (15 minutes = 900 seconds for ULTRATHINK)
                async with asyncio.timeout(900):  # 15 min - matches ULTRATHINK timeout
                    async with async_session_maker() as worker_db:
                        # Convert UUID to string for display
                        conv_id_str = str(conv.id)

                        logger.info(
                            "Worker starting",
                            correlation_id=correlation_id,
                            conversation_id=conv_id_str,
                            worker_index=index
                        )
                        print(f"  [{index}/{len(unanalyzed)}] Analyzing {conv_id_str[:8]}... ", end="", flush=True)

                        # Ensure conv.id is proper UUID type
                        from uuid import UUID
                        conv_uuid = UUID(conv_id_str) if isinstance(conv.id, str) else conv.id

                        # Create service with worker's own session
                        worker_service = TeacherAIService(worker_db)
                        analysis = await worker_service.analyze_conversation(conv_uuid)

                        patterns_count = len(analysis.winning_patterns or [])

                        logger.info(
                            "Worker completed",
                            correlation_id=correlation_id,
                            conversation_id=conv_id_str,
                            worker_index=index,
                            patterns_count=patterns_count
                        )
                        print(f"✓ ({patterns_count} patterns)")

                        return analysis

            except asyncio.TimeoutError:
                # Worker exceeded 10-minute timeout
                logger.error(
                    "Worker timeout",
                    correlation_id=correlation_id,
                    conversation_id=str(conv.id),
                    worker_index=index,
                    timeout_seconds=900
                )
                print(f"⏱ Timeout")
                raise AnalysisTimeoutError(
                    conversation_id=conv.id,
                    timeout_seconds=900
                )

            except DatabaseLockError as e:
                # Another worker is processing - skip silently
                logger.warning(
                    "Conversation locked by another worker",
                    correlation_id=correlation_id,
                    conversation_id=str(conv.id),
                    worker_index=index
                )
                print(f"⊘ Locked")
                return None

            except Exception as e:
                # All other errors - log and track
                async with async_session_maker() as worker_db:
                    error_service = ErrorTrackingService(worker_db)
                    await error_service.log_error(
                        error=e,
                        conversation_id=conv.id,
                        operation="analyze_conversation",
                        correlation_id=correlation_id,
                        additional_context={
                            "worker_index": index,
                            "total_workers": len(unanalyzed),
                            "semaphore_value": semaphore._value
                        }
                    )

                logger.error(
                    "Worker analysis failed",
                    correlation_id=correlation_id,
                    conversation_id=str(conv.id),
                    worker_index=index,
                    error_type=type(e).__name__,
                    error_message=str(e),
                    exc_info=True
                )
                print(f"✗ {type(e).__name__}")

                return None

    # Process all conversations in parallel (with semaphore limiting concurrency)
    tasks = [analyze_one(conv, i+1) for i, conv in enumerate(unanalyzed)]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    # Track success/failure
    successful = []
    failed = []
    error_summary = {}

    for i, r in enumerate(results):
        if isinstance(r, Exception):
            failed.append(unanalyzed[i])
            error_type = type(r).__name__
            error_summary[error_type] = error_summary.get(error_type, 0) + 1
        elif r is not None:
            successful.append(r)
        else:
            # None returned (lock or silent failure)
            failed.append(unanalyzed[i])

    # Comprehensive logging
    logger.info(
        "Batch analysis complete",
        correlation_id=correlation_id,
        total=len(unanalyzed),
        successful=len(successful),
        failed=len(failed),
        success_rate=f"{len(successful) / len(unanalyzed) * 100:.1f}%",
        error_summary=error_summary
    )

    # Console output for human monitoring
    print(f"\n{'='*60}")
    print(f"Batch Results (Correlation ID: {correlation_id})")
    print(f"{'='*60}")
    print(f"✓ Success: {len(successful)}/{len(unanalyzed)} ({len(successful) / len(unanalyzed) * 100:.1f}%)")
    print(f"✗ Failed:  {len(failed)}/{len(unanalyzed)}")
    if error_summary:
        print(f"\nError Breakdown:")
        for error_type, count in sorted(error_summary.items(), key=lambda x: x[1], reverse=True):
            print(f"  {error_type}: {count}")
    print(f"{'='*60}\n")

    analyses = successful
    print(f"✓ Analyzed {len(analyses)}/{len(unanalyzed)} conversations")

    # Calculate statistics
    if analyses:
        total_winning = sum(len(a.winning_patterns or []) for a in analyses)
        total_losing = sum(len(a.losing_patterns or []) for a in analyses)
        avg_trust = sum(a.trust_score or 0 for a in analyses) / len(analyses)

        print(f"  Winning patterns: {total_winning}")
        print(f"  Losing patterns: {total_losing}")
        print(f"  Avg trust score: {avg_trust:.2f}")

    return analyses


# ============================================================================
# STEP 3: EXTRACT PATTERNS
# ============================================================================

async def extract_patterns(
    db: AsyncSession,
    dry_run: bool = False
) -> int:
    """
    Extract and consolidate patterns from analyses.

    Args:
        db: Database session
        dry_run: If True, skip actual extraction

    Returns:
        Number of new patterns created
    """
    print("\n[3/6] EXTRACTING PATTERNS")
    print("=" * 80)

    if dry_run:
        print("[DRY RUN] Would extract and consolidate patterns")
        return 0

    service = TeacherAIService(db)

    try:
        new_patterns = await service.extract_patterns(
            min_confidence=MIN_CONFIDENCE,
            limit=100
        )

        print(f"✓ Extracted {new_patterns} new patterns")

        # Show top patterns
        result = await db.execute(
            select(ExtractedPattern)
            .where(ExtractedPattern.is_active == True)
            .order_by(ExtractedPattern.success_rate.desc())
            .limit(5)
        )
        top_patterns = list(result.scalars().all())

        if top_patterns:
            print("\nTop patterns:")
            for i, pattern in enumerate(top_patterns, 1):
                print(f"  {i}. {pattern.pattern_type}: {pattern.pattern_name[:50]}")
                print(f"     Success rate: {pattern.success_rate:.0%} | Observed: {pattern.times_observed}x")

        return new_patterns

    except Exception as e:
        print(f"✗ Error extracting patterns: {e}")
        import traceback
        traceback.print_exc()
        return 0


# ============================================================================
# STEP 4: OPTIMIZE PROMPT
# ============================================================================

async def optimize_prompt(
    db: AsyncSession,
    performance_data: Optional[Dict] = None,
    dry_run: bool = False
) -> Optional[PromptVersion]:
    """
    Optimize Student AI prompt based on patterns.

    Args:
        db: Database session
        performance_data: Optional performance metrics
        dry_run: If True, skip actual optimization

    Returns:
        New PromptVersion if created, None otherwise
    """
    print("\n[4/6] OPTIMIZING STUDENT AI PROMPT")
    print("=" * 80)

    if dry_run:
        print("[DRY RUN] Would optimize Student AI prompt")
        return None

    # Calculate performance data if not provided
    if not performance_data:
        # Get analyzed conversations
        result = await db.execute(
            select(TrainingConversation)
            .where(TrainingConversation.analysis_status == AnalysisStatus.COMPLETED)
        )
        all_analyzed = list(result.scalars().all())

        converted = [c for c in all_analyzed if c.outcome == ConversationOutcome.CONVERTED]
        lost = [c for c in all_analyzed if c.outcome == ConversationOutcome.LOST]

        conversion_rate = (
            len(converted) / (len(converted) + len(lost)) * 100
            if (len(converted) + len(lost)) > 0
            else 0
        )

        performance_data = {
            "conversations_handled": len(all_analyzed),
            "conversion_rate": conversion_rate,
            "avg_satisfaction": 4.0,
            "common_failures": [],
            "problem_patterns": []
        }

        print(f"Performance metrics:")
        print(f"  Conversations: {len(all_analyzed)}")
        print(f"  Conversion rate: {conversion_rate:.1f}%")

    # Run optimization
    service = TeacherAIService(db)

    try:
        new_prompt = await service.optimize_student_prompt(
            performance_data=performance_data,
            force_update=False
        )

        if new_prompt:
            print(f"✓ New prompt version created: {new_prompt.version}")
            print(f"  Change type: {new_prompt.version_type}")
            print(f"  Summary: {new_prompt.change_summary}")
            return new_prompt
        else:
            print("✓ Current prompt is optimal, no update needed")
            return None

    except Exception as e:
        print(f"✗ Error optimizing prompt: {e}")
        import traceback
        traceback.print_exc()
        return None


# ============================================================================
# STEP 5: TRACK LEARNING CYCLE
# ============================================================================

async def track_learning_cycle(
    db: AsyncSession,
    conversations_analyzed: int,
    patterns_discovered: int,
    prompt_version: Optional[str] = None,
    dry_run: bool = False
) -> Optional[LearningCycle]:
    """
    Track this learning cycle in database.

    Args:
        db: Database session
        conversations_analyzed: Number of conversations analyzed
        patterns_discovered: Number of new patterns found
        prompt_version: Version of new prompt (if created)
        dry_run: If True, skip tracking

    Returns:
        LearningCycle record if created
    """
    print("\n[5/6] TRACKING LEARNING CYCLE")
    print("=" * 80)

    if dry_run:
        print("[DRY RUN] Would track learning cycle in database")
        return None

    # Get next cycle number
    result = await db.execute(
        select(func.max(LearningCycle.cycle_number))
    )
    max_cycle = result.scalar()
    next_cycle = (max_cycle or 0) + 1

    cycle = LearningCycle(
        cycle_number=next_cycle,
        cycle_type="weekly",
        conversations_analyzed=conversations_analyzed,
        patterns_extracted=patterns_discovered,
        new_prompt_version=prompt_version,
        status="completed",
        started_at=datetime.utcnow(),
        completed_at=datetime.utcnow()
    )

    db.add(cycle)
    await db.commit()
    await db.refresh(cycle)

    print(f"✓ Learning cycle tracked: {cycle.id}")
    print(f"  Conversations: {conversations_analyzed}")
    print(f"  Patterns: {patterns_discovered}")
    if prompt_version:
        print(f"  New prompt: {prompt_version}")

    return cycle


# ============================================================================
# STEP 6: GENERATE REPORT
# ============================================================================

def generate_report(
    conversations_synced: int,
    conversations_analyzed: int,
    patterns_extracted: int,
    prompt_updated: bool,
    prompt_version: Optional[str] = None
):
    """Generate final report of learning cycle"""
    print("\n[6/6] LEARNING CYCLE REPORT")
    print("=" * 80)
    print("\n📊 Weekly Learning Cycle Complete\n")
    print(f"Date: {datetime.utcnow().strftime('%Y-%m-%d %H:%M UTC')}")
    print(f"\n📈 Metrics:")
    print(f"  • Conversations synced: {conversations_synced}")
    print(f"  • Conversations analyzed: {conversations_analyzed}")
    print(f"  • Patterns extracted: {patterns_extracted}")
    print(f"  • Prompt updated: {'Yes' if prompt_updated else 'No'}")
    if prompt_version:
        print(f"  • New prompt version: {prompt_version}")

    print(f"\n✅ Next learning cycle: {(datetime.utcnow() + timedelta(days=7)).strftime('%Y-%m-%d')}")
    print("=" * 80)


# ============================================================================
# MAIN PIPELINE
# ============================================================================

async def run_weekly_cycle(days_back: int = DEFAULT_DAYS_BACK, dry_run: bool = False):
    """
    Run complete weekly learning cycle.

    Args:
        days_back: How many days back to analyze
        dry_run: If True, simulate without actual execution
    """
    print("\n" + "=" * 80)
    print("CARBONCRAFT WEEKLY LEARNING CYCLE")
    print("=" * 80)
    print(f"Mode: {'DRY RUN' if dry_run else 'PRODUCTION'}")
    print(f"Date range: Last {days_back} days")
    print(f"Started: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}")

    async with async_session_maker() as db:
        # Step 1: Sync conversations
        training_conversations = await sync_production_conversations(
            db, days_back=days_back, dry_run=dry_run
        )

        # Step 2: Analyze conversations
        analyses = await analyze_conversations(
            db, training_conversations, dry_run=dry_run
        )

        # Step 3: Extract patterns
        new_patterns = await extract_patterns(db, dry_run=dry_run)

        # Step 4: Optimize prompt
        new_prompt = await optimize_prompt(db, dry_run=dry_run)

        # Step 5: Track cycle
        cycle = await track_learning_cycle(
            db,
            conversations_analyzed=len(analyses),
            patterns_discovered=new_patterns,
            prompt_version=new_prompt.version if new_prompt else None,
            dry_run=dry_run
        )

        # Step 6: Generate report
        generate_report(
            conversations_synced=len(training_conversations),
            conversations_analyzed=len(analyses),
            patterns_extracted=new_patterns,
            prompt_updated=new_prompt is not None,
            prompt_version=new_prompt.version if new_prompt else None
        )

    print(f"\nCompleted: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}")
    print("=" * 80)


# ============================================================================
# CLI
# ============================================================================

def parse_args():
    parser = argparse.ArgumentParser(
        description="CarbonCraft Automated Weekly Learning Cycle",
        formatter_class=argparse.RawDescriptionHelpFormatter
    )

    parser.add_argument(
        "--days",
        type=int,
        default=DEFAULT_DAYS_BACK,
        help=f"Number of days back to analyze (default: {DEFAULT_DAYS_BACK})"
    )

    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simulate without actual execution"
    )

    return parser.parse_args()


async def main():
    args = parse_args()

    try:
        await run_weekly_cycle(
            days_back=args.days,
            dry_run=args.dry_run
        )
        return 0
    except Exception as e:
        print(f"\n✗ FATAL ERROR: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)
