#!/usr/bin/env python3
"""
Test script for LLM Judge Service

Tests the Claude CLI-based conversation quality scoring system.

Usage:
    docker exec -it carboncraft_backend python scripts/test_llm_judge.py
"""

import asyncio
import sys
from datetime import datetime, timedelta
from pathlib import Path

# Add parent directory to path for imports
sys.path.insert(0, str(Path(__file__).parent.parent))

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import async_session_maker
from app.models import Conversation, ConversationStatus
from app.services.llm_judge_service import llm_judge_service


async def test_single_conversation():
    """Test scoring a single conversation."""
    print("\n" + "="*80)
    print("TEST 1: Score a Single Conversation")
    print("="*80)

    async with async_session_maker() as db:
        # Find a recent closed conversation
        result = await db.execute(
            select(Conversation)
            .where(Conversation.status == ConversationStatus.CLOSED)
            .order_by(Conversation.started_at.desc())
            .limit(1)
        )
        conversation = result.scalar_one_or_none()

        if not conversation:
            print("❌ No closed conversations found")
            return

        print(f"\nScoring conversation: {conversation.id}")
        print(f"Customer: {conversation.customer_id}")
        print(f"Messages: {len(conversation.messages)}")
        print(f"Status: {conversation.status.value}")

        # Score the conversation
        score = await llm_judge_service.score_conversation(
            db=db,
            conversation_id=conversation.id,
            force_rescore=True
        )

        if score:
            print("\n✅ Scoring successful!")
            print(f"\nScores:")
            print(f"  Helpfulness:          {score.helpfulness_score}/10")
            print(f"  Product Knowledge:    {score.product_knowledge_score}/10")
            print(f"  Objection Handling:   {score.objection_handling_score}/10")
            print(f"  Closing Effectiveness: {score.closing_effectiveness_score}/10")
            print(f"  Overall:              {score.overall_score:.1f}/10")
            print(f"\nRationale:")
            print("-" * 80)
            print(score.rationale)
            print("-" * 80)
        else:
            print("❌ Scoring failed")


async def test_batch_scoring():
    """Test batch scoring of multiple conversations."""
    print("\n" + "="*80)
    print("TEST 2: Batch Score Multiple Conversations")
    print("="*80)

    async with async_session_maker() as db:
        # Find 5 recent closed conversations
        result = await db.execute(
            select(Conversation)
            .where(Conversation.status == ConversationStatus.CLOSED)
            .order_by(Conversation.started_at.desc())
            .limit(5)
        )
        conversations = result.scalars().all()

        if not conversations:
            print("❌ No closed conversations found")
            return

        print(f"\nFound {len(conversations)} conversations to score")

        conversation_ids = [c.id for c in conversations]

        # Batch score with max 2 concurrent
        scores = await llm_judge_service.score_conversations_batch(
            db=db,
            conversation_ids=conversation_ids,
            force_rescore=True,
            max_concurrent=2
        )

        print(f"\n✅ Scored {len(scores)}/{len(conversations)} conversations")

        # Display summary
        if scores:
            print("\nSummary:")
            print("-" * 80)
            avg_helpfulness = sum(s.helpfulness_score for s in scores) / len(scores)
            avg_product = sum(s.product_knowledge_score for s in scores) / len(scores)
            avg_objection = sum(s.objection_handling_score for s in scores) / len(scores)
            avg_closing = sum(s.closing_effectiveness_score for s in scores) / len(scores)
            avg_overall = sum(s.overall_score for s in scores) / len(scores)

            print(f"  Avg Helpfulness:          {avg_helpfulness:.1f}/10")
            print(f"  Avg Product Knowledge:    {avg_product:.1f}/10")
            print(f"  Avg Objection Handling:   {avg_objection:.1f}/10")
            print(f"  Avg Closing Effectiveness: {avg_closing:.1f}/10")
            print(f"  Avg Overall:              {avg_overall:.1f}/10")
            print("-" * 80)


async def test_get_existing_score():
    """Test retrieving existing score."""
    print("\n" + "="*80)
    print("TEST 3: Retrieve Existing Score")
    print("="*80)

    async with async_session_maker() as db:
        # Find a conversation that has been scored
        result = await db.execute(
            select(Conversation)
            .join(Conversation.rubric_scores)
            .limit(1)
        )
        conversation = result.scalar_one_or_none()

        if not conversation:
            print("❌ No scored conversations found")
            return

        print(f"\nRetrieving score for conversation: {conversation.id}")

        # Get existing score
        score = await llm_judge_service.get_conversation_score(
            db=db,
            conversation_id=conversation.id
        )

        if score:
            print("✅ Score retrieved successfully!")
            print(f"\nOverall Score: {score.overall_score:.1f}/10")
            print(f"Scored At: {score.scored_at}")
        else:
            print("❌ Score retrieval failed")


async def test_average_scores():
    """Test calculating average scores for a date range."""
    print("\n" + "="*80)
    print("TEST 4: Calculate Average Scores")
    print("="*80)

    async with async_session_maker() as db:
        # Get averages for last 7 days
        end_date = datetime.utcnow()
        start_date = end_date - timedelta(days=7)

        print(f"\nCalculating averages from {start_date.date()} to {end_date.date()}")

        averages = await llm_judge_service.get_average_scores_by_date_range(
            db=db,
            start_date=start_date,
            end_date=end_date
        )

        print("\n✅ Averages calculated!")
        print("-" * 80)
        print(f"  Total Scored: {averages['total_scored']}")
        print(f"  Avg Helpfulness:          {averages['avg_helpfulness']:.1f}/10")
        print(f"  Avg Product Knowledge:    {averages['avg_product_knowledge']:.1f}/10")
        print(f"  Avg Objection Handling:   {averages['avg_objection_handling']:.1f}/10")
        print(f"  Avg Closing:              {averages['avg_closing']:.1f}/10")
        print(f"  Avg Overall:              {averages['avg_overall']:.1f}/10")
        print("-" * 80)


async def main():
    """Run all tests."""
    print("\n" + "="*80)
    print("LLM Judge Service Test Suite")
    print("="*80)

    try:
        # Test 1: Single conversation scoring
        await test_single_conversation()

        # Test 2: Batch scoring (commented out to save time)
        # await test_batch_scoring()

        # Test 3: Get existing score
        await test_get_existing_score()

        # Test 4: Calculate averages
        await test_average_scores()

        print("\n" + "="*80)
        print("✅ All tests completed!")
        print("="*80 + "\n")

    except Exception as e:
        print(f"\n❌ Test failed with error: {e}")
        import traceback
        traceback.print_exc()
        sys.exit(1)


if __name__ == "__main__":
    asyncio.run(main())
