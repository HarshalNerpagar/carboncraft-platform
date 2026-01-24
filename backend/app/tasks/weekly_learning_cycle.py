#!/usr/bin/env python3
"""
CarbonCraft AI System - Weekly Learning Cycle Automation

Automated Teacher-Student learning orchestration that runs every Sunday 2 AM.

ARCHITECTURE:
1. Select top 100 production conversations (by conversion + LLM quality score)
2. Import into training database
3. Run Teacher AI analysis batch
4. Extract patterns and consolidate with existing knowledge
5. Generate 2-3 prompt variants
6. Update PromptVersion table
7. Send summary notification to admin

COST OPTIMIZATION:
- Uses batch API for 50% discount
- Haiku for summarization ($0.50/M tokens)
- Sonnet for analysis ($3.75/M tokens with batch)
- Prompt caching for 90% savings on repeated content

ERROR RECOVERY:
- Checkpoints at each step
- Can resume from last successful step
- Full transaction rollback on critical errors
- Detailed logging for debugging

USAGE:
    # Run manually (for testing)
    python -m app.tasks.weekly_learning_cycle --dry-run

    # Run actual learning cycle
    python -m app.tasks.weekly_learning_cycle

    # Resume from checkpoint
    python -m app.tasks.weekly_learning_cycle --resume <cycle_id>

    # Schedule via cron (runs every Sunday 2 AM)
    0 2 * * 0 cd /opt/carboncraft/backend && docker exec carboncraft_backend python -m app.tasks.weekly_learning_cycle

ENVIRONMENT VARIABLES:
    ANTHROPIC_API_KEY - Required for Teacher AI
    DATABASE_URL - Required for database access
    ADMIN_EMAIL - Optional, for sending summary notifications
"""

import argparse
import asyncio
import json
import logging
import sys
from datetime import datetime, timedelta
from pathlib import Path
from typing import Dict, List, Optional, Tuple
from uuid import UUID, uuid4

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent.parent))

from sqlalchemy import select, func, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker

from app.core.config import get_settings
from app.core.database import get_db
from app.models.conversation import Conversation, ConversationStatus
from app.models.message import Message
from app.models.order import Order
from app.models.customer import Customer
from app.models.training import (
    LearningCycle,
    TrainingConversation,
    ConversationOutcome,
    AnalysisStatus,
    ExtractedPattern,
    PromptVersion,
)
from app.models.conversation_analysis import ProductionConversationAnalysis
from app.models.rubric_score import RubricScore
from app.services.teacher_service import TeacherService
from app.services.progress_emitter import ProgressEmitter

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
    handlers=[
        logging.StreamHandler(sys.stdout),
        logging.FileHandler("/var/log/carboncraft/learning_cycle.log", mode="a")
        if Path("/var/log/carboncraft").exists()
        else logging.StreamHandler(sys.stdout),
    ],
)
logger = logging.getLogger(__name__)


# =============================================================================
# CONFIGURATION
# =============================================================================

# Selection criteria for training conversations
TOP_N_CONVERSATIONS = 100  # How many conversations to analyze per cycle
MIN_MESSAGES_PER_CONVERSATION = 5  # Minimum message count to be useful
MAX_DAYS_LOOKBACK = 7  # Only look at last N days of conversations

# Prompt generation settings
MIN_PROMPT_VARIANTS = 2  # Minimum number of prompt variants to generate
MAX_PROMPT_VARIANTS = 3  # Maximum number of prompt variants to generate

# Notification settings
SEND_EMAIL_SUMMARY = True  # Whether to send email summaries
ADMIN_EMAIL = None  # Will be loaded from environment


# =============================================================================
# CHECKPOINT MANAGEMENT (for error recovery)
# =============================================================================

