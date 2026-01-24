#!/usr/bin/env python3
"""
CarbonCraft Teacher AI Analysis - CLI Script

Runs Teacher AI (Claude CLI) analysis on conversations to extract patterns
and optimize the Student AI prompt. Pure $0 cost implementation using Claude Code CLI.

Features:
- Analyze specific conversations by ID
- Analyze top-N best/worst performing conversations
- Batch processing with progress tracking
- Dry-run mode for testing
- Extract patterns from analyses
- Optimize Student AI prompt
- Full pipeline execution

Usage:
    # Analyze specific conversations
    docker exec -it carboncraft_backend python scripts/run_teacher_analysis.py \
        --conversation-ids 123e4567-e89b-12d3-a456-426614174000,456e7890-e89b-12d3-a456-426614174001

    # Analyze top 10 converted conversations
    docker exec -it carboncraft_backend python scripts/run_teacher_analysis.py \
        --top-n 10 --outcome converted

    # Analyze worst 5 lost conversations
    docker exec -it carboncraft_backend python scripts/run_teacher_analysis.py \
        --top-n 5 --outcome lost

    # Dry run (test without actually running Claude CLI)
    docker exec -it carboncraft_backend python scripts/run_teacher_analysis.py \
        --top-n 3 --dry-run

    # Run full pipeline: analyze + extract patterns + optimize prompt
    docker exec -it carboncraft_backend python scripts/run_teacher_analysis.py \
        --top-n 20 --full-pipeline

    # Extract patterns only (from already analyzed conversations)
    docker exec -it carboncraft_backend python scripts/run_teacher_analysis.py \
        --extract-patterns

    # Optimize prompt only
    docker exec -it carboncraft_backend python scripts/run_teacher_analysis.py \
        --optimize-prompt

Requirements:
- Claude Code CLI installed and available in PATH
- Database with TrainingConversation records
- Run inside Docker container for correct dependencies

Author: CarbonCraft AI Team
Cost: $0 (uses Claude Code CLI only)
"""

import argparse
import asyncio
import sys
import uuid
from datetime import datetime
from pathlib import Path
from typing import List, Optional

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from app.core.database import async_session_maker
from app.models.training import (
    AnalysisStatus,
    ConversationAnalysis,
    ConversationOutcome,
    TrainingConversation,
)
from app.services.teacher_ai_service import (
    TeacherAIService,
    analyze_conversation_cli,
    extract_patterns_cli,
    optimize_prompt_cli,
)
from app.services.claude_cli_wrapper import get_claude_opus


# ============================================================================
# PROGRESS TRACKING
# ============================================================================

class ProgressTracker:
    """Simple progress tracker for batch operations"""

    def __init__(self, total: int, task_name: str = "Processing"):
        self.total = total
        self.current = 0
        self.task_name = task_name
        self.start_time = datetime.now()
        self.errors = []
        self.successes = []

    def update(self, increment: int = 1, status: str = ""):
        """Update progress and display"""
        self.current += increment
        percentage = (self.current / self.total * 100) if self.total > 0 else 0

        # Calculate ETA
        elapsed = (datetime.now() - self.start_time).total_seconds()
        if self.current > 0:
            avg_time_per_item = elapsed / self.current
            remaining_items = self.total - self.current
            eta_seconds = avg_time_per_item * remaining_items
            eta_str = f"{int(eta_seconds // 60)}m {int(eta_seconds % 60)}s"
        else:
            eta_str = "calculating..."

        # Progress bar
        bar_length = 40
        filled = int(bar_length * self.current / self.total) if self.total > 0 else 0
        bar = "█" * filled + "░" * (bar_length - filled)

        print(
            f"\r{self.task_name}: [{bar}] {self.current}/{self.total} "
            f"({percentage:.1f}%) | ETA: {eta_str} | {status}",
            end="",
            flush=True
        )

    def add_success(self, item_id: str, message: str = ""):
        """Track successful operation"""
        self.successes.append({"id": item_id, "message": message})

    def add_error(self, item_id: str, error: str):
        """Track error"""
        self.errors.append({"id": item_id, "error": str(error)})

    def finish(self):
        """Display final summary"""
        print()  # New line after progress bar
        print("-" * 80)
        print(f"✓ {self.task_name} complete!")
        print(f"  Total: {self.total}")
        print(f"  Successful: {len(self.successes)}")
        print(f"  Failed: {len(self.errors)}")
        print(f"  Duration: {(datetime.now() - self.start_time).total_seconds():.1f}s")

        if self.errors:
            print(f"\n✗ Errors ({len(self.errors)}):")
            for err in self.errors[:5]:  # Show first 5 errors
                print(f"  - {err['id']}: {err['error'][:100]}")
            if len(self.errors) > 5:
                print(f"  ... and {len(self.errors) - 5} more errors")


