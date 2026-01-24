"""
CarbonCraft AI System - Hard Negative Service

Service for managing hard negatives (ULTRATHINK+ Step 7).
Hard negatives are plausible-but-failing responses used for contrastive learning.

Key Features:
- Extract hard negatives from conversation analyses
- Generate synthetic hard negatives for patterns
- Get contrastive pairs for training
- Track usage and effectiveness
"""

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

import structlog
from sqlalchemy import select, func, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.hard_negative import HardNegative, FailureType
from app.models.training import ConversationAnalysis, ExtractedPattern
from app.services.claude_cli_wrapper import get_claude_opus

logger = structlog.get_logger(__name__)


# Prompt for generating synthetic hard negatives
GENERATE_HARD_NEGATIVES_PROMPT = """You are an expert at generating HARD NEGATIVES for AI training.

CONTEXT:
You're analyzing a successful sales pattern from CarbonCraft (premium metal card business in India).
Your task is to generate {count} PLAUSIBLE BUT FAILING responses that could have been given instead.

PATTERN DETAILS:
- Type: {pattern_type}
- Trigger Phrases: {trigger_phrases}
- Correct Response: {correct_response}
- Why It Works: {why_effective}

REQUIREMENTS FOR HARD NEGATIVES:
1. Each response must LOOK reasonable at first glance
2. Each must have a SUBTLE flaw that would cause failure
3. The flaw should NOT be obvious - it should require sales expertise to spot
4. Include variety in failure types: timing, tone, assumptions, missed signals

FAILURE TYPES:
- timing_error: Response at wrong point (too early/late)
- tone_mismatch: Wrong emotional register (too formal/casual/pushy)
- assumption_error: Assumed something incorrectly about customer
- missed_signal: Missed an important customer cue
- over_selling: Too aggressive, pushy, sales-y
- language_mismatch: Wrong language level (Hindi/English mix wrong)

Respond in JSON format:
{{
  "hard_negatives": [
    {{
      "negative_response": "The plausible-but-failing response in Hindi/Hinglish",
      "why_fails": "Detailed explanation of the subtle flaw",
      "failure_type": "timing_error|tone_mismatch|assumption_error|missed_signal|over_selling|language_mismatch",
      "plausibility_score": 0.85,
      "contrastiveness_score": 0.6
    }}
  ]
}}"""