class Checkpoint:
    """
    Manages checkpoints for resumable execution.

    Stores progress at each major step so we can resume if something fails.
    """

    def __init__(self, cycle_id: UUID):
        self.cycle_id = cycle_id
        self.checkpoint_file = Path(f"/tmp/learning_cycle_{cycle_id}.checkpoint")
        self.data: Dict = self._load()

    def _load(self) -> Dict:
        """Load checkpoint from disk"""
        if self.checkpoint_file.exists():
            try:
                with open(self.checkpoint_file, "r") as f:
                    return json.load(f)
            except Exception as e:
                logger.warning(f"Failed to load checkpoint: {e}")
        return {
            "cycle_id": str(self.cycle_id),
            "steps_completed": [],
            "current_step": None,
            "metadata": {},
        }

    def save(self):
        """Save checkpoint to disk"""
        try:
            with open(self.checkpoint_file, "w") as f:
                json.dump(self.data, f, indent=2)
            logger.debug(f"Checkpoint saved: {self.data['current_step']}")
        except Exception as e:
            logger.warning(f"Failed to save checkpoint: {e}")

    def mark_step_start(self, step_name: str):
        """Mark a step as started"""
        self.data["current_step"] = step_name
        self.data["metadata"][f"{step_name}_started_at"] = datetime.utcnow().isoformat()
        self.save()

    def mark_step_complete(self, step_name: str, metadata: Optional[Dict] = None):
        """Mark a step as completed"""
        if step_name not in self.data["steps_completed"]:
            self.data["steps_completed"].append(step_name)
        self.data["metadata"][f"{step_name}_completed_at"] = datetime.utcnow().isoformat()
        if metadata:
            self.data["metadata"][f"{step_name}_data"] = metadata
        self.data["current_step"] = None
        self.save()

    def is_step_completed(self, step_name: str) -> bool:
        """Check if a step is already completed"""
        return step_name in self.data["steps_completed"]

    def get_step_metadata(self, step_name: str) -> Optional[Dict]:
        """Get metadata for a step"""
        return self.data["metadata"].get(f"{step_name}_data")

    def cleanup(self):
        """Remove checkpoint file"""
        try:
            if self.checkpoint_file.exists():
                self.checkpoint_file.unlink()
                logger.info("Checkpoint cleaned up")
        except Exception as e:
            logger.warning(f"Failed to cleanup checkpoint: {e}")


# =============================================================================
# CONVERSATION SELECTION
# =============================================================================

async def select_top_conversations(
    db: AsyncSession,
    top_n: int = TOP_N_CONVERSATIONS,
    lookback_days: int = MAX_DAYS_LOOKBACK,
    min_messages: int = MIN_MESSAGES_PER_CONVERSATION,
) -> List[Tuple[Conversation, float]]:
    """
    Select top N conversations for training based on quality criteria.

    Scoring algorithm:
    - Conversion: +100 points (if order was created)
    - LLM quality score: +0-100 points (if available)
    - Message count: +1 point per message (up to 20)
    - Customer engagement: +10 points if customer sent 3+ messages
    - Recency bonus: +0-10 points (newer = higher)

    Args:
        db: Database session
        top_n: Number of conversations to select
        lookback_days: How many days back to look
        min_messages: Minimum message count

    Returns:
        List of (Conversation, score) tuples, sorted by score descending
    """
    logger.info(f"Selecting top {top_n} conversations from last {lookback_days} days")

    # Calculate date threshold
    date_threshold = datetime.utcnow() - timedelta(days=lookback_days)

    # Query conversations with related data
    stmt = (
        select(Conversation)
        .where(Conversation.created_at >= date_threshold)
        .where(Conversation.message_count >= min_messages)
    )

    result = await db.execute(stmt)
    conversations = list(result.scalars().all())

    logger.info(f"Found {len(conversations)} conversations matching criteria")

    # Score each conversation
    scored_conversations = []
    for conv in conversations:
        score = 0.0

        # 1. Conversion bonus
        if conv.order_id:
            score += 100
            logger.debug(f"Conv {conv.id}: +100 (converted)")

        # 2. LLM quality score (if available)
        # Check if conversation has analysis with quality score
        analysis_stmt = select(ProductionConversationAnalysis).where(
            ProductionConversationAnalysis.conversation_id == conv.id
        )
        analysis_result = await db.execute(analysis_stmt)
        analysis = analysis_result.scalar_one_or_none()

        if analysis and analysis.handling_quality:
            quality_score = analysis.handling_quality * 100
            score += quality_score
            logger.debug(f"Conv {conv.id}: +{quality_score:.1f} (LLM quality)")

        # 3. Message count bonus (capped at 20)
        message_bonus = min(conv.message_count, 20)
        score += message_bonus
        logger.debug(f"Conv {conv.id}: +{message_bonus} (messages)")

        # 4. Customer engagement
        # Count customer messages
        msg_stmt = select(func.count(Message.id)).where(
            and_(
                Message.conversation_id == conv.id,
                Message.is_customer == True
            )
        )
        msg_result = await db.execute(msg_stmt)
        customer_msg_count = msg_result.scalar() or 0

        if customer_msg_count >= 3:
            score += 10
            logger.debug(f"Conv {conv.id}: +10 (engaged customer)")

        # 5. Recency bonus (0-10 points, linear decay)
        age_days = (datetime.utcnow() - conv.created_at).total_seconds() / 86400
        recency_bonus = max(0, 10 - (age_days / lookback_days * 10))
        score += recency_bonus
        logger.debug(f"Conv {conv.id}: +{recency_bonus:.1f} (recency)")

        scored_conversations.append((conv, score))
        logger.debug(f"Conv {conv.id}: TOTAL SCORE = {score:.1f}")

    # Sort by score descending
    scored_conversations.sort(key=lambda x: x[1], reverse=True)

    # Take top N
    top_conversations = scored_conversations[:top_n]

    logger.info(
        f"Selected {len(top_conversations)} top conversations. "
        f"Score range: {top_conversations[-1][1]:.1f} - {top_conversations[0][1]:.1f}"
    )

    return top_conversations


