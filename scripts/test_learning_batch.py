#!/usr/bin/env python3
"""Quick test script for learning system - tests on N conversations."""

import asyncio
import sys
from datetime import datetime

# Add app to path
sys.path.insert(0, '/app')

from sqlalchemy import select
from app.core.database import get_async_session
from app.models.training import AnalysisStatus, TrainingConversation, ConversationAnalysis
from app.services.teacher_ai_service import TeacherAIService


async def test_learning_batch(batch_size: int = 10):
    """Test learning system on a batch of conversations."""
    print(f"\nTesting learning system on {batch_size} conversations...")
    print("=" * 80)

    async with get_async_session() as db:
        # Get or create pending conversations
        result = await db.execute(
            select(TrainingConversation)
            .where(TrainingConversation.analysis_status == AnalysisStatus.PENDING)
            .limit(batch_size)
        )
        pending = list(result.scalars().all())

        if len(pending) < batch_size:
            print(f"Only {len(pending)} pending - marking some completed as pending...")
            result2 = await db.execute(
                select(TrainingConversation)
                .where(TrainingConversation.analysis_status == AnalysisStatus.COMPLETED)
                .limit(batch_size - len(pending))
            )
            to_mark = list(result2.scalars().all())
            for conv in to_mark:
                conv.analysis_status = AnalysisStatus.PENDING
            await db.commit()
            pending.extend(to_mark)

        print(f"\nAnalyzing {len(pending)} conversations...")

        # Analyze with Teacher AI
        service = TeacherAIService(db)
        results = {
            "success": 0,
            "failed": 0,
            "ultrathink": 0,
            "winning_patterns": 0,
            "losing_patterns": 0
        }

        for i, conv in enumerate(pending, 1):
            try:
                print(f"[{i}/{len(pending)}] {str(conv.id)[:8]}...", end=" ", flush=True)
                analysis = await service.analyze_conversation(conv.id)

                results["success"] += 1
                if analysis.ultrathink_analysis:
                    results["ultrathink"] += 1
                results["winning_patterns"] += len(analysis.winning_patterns or [])
                results["losing_patterns"] += len(analysis.losing_patterns or [])

                print(f"✓ (W:{len(analysis.winning_patterns or [])} L:{len(analysis.losing_patterns or [])} U:{'✓' if analysis.ultrathink_analysis else '✗'})")

            except Exception as e:
                results["failed"] += 1
                print(f"✗ ERROR: {str(e)[:80]}")

        # Print results
        print("\n" + "=" * 80)
        print("RESULTS:")
        print(f"  Success: {results['success']}/{len(pending)}")
        print(f"  Failed: {results['failed']}/{len(pending)}")
        print(f"  ULTRATHINK coverage: {results['ultrathink']}/{results['success']} ({results['ultrathink']/results['success']*100:.1f}%)" if results['success'] > 0 else "  ULTRATHINK coverage: 0%")
        print(f"  Total winning patterns: {results['winning_patterns']}")
        print(f"  Total losing patterns: {results['losing_patterns']}")
        print("=" * 80)

        return results


if __name__ == "__main__":
    batch_size = int(sys.argv[1]) if len(sys.argv) > 1 else 10
    asyncio.run(test_learning_batch(batch_size))
