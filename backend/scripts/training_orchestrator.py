#!/usr/bin/env python3
"""
CarbonCraft Unified Training Orchestrator

Single CLI entry point for all training pipeline operations:
- backfill: Process all historical conversations
- weekly: Standard weekly learning cycle
- daily: Lightweight daily scoring
- retry: Process failed analyses from retry queue

This unifies the daily/weekly learning and historical backfill systems
into a single, repeatable pipeline with:
- Full coverage (no 100-analysis cap)
- Window-based conversion attribution
- Automatic retry queue for failed analyses
- Comprehensive observability metrics

Usage:
    # Backfill - process all historical data
    python scripts/training_orchestrator.py backfill --batch-size 50 --max-retries 3

    # Weekly - standard learning cycle
    python scripts/training_orchestrator.py weekly --days 7

    # Daily - lightweight scoring
    python scripts/training_orchestrator.py daily --date 2025-01-20

    # Retry - process failed analyses
    python scripts/training_orchestrator.py retry --max-age-days 7

    # Dry run any mode
    python scripts/training_orchestrator.py weekly --days 7 --dry-run

Author: CarbonCraft AI Team
Cost: $0 (Claude CLI only)
"""

import argparse
import asyncio
import secrets
import sys
from datetime import datetime, timedelta
from decimal import Decimal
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
from app.models.analysis_retry_queue import AnalysisRetryQueue, RetryStatus
from app.models.order import Order, OrderStatus
from app.services.teacher_ai_service import TeacherAIService
from app.services.retry_queue_service import RetryQueueService
from app.services.error_tracking_service import ErrorTrackingService
from app.services.exceptions import DatabaseLockError, AnalysisTimeoutError

logger = structlog.get_logger(__name__)


# ============================================================================
# CONFIGURATION
# ============================================================================

DEFAULT_BATCH_SIZE = 50
DEFAULT_DAYS_BACK = 7
MIN_MESSAGES = 3
MIN_CONFIDENCE = 0.6
PARALLEL_WORKERS = 20
WORKER_TIMEOUT = 900  # 15 minutes - matches ULTRATHINK timeout
DEFAULT_ATTRIBUTION_WINDOW = 7  # days
MAX_RETRIES = 3


# ============================================================================
# WINDOW-BASED CONVERSION ATTRIBUTION
# ============================================================================