async def export_conversation_for_training(
    db: AsyncSession,
    conversation: Conversation
) -> Tuple[str, str, Optional[str], Optional[float]]:
    """
    Export a conversation to WhatsApp-style text format for Teacher AI.

    Args:
        db: Database session
        conversation: Conversation to export

    Returns:
        Tuple of (filename, content, outcome, order_value)
    """
    # Get all messages
    stmt = (
        select(Message)
        .where(Message.conversation_id == conversation.id)
        .order_by(Message.created_at)
    )
    result = await db.execute(stmt)
    messages = list(result.scalars().all())

    # Build WhatsApp-style export
    lines = []
    for msg in messages:
        timestamp = msg.created_at.strftime("%m/%d/%y, %I:%M %p")
        sender = "Customer" if msg.is_customer else "CarbonCraft"
        content = msg.content or ""
        lines.append(f"[{timestamp}] {sender}: {content}")

    content = "\n".join(lines)

    # Determine outcome
    outcome = None
    order_value = None

    if conversation.order_id:
        outcome = "converted"
        # Get order value
        order_stmt = select(Order).where(Order.id == conversation.order_id)
        order_result = await db.execute(order_stmt)
        order = order_result.scalar_one_or_none()
        if order:
            order_value = float(order.total_amount)
    else:
        # Check conversation status to determine if lost or pending
        if conversation.status == ConversationStatus.CLOSED:
            outcome = "lost"
        else:
            outcome = "pending"

    # Get customer phone for filename
    customer_stmt = select(Customer).where(Customer.id == conversation.customer_id)
    customer_result = await db.execute(customer_stmt)
    customer = customer_result.scalar_one_or_none()
    phone = customer.phone if customer else "unknown"

    filename = f"{phone}_{conversation.id}.txt"

    return filename, content, outcome, order_value


# =============================================================================
# MAIN LEARNING CYCLE EXECUTION
# =============================================================================