class HardNegativeService:
    """
    Service for managing hard negatives for contrastive learning.

    Hard negatives teach the AI what NOT to do by providing examples
    that look correct but would fail for subtle reasons.
    """

    def __init__(self, db: AsyncSession):
        """
        Initialize Hard Negative service.

        Args:
            db: Async database session
        """
        self.db = db
        self.claude = get_claude_opus()

    async def extract_hard_negatives_from_analysis(
        self,
        analysis: ConversationAnalysis
    ) -> List[HardNegative]:
        """
        Extract hard negatives from a conversation analysis.

        Reads the step7_hard_negatives field and creates HardNegative records.

        Args:
            analysis: ConversationAnalysis with hard_negatives field populated

        Returns:
            List of created HardNegative records
        """
        hard_negatives = []

        if not analysis.hard_negatives:
            logger.debug(
                "No hard negatives in analysis",
                analysis_id=str(analysis.id)
            )
            return hard_negatives

        for neg_data in analysis.hard_negatives:
            hard_neg = HardNegative(
                analysis_id=analysis.id,
                negative_response=neg_data.get("negative_response", ""),
                why_fails=neg_data.get("why_fails", ""),
                failure_type=neg_data.get("failure_type"),
                trigger_context=neg_data.get("trigger_context"),
                correct_response=neg_data.get("correct_alternative"),
                plausibility_score=neg_data.get("plausibility_score", 0.7),
                contrastiveness_score=neg_data.get("contrastiveness_score", 0.5),
            )
            self.db.add(hard_neg)
            hard_negatives.append(hard_neg)

        await self.db.commit()

        logger.info(
            "Extracted hard negatives from analysis",
            analysis_id=str(analysis.id),
            count=len(hard_negatives)
        )

        return hard_negatives

    async def generate_synthetic_hard_negatives(
        self,
        pattern: ExtractedPattern,
        count: int = 5
    ) -> List[HardNegative]:
        """
        Generate synthetic hard negatives for a pattern using Claude.

        Uses the pattern's successful response to generate plausible-but-failing
        alternatives for contrastive training.

        Args:
            pattern: The ExtractedPattern to generate negatives for
            count: Number of hard negatives to generate (default 5)

        Returns:
            List of created HardNegative records
        """
        prompt = GENERATE_HARD_NEGATIVES_PROMPT.format(
            count=count,
            pattern_type=pattern.pattern_type,
            trigger_phrases=", ".join(pattern.trigger_phrases or []),
            correct_response=pattern.response_template or "",
            why_effective=pattern.why_effective or pattern.description or ""
        )

        try:
            result = await self.claude.prompt_json(prompt, max_tokens=4000)
        except Exception as e:
            logger.error(
                "Failed to generate hard negatives",
                pattern_id=str(pattern.id),
                error=str(e)
            )
            return []

        hard_negatives = []
        for neg_data in result.get("hard_negatives", []):
            hard_neg = HardNegative(
                pattern_id=pattern.id,
                negative_response=neg_data.get("negative_response", ""),
                why_fails=neg_data.get("why_fails", ""),
                failure_type=neg_data.get("failure_type"),
                trigger_context=", ".join(pattern.trigger_phrases or []),
                correct_response=pattern.response_template,
                plausibility_score=neg_data.get("plausibility_score", 0.7),
                contrastiveness_score=neg_data.get("contrastiveness_score", 0.5),
            )
            self.db.add(hard_neg)
            hard_negatives.append(hard_neg)

        await self.db.commit()

        # Update pattern's hard_negative_examples field
        pattern.hard_negative_examples = [
            {
                "negative": hn.negative_response,
                "why_fails": hn.why_fails,
                "failure_type": hn.failure_type
            }
            for hn in hard_negatives
        ]
        await self.db.commit()

        logger.info(
            "Generated synthetic hard negatives",
            pattern_id=str(pattern.id),
            count=len(hard_negatives)
        )

        return hard_negatives

    async def get_contrastive_pairs(
        self,
        pattern_type: Optional[str] = None,
        failure_type: Optional[str] = None,
        limit: int = 10
    ) -> List[Dict[str, Any]]:
        """
        Get contrastive pairs for training.

        Returns pairs of (negative, positive) responses with explanations.

        Args:
            pattern_type: Optional filter by pattern type
            failure_type: Optional filter by failure type
            limit: Maximum number of pairs to return

        Returns:
            List of contrastive pair dictionaries
        """
        query = select(HardNegative).where(
            HardNegative.is_active == True,
            HardNegative.correct_response.isnot(None)
        )

        if failure_type:
            query = query.where(HardNegative.failure_type == failure_type)

        if pattern_type:
            query = query.join(ExtractedPattern).where(
                ExtractedPattern.pattern_type == pattern_type
            )

        query = query.order_by(
            HardNegative.plausibility_score.desc()
        ).limit(limit)

        result = await self.db.execute(query)
        hard_negatives = list(result.scalars().all())

        pairs = []
        for hn in hard_negatives:
            pairs.append(hn.to_contrastive_pair())
            # Increment usage counter
            hn.used_in_training_count += 1

        await self.db.commit()

        return pairs

    async def get_hard_negatives(
        self,
        limit: int = 50,
        pattern_type: Optional[str] = None,
        failure_type: Optional[str] = None,
        min_plausibility: float = 0.0
    ) -> List[HardNegative]:
        """
        Get hard negatives with optional filters.

        Args:
            limit: Maximum results
            pattern_type: Filter by pattern type
            failure_type: Filter by failure type
            min_plausibility: Minimum plausibility score

        Returns:
            List of HardNegative records
        """
        query = select(HardNegative).where(
            HardNegative.is_active == True,
            HardNegative.plausibility_score >= min_plausibility
        )

        if failure_type:
            query = query.where(HardNegative.failure_type == failure_type)

        if pattern_type:
            query = query.join(ExtractedPattern).where(
                ExtractedPattern.pattern_type == pattern_type
            )

        query = query.order_by(
            HardNegative.created_at.desc()
        ).limit(limit)

        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def get_failure_type_stats(self) -> Dict[str, int]:
        """
        Get statistics on failure types.

        Returns:
            Dict mapping failure type to count
        """
        result = await self.db.execute(
            select(
                HardNegative.failure_type,
                func.count(HardNegative.id)
            ).where(
                HardNegative.is_active == True
            ).group_by(
                HardNegative.failure_type
            )
        )

        return {row[0]: row[1] for row in result.all() if row[0]}


# Convenience function
async def extract_hard_negatives_from_analysis(
    db: AsyncSession,
    analysis: ConversationAnalysis
) -> List[HardNegative]:
    """Convenience function to extract hard negatives from an analysis."""
    service = HardNegativeService(db)
    return await service.extract_hard_negatives_from_analysis(analysis)


async def get_contrastive_pairs(
    db: AsyncSession,
    pattern_type: Optional[str] = None,
    limit: int = 10
) -> List[Dict[str, Any]]:
    """Convenience function to get contrastive training pairs."""
    service = HardNegativeService(db)
    return await service.get_contrastive_pairs(pattern_type=pattern_type, limit=limit)
