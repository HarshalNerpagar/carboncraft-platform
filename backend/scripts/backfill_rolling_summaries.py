"""
Backfill Rolling Summaries Script

Generates missing rolling summaries for conversations using Anthropic API.
Processes conversations that have NULL or empty summary_text.

Usage:
    # Process all missing summaries
    docker exec carboncraft_backend python scripts/backfill_rolling_summaries.py

    # Process specific batch size
    docker exec carboncraft_backend python scripts/backfill_rolling_summaries.py --batch-size 50

    # Test with sample
    docker exec carboncraft_backend python scripts/backfill_rolling_summaries.py --sample 10

    # Skip rate limiting (use with caution)
    docker exec carboncraft_backend python scripts/backfill_rolling_summaries.py --no-rate-limit

Rate Limiting:
    - Default: 2 second sleep between summaries
    - Anthropic rate limit: 50 requests/min (API tier 1)
    - This script processes ~30 summaries/minute safely

Progress Tracking:
    - Logs every 10 conversations
    - Shows success/failure count
    - Saves progress (can resume if interrupted)
"""

import asyncio
import json
import logging
import sys
from datetime import datetime
from pathlib import Path
from typing import Dict, Any, Optional, List

# Add parent directory to path
sys.path.insert(0, str(Path(__file__).parent.parent))

from anthropic import AsyncAnthropic
from sqlalchemy import select, func, or_
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession
from sqlalchemy.orm import sessionmaker, selectinload

from app.core.config import settings
from app.models import Conversation, RollingSummary, Message

logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)


class SummaryGenerator:
    """Generates conversation summaries using Anthropic API."""

    SYSTEM_PROMPT = """You are analyzing WhatsApp conversations for CarbonCraft, a premium metal card customization business.

Your task is to generate a structured rolling summary of each conversation.

Return ONLY a valid JSON object with this exact structure:
{
  "summary_text": "2-3 sentence summary of conversation progress",
  "customer_intent": "purchase_inquiry|pricing_question|process_question|support|complaint|follow_up",
  "interested_products": ["matte_black", "glossy", "gold", "rose_gold", "nfc_card", "custom"],
  "mentioned_objections": ["price", "trust", "safety", "timing", "nfc", "process"],
  "stage": "inquiry|qualification|objection|closing|converted|lost"
}

Do not include markdown formatting or any text outside the JSON object."""

    def __init__(self, rate_limit_delay: float = 2.0):
        """
        Initialize summary generator.

        Args:
            rate_limit_delay: Seconds to sleep between API calls
        """
        self.rate_limit_delay = rate_limit_delay
        self.total_processed = 0
        self.total_success = 0
        self.total_failed = 0

        # Initialize Anthropic client
        api_key = settings.anthropic_api_key or settings.claude_api_key
        if not api_key:
            raise ValueError("ANTHROPIC_API_KEY or CLAUDE_API_KEY must be set")

        self.client = AsyncAnthropic(api_key=api_key)

    def _format_messages(self, messages: List[Message]) -> str:
        """Format messages for Claude prompt."""
        formatted = []
        for msg in messages:
            sender = msg.sender_type.value.upper()
            content = msg.content
            timestamp = msg.created_at.strftime("%Y-%m-%d %H:%M")
            formatted.append(f"[{timestamp}] {sender}: {content}")
        return "\n".join(formatted)

    async def generate_summary(self, conversation: Conversation, messages: List[Message]) -> Optional[Dict[str, Any]]:
        """
        Generate summary using Anthropic API.

        Args:
            conversation: Conversation object
            messages: List of messages in conversation

        Returns:
            Dictionary with summary data or None if failed
        """
        if not messages:
            logger.warning(f"Conversation {conversation.id} has no messages, skipping")
            return None

        # Format messages for prompt
        messages_text = self._format_messages(messages)
        user_prompt = f"Analyze this conversation:\n\n{messages_text}"

        try:
            # Call Anthropic API
            response = await self.client.messages.create(
                model="claude-3-5-sonnet-20241022",
                max_tokens=1024,
                system=self.SYSTEM_PROMPT,
                messages=[
                    {"role": "user", "content": user_prompt}
                ]
            )

            # Extract text content
            content = response.content[0].text if response.content else ""

            # Parse JSON response (strip markdown code blocks if present)
            content = content.strip()
            if content.startswith("```json"):
                content = content[7:]
            if content.startswith("```"):
                content = content[3:]
            if content.endswith("```"):
                content = content[:-3]
            content = content.strip()

            try:
                summary_data = json.loads(content)
            except json.JSONDecodeError as e:
                logger.error(f"Failed to parse Claude response for {conversation.id}: {e}")
                logger.debug(f"Raw output: {content[:200]}")
                return None

            # Validate required fields
            required_fields = ['summary_text', 'customer_intent', 'stage']
            if not all(field in summary_data for field in required_fields):
                logger.error(f"Missing required fields in summary for {conversation.id}")
                logger.debug(f"Got fields: {list(summary_data.keys())}")
                return None

            # Ensure arrays exist (default to empty)
            summary_data.setdefault('interested_products', [])
            summary_data.setdefault('mentioned_objections', [])

            return summary_data

        except Exception as e:
            logger.error(f"Unexpected error generating summary for {conversation.id}: {e}")
            return None

    async def apply_rate_limit(self):
        """Apply rate limiting delay."""
        if self.rate_limit_delay > 0:
            await asyncio.sleep(self.rate_limit_delay)