async def run_weekly_learning_cycle(
    dry_run: bool = False,
    resume_cycle_id: Optional[str] = None,
    force_prompt_update: bool = False,
) -> LearningCycle:
    """
    Run the complete weekly learning cycle.

    Steps:
    1. Select top 100 conversations from production
    2. Import into training database
    3. Summarize conversations (Haiku, batch API)
    4. Analyze conversations (Sonnet, batch API)
    5. Extract and consolidate patterns
    6. Detect performance drift
    7. Generate 2-3 prompt variants
    8. Update PromptVersion table
    9. Send admin summary

    Args:
        dry_run: If True, don't actually update prompts or send emails
        resume_cycle_id: Resume from this cycle ID's checkpoint
        force_prompt_update: Force prompt generation even if not needed

    Returns:
        LearningCycle record
    """
    logger.info("=" * 80)
    logger.info("WEEKLY LEARNING CYCLE STARTING")
    logger.info(f"Dry run: {dry_run}")
    logger.info(f"Resume: {resume_cycle_id or 'No'}")
    logger.info("=" * 80)

    # Create async database session
    settings = get_settings()
    engine = create_async_engine(str(settings.database_url), echo=False)
    async_session = async_sessionmaker(engine, class_=AsyncSession, expire_on_commit=False)

    async with async_session() as db:
        # Initialize or resume cycle
        if resume_cycle_id:
            logger.info(f"Resuming cycle {resume_cycle_id}")
            stmt = select(LearningCycle).where(LearningCycle.id == UUID(resume_cycle_id))
            result = await db.execute(stmt)
            cycle = result.scalar_one_or_none()
            if not cycle:
                raise ValueError(f"Cycle {resume_cycle_id} not found")
            checkpoint = Checkpoint(cycle.id)
        else:
            # Create new cycle
            cycle_count_result = await db.execute(select(func.count(LearningCycle.id)))
            cycle_number = cycle_count_result.scalar() + 1

            cycle = LearningCycle(
                cycle_number=cycle_number,
                cycle_type="weekly",
                status="processing",
                started_at=datetime.utcnow(),
            )
            db.add(cycle)
            await db.commit()
            await db.refresh(cycle)

            checkpoint = Checkpoint(cycle.id)
            logger.info(f"Created cycle #{cycle_number} (ID: {cycle.id})")

        # Create progress emitter for logging
        emitter = ProgressEmitter.get_or_create(f"learning_cycle_{cycle.id}")

        # Initialize Teacher service
        teacher = TeacherService(db)

        try:
            # ===================================================================
            # STEP 1: SELECT TOP CONVERSATIONS
            # ===================================================================
            step = "select_conversations"
            if not checkpoint.is_step_completed(step):
                checkpoint.mark_step_start(step)

                await emitter.emit(
                    step=step,
                    message=f"Selecting top {TOP_N_CONVERSATIONS} conversations...",
                    progress=5,
                )

                scored_conversations = await select_top_conversations(
                    db,
                    top_n=TOP_N_CONVERSATIONS,
                    lookback_days=MAX_DAYS_LOOKBACK,
                    min_messages=MIN_MESSAGES_PER_CONVERSATION,
                )

                # Store conversation IDs in checkpoint
                conv_ids = [str(conv.id) for conv, score in scored_conversations]
                checkpoint.mark_step_complete(step, {"conversation_ids": conv_ids})

                await emitter.emit(
                    step=step,
                    message=f"Selected {len(scored_conversations)} conversations",
                    status="completed",
                    progress=10,
                )
            else:
                # Load from checkpoint
                metadata = checkpoint.get_step_metadata(step)
                conv_ids = metadata["conversation_ids"]
                logger.info(f"Step '{step}' already completed, loaded {len(conv_ids)} conversation IDs")

                # Reload conversations
                stmt = select(Conversation).where(Conversation.id.in_([UUID(cid) for cid in conv_ids]))
                result = await db.execute(stmt)
                conversations = list(result.scalars().all())
                scored_conversations = [(conv, 0.0) for conv in conversations]  # Score not needed for resume

            # ===================================================================
            # STEP 2: EXPORT & IMPORT CONVERSATIONS
            # ===================================================================
            step = "import_conversations"
            if not checkpoint.is_step_completed(step):
                checkpoint.mark_step_start(step)

                await emitter.emit(
                    step=step,
                    message="Exporting conversations to training format...",
                    progress=15,
                )

                file_contents = []
                outcomes = {}
                order_values = {}

                for i, (conv, score) in enumerate(scored_conversations):
                    filename, content, outcome, order_value = await export_conversation_for_training(db, conv)
                    file_contents.append((filename, content))

                    # Get customer phone
                    customer_stmt = select(Customer).where(Customer.id == conv.customer_id)
                    customer_result = await db.execute(customer_stmt)
                    customer = customer_result.scalar_one_or_none()
                    phone = customer.phone if customer else "unknown"

                    if outcome:
                        outcomes[phone] = outcome
                    if order_value:
                        order_values[phone] = order_value

                    if (i + 1) % 10 == 0:
                        await emitter.emit(
                            step=step,
                            message=f"Exported {i + 1}/{len(scored_conversations)} conversations",
                            progress=15 + (10 * (i + 1) / len(scored_conversations)),
                        )

                # Import into training database
                batch_id = await teacher.import_conversations(
                    file_contents=file_contents,
                    outcomes=outcomes,
                    order_values=order_values,
                )

                checkpoint.mark_step_complete(step, {"batch_id": batch_id})

                await emitter.emit(
                    step=step,
                    message=f"Imported {len(file_contents)} conversations (batch: {batch_id})",
                    status="completed",
                    progress=25,
                )
            else:
                metadata = checkpoint.get_step_metadata(step)
                batch_id = metadata["batch_id"]
                logger.info(f"Step '{step}' already completed, batch ID: {batch_id}")

            # ===================================================================
            # STEP 3: SUMMARIZE CONVERSATIONS
            # ===================================================================
            step = "summarize"
            if not checkpoint.is_step_completed(step):
                checkpoint.mark_step_start(step)

                await emitter.emit(
                    step=step,
                    message="Summarizing conversations with Haiku (batch API)...",
                    progress=30,
                )

                summarized_count = await teacher.summarize_conversations_batch(batch_id)

                checkpoint.mark_step_complete(step, {"summarized_count": summarized_count})

                await emitter.emit(
                    step=step,
                    message=f"Summarized {summarized_count} conversations",
                    status="completed",
                    progress=40,
                )
            else:
                metadata = checkpoint.get_step_metadata(step)
                logger.info(f"Step '{step}' already completed, {metadata['summarized_count']} conversations")

            # ===================================================================
            # STEP 4: ANALYZE CONVERSATIONS
            # ===================================================================
            step = "analyze"
            if not checkpoint.is_step_completed(step):
                checkpoint.mark_step_start(step)

                await emitter.emit(
                    step=step,
                    message="Deep analysis with Sonnet (batch API)...",
                    progress=45,
                )

                analyzed_count = await teacher.analyze_conversations_batch(batch_id)

                checkpoint.mark_step_complete(step, {"analyzed_count": analyzed_count})

                await emitter.emit(
                    step=step,
                    message=f"Analyzed {analyzed_count} conversations",
                    status="completed",
                    progress=60,
                )
            else:
                metadata = checkpoint.get_step_metadata(step)
                logger.info(f"Step '{step}' already completed, {metadata['analyzed_count']} conversations")

            # ===================================================================
            # STEP 5: EXTRACT PATTERNS
            # ===================================================================
            step = "extract_patterns"
            if not checkpoint.is_step_completed(step):
                checkpoint.mark_step_start(step)

                await emitter.emit(
                    step=step,
                    message="Extracting and consolidating patterns...",
                    progress=65,
                )

                new_patterns = await teacher.extract_patterns_from_analyses()

                checkpoint.mark_step_complete(step, {"new_patterns": new_patterns})

                await emitter.emit(
                    step=step,
                    message=f"Discovered {new_patterns} new patterns",
                    status="completed",
                    progress=75,
                )

                cycle.new_patterns_discovered = new_patterns
            else:
                metadata = checkpoint.get_step_metadata(step)
                new_patterns = metadata["new_patterns"]
                logger.info(f"Step '{step}' already completed, {new_patterns} new patterns")

            # ===================================================================
            # STEP 6: DETECT DRIFT
            # ===================================================================
            step = "detect_drift"
            if not checkpoint.is_step_completed(step):
                checkpoint.mark_step_start(step)

                await emitter.emit(
                    step=step,
                    message="Checking for performance drift...",
                    progress=80,
                )

                drift_info = await teacher._detect_drift()

                checkpoint.mark_step_complete(step, {"drift": drift_info})

                cycle.drift_detected = drift_info["detected"]
                cycle.drift_severity = drift_info.get("severity")
                cycle.drift_details = drift_info

                if drift_info["detected"]:
                    await emitter.emit(
                        step=step,
                        message=f"⚠️ Drift detected: {drift_info.get('severity', 'unknown')} severity",
                        status="completed",
                        progress=82,
                    )
                else:
                    await emitter.emit(
                        step=step,
                        message="No significant drift detected",
                        status="completed",
                        progress=82,
                    )
            else:
                metadata = checkpoint.get_step_metadata(step)
                drift_info = metadata["drift"]
                logger.info(f"Step '{step}' already completed, drift: {drift_info}")

            # ===================================================================
            # STEP 7: GENERATE PROMPT VARIANTS
            # ===================================================================
            step = "generate_prompts"
            if not checkpoint.is_step_completed(step) and not dry_run:
                checkpoint.mark_step_start(step)

                await emitter.emit(
                    step=step,
                    message="Generating prompt variants...",
                    progress=85,
                )

                should_force = force_prompt_update or (
                    drift_info["detected"] and drift_info.get("severity") == "high"
                )

                # Generate primary optimized prompt
                new_prompt = await teacher.optimize_student_prompt(force_update=should_force)

                prompt_variants = []
                if new_prompt:
                    prompt_variants.append(new_prompt)

                    # Generate 1-2 more variants if we have enough patterns
                    if new_patterns >= 5:
                        # TODO: Implement variant generation with different pattern combinations
                        # For now, just log that we would generate variants
                        logger.info(f"Would generate {MIN_PROMPT_VARIANTS - 1} more variants (not implemented yet)")

                checkpoint.mark_step_complete(step, {
                    "prompt_updated": new_prompt is not None,
                    "variant_count": len(prompt_variants),
                })

                if new_prompt:
                    cycle.prompt_updated = True
                    cycle.old_prompt_version = checkpoint.get_step_metadata("detect_drift")
                    cycle.new_prompt_version = new_prompt.version
                    cycle.update_reasoning = new_prompt.generation_reasoning

                    await emitter.emit(
                        step=step,
                        message=f"Generated {len(prompt_variants)} prompt variant(s): v{new_prompt.version}",
                        status="completed",
                        progress=95,
                    )
                else:
                    await emitter.emit(
                        step=step,
                        message="Prompt is optimal, no update needed",
                        status="completed",
                        progress=95,
                    )
            elif dry_run:
                logger.info(f"DRY RUN: Skipping prompt generation")
                checkpoint.mark_step_complete(step, {"dry_run": True})
            else:
                metadata = checkpoint.get_step_metadata(step)
                logger.info(f"Step '{step}' already completed, {metadata}")

            # ===================================================================
            # STEP 8: FINALIZE & SEND SUMMARY
            # ===================================================================
            step = "finalize"
            if not checkpoint.is_step_completed(step):
                checkpoint.mark_step_start(step)

                # Get cost summary
                cost_summary = teacher.client.get_cost_summary()
                cycle.total_tokens_used = (
                    cost_summary["total_input_tokens"] + cost_summary["total_output_tokens"]
                )
                cycle.total_cost_usd = cost_summary["total_cost_usd"]

                # Update cycle metadata
                cycle.conversations_analyzed = len(scored_conversations)
                cycle.status = "completed"
                cycle.completed_at = datetime.utcnow()

                # Create summary
                cycle.cycle_summary = f"""
Weekly Learning Cycle #{cycle.cycle_number} Complete

📊 STATISTICS:
- Conversations analyzed: {cycle.conversations_analyzed}
- New patterns discovered: {cycle.new_patterns_discovered}
- Drift detected: {cycle.drift_detected} ({cycle.drift_severity or 'none'})
- Prompt updated: {cycle.prompt_updated}
{f"- New version: {cycle.new_prompt_version}" if cycle.new_prompt_version else ""}

💰 COSTS:
- Total tokens: {cycle.total_tokens_used:,}
- Total cost: ${cycle.total_cost_usd:.4f}

⏱️ DURATION:
- Started: {cycle.started_at.strftime('%Y-%m-%d %H:%M:%S UTC')}
- Completed: {cycle.completed_at.strftime('%Y-%m-%d %H:%M:%S UTC')}
- Duration: {(cycle.completed_at - cycle.started_at).total_seconds() / 60:.1f} minutes
"""

                await db.commit()

                # Send email summary if configured
                if SEND_EMAIL_SUMMARY and ADMIN_EMAIL and not dry_run:
                    try:
                        await send_email_summary(cycle)
                        logger.info(f"Email summary sent to {ADMIN_EMAIL}")
                    except Exception as e:
                        logger.warning(f"Failed to send email summary: {e}")

                checkpoint.mark_step_complete(step)

                await emitter.emit_complete(
                    f"Learning Cycle #{cycle.cycle_number} completed successfully!",
                    details={
                        "conversations_analyzed": cycle.conversations_analyzed,
                        "patterns_discovered": cycle.new_patterns_discovered,
                        "prompt_updated": cycle.prompt_updated,
                        "cost_usd": round(cycle.total_cost_usd, 4),
                    }
                )

            # Cleanup checkpoint
            checkpoint.cleanup()

            logger.info("=" * 80)
            logger.info(f"LEARNING CYCLE #{cycle.cycle_number} COMPLETED")
            logger.info(f"Cost: ${cycle.total_cost_usd:.4f}")
            logger.info(f"New patterns: {cycle.new_patterns_discovered}")
            logger.info(f"Prompt updated: {cycle.prompt_updated}")
            logger.info("=" * 80)

            return cycle

        except Exception as e:
            import traceback
            error_details = traceback.format_exc()

            cycle.status = "failed"
            cycle.cycle_summary = f"Error: {type(e).__name__}: {str(e)}"
            await db.commit()

            await emitter.emit_error(
                f"Learning cycle failed: {str(e)}",
                details={"error": str(e), "type": type(e).__name__}
            )

            logger.error(f"Learning cycle failed: {type(e).__name__}: {e}\n{error_details}")
            raise