async def determine_outcome_with_window(
    db: AsyncSession,
    customer_id: Optional[UUID],
    first_msg_time: datetime,
    last_msg_time: datetime,
    conversation_status: str,
    window_days: int = DEFAULT_ATTRIBUTION_WINDOW
) -> Dict:
    """
    Determine conversation outcome using window-based attribution.

    A conversation is credited as CONVERTED only if an order was created
    within the attribution window after the conversation.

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
    if not customer_id:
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
# STEP 1: SYNC PRODUCTION CONVERSATIONS
# ============================================================================

async def sync_conversations(
    db: AsyncSession,
    days_back: int = DEFAULT_DAYS_BACK,
    dry_run: bool = False
) -> Tuple[List[TrainingConversation], Dict]:
    """
    Sync production conversations to training data.

    Returns:
        Tuple of (training_conversations, metrics)
    """
    print("\n[1/7] SYNCING PRODUCTION CONVERSATIONS")
    print("=" * 80)

    end_date = datetime.utcnow()
    start_date = end_date - timedelta(days=days_back)
    print(f"Date range: {start_date.date()} to {end_date.date()}")

    # Get conversations from date range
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

    result = await db.execute(query)
    conversations = list(result.scalars().all())
    print(f"Found {len(conversations)} conversations in date range")

    # Filter by message count
    valid_conversations = []
    for conv in conversations:
        msg_result = await db.execute(
            select(func.count(Message.id))
            .where(Message.conversation_id == conv.id)
        )
        msg_count = msg_result.scalar() or 0
        if msg_count >= MIN_MESSAGES:
            valid_conversations.append((conv, msg_count))

    print(f"Found {len(valid_conversations)} with {MIN_MESSAGES}+ messages")

    if dry_run:
        print("\n[DRY RUN] Would sync these conversations")
        return [], {"synced": 0, "updated": 0, "total": len(valid_conversations)}

    # Sync to TrainingConversation
    training_conversations = []
    synced_count = 0
    updated_count = 0
    import_batch_id = uuid4()

    for conv, msg_count in valid_conversations:
        # Get messages
        messages_result = await db.execute(
            select(Message)
            .where(Message.conversation_id == conv.id)
            .order_by(Message.created_at)
        )
        messages = list(messages_result.scalars().all())
        if not messages:
            continue

        customer_phone = conv.customer.phone if conv.customer else None
        last_msg_time = messages[-1].created_at
        first_msg_time = messages[0].created_at

        # Check for existing
        window_start = last_msg_time - timedelta(days=1)
        window_end = last_msg_time + timedelta(days=1)
        existing_result = await db.execute(
            select(TrainingConversation)
            .where(TrainingConversation.customer_phone == customer_phone)
            .where(TrainingConversation.last_message_at >= window_start)
            .where(TrainingConversation.last_message_at <= window_end)
        )
        existing = existing_result.scalar_one_or_none()

        # Format content
        raw_content = "\n".join([
            f"{'Customer' if m.sender_type.value == 'customer' else 'AI'}: {m.content}"
            for m in messages
        ])

        customer_count = sum(1 for m in messages if m.sender_type.value == 'customer')
        business_count = sum(1 for m in messages if m.sender_type.value != 'customer')
        duration_days = (last_msg_time - first_msg_time).days if first_msg_time and last_msg_time else 0

        # Window-based attribution
        attribution = await determine_outcome_with_window(
            db=db,
            customer_id=conv.customer_id if conv.customer else None,
            first_msg_time=first_msg_time,
            last_msg_time=last_msg_time,
            conversation_status=conv.status.value
        )

        if existing:
            existing.raw_content = raw_content[:50000]
            existing.message_count = msg_count
            existing.customer_message_count = customer_count
            existing.business_message_count = business_count
            existing.outcome = attribution["outcome"]
            existing.order_value = attribution["order_value"]
            existing.last_message_at = last_msg_time
            existing.duration_days = duration_days
            existing.order_id = attribution["order_id"]
            existing.order_created_at = attribution["order_created_at"]
            existing.conversion_window_days = attribution["window_days"]
            existing.attributed_value = attribution["order_value"]
            updated_count += 1
            training_conversations.append(existing)
        else:
            training_conv = TrainingConversation(
                id=uuid4(),
                customer_phone=customer_phone,
                import_batch_id=import_batch_id,
                source_file=f"orchestrator_sync_{datetime.utcnow().strftime('%Y%m%d')}",
                raw_content=raw_content[:50000],
                message_count=msg_count,
                customer_message_count=customer_count,
                business_message_count=business_count,
                first_message_at=first_msg_time,
                last_message_at=last_msg_time,
                duration_days=duration_days,
                outcome=attribution["outcome"],
                order_value=attribution["order_value"],
                order_id=attribution["order_id"],
                order_created_at=attribution["order_created_at"],
                conversion_window_days=attribution["window_days"],
                attributed_value=attribution["order_value"],
                analysis_status=AnalysisStatus.PENDING,
                created_at=datetime.utcnow()
            )
            db.add(training_conv)
            synced_count += 1
            training_conversations.append(training_conv)

    await db.commit()

    print(f"✓ Synced {synced_count} new, updated {updated_count} existing")

    return training_conversations, {
        "synced": synced_count,
        "updated": updated_count,
        "total": len(training_conversations)
    }


# ============================================================================
# STEP 2: ANALYZE CONVERSATIONS
# ============================================================================

async def analyze_conversations(
    db: AsyncSession,
    conversations: List[TrainingConversation],
    max_retries: int = MAX_RETRIES,
    dry_run: bool = False
) -> Tuple[List[ConversationAnalysis], Dict]:
    """
    Analyze conversations with Teacher AI.

    Failed analyses are enqueued for retry.

    Returns:
        Tuple of (analyses, metrics)
    """
    print("\n[2/7] ANALYZING CONVERSATIONS")
    print("=" * 80)

    # Filter to unanalyzed
    unanalyzed = []
    for c in conversations:
        if c.analysis_status == AnalysisStatus.PENDING:
            existing_result = await db.execute(
                select(ConversationAnalysis).where(
                    ConversationAnalysis.conversation_id == c.id
                )
            )
            if not existing_result.scalar_one_or_none():
                unanalyzed.append(c)
            else:
                c.analysis_status = AnalysisStatus.COMPLETED
                await db.commit()

    print(f"Conversations to analyze: {len(unanalyzed)}")

    if not unanalyzed:
        print("No unanalyzed conversations found")
        return [], {"total": 0, "succeeded": 0, "failed": 0, "enqueued": 0}

    if dry_run:
        print("[DRY RUN] Would analyze conversations")
        return [], {"total": len(unanalyzed), "succeeded": 0, "failed": 0, "enqueued": 0}

    correlation_id = secrets.token_hex(8)
    print(f"Parallel processing with {PARALLEL_WORKERS} workers (correlation: {correlation_id})")

    semaphore = asyncio.Semaphore(PARALLEL_WORKERS)
    retry_service = RetryQueueService(db)

    async def analyze_one(conv, index):
        async with semaphore:
            try:
                async with asyncio.timeout(WORKER_TIMEOUT):
                    async with async_session_maker() as worker_db:
                        conv_id_str = str(conv.id)
                        print(f"  [{index}/{len(unanalyzed)}] Analyzing {conv_id_str[:8]}... ", end="", flush=True)

                        conv_uuid = UUID(conv_id_str) if isinstance(conv.id, str) else conv.id
                        worker_service = TeacherAIService(worker_db)
                        analysis = await worker_service.analyze_conversation(conv_uuid)

                        patterns_count = len(analysis.winning_patterns or [])
                        print(f"✓ ({patterns_count} patterns)")
                        return {"success": True, "analysis": analysis}

            except asyncio.TimeoutError:
                print(f"⏱ Timeout")
                return {"success": False, "error": AnalysisTimeoutError(conv.id, WORKER_TIMEOUT), "conv": conv}

            except DatabaseLockError:
                print(f"⊘ Locked")
                return {"success": False, "error": None, "conv": conv}

            except Exception as e:
                print(f"✗ {type(e).__name__}")
                return {"success": False, "error": e, "conv": conv}

    # Process all
    tasks = [analyze_one(conv, i+1) for i, conv in enumerate(unanalyzed)]
    results = await asyncio.gather(*tasks, return_exceptions=True)

    # Tally results and enqueue failures
    successful = []
    failed = []
    enqueued = 0

    for r in results:
        if isinstance(r, Exception):
            failed.append(r)
        elif r.get("success"):
            successful.append(r["analysis"])
        elif r.get("error"):
            failed.append(r["conv"])
            # Enqueue for retry
            await retry_service.enqueue_failed(
                r["conv"].id,
                r["error"],
                max_retries=max_retries
            )
            enqueued += 1

    await db.commit()

    print(f"\n✓ Analyzed {len(successful)}/{len(unanalyzed)} conversations")
    print(f"  Failed: {len(failed)}, Enqueued for retry: {enqueued}")

    return successful, {
        "total": len(unanalyzed),
        "succeeded": len(successful),
        "failed": len(failed),
        "enqueued": enqueued
    }


# ============================================================================
# STEP 3: PROCESS RETRY QUEUE
# ============================================================================

async def process_retry_queue(
    db: AsyncSession,
    batch_size: int = 10,
    dry_run: bool = False
) -> Dict:
    """
    Process entries from the retry queue.

    Returns:
        Metrics dict
    """
    print("\n[3/7] PROCESSING RETRY QUEUE")
    print("=" * 80)

    retry_service = RetryQueueService(db)

    # Get queue stats
    stats = await retry_service.get_queue_stats()
    print(f"Queue status: {stats}")

    if dry_run:
        print("[DRY RUN] Would process retry queue")
        return {"attempted": 0, "succeeded": 0, "failed": 0}

    # Reset stuck entries
    reset_count = await retry_service.reset_stuck_processing(timeout_minutes=30)
    if reset_count:
        print(f"  Reset {reset_count} stuck entries")

    # Get ready for retry
    ready_entries = await retry_service.get_ready_for_retry(batch_size=batch_size)
    if not ready_entries:
        print("No entries ready for retry")
        return {"attempted": 0, "succeeded": 0, "failed": 0}

    print(f"Processing {len(ready_entries)} retry entries...")

    succeeded = 0
    failed = 0

    for entry in ready_entries:
        conv_id = entry.conversation_id
        print(f"  Retrying {str(conv_id)[:8]}... ", end="", flush=True)

        try:
            async with async_session_maker() as worker_db:
                service = TeacherAIService(worker_db)
                async with asyncio.timeout(WORKER_TIMEOUT):
                    await service.analyze_conversation(conv_id)

            await retry_service.mark_succeeded(conv_id)
            print("✓")
            succeeded += 1

        except Exception as e:
            await retry_service.mark_failed(conv_id, e)
            print(f"✗ {type(e).__name__}")
            failed += 1

    print(f"✓ Retry results: {succeeded} succeeded, {failed} failed")

    return {
        "attempted": len(ready_entries),
        "succeeded": succeeded,
        "failed": failed
    }


# ============================================================================
# STEP 4: EXTRACT PATTERNS (PAGINATED)
# ============================================================================

async def extract_patterns_paginated(
    db: AsyncSession,
    dry_run: bool = False
) -> Dict:
    """
    Extract patterns from ALL analyses using pagination.

    Returns:
        Metrics dict
    """
    print("\n[4/7] EXTRACTING PATTERNS (PAGINATED)")
    print("=" * 80)

    if dry_run:
        print("[DRY RUN] Would extract patterns")
        return {"pages": 0, "created": 0, "reinforced": 0, "deprecated": 0}

    service = TeacherAIService(db)
    metrics = await service.extract_patterns_paginated(
        min_confidence=MIN_CONFIDENCE,
        page_size=100
    )

    print(f"✓ Processed {metrics['pages_processed']} pages, {metrics['total_analyses']} analyses")
    print(f"  Created: {metrics['patterns_created']}, Reinforced: {metrics['patterns_reinforced']}")

    return {
        "pages": metrics["pages_processed"],
        "total_analyses": metrics["total_analyses"],
        "created": metrics["patterns_created"],
        "reinforced": metrics["patterns_reinforced"],
        "deprecated": metrics["patterns_deprecated"]
    }


# ============================================================================
# STEP 5: OPTIMIZE PROMPT
# ============================================================================

async def optimize_prompt(
    db: AsyncSession,
    dry_run: bool = False
) -> Tuple[Optional[PromptVersion], Dict]:
    """
    Optimize Student AI prompt.

    Returns:
        Tuple of (new_prompt, metrics)
    """
    print("\n[5/7] OPTIMIZING PROMPT")
    print("=" * 80)

    if dry_run:
        print("[DRY RUN] Would optimize prompt")
        return None, {"updated": False}

    # Calculate performance data
    result = await db.execute(
        select(TrainingConversation)
        .where(TrainingConversation.analysis_status == AnalysisStatus.COMPLETED)
    )
    analyzed = list(result.scalars().all())

    converted = len([c for c in analyzed if c.outcome == ConversationOutcome.CONVERTED])
    lost = len([c for c in analyzed if c.outcome == ConversationOutcome.LOST])
    rate = (converted / (converted + lost) * 100) if (converted + lost) > 0 else 0

    performance_data = {
        "conversations_handled": len(analyzed),
        "conversion_rate": rate,
        "avg_satisfaction": 4.0,
        "common_failures": [],
        "problem_patterns": []
    }

    print(f"Performance: {len(analyzed)} analyzed, {rate:.1f}% conversion")

    service = TeacherAIService(db)
    new_prompt = await service.optimize_student_prompt(
        performance_data=performance_data,
        force_update=False
    )

    if new_prompt:
        print(f"✓ New prompt version: {new_prompt.version}")
        return new_prompt, {"updated": True, "version": new_prompt.version}
    else:
        print("✓ Current prompt is optimal")
        return None, {"updated": False}


# ============================================================================
# STEP 6: RECORD LEARNING CYCLE
# ============================================================================

async def record_learning_cycle(
    db: AsyncSession,
    cycle_type: str,
    sync_metrics: Dict,
    analysis_metrics: Dict,
    retry_metrics: Dict,
    pattern_metrics: Dict,
    prompt_metrics: Dict,
    dry_run: bool = False
) -> Optional[LearningCycle]:
    """
    Record this learning cycle with full metrics.

    Returns:
        LearningCycle record
    """
    print("\n[6/7] RECORDING LEARNING CYCLE")
    print("=" * 80)

    if dry_run:
        print("[DRY RUN] Would record learning cycle")
        return None

    # Get next cycle number
    result = await db.execute(
        select(func.max(LearningCycle.cycle_number))
    )
    max_cycle = result.scalar()
    next_cycle = (max_cycle or 0) + 1

    # Calculate coverage
    total_valid = sync_metrics.get("total", 0)
    total_succeeded = analysis_metrics.get("succeeded", 0)
    coverage = (total_succeeded / total_valid * 100) if total_valid > 0 else 0

    cycle = LearningCycle(
        cycle_number=next_cycle,
        cycle_type=cycle_type,
        started_at=datetime.utcnow(),
        completed_at=datetime.utcnow(),
        conversations_analyzed=analysis_metrics.get("succeeded", 0),
        patterns_extracted=pattern_metrics.get("created", 0),
        new_prompt_version=prompt_metrics.get("version"),
        status="completed",
        # Extended metrics
        total_pending=sync_metrics.get("total", 0),
        total_failed=analysis_metrics.get("failed", 0),
        retries_attempted=retry_metrics.get("attempted", 0),
        retries_succeeded=retry_metrics.get("succeeded", 0),
        pattern_pages_processed=pattern_metrics.get("pages", 0),
        coverage_percentage=Decimal(str(round(coverage, 2))),
        # Prompt tracking
        prompt_updated=prompt_metrics.get("updated", False),
        new_patterns_discovered=pattern_metrics.get("created", 0),
        patterns_reinforced=pattern_metrics.get("reinforced", 0),
        patterns_deprecated=pattern_metrics.get("deprecated", 0),
    )

    db.add(cycle)
    await db.commit()
    await db.refresh(cycle)

    print(f"✓ Recorded cycle #{next_cycle}")

    return cycle


# ============================================================================
# STEP 7: GENERATE REPORT
# ============================================================================

def generate_report(
    cycle_type: str,
    sync_metrics: Dict,
    analysis_metrics: Dict,
    retry_metrics: Dict,
    pattern_metrics: Dict,
    prompt_metrics: Dict,
    cycle: Optional[LearningCycle] = None
):
    """Generate final report."""
    print("\n[7/7] FINAL REPORT")
    print("=" * 80)

    total_valid = sync_metrics.get("total", 0)
    succeeded = analysis_metrics.get("succeeded", 0)
    coverage = (succeeded / total_valid * 100) if total_valid > 0 else 0

    print(f"""