async def backfill_summaries(
    batch_size: int = 100,
    sample_size: Optional[int] = None,
    rate_limit_delay: float = 2.0
):
    """
    Backfill missing rolling summaries.

    Args:
        batch_size: Number of conversations to fetch per database query
        sample_size: If set, only process this many conversations (for testing)
        rate_limit_delay: Seconds to sleep between API calls (0 to disable)
    """
    # Create async engine
    engine = create_async_engine(
        settings.database_url,
        echo=False,
        pool_size=5,
        max_overflow=10
    )

    async_session = sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False
    )

    generator = SummaryGenerator(rate_limit_delay=rate_limit_delay)

    async with async_session() as db:
        # Count conversations needing summaries
        count_stmt = (
            select(func.count(Conversation.id))
            .join(RollingSummary, Conversation.id == RollingSummary.conversation_id, isouter=True)
            .where(
                or_(
                    RollingSummary.id.is_(None),
                    RollingSummary.summary_text.is_(None),
                    RollingSummary.summary_text == ''
                )
            )
        )
        result = await db.execute(count_stmt)
        total_count = result.scalar()

        logger.info(f"Found {total_count} conversations needing summaries")

        if total_count == 0:
            logger.info("All conversations already have summaries!")
            return

        # Limit to sample size if specified
        process_count = min(sample_size, total_count) if sample_size else total_count

        logger.info(f"Processing {process_count} conversations...")

        # Process in batches
        offset = 0

        while offset < process_count:
            # Fetch batch
            stmt = (
                select(Conversation)
                .join(RollingSummary, Conversation.id == RollingSummary.conversation_id, isouter=True)
                .where(
                    or_(
                        RollingSummary.id.is_(None),
                        RollingSummary.summary_text.is_(None),
                        RollingSummary.summary_text == ''
                    )
                )
                .options(
                    selectinload(Conversation.messages),
                    selectinload(Conversation.rolling_summary)
                )
                .limit(batch_size)
                .offset(offset)
            )

            result = await db.execute(stmt)
            conversations = result.scalars().all()

            if not conversations:
                break

            logger.info(f"Processing batch {offset}-{offset + len(conversations)} of {process_count}")

            # Process each conversation
            for conv in conversations:
                try:
                    # Get messages
                    messages = conv.messages

                    if not messages:
                        logger.warning(f"Conversation {conv.id} has no messages, skipping")
                        generator.total_failed += 1
                        continue

                    # Generate summary
                    summary_data = await generator.generate_summary(conv, messages)

                    if not summary_data:
                        logger.error(f"Failed to generate summary for {conv.id}")
                        generator.total_failed += 1
                        continue

                    # Update or create rolling summary
                    if conv.rolling_summary:
                        # Update existing
                        rolling_summary = conv.rolling_summary
                        rolling_summary.summary_text = summary_data['summary_text']
                        rolling_summary.customer_intent = summary_data['customer_intent']
                        rolling_summary.interested_products = summary_data['interested_products']
                        rolling_summary.mentioned_objections = summary_data['mentioned_objections']
                        rolling_summary.stage = summary_data['stage']
                        rolling_summary.messages_summarized = len(messages)
                        rolling_summary.last_message_id = messages[-1].id if messages else None
                        rolling_summary.updated_at = datetime.utcnow()
                    else:
                        # Create new
                        rolling_summary = RollingSummary(
                            conversation_id=conv.id,
                            summary_text=summary_data['summary_text'],
                            customer_intent=summary_data['customer_intent'],
                            interested_products=summary_data['interested_products'],
                            mentioned_objections=summary_data['mentioned_objections'],
                            stage=summary_data['stage'],
                            messages_summarized=len(messages),
                            last_message_id=messages[-1].id if messages else None
                        )
                        db.add(rolling_summary)

                    # Commit individual conversation (allows resuming if interrupted)
                    await db.commit()

                    generator.total_success += 1
                    generator.total_processed += 1

                    # Log progress every 10 conversations
                    if generator.total_processed % 10 == 0:
                        success_rate = (generator.total_success / generator.total_processed) * 100
                        logger.info(
                            f"Progress: {generator.total_processed}/{process_count} "
                            f"(Success: {generator.total_success}, Failed: {generator.total_failed}, "
                            f"Rate: {success_rate:.1f}%)"
                        )

                    # Apply rate limiting
                    await generator.apply_rate_limit()

                except Exception as e:
                    logger.error(f"Failed to process conversation {conv.id}: {e}")
                    generator.total_failed += 1
                    generator.total_processed += 1
                    await db.rollback()
                    continue

            offset += batch_size

            # Break if we've reached sample size
            if sample_size and offset >= sample_size:
                break

    # Final summary
    logger.info("\n" + "="*60)
    logger.info("BACKFILL COMPLETE")
    logger.info("="*60)
    logger.info(f"Total Processed: {generator.total_processed}")
    logger.info(f"Successful: {generator.total_success}")
    logger.info(f"Failed: {generator.total_failed}")
    if generator.total_processed > 0:
        success_rate = (generator.total_success / generator.total_processed) * 100
        logger.info(f"Success Rate: {success_rate:.1f}%")
    logger.info("="*60)

    await engine.dispose()