# ============================================================================
# CONVERSATION SELECTION
# ============================================================================

async def get_conversations_by_ids(
    db: AsyncSession,
    conversation_ids: List[uuid.UUID]
) -> List[TrainingConversation]:
    """
    Fetch conversations by specific IDs.

    Args:
        db: Database session
        conversation_ids: List of conversation UUIDs

    Returns:
        List of TrainingConversation records
    """
    result = await db.execute(
        select(TrainingConversation)
        .where(TrainingConversation.id.in_(conversation_ids))
    )
    conversations = list(result.scalars().all())

    print(f"Found {len(conversations)}/{len(conversation_ids)} conversations")
    return conversations


async def get_top_n_conversations(
    db: AsyncSession,
    n: int,
    outcome: Optional[ConversationOutcome] = None,
    only_unanalyzed: bool = True
) -> List[TrainingConversation]:
    """
    Fetch top N conversations based on criteria.

    Args:
        db: Database session
        n: Number of conversations to fetch
        outcome: Filter by outcome (converted/lost/pending/support)
        only_unanalyzed: Only fetch conversations not yet analyzed

    Returns:
        List of TrainingConversation records
    """
    query = select(TrainingConversation)

    # Filter by outcome
    if outcome:
        query = query.where(TrainingConversation.outcome == outcome)

    # Filter by analysis status
    if only_unanalyzed:
        query = query.where(TrainingConversation.analysis_status == AnalysisStatus.PENDING)

    # Order by value: converted with high order value first, then lost, then others
    if outcome == ConversationOutcome.CONVERTED:
        query = query.order_by(TrainingConversation.order_value.desc().nullslast())
    elif outcome == ConversationOutcome.LOST:
        # For lost conversations, prefer recent ones
        query = query.order_by(TrainingConversation.last_message_at.desc().nullslast())
    else:
        # Default: most recent first
        query = query.order_by(TrainingConversation.created_at.desc())

    query = query.limit(n)

    result = await db.execute(query)
    conversations = list(result.scalars().all())

    print(f"Found {len(conversations)} conversations")
    if outcome:
        print(f"  Outcome: {outcome.value}")
    if only_unanalyzed:
        print(f"  Status: unanalyzed only")

    return conversations


# ============================================================================
# ANALYSIS OPERATIONS
# ============================================================================

async def analyze_conversations(
    db: AsyncSession,
    conversations: List[TrainingConversation],
    dry_run: bool = False
) -> List[ConversationAnalysis]:
    """
    Analyze multiple conversations with progress tracking.

    Args:
        db: Database session
        conversations: List of conversations to analyze
        dry_run: If True, skip actual analysis and just simulate

    Returns:
        List of ConversationAnalysis records created
    """
    if not conversations:
        print("No conversations to analyze")
        return []

    print(f"\n{'[DRY RUN] ' if dry_run else ''}Analyzing {len(conversations)} conversations...")
    print("=" * 80)

    progress = ProgressTracker(len(conversations), "Analysis")
    analyses = []

    for i, conv in enumerate(conversations, 1):
        # Display current conversation info
        outcome_str = conv.outcome.value if conv.outcome else "unknown"
        value_str = f"₹{conv.order_value:,.0f}" if conv.order_value else "N/A"
        status = f"{outcome_str} | {value_str} | {conv.customer_phone or 'N/A'}"

        progress.update(0, status)  # Update status without incrementing

        if dry_run:
            # Simulate analysis
            print(f"\n  [{i}/{len(conversations)}] DRY RUN: Would analyze {conv.id}")
            print(f"    Phone: {conv.customer_phone}")
            print(f"    Outcome: {outcome_str}")
            print(f"    Order value: {value_str}")
            print(f"    Messages: {conv.message_count}")
            progress.add_success(str(conv.id), "Simulated")
        else:
            try:
                # Actual analysis
                analysis = await analyze_conversation_cli(db, conv.id)
                analyses.append(analysis)
                progress.add_success(
                    str(conv.id),
                    f"{len(analysis.winning_patterns)} patterns"
                )
            except Exception as e:
                progress.add_error(str(conv.id), str(e))
                print(f"\n  ✗ Error analyzing {conv.id}: {e}")
                continue

        progress.update(1)

    progress.finish()
    return analyses