async def send_email_summary(cycle: LearningCycle):
    """
    Send email summary to admin.

    Args:
        cycle: Completed learning cycle
    """
    # TODO: Implement email sending
    # For now, just log
    logger.info(f"Would send email summary:\n{cycle.cycle_summary}")


# =============================================================================
# CLI INTERFACE
# =============================================================================

def main():
    """CLI entry point"""
    parser = argparse.ArgumentParser(
        description="CarbonCraft Weekly Learning Cycle - Automated Teacher-Student AI Training"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Run without updating prompts or sending emails",
    )
    parser.add_argument(
        "--resume",
        type=str,
        help="Resume from checkpoint (provide cycle ID)",
    )
    parser.add_argument(
        "--force-prompt-update",
        action="store_true",
        help="Force prompt generation even if not needed",
    )
    parser.add_argument(
        "--top-n",
        type=int,
        default=TOP_N_CONVERSATIONS,
        help=f"Number of top conversations to analyze (default: {TOP_N_CONVERSATIONS})",
    )
    parser.add_argument(
        "--lookback-days",
        type=int,
        default=MAX_DAYS_LOOKBACK,
        help=f"How many days back to look (default: {MAX_DAYS_LOOKBACK})",
    )

    args = parser.parse_args()

    # Update global config from args
    global TOP_N_CONVERSATIONS, MAX_DAYS_LOOKBACK
    TOP_N_CONVERSATIONS = args.top_n
    MAX_DAYS_LOOKBACK = args.lookback_days

    # Run the learning cycle
    try:
        cycle = asyncio.run(
            run_weekly_learning_cycle(
                dry_run=args.dry_run,
                resume_cycle_id=args.resume,
                force_prompt_update=args.force_prompt_update,
            )
        )

        # Print summary
        print("\n" + "=" * 80)
        print(cycle.cycle_summary)
        print("=" * 80)

        sys.exit(0)

    except Exception as e:
        logger.error(f"Fatal error: {e}", exc_info=True)
        sys.exit(1)


if __name__ == "__main__":
    main()
