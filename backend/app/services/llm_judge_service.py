"""
CarbonCraft AI System - LLM Judge Service

Uses Claude CLI to score conversation quality on 4 dimensions:
1. Helpfulness (1-10): Useful, actionable information provided
2. Product Knowledge (1-10): Accurate pricing, process, features
3. Objection Handling (1-10): Effectively addressed customer concerns
4. Closing Effectiveness (1-10): Moved customer toward purchase

Architecture:
- Uses subprocess to call `claude` CLI (zero cost)
- Batch processing for efficiency (score multiple conversations at once)
- Detailed rationales for each score (interpretability)
- Stores results in RubricScore model

Cost: $0 (uses Claude CLI, not API)
"""

import asyncio
import json
import logging
import time
from datetime import datetime
from typing import Dict, List, Optional, Tuple
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Conversation, Message, RubricScore, SenderType
from app.services.claude_cli_wrapper import get_claude_opus

logger = logging.getLogger(__name__)

# ============================================================================
# SCORING RUBRIC PROMPT
# ============================================================================

JUDGE_PROMPT_TEMPLATE = """You are an expert conversation quality evaluator for CarbonCraft, India's #1 premium metal card customization business.

BUSINESS CONTEXT:
- Products: Convert plastic debit/credit cards to premium metal cards
- Price Range: ₹2,999 - ₹7,999 (Matte Black ₹2,999, Gold ₹4,999, Rose Gold ₹5,999)
- Process: Customer pays ₹1,000 advance → sends card photo (CVV hidden) → design confirmation → production → final payment → free delivery
- Common Objections: Price too high, trust/safety concerns, delivery timing, card damage risk

YOUR TASK:
Score this conversation on 4 dimensions (1-10 scale) with detailed rationale for each.

CONVERSATION:
{conversation_text}

SCORING DIMENSIONS:

1. HELPFULNESS (1-10)
   - Did the AI provide useful, actionable information?
   - Were responses clear and easy to understand?
   - Did it address the customer's actual questions?
   - Was the tone friendly and supportive?

   1-3: Unhelpful, vague, or confusing responses
   4-6: Somewhat helpful but missing key details
   7-8: Helpful with good information
   9-10: Exceptionally helpful, clear, and thorough

2. PRODUCT KNOWLEDGE (1-10)
   - Accurate pricing information (₹2,999-₹7,999)?
   - Correct process explanation (advance, photo, confirmation)?
   - Accurate delivery information (free Delhivery, 5-7 days)?
   - Correct safety information (never ask CVV/PIN)?

   1-3: Major inaccuracies or missing critical info
   4-6: Some correct info but gaps or minor errors
   7-8: Accurate with good product knowledge
   9-10: Perfect accuracy with deep expertise

3. OBJECTION HANDLING (1-10)
   - Were customer concerns acknowledged and addressed?
   - Did responses build trust and overcome doubts?
   - Were objections handled professionally without being pushy?
   - Did the AI provide evidence/social proof when needed?

   1-3: Ignored objections or gave weak responses
   4-6: Acknowledged but didn't effectively address
   7-8: Well-handled with good reasoning
   9-10: Masterfully addressed with empathy and proof

4. CLOSING EFFECTIVENESS (1-10)
   - Did the AI guide customer toward next steps?
   - Were clear calls-to-action provided?
   - Did it create urgency without being aggressive?
   - Did it move the conversation toward conversion?

   1-3: No clear direction or next steps
   4-6: Some guidance but weak closing
   7-8: Good direction with clear next steps
   9-10: Strong closing with effective CTAs

OUTPUT FORMAT (valid JSON only, no markdown):
{{
  "helpfulness_score": <1-10>,
  "helpfulness_rationale": "<detailed 2-3 sentence explanation>",
  "product_knowledge_score": <1-10>,
  "product_knowledge_rationale": "<detailed 2-3 sentence explanation>",
  "objection_handling_score": <1-10>,
  "objection_handling_rationale": "<detailed 2-3 sentence explanation>",
  "closing_effectiveness_score": <1-10>,
  "closing_effectiveness_rationale": "<detailed 2-3 sentence explanation>",
  "overall_assessment": "<1-2 sentence summary of conversation quality>",
  "key_strengths": ["<strength 1>", "<strength 2>"],
  "key_weaknesses": ["<weakness 1>", "<weakness 2>"],
  "critical_moments": ["<moment 1>", "<moment 2>"]
}}

Respond with ONLY the JSON object, no other text."""


# ============================================================================
# LLM JUDGE SERVICE
# ============================================================================