async def batch_analyze(
    conversation_ids: Optional[List[str]] = None,
    top_n: Optional[int] = None,
    outcome: Optional[str] = None,
    dry_run: bool = False
) -> None:
    """
    Main batch analysis function.

    Args:
        conversation_ids: Specific conversation IDs to analyze
        top_n: Number of top conversations to analyze
        outcome: Filter by outcome (converted/lost/pending/support)
        dry_run: If True, simulate without actual analysis
    """
    async with async_session_maker() as db:
        # Determine which conversations to analyze
        if conversation_ids:
            # Analyze specific IDs
            uuids = [uuid.UUID(cid) for cid in conversation_ids]
            conversations = await get_conversations_by_ids(db, uuids)
        elif top_n:
            # Analyze top N
            outcome_enum = ConversationOutcome(outcome) if outcome else None
            conversations = await get_top_n_conversations(
                db,
                n=top_n,
                outcome=outcome_enum,
                only_unanalyzed=True
            )
        else:
            print("Error: Must specify either --conversation-ids or --top-n")
            sys.exit(1)

        if not conversations:
            print("No conversations found matching criteria")
            return

        # Run analysis
        analyses = await analyze_conversations(db, conversations, dry_run=dry_run)

        # Summary
        if not dry_run and analyses:
            print("\n" + "=" * 80)
            print("ANALYSIS SUMMARY")
            print("=" * 80)

            # Calculate aggregate stats
            total_winning = sum(len(a.winning_patterns or []) for a in analyses)
            total_losing = sum(len(a.losing_patterns or []) for a in analyses)
            total_recommendations = sum(len(a.training_recommendations or []) for a in analyses)

            avg_trust = sum(a.trust_score or 0 for a in analyses) / len(analyses)
            avg_handling = sum(a.handling_quality or 0 for a in analyses) / len(analyses)

            print(f"Conversations analyzed: {len(analyses)}")
            print(f"Total winning patterns: {total_winning}")
            print(f"Total losing patterns: {total_losing}")
            print(f"Total training recommendations: {total_recommendations}")
            print(f"Average trust score: {avg_trust:.2f}")
            print(f"Average handling quality: {avg_handling:.2f}")


# ============================================================================
# PATTERN EXTRACTION
# ============================================================================

async def extract_patterns(min_confidence: float = 0.6, dry_run: bool = False) -> None:
    """
    Extract patterns from analyzed conversations.

    Args:
        min_confidence: Minimum confidence threshold (0.0-1.0)
        dry_run: If True, simulate without actual extraction
    """
    print(f"\n{'[DRY RUN] ' if dry_run else ''}Extracting patterns...")
    print(f"Minimum confidence: {min_confidence}")
    print("=" * 80)

    if dry_run:
        print("DRY RUN: Would extract patterns from analyzed conversations")
        print("  - Consolidate patterns across conversations")
        print("  - Identify novel patterns")
        print("  - Reinforce existing patterns")
        print("  - Detect conflicts")
        return

    async with async_session_maker() as db:
        try:
            count = await extract_patterns_cli(db, min_confidence)
            print(f"\n✓ Extracted {count} new patterns!")

        except Exception as e:
            print(f"✗ Error extracting patterns: {e}")
            import traceback
            traceback.print_exc()


# ============================================================================
# PROMPT OPTIMIZATION
# ============================================================================

async def optimize_prompt(dry_run: bool = False) -> None:
    """
    Optimize the Student AI prompt based on patterns.

    Args:
        dry_run: If True, simulate without actual optimization
    """
    print(f"\n{'[DRY RUN] ' if dry_run else ''}Optimizing Student AI prompt...")
    print("=" * 80)

    if dry_run:
        print("DRY RUN: Would optimize Student AI prompt")
        print("  - Analyze current prompt performance")
        print("  - Incorporate new patterns")
        print("  - Generate new prompt version")
        return

    async with async_session_maker() as db:
        try:
            # Get performance data from database
            result = await db.execute(
                select(TrainingConversation)
                .where(TrainingConversation.analysis_status == AnalysisStatus.COMPLETED)
            )
            all_analyzed = list(result.scalars().all())

            if not all_analyzed:
                print("No analyzed conversations found. Run analysis first.")
                return

            # Calculate performance metrics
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
                "avg_satisfaction": 4.0,  # Placeholder
                "common_failures": [
                    "Price objections not handled well",
                    "Trust concerns not addressed",
                    "Delivery timeline questions unclear"
                ],
                "problem_patterns": []
            }

            print(f"\nPerformance metrics:")
            print(f"  Conversations: {len(all_analyzed)}")
            print(f"  Converted: {len(converted)}")
            print(f"  Lost: {len(lost)}")
            print(f"  Conversion rate: {conversion_rate:.1f}%")

            new_prompt = await optimize_prompt_cli(db, performance_data)

            if new_prompt:
                print(f"\n✓ New prompt version created: {new_prompt.version}")
                print(f"  Change type: {new_prompt.version_type}")
                print(f"  Summary: {new_prompt.change_summary}")
                print(f"\n  Reasoning: {new_prompt.generation_reasoning}")
            else:
                print("\n✓ Current prompt is optimal, no update needed")

        except Exception as e:
            print(f"✗ Error optimizing prompt: {e}")
            import traceback
            traceback.print_exc()


# ============================================================================
# FULL PIPELINE
# ============================================================================