FINAL METRICS
================================================================================
Mode: {cycle_type.upper()}
Cycle: #{cycle.cycle_number if cycle else 'N/A'}

COVERAGE
--------
Conversations Synced: {sync_metrics.get('synced', 0)} new, {sync_metrics.get('updated', 0)} updated
Total Valid: {total_valid}
Analyzed: {succeeded}
Coverage: {coverage:.1f}%

ANALYSIS
--------
Succeeded: {analysis_metrics.get('succeeded', 0)}
Failed: {analysis_metrics.get('failed', 0)}
Enqueued for Retry: {analysis_metrics.get('enqueued', 0)}

RETRY QUEUE
-----------
Attempted: {retry_metrics.get('attempted', 0)}
Succeeded: {retry_metrics.get('succeeded', 0)}
Failed: {retry_metrics.get('failed', 0)}

PATTERNS
--------
Pages Processed: {pattern_metrics.get('pages', 0)}
New Patterns: {pattern_metrics.get('created', 0)}
Reinforced: {pattern_metrics.get('reinforced', 0)}
Deprecated: {pattern_metrics.get('deprecated', 0)}

PROMPT
------
Updated: {'Yes' if prompt_metrics.get('updated') else 'No'}
Version: {prompt_metrics.get('version', 'N/A')}