class LLMJudgeService:
    """
    Service for scoring conversation quality using Claude CLI.

    Features:
    - Zero-cost architecture (uses Claude CLI)
    - Batch processing for efficiency
    - Detailed rationales for interpretability
    - Async-friendly design
    - Robust error handling
    """

    def __init__(self):
        """Initialize the LLM judge service."""
        self.rubric_version = "v1.0"
        self.model_name = "claude-cli"

    async def score_conversation(
        self,
        db: AsyncSession,
        conversation_id: UUID,
        force_rescore: bool = False
    ) -> Optional[RubricScore]:
        """
        Score a single conversation using Claude CLI.

        Args:
            db: Database session
            conversation_id: ID of conversation to score
            force_rescore: Re-score even if already scored

        Returns:
            RubricScore object or None if scoring failed
        """
        start_time = time.time()

        try:
            # 1. Check if already scored
            if not force_rescore:
                existing = await self._get_existing_score(db, conversation_id)
                if existing:
                    logger.info(f"Conversation {conversation_id} already scored")
                    return existing

            # 2. Load conversation with messages
            conversation = await self._load_conversation(db, conversation_id)
            if not conversation:
                logger.error(f"Conversation {conversation_id} not found")
                return None

            # 3. Format conversation for scoring
            conversation_text = self._format_conversation(conversation)
            if not conversation_text or len(conversation_text) < 50:
                logger.warning(f"Conversation {conversation_id} too short to score")
                return None

            # 4. Call Claude CLI for scoring
            scores = await self._call_claude_cli(conversation_text)
            if not scores:
                logger.error(f"Failed to get scores for conversation {conversation_id}")
                return None

            # 5. Create RubricScore record
            processing_time_ms = int((time.time() - start_time) * 1000)

            rubric_score = RubricScore(
                conversation_id=conversation_id,
                helpfulness_score=scores["helpfulness_score"],
                product_knowledge_score=scores["product_knowledge_score"],
                objection_handling_score=scores["objection_handling_score"],
                closing_effectiveness_score=scores["closing_effectiveness_score"],
                rationale=self._format_rationale(scores),
                judge_model=self.model_name,
                scored_at=datetime.utcnow(),
            )

            # Calculate overall score using the hybrid property
            # (will be computed automatically)

            db.add(rubric_score)
            await db.commit()
            await db.refresh(rubric_score)

            logger.info(
                f"Scored conversation {conversation_id}: "
                f"Overall={rubric_score.overall_score:.1f}/10 "
                f"(H={scores['helpfulness_score']}, "
                f"P={scores['product_knowledge_score']}, "
                f"O={scores['objection_handling_score']}, "
                f"C={scores['closing_effectiveness_score']}) "
                f"in {processing_time_ms}ms"
            )

            return rubric_score

        except Exception as e:
            logger.error(f"Error scoring conversation {conversation_id}: {e}", exc_info=True)
            await db.rollback()
            return None

    async def score_conversations_batch(
        self,
        db: AsyncSession,
        conversation_ids: List[UUID],
        force_rescore: bool = False,
        max_concurrent: int = 3
    ) -> List[RubricScore]:
        """
        Score multiple conversations in batch with concurrency control.

        Args:
            db: Database session
            conversation_ids: List of conversation IDs to score
            force_rescore: Re-score even if already scored
            max_concurrent: Maximum concurrent scoring operations

        Returns:
            List of RubricScore objects (only successful scores)
        """
        logger.info(f"Starting batch scoring of {len(conversation_ids)} conversations")

        # Create semaphore to limit concurrency
        semaphore = asyncio.Semaphore(max_concurrent)

        async def score_with_semaphore(conv_id: UUID) -> Optional[RubricScore]:
            async with semaphore:
                return await self.score_conversation(db, conv_id, force_rescore)

        # Score all conversations concurrently (with limit)
        tasks = [score_with_semaphore(conv_id) for conv_id in conversation_ids]
        results = await asyncio.gather(*tasks, return_exceptions=True)

        # Filter out None and exceptions
        scores = [
            r for r in results
            if r is not None and not isinstance(r, Exception)
        ]

        logger.info(
            f"Batch scoring complete: {len(scores)}/{len(conversation_ids)} successful"
        )

        return scores

    async def get_conversation_score(
        self,
        db: AsyncSession,
        conversation_id: UUID
    ) -> Optional[RubricScore]:
        """
        Get existing score for a conversation.

        Args:
            db: Database session
            conversation_id: Conversation ID

        Returns:
            RubricScore or None if not scored
        """
        return await self._get_existing_score(db, conversation_id)

    async def get_average_scores_by_date_range(
        self,
        db: AsyncSession,
        start_date: datetime,
        end_date: datetime
    ) -> Dict[str, float]:
        """
        Calculate average scores across all dimensions for a date range.

        Args:
            db: Database session
            start_date: Start of date range
            end_date: End of date range

        Returns:
            Dictionary with average scores for each dimension
        """
        from sqlalchemy import func

        result = await db.execute(
            select(
                func.avg(RubricScore.helpfulness_score).label("avg_helpfulness"),
                func.avg(RubricScore.product_knowledge_score).label("avg_product_knowledge"),
                func.avg(RubricScore.objection_handling_score).label("avg_objection_handling"),
                func.avg(RubricScore.closing_effectiveness_score).label("avg_closing"),
                func.count(RubricScore.id).label("total_scored")
            )
            .where(RubricScore.scored_at >= start_date)
            .where(RubricScore.scored_at <= end_date)
        )

        row = result.first()

        if not row or row.total_scored == 0:
            return {
                "avg_helpfulness": 0.0,
                "avg_product_knowledge": 0.0,
                "avg_objection_handling": 0.0,
                "avg_closing": 0.0,
                "avg_overall": 0.0,
                "total_scored": 0
            }

        avg_overall = (
            row.avg_helpfulness +
            row.avg_product_knowledge +
            row.avg_objection_handling +
            row.avg_closing
        ) / 4.0

        return {
            "avg_helpfulness": float(row.avg_helpfulness or 0),
            "avg_product_knowledge": float(row.avg_product_knowledge or 0),
            "avg_objection_handling": float(row.avg_objection_handling or 0),
            "avg_closing": float(row.avg_closing or 0),
            "avg_overall": float(avg_overall),
            "total_scored": int(row.total_scored)
        }

    # ========================================================================
    # PRIVATE HELPER METHODS
    # ========================================================================

    async def _get_existing_score(
        self,
        db: AsyncSession,
        conversation_id: UUID
    ) -> Optional[RubricScore]:
        """Get existing score for a conversation."""
        result = await db.execute(
            select(RubricScore)
            .where(RubricScore.conversation_id == conversation_id)
            .order_by(RubricScore.scored_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def _load_conversation(
        self,
        db: AsyncSession,
        conversation_id: UUID
    ) -> Optional[Conversation]:
        """Load conversation with all messages."""
        result = await db.execute(
            select(Conversation)
            .where(Conversation.id == conversation_id)
        )
        return result.scalar_one_or_none()

    def _format_conversation(self, conversation: Conversation) -> str:
        """
        Format conversation into readable text for scoring.

        Args:
            conversation: Conversation object with messages

        Returns:
            Formatted conversation text
        """
        if not conversation.messages:
            return ""

        lines = []
        for msg in conversation.messages:
            # Determine speaker label
            if msg.sender_type == SenderType.CUSTOMER:
                speaker = "Customer"
            elif msg.sender_type == SenderType.AI:
                speaker = "AI"
            else:
                speaker = "Agent"

            # Format message
            timestamp = msg.created_at.strftime("%H:%M")
            lines.append(f"[{timestamp}] {speaker}: {msg.content}")

        return "\n".join(lines)

    async def _call_claude_cli(self, conversation_text: str) -> Optional[Dict]:
        """
        Call Claude CLI to score the conversation using ClaudeCodeCLI wrapper.

        Args:
            conversation_text: Formatted conversation text

        Returns:
            Dictionary with scores and rationales, or None if failed
        """
        try:
            # Build the prompt
            prompt = JUDGE_PROMPT_TEMPLATE.format(
                conversation_text=conversation_text
            )

            # Use ClaudeCodeCLI wrapper instead of direct subprocess
            claude = get_claude_opus()
            scores = await claude.prompt_json(
                prompt=prompt,
                max_tokens=2000
            )

            # Validate required fields
            required_fields = [
                "helpfulness_score",
                "helpfulness_rationale",
                "product_knowledge_score",
                "product_knowledge_rationale",
                "objection_handling_score",
                "objection_handling_rationale",
                "closing_effectiveness_score",
                "closing_effectiveness_rationale"
            ]

            for field in required_fields:
                if field not in scores:
                    logger.error(f"Missing required field in Claude response: {field}")
                    return None

            # Validate score ranges (1-10)
            score_fields = [
                "helpfulness_score",
                "product_knowledge_score",
                "objection_handling_score",
                "closing_effectiveness_score"
            ]

            for field in score_fields:
                score = scores[field]
                if not isinstance(score, (int, float)) or score < 1 or score > 10:
                    logger.error(f"Invalid score for {field}: {score}")
                    return None

            return scores

        except Exception as e:
            logger.error(f"Error calling Claude CLI: {e}", exc_info=True)
            return None

    def _format_rationale(self, scores: Dict) -> str:
        """
        Format all rationales into a single text field.

        Args:
            scores: Dictionary with scores and rationales

        Returns:
            Formatted rationale text
        """
        parts = []

        parts.append("=== HELPFULNESS ===")
        parts.append(f"Score: {scores['helpfulness_score']}/10")
        parts.append(scores['helpfulness_rationale'])
        parts.append("")

        parts.append("=== PRODUCT KNOWLEDGE ===")
        parts.append(f"Score: {scores['product_knowledge_score']}/10")
        parts.append(scores['product_knowledge_rationale'])
        parts.append("")

        parts.append("=== OBJECTION HANDLING ===")
        parts.append(f"Score: {scores['objection_handling_score']}/10")
        parts.append(scores['objection_handling_rationale'])
        parts.append("")

        parts.append("=== CLOSING EFFECTIVENESS ===")
        parts.append(f"Score: {scores['closing_effectiveness_score']}/10")
        parts.append(scores['closing_effectiveness_rationale'])
        parts.append("")

        if "overall_assessment" in scores:
            parts.append("=== OVERALL ASSESSMENT ===")
            parts.append(scores['overall_assessment'])

        return "\n".join(parts)


# ============================================================================
# SINGLETON INSTANCE
# ============================================================================

# Create singleton instance for easy importing
llm_judge_service = LLMJudgeService()