async def verify_summaries():
    """Verify that summaries were created correctly."""
    engine = create_async_engine(
        settings.database_url,
        echo=False
    )

    async_session = sessionmaker(
        engine,
        class_=AsyncSession,
        expire_on_commit=False
    )

    async with async_session() as db:
        # Count conversations with summaries
        with_summary = await db.execute(
            select(func.count(RollingSummary.id)).where(
                RollingSummary.summary_text.isnot(None),
                RollingSummary.summary_text != ''
            )
        )
        with_count = with_summary.scalar()

        # Count total conversations
        total = await db.execute(select(func.count(Conversation.id)))
        total_count = total.scalar()

        # Count missing summaries
        missing = await db.execute(
            select(func.count(Conversation.id))
            .join(RollingSummary, Conversation.id == RollingSummary.conversation_id, isouter=True)
            .where(
                or_(
                    RollingSummary.id.is_(None),
                    RollingSummary.summary_text.is_(None),
                    RollingSummary.summary_text == ''
                )
            )
        )
        missing_count = missing.scalar()

        logger.info("\n" + "="*60)
        logger.info("SUMMARY VERIFICATION")
        logger.info("="*60)
        logger.info(f"Total Conversations: {total_count}")
        logger.info(f"With Summaries: {with_count} ({with_count/total_count*100:.1f}%)")
        logger.info(f"Missing Summaries: {missing_count}")
        logger.info("="*60)

        # Sample a few summaries to check quality
        stmt = (
            select(RollingSummary)
            .where(
                RollingSummary.summary_text.isnot(None),
                RollingSummary.summary_text != ''
            )
            .limit(3)
        )
        result = await db.execute(stmt)
        samples = result.scalars().all()

        if samples:
            logger.info("\nSample Summaries:")
            logger.info("-" * 60)
            for i, sample in enumerate(samples, 1):
                logger.info(f"\nSample {i}:")
                logger.info(f"  Summary: {sample.summary_text[:100]}...")
                logger.info(f"  Intent: {sample.customer_intent}")
                logger.info(f"  Stage: {sample.stage}")
                logger.info(f"  Products: {sample.interested_products}")
                logger.info(f"  Objections: {sample.mentioned_objections}")
                logger.info(f"  Messages Summarized: {sample.messages_summarized}")

    await engine.dispose()


if __name__ == "__main__":
    import argparse

    parser = argparse.ArgumentParser(description="Backfill rolling summaries using Claude CLI")
    parser.add_argument(
        "--mode",
        choices=["backfill", "verify"],
        default="backfill",
        help="Operation mode: backfill (generate summaries), verify (check status)"
    )
    parser.add_argument(
        "--batch-size",
        type=int,
        default=100,
        help="Number of conversations to fetch per database query (default: 100)"
    )
    parser.add_argument(
        "--sample",
        type=int,
        default=None,
        help="Process only this many conversations (for testing)"
    )
    parser.add_argument(
        "--no-rate-limit",
        action="store_true",
        help="Disable rate limiting (use with caution!)"
    )
    parser.add_argument(
        "--rate-limit-delay",
        type=float,
        default=2.0,
        help="Seconds to sleep between API calls (default: 2.0)"
    )

    args = parser.parse_args()

    start_time = datetime.now()

    if args.mode == "backfill":
        rate_limit = 0 if args.no_rate_limit else args.rate_limit_delay

        logger.info("="*60)
        logger.info("ROLLING SUMMARY BACKFILL")
        logger.info("="*60)
        logger.info(f"Batch Size: {args.batch_size}")
        logger.info(f"Sample Size: {args.sample or 'All'}")
        logger.info(f"Rate Limit: {rate_limit}s between calls")
        logger.info("="*60 + "\n")

        asyncio.run(backfill_summaries(
            batch_size=args.batch_size,
            sample_size=args.sample,
            rate_limit_delay=rate_limit
        ))
    elif args.mode == "verify":
        logger.info("Verifying rolling summaries...")
        asyncio.run(verify_summaries())

    elapsed = (datetime.now() - start_time).total_seconds()
    logger.info(f"\nCompleted in {elapsed:.1f} seconds")