================================================================================
Completed: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}
""")


# ============================================================================
# MODE HANDLERS
# ============================================================================

async def run_backfill(
    days_back: int,
    batch_size: int,
    max_retries: int,
    dry_run: bool
):
    """Run backfill mode - process all historical conversations."""
    print("\n" + "=" * 80)
    print("TRAINING ORCHESTRATOR - BACKFILL MODE")
    print("=" * 80)
    print(f"Days back: {days_back}")
    print(f"Batch size: {batch_size}")
    print(f"Max retries: {max_retries}")
    print(f"Mode: {'DRY RUN' if dry_run else 'PRODUCTION'}")

    async with async_session_maker() as db:
        sync_metrics = {"synced": 0, "updated": 0, "total": 0}
        analysis_metrics = {"total": 0, "succeeded": 0, "failed": 0, "enqueued": 0}
        retry_metrics = {"attempted": 0, "succeeded": 0, "failed": 0}
        pattern_metrics = {"pages": 0, "created": 0, "reinforced": 0, "deprecated": 0}
        prompt_metrics = {"updated": False}

        # Step 1: Sync
        conversations, sync_metrics = await sync_conversations(db, days_back, dry_run)

        # Step 2: Analyze
        analyses, analysis_metrics = await analyze_conversations(
            db, conversations, max_retries, dry_run
        )

        # Step 3: Retry queue
        retry_metrics = await process_retry_queue(db, batch_size, dry_run)

        # Step 4: Extract patterns (paginated)
        pattern_metrics = await extract_patterns_paginated(db, dry_run)

        # Step 5: Optimize prompt
        new_prompt, prompt_metrics = await optimize_prompt(db, dry_run)

        # Step 6: Record cycle
        cycle = await record_learning_cycle(
            db, "backfill",
            sync_metrics, analysis_metrics, retry_metrics,
            pattern_metrics, prompt_metrics, dry_run
        )

        # Step 7: Report
        generate_report(
            "backfill",
            sync_metrics, analysis_metrics, retry_metrics,
            pattern_metrics, prompt_metrics, cycle
        )


async def run_weekly(days_back: int, dry_run: bool):
    """Run weekly mode - standard learning cycle."""
    print("\n" + "=" * 80)
    print("TRAINING ORCHESTRATOR - WEEKLY MODE")
    print("=" * 80)
    print(f"Days back: {days_back}")
    print(f"Mode: {'DRY RUN' if dry_run else 'PRODUCTION'}")

    async with async_session_maker() as db:
        sync_metrics = {"synced": 0, "updated": 0, "total": 0}
        analysis_metrics = {"total": 0, "succeeded": 0, "failed": 0, "enqueued": 0}
        retry_metrics = {"attempted": 0, "succeeded": 0, "failed": 0}
        pattern_metrics = {"pages": 0, "created": 0, "reinforced": 0, "deprecated": 0}
        prompt_metrics = {"updated": False}

        conversations, sync_metrics = await sync_conversations(db, days_back, dry_run)
        analyses, analysis_metrics = await analyze_conversations(db, conversations, MAX_RETRIES, dry_run)
        retry_metrics = await process_retry_queue(db, 10, dry_run)
        pattern_metrics = await extract_patterns_paginated(db, dry_run)
        new_prompt, prompt_metrics = await optimize_prompt(db, dry_run)
        cycle = await record_learning_cycle(
            db, "weekly",
            sync_metrics, analysis_metrics, retry_metrics,
            pattern_metrics, prompt_metrics, dry_run
        )
        generate_report(
            "weekly",
            sync_metrics, analysis_metrics, retry_metrics,
            pattern_metrics, prompt_metrics, cycle
        )


async def sync_conversations_for_date(
    db: AsyncSession,
    target_date: datetime,
    dry_run: bool = False
) -> Tuple[List[TrainingConversation], Dict]:
    """
    Sync conversations for a specific date (not days_back from today).

    Args:
        db: Database session
        target_date: The specific date to sync
        dry_run: If True, simulate without changes

    Returns:
        Tuple of (training_conversations, metrics)
    """
    print(f"\n[1/7] SYNCING CONVERSATIONS FOR {target_date.date()}")
    print("=" * 80)

    # Date range: target_date 00:00:00 to 23:59:59
    start_date = target_date.replace(hour=0, minute=0, second=0, microsecond=0)
    end_date = target_date.replace(hour=23, minute=59, second=59, microsecond=999999)
    print(f"Date range: {start_date} to {end_date}")

    # Get conversations from date range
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

    result = await db.execute(query)
    conversations = list(result.scalars().all())
    print(f"Found {len(conversations)} conversations on {target_date.date()}")

    # Filter by message count
    valid_conversations = []
    for conv in conversations:
        msg_result = await db.execute(
            select(func.count(Message.id))
            .where(Message.conversation_id == conv.id)
        )
        msg_count = msg_result.scalar() or 0
        if msg_count >= MIN_MESSAGES:
            valid_conversations.append((conv, msg_count))

    print(f"Found {len(valid_conversations)} with {MIN_MESSAGES}+ messages")

    if dry_run:
        print("\n[DRY RUN] Would sync these conversations")
        return [], {"synced": 0, "updated": 0, "total": len(valid_conversations)}

    # Use the same sync logic as sync_conversations
    training_conversations = []
    synced_count = 0
    updated_count = 0
    import_batch_id = uuid4()

    for conv, msg_count in valid_conversations:
        messages_result = await db.execute(
            select(Message)
            .where(Message.conversation_id == conv.id)
            .order_by(Message.created_at)
        )
        messages = list(messages_result.scalars().all())
        if not messages:
            continue

        customer_phone = conv.customer.phone if conv.customer else None
        last_msg_time = messages[-1].created_at
        first_msg_time = messages[0].created_at

        window_start = last_msg_time - timedelta(days=1)
        window_end = last_msg_time + timedelta(days=1)
        existing_result = await db.execute(
            select(TrainingConversation)
            .where(TrainingConversation.customer_phone == customer_phone)
            .where(TrainingConversation.last_message_at >= window_start)
            .where(TrainingConversation.last_message_at <= window_end)
        )
        existing = existing_result.scalar_one_or_none()

        raw_content = "\n".join([
            f"{'Customer' if m.sender_type.value == 'customer' else 'AI'}: {m.content}"
            for m in messages
        ])

        customer_count = sum(1 for m in messages if m.sender_type.value == 'customer')
        business_count = sum(1 for m in messages if m.sender_type.value != 'customer')
        duration_days = (last_msg_time - first_msg_time).days if first_msg_time and last_msg_time else 0

        attribution = await determine_outcome_with_window(
            db=db,
            customer_id=conv.customer_id if conv.customer else None,
            first_msg_time=first_msg_time,
            last_msg_time=last_msg_time,
            conversation_status=conv.status.value
        )

        if existing:
            existing.raw_content = raw_content[:50000]
            existing.message_count = msg_count
            existing.customer_message_count = customer_count
            existing.business_message_count = business_count
            existing.outcome = attribution["outcome"]
            existing.order_value = attribution["order_value"]
            existing.last_message_at = last_msg_time
            existing.duration_days = duration_days
            existing.order_id = attribution["order_id"]
            existing.order_created_at = attribution["order_created_at"]
            existing.conversion_window_days = attribution["window_days"]
            existing.attributed_value = attribution["order_value"]
            updated_count += 1
            training_conversations.append(existing)
        else:
            training_conv = TrainingConversation(
                id=uuid4(),
                customer_phone=customer_phone,
                import_batch_id=import_batch_id,
                source_file=f"orchestrator_daily_{target_date.strftime('%Y%m%d')}",
                raw_content=raw_content[:50000],
                message_count=msg_count,
                customer_message_count=customer_count,
                business_message_count=business_count,
                first_message_at=first_msg_time,
                last_message_at=last_msg_time,
                duration_days=duration_days,
                outcome=attribution["outcome"],
                order_value=attribution["order_value"],
                order_id=attribution["order_id"],
                order_created_at=attribution["order_created_at"],
                conversion_window_days=attribution["window_days"],
                attributed_value=attribution["order_value"],
                analysis_status=AnalysisStatus.PENDING,
                created_at=datetime.utcnow()
            )
            db.add(training_conv)
            synced_count += 1
            training_conversations.append(training_conv)

    await db.commit()

    print(f"✓ Synced {synced_count} new, updated {updated_count} existing")

    return training_conversations, {
        "synced": synced_count,
        "updated": updated_count,
        "total": len(training_conversations)
    }


async def run_daily(target_date: str, dry_run: bool):
    """Run daily mode - lightweight scoring for a specific date."""
    print("\n" + "=" * 80)
    print("TRAINING ORCHESTRATOR - DAILY MODE")
    print("=" * 80)
    print(f"Target date: {target_date}")
    print(f"Mode: {'DRY RUN' if dry_run else 'PRODUCTION'}")

    # Parse date
    try:
        dt = datetime.strptime(target_date, "%Y-%m-%d")
    except ValueError:
        print(f"Invalid date format: {target_date}. Use YYYY-MM-DD")
        return

    async with async_session_maker() as db:
        sync_metrics = {"synced": 0, "updated": 0, "total": 0}
        analysis_metrics = {"total": 0, "succeeded": 0, "failed": 0, "enqueued": 0}
        retry_metrics = {"attempted": 0, "succeeded": 0, "failed": 0}
        pattern_metrics = {"pages": 0, "created": 0, "reinforced": 0, "deprecated": 0}
        prompt_metrics = {"updated": False}

        # Daily mode: sync specific date, analyze, skip prompt optimization
        conversations, sync_metrics = await sync_conversations_for_date(db, dt, dry_run)
        analyses, analysis_metrics = await analyze_conversations(db, conversations, MAX_RETRIES, dry_run)

        # Skip pattern extraction and prompt optimization for daily
        print("\n[4/7] SKIPPED (daily mode)")
        print("\n[5/7] SKIPPED (daily mode)")

        cycle = await record_learning_cycle(
            db, "daily",
            sync_metrics, analysis_metrics, retry_metrics,
            pattern_metrics, prompt_metrics, dry_run
        )
        generate_report(
            "daily",
            sync_metrics, analysis_metrics, retry_metrics,
            pattern_metrics, prompt_metrics, cycle
        )


async def run_retry(max_age_days: int, batch_size: int, dry_run: bool):
    """Run retry mode - process failed analyses from queue."""
    print("\n" + "=" * 80)
    print("TRAINING ORCHESTRATOR - RETRY MODE")
    print("=" * 80)
    print(f"Max age: {max_age_days} days")
    print(f"Batch size: {batch_size}")
    print(f"Mode: {'DRY RUN' if dry_run else 'PRODUCTION'}")

    async with async_session_maker() as db:
        retry_metrics = await process_retry_queue(db, batch_size, dry_run)

        print(f"\n✓ Retry processing complete")
        print(f"  Attempted: {retry_metrics['attempted']}")
        print(f"  Succeeded: {retry_metrics['succeeded']}")
        print(f"  Failed: {retry_metrics['failed']}")


# ============================================================================
# CLI
# ============================================================================

def parse_args():
    parser = argparse.ArgumentParser(
        description="CarbonCraft Unified Training Orchestrator",
        formatter_class=argparse.RawDescriptionHelpFormatter
    )

    subparsers = parser.add_subparsers(dest="mode", help="Operating mode")

    # Backfill mode
    backfill = subparsers.add_parser("backfill", help="Process all historical data")
    backfill.add_argument("--days", type=int, default=90, help="Days of history to process")
    backfill.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE, help="Batch size")
    backfill.add_argument("--max-retries", type=int, default=MAX_RETRIES, help="Max retries")
    backfill.add_argument("--dry-run", action="store_true", help="Simulate without changes")

    # Weekly mode
    weekly = subparsers.add_parser("weekly", help="Standard weekly learning cycle")
    weekly.add_argument("--days", type=int, default=7, help="Days back to analyze")
    weekly.add_argument("--dry-run", action="store_true", help="Simulate without changes")

    # Daily mode
    daily = subparsers.add_parser("daily", help="Lightweight daily scoring")
    daily.add_argument("--date", type=str, default=datetime.utcnow().strftime("%Y-%m-%d"),
                       help="Target date (YYYY-MM-DD)")
    daily.add_argument("--dry-run", action="store_true", help="Simulate without changes")

    # Retry mode
    retry = subparsers.add_parser("retry", help="Process failed analyses")
    retry.add_argument("--max-age-days", type=int, default=7, help="Max age of retries")
    retry.add_argument("--batch-size", type=int, default=10, help="Batch size")
    retry.add_argument("--dry-run", action="store_true", help="Simulate without changes")

    return parser.parse_args()


async def main():
    args = parse_args()

    if not args.mode:
        print("Usage: python scripts/training_orchestrator.py {backfill|weekly|daily|retry} [options]")
        print("Run with --help for more information.")
        return 1

    try:
        if args.mode == "backfill":
            await run_backfill(args.days, args.batch_size, args.max_retries, args.dry_run)
        elif args.mode == "weekly":
            await run_weekly(args.days, args.dry_run)
        elif args.mode == "daily":
            await run_daily(args.date, args.dry_run)
        elif args.mode == "retry":
            await run_retry(args.max_age_days, args.batch_size, args.dry_run)
        return 0
    except Exception as e:
        print(f"\n✗ FATAL ERROR: {e}")
        import traceback
        traceback.print_exc()
        return 1


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    sys.exit(exit_code)
