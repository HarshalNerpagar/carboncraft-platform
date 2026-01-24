#!/usr/bin/env python3
"""
CarbonCraft Comprehensive Learning System Test

Tests the entire self-learning pipeline on production conversations:
1. Small batch (10 conversations)
2. Medium batch (100 conversations)
3. Full dataset (4000+ conversations)

Monitors for errors, performance, and data quality throughout.
"""

import asyncio
import sys
from datetime import datetime, timedelta
from typing import Dict, List

from sqlalchemy import select, func
from sqlalchemy.ext.asyncio import AsyncSession

# Add app to path
sys.path.insert(0, '/app')

from app.core.database import get_async_session
from app.models.training import (
    AnalysisStatus,
    TrainingConversation,
    ConversationAnalysis,
    ExtractedPattern,
    PromptVersion,
    LearningCycle
)
from app.services.teacher_ai_service import TeacherAIService
from app.services.pattern_extraction_service import PatternExtractionService
from app.services.prompt_generator_service import PromptGeneratorService


class LearningSystemTester:
    """Comprehensive testing harness for the learning system."""

    def __init__(self):
        self.results = {
            "test_10": {},
            "test_100": {},
            "test_full": {},
        }

    async def run_all_tests(self):
        """Execute all test batches sequentially."""
        print("=" * 80)
        print("CARBONCRAFT LEARNING SYSTEM - COMPREHENSIVE TEST")
        print("=" * 80)
        print(f"Started: {datetime.utcnow().strftime('%Y-%m-%d %H:%M:%S UTC')}\n")

        # Phase 1: Test on 10 conversations
        print("\n" + "=" * 80)
        print("PHASE 1: SMALL BATCH TEST (10 Conversations)")
        print("=" * 80)
        await self.test_batch(batch_size=10, batch_name="test_10")

        # Phase 2: Test on 100 conversations
        print("\n" + "=" * 80)
        print("PHASE 2: MEDIUM BATCH TEST (100 Conversations)")
        print("=" * 80)
        await self.test_batch(batch_size=100, batch_name="test_100")

        # Phase 3: Full dataset
        print("\n" + "=" * 80)
        print("PHASE 3: FULL DATASET TEST (All Conversations)")
        print("=" * 80)
        await self.test_batch(batch_size=None, batch_name="test_full")

        # Final Report
        self.print_final_report()

    async def test_batch(self, batch_size: int = None, batch_name: str = "test"):
        """Test a specific batch size."""
        async with get_async_session() as db:
            start_time = datetime.utcnow()

            # 1. Get conversations to analyze
            print(f"\n[1/5] Fetching conversations for analysis...")
            conversations = await self.get_pending_conversations(db, limit=batch_size)
            print(f"✓ Found {len(conversations)} conversations to analyze")

            if len(conversations) == 0:
                print("⚠ No pending conversations - marking some as PENDING")
                await self.mark_conversations_pending(db, count=batch_size or 100)
                conversations = await self.get_pending_conversations(db, limit=batch_size)
                print(f"✓ Marked {len(conversations)} conversations as PENDING")

            # 2. Analyze conversations with Teacher AI
            print(f"\n[2/5] Analyzing conversations with Teacher AI...")
            analyses = await self.analyze_conversations(db, conversations)
            print(f"✓ Completed {len(analyses)} analyses")

            # Validate analyses
            ultrathink_count = sum(1 for a in analyses if a.ultrathink_analysis is not None)
            print(f"  - {ultrathink_count}/{len(analyses)} have ULTRATHINK analysis")

            # 3. Extract patterns
            print(f"\n[3/5] Extracting patterns...")
            patterns = await self.extract_patterns(db, analyses)
            print(f"✓ Extracted {len(patterns)} new patterns")

            # 4. Check for prompt optimization
            print(f"\n[4/5] Checking prompt optimization...")
            new_prompt = await self.check_prompt_optimization(db)
            if new_prompt:
                print(f"✓ New prompt version generated: {new_prompt.version}")
            else:
                print("✓ Current prompt is optimal")

            # 5. Validate results
            print(f"\n[5/5] Validating results...")
            validation = await self.validate_results(db, conversations, analyses, patterns)

            end_time = datetime.utcnow()
            duration = (end_time - start_time).total_seconds()

            # Store results
            self.results[batch_name] = {
                "conversations": len(conversations),
                "analyses": len(analyses),
                "ultrathink_count": ultrathink_count,
                "patterns": len(patterns),
                "new_prompt": new_prompt.version if new_prompt else None,
                "duration_seconds": duration,
                "validation": validation,
                "timestamp": start_time.isoformat()
            }

            print(f"\n✅ {batch_name.upper()} COMPLETE in {duration:.1f}s")

    async def get_pending_conversations(
        self,
        db: AsyncSession,
        limit: int = None
    ) -> List[TrainingConversation]:
        """Get conversations pending analysis."""
        query = select(TrainingConversation).where(
            TrainingConversation.analysis_status == AnalysisStatus.PENDING
        )

        if limit:
            query = query.limit(limit)

        result = await db.execute(query)
        return list(result.scalars().all())

    async def mark_conversations_pending(self, db: AsyncSession, count: int):
        """Mark some completed conversations as pending for testing."""
        result = await db.execute(
            select(TrainingConversation)
            .where(TrainingConversation.analysis_status == AnalysisStatus.COMPLETED)
            .limit(count)
        )
        convs = result.scalars().all()

        for conv in convs:
            conv.analysis_status = AnalysisStatus.PENDING

        await db.commit()

    async def analyze_conversations(
        self,
        db: AsyncSession,
        conversations: List[TrainingConversation]
    ) -> List[ConversationAnalysis]:
        """Analyze conversations with Teacher AI."""
        service = TeacherAIService(db)
        analyses = []

        for i, conv in enumerate(conversations, 1):
            try:
                print(f"  [{i}/{len(conversations)}] Analyzing {str(conv.id)[:8]}...", end=" ", flush=True)
                analysis = await service.analyze_conversation(conv.id)
                analyses.append(analysis)
                print(f"✓ ({len(analysis.winning_patterns)} winning, {len(analysis.losing_patterns)} losing)")
            except Exception as e:
                print(f"✗ ERROR: {str(e)[:100]}")
                continue

        return analyses

    async def extract_patterns(
        self,
        db: AsyncSession,
        analyses: List[ConversationAnalysis]
    ) -> List[ExtractedPattern]:
        """Extract patterns from analyses."""
        if not analyses:
            return []

        service = PatternExtractionService(db)
        count = await service.extract_patterns(min_confidence=0.6)

        # Get newly created patterns
        result = await db.execute(
            select(ExtractedPattern)
            .where(ExtractedPattern.is_active == True)
            .order_by(ExtractedPattern.created_at.desc())
            .limit(count)
        )
        return list(result.scalars().all())

    async def check_prompt_optimization(
        self,
        db: AsyncSession
    ) -> PromptVersion:
        """Check if prompt should be optimized."""
        service = PromptGeneratorService(db)
        new_prompt = await service.optimize_student_prompt()
        return new_prompt

    async def validate_results(
        self,
        db: AsyncSession,
        conversations: List[TrainingConversation],
        analyses: List[ConversationAnalysis],
        patterns: List[ExtractedPattern]
    ) -> Dict:
        """Validate the quality of results."""
        validation = {
            "all_conversations_analyzed": len(analyses) == len(conversations),
            "ultrathink_coverage": 0,
            "pattern_quality": 0,
            "errors": []
        }

        # Check ultrathink coverage
        ultrathink_count = sum(1 for a in analyses if a.ultrathink_analysis is not None)
        validation["ultrathink_coverage"] = (ultrathink_count / len(analyses) * 100) if analyses else 0

        # Check pattern quality
        if patterns:
            high_quality = sum(1 for p in patterns if (p.success_rate or 0) >= 0.7)
            validation["pattern_quality"] = (high_quality / len(patterns) * 100)

        # Check for failed analyses
        failed_result = await db.execute(
            select(func.count())
            .select_from(TrainingConversation)
            .where(TrainingConversation.analysis_status == AnalysisStatus.FAILED)
        )
        failed_count = failed_result.scalar()
        if failed_count > 0:
            validation["errors"].append(f"{failed_count} conversations failed analysis")

        return validation

    def print_final_report(self):
        """Print comprehensive final report."""
        print("\n" + "=" * 80)
        print("FINAL COMPREHENSIVE REPORT")
        print("=" * 80)

        for test_name, results in self.results.items():
            if not results:
                continue

            print(f"\n{test_name.upper().replace('_', ' ')}:")
            print(f"  Conversations analyzed: {results['conversations']}")
            print(f"  Analyses created: {results['analyses']}")
            print(f"  ULTRATHINK coverage: {results['ultrathink_count']}/{results['analyses']} ({results['ultrathink_count']/results['analyses']*100:.1f}%)")
            print(f"  Patterns extracted: {results['patterns']}")
            print(f"  New prompt version: {results['new_prompt'] or 'None'}")
            print(f"  Duration: {results['duration_seconds']:.1f}s")
            print(f"  Validation:")
            print(f"    - Ultrathink coverage: {results['validation']['ultrathink_coverage']:.1f}%")
            print(f"    - Pattern quality: {results['validation']['pattern_quality']:.1f}%")
            if results['validation']['errors']:
                print(f"    - Errors: {', '.join(results['validation']['errors'])}")

        print("\n" + "=" * 80)
        print("TEST COMPLETE")
        print("=" * 80)


async def main():
    """Run comprehensive tests."""
    tester = LearningSystemTester()
    await tester.run_all_tests()


if __name__ == "__main__":
    asyncio.run(main())