async def run_full_pipeline(
    conversation_ids: Optional[List[str]] = None,
    top_n: Optional[int] = None,
    outcome: Optional[str] = None,
    dry_run: bool = False
) -> None:
    """
    Run full Teacher AI pipeline: analyze → extract → optimize.

    Args:
        conversation_ids: Specific conversation IDs
        top_n: Number of top conversations
        outcome: Filter by outcome
        dry_run: Simulate without actual execution
    """
    print("\n" + "=" * 80)
    print("FULL TEACHER AI PIPELINE")
    print("=" * 80)

    # Step 1: Analyze conversations
    print("\n[1/3] ANALYZE CONVERSATIONS")
    await batch_analyze(
        conversation_ids=conversation_ids,
        top_n=top_n,
        outcome=outcome,
        dry_run=dry_run
    )

    # Step 2: Extract patterns
    print("\n[2/3] EXTRACT PATTERNS")
    await extract_patterns(min_confidence=0.6, dry_run=dry_run)

    # Step 3: Optimize prompt
    print("\n[3/3] OPTIMIZE PROMPT")
    await optimize_prompt(dry_run=dry_run)

    print("\n" + "=" * 80)
    print("✓ FULL PIPELINE COMPLETE")
    print("=" * 80)


# ============================================================================
# CLI ARGUMENT PARSING
# ============================================================================

def parse_args():
    """Parse command-line arguments"""
    parser = argparse.ArgumentParser(
        description="CarbonCraft Teacher AI Analysis CLI",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog=__doc__
    )

    # Input selection
    input_group = parser.add_mutually_exclusive_group()
    input_group.add_argument(
        "--conversation-ids",
        type=str,
        help="Comma-separated list of conversation UUIDs to analyze"
    )
    input_group.add_argument(
        "--top-n",
        type=int,
        help="Analyze top N conversations (by outcome and value)"
    )

    # Filters
    parser.add_argument(
        "--outcome",
        type=str,
        choices=["converted", "lost", "pending", "support"],
        help="Filter conversations by outcome (use with --top-n)"
    )

    # Operations
    parser.add_argument(
        "--extract-patterns",
        action="store_true",
        help="Extract patterns from already analyzed conversations"
    )
    parser.add_argument(
        "--optimize-prompt",
        action="store_true",
        help="Optimize Student AI prompt based on patterns"
    )
    parser.add_argument(
        "--full-pipeline",
        action="store_true",
        help="Run full pipeline: analyze + extract + optimize"
    )

    # Options
    parser.add_argument(
        "--min-confidence",
        type=float,
        default=0.6,
        help="Minimum confidence for pattern extraction (0.0-1.0, default: 0.6)"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Simulate operations without actually running Claude CLI"
    )
    parser.add_argument(
        "--test-cli",
        action="store_true",
        help="Test if Claude CLI is available"
    )

    return parser.parse_args()


# ============================================================================
# CLI TESTING
# ============================================================================

async def test_claude_cli():
    """Test if Claude CLI is available and working"""
    print("Testing Claude CLI availability...")
    print("=" * 80)

    try:
        cli = get_claude_opus()
        print(f"✓ Claude CLI is available at: {cli.claude_path}")

        # Test simple query
        print("\nTesting simple query: 'What is 2+2?'")
        response = await cli.prompt(
            "What is 2+2? Respond with just the number.",
            max_tokens=100
        )
        print(f"Response: {response[:200]}")
        print("\n✓ Claude CLI is working correctly!")

    except Exception as e:
        print(f"\n✗ Error: {e}")
        print("\nClaude CLI may not be installed or configured correctly.")
        print("Install: https://claude.ai/download")
        import traceback
        traceback.print_exc()


# ============================================================================
# MAIN
# ============================================================================

async def main():
    """Main entry point"""
    args = parse_args()

    # Test CLI if requested
    if args.test_cli:
        await test_claude_cli()
        return

    # Extract patterns only
    if args.extract_patterns:
        await extract_patterns(
            min_confidence=args.min_confidence,
            dry_run=args.dry_run
        )
        return

    # Optimize prompt only
    if args.optimize_prompt:
        await optimize_prompt(dry_run=args.dry_run)
        return

    # Full pipeline
    if args.full_pipeline:
        await run_full_pipeline(
            conversation_ids=args.conversation_ids.split(",") if args.conversation_ids else None,
            top_n=args.top_n,
            outcome=args.outcome,
            dry_run=args.dry_run
        )
        return

    # Regular analysis
    if args.conversation_ids or args.top_n:
        await batch_analyze(
            conversation_ids=args.conversation_ids.split(",") if args.conversation_ids else None,
            top_n=args.top_n,
            outcome=args.outcome,
            dry_run=args.dry_run
        )
        return

    # No operation specified
    print("Error: No operation specified")
    print("Use --help for usage information")
    sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
