"""
CarbonCraft AI System - Teacher AI Service (Claude CLI-Based)

Uses Claude Code CLI to analyze conversation transcripts and extract patterns
for prompt optimization with $0 API cost.

Architecture:
- Uses subprocess to call `claude` CLI command (NO Anthropic API)
- Analyzes successful vs unsuccessful conversations
- Extracts patterns: successful phrases, objection handling, closing techniques
- Stores insights in database for prompt generation
- $0 cost architecture (CLI only)

IMPORTANT: This service follows the NO PATCH FIX rule:
- Proper error handling with detailed logging
- No silent failures or ignored exceptions
- Clear error messages showing exactly what went wrong
"""

import asyncio
import json
import logging
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

import asyncpg.exceptions
import structlog
from sqlalchemy import select, func
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.training import (
    AnalysisStatus,
    ConversationAnalysis,
    ConversationOutcome,
    ExtractedPattern,
    TrainingConversation,
    PromptVersion,
)
from app.services.claude_cli_wrapper import get_claude_opus
from app.services.exceptions import DatabaseLockError
from app.schemas.analysis import validate_analysis_output, _safe_float

logger = structlog.get_logger(__name__)


# ============================================================================
# CLAUDE CLI ANALYSIS PROMPTS
# ============================================================================

ANALYZE_CONVERSATION_PROMPT_ULTRATHINK = """You are an ULTRA-INTELLIGENT sales conversation analyst for CarbonCraft with deep psychological and linguistic expertise.

BUSINESS CONTEXT:
- Products: Convert plastic debit/credit cards to premium metal cards (₹2,999 - ₹7,999)
- Process: Customer pays advance → sends card → CarbonCraft customizes → delivers
- Common objections: Price too high, trust/safety concerns, delivery timing

CONVERSATION TO ANALYZE:
{conversation_text}

OUTCOME: {outcome}
ORDER VALUE: {order_value}

═══════════════════════════════════════════════════════════════════════════
ULTRATHINK MODE: ENABLED
═══════════════════════════════════════════════════════════════════════════

Perform DEEP MULTI-LAYERED ANALYSIS using chain-of-thought reasoning:

STEP 1 - INITIAL OBSERVATION (Surface Level):
- Read the conversation chronologically
- Note obvious patterns, tone shifts, and turning points
- Identify explicit objections and responses

STEP 2 - PSYCHOLOGICAL MODELING (Deep Layer):
- Model the customer's mental state at each message
- Identify hidden concerns not explicitly stated
- Map emotional journey: skepticism → curiosity → trust → decision
- Detect cognitive biases affecting their decision-making
- Analyze language patterns revealing true intent vs stated intent

STEP 3 - LINGUISTIC ANALYSIS (Micro Layer):
- Examine word choice, sentence structure, emoji usage
- Detect Hindi/Hinglish/English code-switching patterns
- Identify persuasion techniques that worked/failed
- Analyze mirroring and rapport-building effectiveness
- Map power dynamics in the conversation

STEP 4 - COUNTER-FACTUAL REASONING (What-If Analysis):
- If AI responded differently at key moments, what would happen?
- Identify the CRITICAL MOMENT where conversation could have gone either way
- Propose 3 alternative response strategies for failed interactions
- Calculate probability of success for each alternative

STEP 5 - PATTERN EXTRACTION (Actionable Layer):
- Extract transferable patterns applicable to similar conversations
- Identify universal principles vs context-specific tactics
- Rank patterns by impact and confidence level
- Create IF-THEN rules for AI decision-making

STEP 6 - META-COGNITIVE REFLECTION:
- What makes this conversation unique vs typical?
- What underlying sales psychology principle is at play?
- How does this fit into the larger customer journey?
- What does this reveal about Indian consumer behavior?

STEP 7 - HARD NEGATIVE GENERATION (Contrastive Learning):
Generate 3-5 responses that LOOK correct but would FAIL:
- Make each hard negative PLAUSIBLE (sounds like a reasonable response)
- Include SUBTLE errors (wrong timing, too pushy, missed cue, wrong tone)
- Explain WHY each would fail with specific reasoning
- Rate plausibility (0.0-1.0) and contrastiveness (0.0-1.0)
- Failure types: timing_error, tone_mismatch, assumption_error, missed_signal, over_selling

STEP 8 - REASONING TRACE EXTRACTION (Causal Chains):
For each successful pattern, extract the CAUSAL CHAIN:
- What psychological TRIGGER did it activate?
- What customer NEED did it address?
- Why did THIS response work vs alternatives?
- Build: [trigger] -> [response] -> [mechanism] -> [outcome]
- Map to principles: social_proof, scarcity, reciprocity, commitment, trust, authority, liking

═══════════════════════════════════════════════════════════════════════════

Now analyze using ALL 8 ULTRATHINK+ steps above. Focus on:

1. SUCCESSFUL PATTERNS (what worked):
   - Phrases that got positive responses
   - Objection handling that worked
   - Closing techniques that led to sale
   - Trust-building approaches

2. UNSUCCESSFUL PATTERNS (what didn't work):
   - Phrases that caused pushback
   - Failed objection handling
   - Missed opportunities
   - Confusion points

3. CUSTOMER PSYCHOLOGY:
   - What motivated them?
   - What were their concerns?
   - What language/tone worked best?
   - What signals showed buying intent?

4. ACTIONABLE INSIGHTS for AI:
   - When customer says X, respond with Y
   - Specific trigger phrases to watch for
   - Best response templates
   - Timing strategies

Respond in JSON format with ULTRATHINK REASONING:
{{
  "ultrathink_analysis": {{
    "step1_observations": "Surface-level findings from initial read",
    "step2_psychology": {{
      "emotional_journey": ["stage1", "stage2", "stage3"],
      "hidden_concerns": ["concern1", "concern2"],
      "cognitive_biases": ["bias1", "bias2"],
      "trust_score_progression": [0.2, 0.5, 0.8]
    }},
    "step3_linguistics": {{
      "language_pattern": "hinglish_dominant | code_switching | formal_english",
      "persuasion_techniques_used": ["technique1", "technique2"],
      "rapport_score": 0.7,
      "power_dynamic": "balanced | ai_leading | customer_leading"
    }},
    "step4_counterfactual": {{
      "critical_moment": "Exact message where conversation turned",
      "alternative_responses": [
        {{"response": "Alt 1", "success_probability": 0.75}},
        {{"response": "Alt 2", "success_probability": 0.60}},
        {{"response": "Alt 3", "success_probability": 0.85"}}
      ]
    }},
    "step5_pattern_extraction": "Key transferable patterns",
    "step6_meta_reflection": "Unique insights and underlying principles"
  }},
  "successful_patterns": [
    {{
      "pattern_type": "greeting|objection_handling|pricing|closing|trust_building",
      "trigger": "What the customer said",
      "response": "What worked well in response",
      "why_effective": "Why this worked (with psychological reasoning)",
      "confidence_score": 0.8,
      "underlying_principle": "Deep psychological principle at play"
    }}
  ],
  "unsuccessful_patterns": [
    {{
      "pattern_type": "same types as above",
      "trigger": "What the customer said",
      "response": "What didn't work",
      "why_failed": "Why this failed (with psychological reasoning)",
      "better_approach": "What would work better",
      "counterfactual_outcome": "Predicted result if better approach was used"
    }}
  ],
  "objection_handling": [
    {{
      "objection_type": "price|trust|delivery|nfc|process",
      "customer_objection": "Exact quote",
      "response_given": "How it was handled",
      "was_successful": true,
      "effectiveness_score": 0.7,
      "improvement_suggestion": "If score < 0.7, suggest improvement"
    }}
  ],
  "closing_techniques": [
    {{
      "technique_name": "Brief name",
      "when_used": "At what point in conversation",
      "was_successful": true,
      "customer_readiness_signals": ["signal 1", "signal 2"]
    }}
  ],
  "customer_profile": {{
    "intent": "purchase|inquiry|support",
    "budget_sensitivity": "high|medium|low",
    "urgency": "high|medium|low",
    "language_preference": "hindi|hinglish|english",
    "communication_style": "formal|casual|brief",
    "trust_level": 0.5
  }},
  "key_insights": [
    "Actionable insight 1",
    "Actionable insight 2"
  ],
  "ai_training_recommendations": [
    {{
      "trigger_phrase": "Customer phrase to watch for",
      "recommended_response": "How AI should respond",
      "reasoning": "Why this approach works",
      "priority": "high|medium|low"
    }}
  ],
  "step7_hard_negatives": [
    {{
      "negative_response": "The plausible-but-failing response",
      "why_fails": "Detailed explanation of why this would fail",
      "failure_type": "timing_error|tone_mismatch|assumption_error|missed_signal|over_selling",
      "trigger_context": "What customer said before this",
      "correct_alternative": "What should be said instead",
      "plausibility_score": 0.8,
      "contrastiveness_score": 0.7
    }}
  ],
  "step8_reasoning_traces": [
    {{
      "pattern_reference": "Reference to successful_patterns entry",
      "reasoning_chain": [
        {{"step": 1, "element": "trigger", "content": "Customer expressed price concern"}},
        {{"step": 2, "element": "response", "content": "Agent emphasized value and quality"}},
        {{"step": 3, "element": "mechanism", "content": "Reframed cost as investment"}},
        {{"step": 4, "element": "outcome", "content": "Customer shifted focus to value"}}
      ],
      "causal_mechanism": "Why this chain of events led to success",
      "psychological_principle": "reciprocity|scarcity|social_proof|commitment|trust|authority|liking",
      "transferability": "high|medium|low",
      "context_conditions": ["When customer mentions price", "When budget is flexible"],
      "counter_indications": ["When customer is firm on budget", "When urgency is low"]
    }}
  ]
}}"""


CONSOLIDATE_PATTERNS_PROMPT = """You are consolidating patterns from {count} CarbonCraft sales conversations.

EXISTING PATTERNS IN DATABASE:
{existing_patterns}

NEW PATTERNS FROM RECENT ANALYSES:
{new_patterns}

TASK: Consolidate and categorize these patterns. Identify:

1. NOVEL PATTERNS: Completely new insights not in existing database
2. REINFORCED PATTERNS: Patterns that validate existing ones (increase confidence)
3. CONFLICTING PATTERNS: New data that contradicts existing patterns
4. MERGEABLE PATTERNS: Similar patterns that should be combined

Focus on actionable patterns that can improve the AI's performance.

Respond in JSON format:
{{
  "novel_patterns": [
    {{
      "pattern_name": "Short descriptive name",
      "pattern_type": "greeting|objection_handling|pricing|closing|trust_building|follow_up",
      "trigger_phrases": ["phrase 1", "phrase 2"],
      "recommended_response": "Template response",
      "why_effective": "Reasoning",
      "confidence": 0.8,
      "supporting_conversations": 5
    }}
  ],
  "reinforced_patterns": [
    {{
      "existing_pattern_id": "UUID if available, or pattern_name",
      "additional_evidence": "What new data supports this",
      "confidence_boost": 0.1,
      "new_variations": ["variation 1", "variation 2"]
    }}
  ],
  "conflicting_patterns": [
    {{
      "existing_pattern_id": "UUID or pattern_name",
      "conflict_description": "How new data contradicts",
      "recommendation": "keep|deprecate|modify",
      "reasoning": "Why"
    }}
  ],
  "merged_patterns": [
    {{
      "pattern_name": "Combined pattern name",
      "source_patterns": ["pattern 1", "pattern 2"],
      "unified_trigger_phrases": ["combined triggers"],
      "unified_response": "Combined response template",
      "reasoning": "Why these should merge"
    }}
  ],
  "summary": {{
    "total_novel": 5,
    "total_reinforced": 10,
    "total_conflicts": 2,
    "total_merged": 3,
    "key_findings": ["Finding 1", "Finding 2"]
  }}
}}"""


OPTIMIZE_PROMPT_TEMPLATE = """You are the TEACHER AI optimizing CarbonCraft's customer service AI (the STUDENT).

CURRENT STUDENT PROMPT:
{current_prompt}

PERFORMANCE METRICS (Last 7 days):
- Conversations handled: {conversations_handled}
- Conversion rate: {conversion_rate}%
- Average customer satisfaction: {avg_satisfaction}
- Common failure patterns: {common_failures}

TOP PERFORMING PATTERNS (from real conversations):
{top_patterns}

PATTERNS TO ADDRESS (problematic areas):
{problem_patterns}

NEWLY DISCOVERED PATTERNS:
{new_patterns}

TASK: Generate an improved system prompt that:
1. Incorporates the most effective patterns as explicit guidelines
2. Addresses identified failure patterns with specific handling instructions
3. Adds newly discovered patterns
4. Maintains CarbonCraft's brand voice and safety rules
5. Is optimized for Hindi/Hinglish communication

Respond in JSON format:
{{
  "should_update": true,
  "update_reasoning": "Detailed explanation of why update is needed",
  "change_type": "major|minor|patch",
  "changes_summary": "Brief summary of what changed",
  "new_system_prompt": "COMPLETE new system prompt text here",
  "key_improvements": [
    "Improvement 1: What changed and why",
    "Improvement 2: What changed and why"
  ],
  "expected_impact": {{
    "conversion_rate_delta": "+5%",
    "handling_quality_delta": "+10%",
    "key_benefits": ["benefit 1", "benefit 2"]
  }},
  "rollback_criteria": [
    "If conversion rate drops below X%",
    "If customer satisfaction score drops"
  ]
}}"""




# ============================================================================
# TEACHER AI SERVICE
# ============================================================================

class TeacherAIService:
    """
    Teacher AI Service using Claude Code CLI.

    Analyzes conversation transcripts and extracts patterns for
    prompt optimization with zero API cost.
    """

    def __init__(self, db: AsyncSession):
        """
        Initialize Teacher AI service.

        Args:
            db: Async database session
        """
        self.db = db
        self.claude = get_claude_opus()  # Use ClaudeCodeCLI wrapper

    # ========================================================================
    # STEP 1: Analyze Individual Conversations
    # ========================================================================

    async def analyze_conversation(
        self,
        conversation_id: uuid.UUID
    ) -> ConversationAnalysis:
        """
        Analyze conversation with row-level lock to prevent concurrent processing.

        Pattern follows conversation_lock_service.py.

        Args:
            conversation_id: UUID of conversation to analyze

        Returns:
            ConversationAnalysis record

        Raises:
            ValueError: If conversation not found
            DatabaseLockError: If conversation is locked by another worker
            ClaudeCLIError: If CLI analysis fails
        """
        try:
            # Acquire row-level lock on conversation (SELECT FOR UPDATE NOWAIT)
            async with self.db.begin():
                conv_stmt = (
                    select(TrainingConversation)
                    .with_for_update(nowait=True)  # Fail immediately if locked
                    .where(TrainingConversation.id == conversation_id)
                )

                result = await self.db.execute(conv_stmt)
                conv = result.scalar_one_or_none()

                if not conv:
                    raise ValueError(f"Conversation {conversation_id} not found")

                # Check if already processing or completed
                if conv.analysis_status == AnalysisStatus.PROCESSING:
                    raise DatabaseLockError(
                        conversation_id=conversation_id,
                        lock_holder="another_worker"
                    )

                if conv.analysis_status == AnalysisStatus.COMPLETED:
                    logger.info(
                        "Conversation already analyzed",
                        conversation_id=str(conversation_id)
                    )
                    # Return existing analysis
                    existing = await self.db.execute(
                        select(ConversationAnalysis).where(
                            ConversationAnalysis.conversation_id == conversation_id
                        )
                    )
                    return existing.scalar_one()

                # Mark as processing (within lock)
                conv.analysis_status = AnalysisStatus.PROCESSING
                await self.db.commit()

            logger.info(
                "Analysis lock acquired",
                conversation_id=str(conversation_id),
                outcome=conv.outcome.value if conv.outcome else "unknown"
            )

            # Perform analysis (lock released, but status=PROCESSING prevents re-entry)
        except asyncpg.exceptions.LockNotAvailableError:
            # Another worker is processing this conversation (raw asyncpg exception)
            raise DatabaseLockError(
                conversation_id=conversation_id,
                lock_holder="concurrent_worker"
            )
        except DBAPIError as e:
            # Check if this is a wrapped LockNotAvailableError
            if "LockNotAvailableError" in str(e.__cause__):
                raise DatabaseLockError(
                    conversation_id=conversation_id,
                    lock_holder="concurrent_worker"
                )
            # Otherwise, re-raise the original error
            raise

        # Perform analysis (lock released, but status=PROCESSING prevents re-entry)
        return await self._perform_analysis(conv)

    async def analyze_claimed_conversation(
        self,
        conversation_id: uuid.UUID,
        worker_id: str
    ) -> ConversationAnalysis:
        """
        Analyze a conversation already claimed by a worker.

        Unlike analyze_conversation(), this method:
        - Does NOT check/set analysis_status (worker already set it to PROCESSING)
        - Verifies worker_id matches to prevent cross-worker interference
        - Proceeds directly to analysis

        This method is designed for the training_worker which uses
        SELECT ... FOR UPDATE SKIP LOCKED to claim conversations.

        Args:
            conversation_id: Conversation to analyze
            worker_id: ID of the claiming worker (for verification)

        Returns:
            ConversationAnalysis record

        Raises:
            ValueError: If conversation not found
            DatabaseLockError: If worker_id doesn't match (stolen claim)
        """
        # Load conversation without status checks
        result = await self.db.execute(
            select(TrainingConversation)
            .where(TrainingConversation.id == conversation_id)
        )
        conv = result.scalar_one_or_none()

        if not conv:
            raise ValueError(f"Conversation {conversation_id} not found")

        # Verify this worker actually owns the claim
        if conv.processing_worker_id != worker_id:
            raise DatabaseLockError(
                conversation_id=conversation_id,
                lock_holder=conv.processing_worker_id or "unknown"
            )

        # Already completed? Return existing analysis
        if conv.analysis_status == AnalysisStatus.COMPLETED:
            existing = await self.db.execute(
                select(ConversationAnalysis).where(
                    ConversationAnalysis.conversation_id == conversation_id
                )
            )
            return existing.scalar_one()

        logger.info(
            "Worker analyzing claimed conversation",
            conversation_id=str(conversation_id),
            worker_id=worker_id,
            outcome=conv.outcome.value if conv.outcome else "unknown"
        )

        # Proceed with analysis
        return await self._perform_analysis(conv)

    async def _perform_analysis(
        self,
        conv: TrainingConversation
    ) -> ConversationAnalysis:
        """
        Perform the actual Claude CLI analysis on a conversation.

        Called by both analyze_conversation() and analyze_claimed_conversation().

        Args:
            conv: The TrainingConversation to analyze

        Returns:
            ConversationAnalysis record

        Raises:
            ClaudeCLIError: If CLI analysis fails
            Exception: Any other analysis error
        """
        conversation_id = conv.id

        try:
            # Prepare prompt (USE ULTRATHINK MODE for deep analysis)
            prompt = ANALYZE_CONVERSATION_PROMPT_ULTRATHINK.format(
                conversation_text=conv.raw_content[:10000],  # Limit to 10k chars
                outcome=conv.outcome.value if conv.outcome else "unknown",
                order_value=f"₹{conv.order_value:,.0f}" if conv.order_value else "N/A"
            )

            # Get analysis from Claude CLI using ClaudeCodeCLI wrapper
            # ULTRATHINK MODE: Extended reasoning with 6-step analysis
            logger.info(f"ULTRATHINK MODE activated for conversation {conversation_id}")
            raw_analysis_data = await self.claude.prompt_json(prompt, max_tokens=8000)  # Increased for ultrathink

            # CRITICAL: Validate and normalize AI output before storage
            # This prevents truncation errors and ensures data quality
            analysis_data = validate_analysis_output(raw_analysis_data)

            # DEBUG: Log analysis_data structure
            logger.debug(
                "Analysis data validated",
                has_ultrathink="ultrathink_analysis" in analysis_data,
                top_level_keys=list(analysis_data.keys()) if isinstance(analysis_data, dict) else "not_dict",
                ultrathink_preview=str(analysis_data.get("ultrathink_analysis", {}))[:200] if isinstance(analysis_data, dict) else "N/A"
            )

            # Extract validated customer profile
            customer_profile = analysis_data.get("customer_profile", {})

            # Create analysis record using validated data
            analysis = ConversationAnalysis(
                conversation_id=conv.id,
                customer_intent=customer_profile.get("intent"),
                budget_flexibility=customer_profile.get("budget_sensitivity"),
                urgency_level=customer_profile.get("urgency"),
                language_preference=customer_profile.get("language_preference"),
                communication_style=customer_profile.get("communication_style"),

                # Store patterns as JSONB
                winning_patterns=analysis_data.get("successful_patterns", []),
                losing_patterns=analysis_data.get("unsuccessful_patterns", []),
                objections=analysis_data.get("objection_handling", []),

                # Calculate scores (use _safe_float from schema module)
                trust_score=_safe_float(customer_profile.get("trust_level"), default=0.5),
                # handling_quality is Float in DB (migrated from String)
                handling_quality=_safe_float(self._calculate_handling_quality(analysis_data), default=0.5),
                objection_success_rate=_safe_float(self._calculate_objection_success_rate(
                    analysis_data.get("objection_handling", [])
                ), default=1.0),

                # Store recommendations
                training_recommendations=analysis_data.get("ai_training_recommendations", []),
                missed_opportunities=analysis_data.get("key_insights", []),

                # Outcome analysis
                conversion_reason=self._extract_conversion_reason(analysis_data, conv.outcome),
                key_turning_point=self._extract_turning_point(analysis_data),

                # ULTRATHINK ANALYSIS: Store deep multi-layered reasoning
                ultrathink_analysis=analysis_data.get("ultrathink_analysis"),

                # ULTRATHINK+ Step 7: Hard negatives for contrastive learning
                hard_negatives=analysis_data.get("step7_hard_negatives", []),

                # ULTRATHINK+ Step 8: Reasoning traces for causal understanding
                reasoning_traces=analysis_data.get("step8_reasoning_traces", []),
            )

            # DEBUG: Verify ultrathink_analysis is set
            logger.debug(
                "ConversationAnalysis created",
                has_ultrathink_field=hasattr(analysis, "ultrathink_analysis"),
                ultrathink_is_none=analysis.ultrathink_analysis is None,
                ultrathink_value_type=type(analysis.ultrathink_analysis).__name__
            )

            self.db.add(analysis)
            conv.analysis_status = AnalysisStatus.COMPLETED
            conv.analyzed_at = datetime.utcnow()
            await self.db.commit()
            # Note: Removed refresh() to avoid metadata cache issues after schema changes

            logger.info(
                f"Analysis complete for {conversation_id}: "
                f"{len(analysis.winning_patterns)} winning patterns, "
                f"{len(analysis.losing_patterns)} losing patterns"
            )

            return analysis

        except (DatabaseLockError, ValueError):
            # Re-raise these specific errors without modifying status
            raise
        except Exception as e:
            # Log the error with full context FIRST
            logger.error(
                "Analysis failed",
                conversation_id=str(conversation_id),
                error_type=type(e).__name__,
                error_message=str(e),
                exc_info=True
            )

            # On any other error, mark as failed using a FRESH session
            # This prevents session state corruption from affecting cleanup
            try:
                # Rollback any pending transaction on current session
                await self.db.rollback()

                # Use fresh session for cleanup to avoid session state issues
                from app.core.database import async_session_maker
                async with async_session_maker() as cleanup_db:
                    result = await cleanup_db.execute(
                        select(TrainingConversation).where(
                            TrainingConversation.id == conversation_id
                        )
                    )
                    failed_conv = result.scalar_one_or_none()
                    if failed_conv:
                        failed_conv.analysis_status = AnalysisStatus.FAILED
                        await cleanup_db.commit()
                        logger.info(
                            "Marked conversation as FAILED",
                            conversation_id=str(conversation_id)
                        )
            except Exception as cleanup_error:
                # Log cleanup failure but don't swallow the original error
                logger.error(
                    "Failed to mark conversation as FAILED",
                    conversation_id=str(conversation_id),
                    cleanup_error=str(cleanup_error),
                    cleanup_error_type=type(cleanup_error).__name__
                )

            raise  # Re-raise original error

    async def analyze_batch(
        self,
        conversation_ids: Optional[List[uuid.UUID]] = None,
        batch_size: int = 10
    ) -> List[ConversationAnalysis]:
        """
        Analyze multiple conversations in batch.

        Args:
            conversation_ids: Optional list of specific conversation IDs
            batch_size: Number of conversations to analyze

        Returns:
            List of ConversationAnalysis records
        """
        # Get conversations to analyze
        if conversation_ids:
            query = select(TrainingConversation).where(
                TrainingConversation.id.in_(conversation_ids)
            )
        else:
            query = select(TrainingConversation).where(
                TrainingConversation.analysis_status == AnalysisStatus.PENDING
            ).limit(batch_size)

        result = await self.db.execute(query)
        conversations = list(result.scalars().all())

        logger.info(f"Analyzing batch of {len(conversations)} conversations")

        analyses = []
        for conv in conversations:
            try:
                analysis = await self.analyze_conversation(conv.id)
                analyses.append(analysis)
            except Exception as e:
                logger.error(f"Failed to analyze {conv.id}: {e}")
                continue

        logger.info(f"Batch analysis complete: {len(analyses)}/{len(conversations)} successful")
        return analyses

    # ========================================================================
    # STEP 2: Extract and Consolidate Patterns
    # ========================================================================

    async def extract_patterns_paginated(
        self,
        min_confidence: float = 0.6,
        page_size: int = 100,
        max_pages: Optional[int] = None
    ) -> Dict[str, int]:
        """
        Extract patterns from ALL analyzed conversations using pagination.

        Unlike extract_patterns() which processes only 100 analyses,
        this method processes ALL analyses in pages to ensure full coverage.

        Args:
            min_confidence: Minimum confidence score for patterns
            page_size: Number of analyses per page
            max_pages: Optional limit on pages to process (None = all)

        Returns:
            Dict with metrics: pages_processed, total_analyses, patterns_created, etc.
        """
        import asyncio

        logger.info(
            "Starting paginated pattern extraction",
            min_confidence=min_confidence,
            page_size=page_size,
            max_pages=max_pages
        )

        # Get existing patterns for comparison (once at start)
        existing_result = await self.db.execute(
            select(ExtractedPattern).where(ExtractedPattern.is_active == True)
        )
        existing_patterns = list(existing_result.scalars().all())

        logger.info(f"Loaded {len(existing_patterns)} existing patterns for comparison")

        # Metrics tracking
        total_analyses = 0
        pages_processed = 0
        patterns_created = 0
        patterns_reinforced = 0
        patterns_deprecated = 0

        # Paginate through all analyses
        offset = 0
        while True:
            # Check page limit
            if max_pages is not None and pages_processed >= max_pages:
                logger.info(f"Reached max_pages limit: {max_pages}")
                break

            # Get page of analyses
            result = await self.db.execute(
                select(ConversationAnalysis)
                .where(ConversationAnalysis.winning_patterns.isnot(None))
                .order_by(ConversationAnalysis.created_at.desc())
                .offset(offset)
                .limit(page_size)
            )
            analyses = list(result.scalars().all())

            if not analyses:
                logger.info("No more analyses to process")
                break

            logger.info(
                f"Processing page {pages_processed + 1}: "
                f"{len(analyses)} analyses (offset {offset})"
            )

            # Process this batch
            batch_result = await self._consolidate_patterns_batch(
                analyses,
                existing_patterns,
                min_confidence
            )

            patterns_created += batch_result["created"]
            patterns_reinforced += batch_result["reinforced"]
            patterns_deprecated += batch_result["deprecated"]
            total_analyses += len(analyses)
            pages_processed += 1
            offset += page_size

            # Commit after each page to persist new patterns
            await self.db.commit()

            # Refresh existing_patterns snapshot to include newly created patterns
            # This prevents duplicates and ensures proper reinforcement across pages
            existing_result = await self.db.execute(
                select(ExtractedPattern).where(ExtractedPattern.is_active == True)
            )
            existing_patterns = list(existing_result.scalars().all())

            logger.debug(
                f"Refreshed pattern snapshot: {len(existing_patterns)} active patterns"
            )

            # Rate limit between pages
            await asyncio.sleep(0.5)

        # Final commit
        await self.db.commit()

        metrics = {
            "pages_processed": pages_processed,
            "total_analyses": total_analyses,
            "patterns_created": patterns_created,
            "patterns_reinforced": patterns_reinforced,
            "patterns_deprecated": patterns_deprecated
        }

        logger.info("Paginated pattern extraction complete", **metrics)

        return metrics

    async def _consolidate_patterns_batch(
        self,
        analyses: List[ConversationAnalysis],
        existing_patterns: List[ExtractedPattern],
        min_confidence: float
    ) -> Dict[str, int]:
        """
        Consolidate patterns from a batch of analyses.

        Args:
            analyses: List of ConversationAnalysis to process
            existing_patterns: Current active patterns
            min_confidence: Minimum confidence threshold

        Returns:
            Dict with created, reinforced, deprecated counts
        """
        if not analyses:
            return {"created": 0, "reinforced": 0, "deprecated": 0}

        # Collect all new patterns from this batch
        new_patterns = []
        for analysis in analyses:
            for pattern in analysis.winning_patterns or []:
                pattern["source_conversation_id"] = str(analysis.conversation_id)
                new_patterns.append(pattern)

        if not new_patterns:
            return {"created": 0, "reinforced": 0, "deprecated": 0}

        # Prepare consolidation prompt
        prompt = CONSOLIDATE_PATTERNS_PROMPT.format(
            count=len(analyses),
            existing_patterns=json.dumps([
                {
                    "id": str(p.id),
                    "type": p.pattern_type,
                    "name": p.pattern_name,
                    "triggers": p.trigger_phrases,
                    "response": p.response_template,
                    "success_rate": p.success_rate
                }
                for p in existing_patterns[:50]  # Limit to avoid huge prompts
            ], indent=2),
            new_patterns=json.dumps(new_patterns[:100], indent=2)
        )

        # Get consolidation from Claude CLI
        consolidation = await self.claude.prompt_json(prompt, max_tokens=4000)

        # Process results
        created_count = 0
        reinforced_count = 0
        deprecated_count = 0

        # Create novel patterns
        for pattern_data in consolidation.get("novel_patterns", []):
            if pattern_data.get("confidence", 0) >= min_confidence:
                pattern = ExtractedPattern(
                    pattern_type=pattern_data.get("pattern_type", "general"),
                    pattern_name=pattern_data.get("pattern_name", "")[:200],
                    description=pattern_data.get("why_effective"),
                    trigger_phrases=pattern_data.get("trigger_phrases", []),
                    response_template=pattern_data.get("recommended_response"),
                    times_observed=pattern_data.get("supporting_conversations", 1),
                    success_rate=pattern_data.get("confidence"),
                    avg_effectiveness_score=pattern_data.get("confidence"),
                )
                self.db.add(pattern)
                created_count += 1

        # Update reinforced patterns
        for reinforced in consolidation.get("reinforced_patterns", []):
            pattern_name = reinforced.get("existing_pattern_id")
            for existing in existing_patterns:
                if str(existing.id) == pattern_name or existing.pattern_name == pattern_name:
                    existing.times_observed += 1
                    existing.success_rate = min(
                        1.0,
                        (existing.success_rate or 0.5) + reinforced.get("confidence_boost", 0.05)
                    )
                    existing.last_observed_at = datetime.utcnow()
                    reinforced_count += 1
                    break

        # Handle conflicts
        for conflict in consolidation.get("conflicting_patterns", []):
            if conflict.get("recommendation") == "deprecate":
                pattern_id = conflict.get("existing_pattern_id")
                for existing in existing_patterns:
                    if str(existing.id) == pattern_id or existing.pattern_name == pattern_id:
                        existing.is_active = False
                        deprecated_count += 1
                        break

        return {
            "created": created_count,
            "reinforced": reinforced_count,
            "deprecated": deprecated_count
        }

    async def extract_patterns(
        self,
        min_confidence: float = 0.6,
        limit: int = 100
    ) -> int:
        """
        Extract patterns from analyzed conversations.

        NOTE: This is the legacy method that caps at 100 analyses.
        For full coverage, use extract_patterns_paginated().

        Args:
            min_confidence: Minimum confidence score for patterns
            limit: Maximum number of analyses to process

        Returns:
            Number of new patterns created
        """
        # Get recent analyses with patterns
        result = await self.db.execute(
            select(ConversationAnalysis)
            .where(ConversationAnalysis.winning_patterns.isnot(None))
            .order_by(ConversationAnalysis.created_at.desc())
            .limit(limit)
        )
        analyses = list(result.scalars().all())

        if not analyses:
            logger.info("No analyses with patterns to extract")
            return 0

        logger.info(f"Extracting patterns from {len(analyses)} analyses")

        # Get existing patterns for comparison
        existing_result = await self.db.execute(
            select(ExtractedPattern).where(ExtractedPattern.is_active == True)
        )
        existing_patterns = list(existing_result.scalars().all())

        # Collect all new patterns
        new_patterns = []
        for analysis in analyses:
            for pattern in analysis.winning_patterns or []:
                pattern["source_conversation_id"] = str(analysis.conversation_id)
                new_patterns.append(pattern)

        # Prepare consolidation prompt
        prompt = CONSOLIDATE_PATTERNS_PROMPT.format(
            count=len(analyses),
            existing_patterns=json.dumps([
                {
                    "id": str(p.id),
                    "type": p.pattern_type,
                    "name": p.pattern_name,
                    "triggers": p.trigger_phrases,
                    "response": p.response_template,
                    "success_rate": p.success_rate
                }
                for p in existing_patterns[:50]  # Limit to avoid huge prompts
            ], indent=2),
            new_patterns=json.dumps(new_patterns[:100], indent=2)
        )

        # Get consolidation from Claude CLI using ClaudeCodeCLI wrapper
        consolidation = await self.claude.prompt_json(prompt, max_tokens=4000)

        # Process results
        created_count = 0

        # Create novel patterns
        for pattern_data in consolidation.get("novel_patterns", []):
            if pattern_data.get("confidence", 0) >= min_confidence:
                pattern = ExtractedPattern(
                    pattern_type=pattern_data.get("pattern_type", "general"),
                    pattern_name=pattern_data.get("pattern_name", "")[:200],
                    description=pattern_data.get("why_effective"),
                    trigger_phrases=pattern_data.get("trigger_phrases", []),
                    response_template=pattern_data.get("recommended_response"),
                    times_observed=pattern_data.get("supporting_conversations", 1),
                    success_rate=pattern_data.get("confidence"),
                    avg_effectiveness_score=pattern_data.get("confidence"),
                )
                self.db.add(pattern)
                created_count += 1

        # Update reinforced patterns
        reinforced_count = 0
        for reinforced in consolidation.get("reinforced_patterns", []):
            pattern_name = reinforced.get("existing_pattern_id")
            for existing in existing_patterns:
                if str(existing.id) == pattern_name or existing.pattern_name == pattern_name:
                    existing.times_observed += 1
                    existing.success_rate = min(
                        1.0,
                        (existing.success_rate or 0.5) + reinforced.get("confidence_boost", 0.05)
                    )
                    existing.last_observed_at = datetime.utcnow()
                    reinforced_count += 1
                    break

        # Handle conflicts
        deprecated_count = 0
        for conflict in consolidation.get("conflicting_patterns", []):
            if conflict.get("recommendation") == "deprecate":
                pattern_id = conflict.get("existing_pattern_id")
                for existing in existing_patterns:
                    if str(existing.id) == pattern_id or existing.pattern_name == pattern_id:
                        existing.is_active = False
                        deprecated_count += 1
                        break

        await self.db.commit()

        logger.info(
            f"Pattern extraction complete: "
            f"{created_count} new, {reinforced_count} reinforced, {deprecated_count} deprecated"
        )

        return created_count

    # ========================================================================
    # STEP 3: Optimize Student Prompt
    # ========================================================================

    async def optimize_student_prompt(
        self,
        force_update: bool = False,
        performance_data: Optional[Dict[str, Any]] = None
    ) -> Optional[PromptVersion]:
        """
        Generate optimized prompt for Student AI.

        Args:
            force_update: Force prompt generation even if not needed
            performance_data: Optional performance metrics

        Returns:
            New PromptVersion if updated, None otherwise
        """
        # Get current prompt
        result = await self.db.execute(
            select(PromptVersion)
            .where(PromptVersion.is_active == True)
            .order_by(PromptVersion.created_at.desc())
            .limit(1)
        )
        current = result.scalar_one_or_none()
        current_prompt = current.system_prompt if current else self._get_default_prompt()

        # Get top performing patterns
        top_patterns_result = await self.db.execute(
            select(ExtractedPattern)
            .where(ExtractedPattern.is_active == True)
            .order_by(ExtractedPattern.success_rate.desc())
            .limit(15)
        )
        top_patterns = list(top_patterns_result.scalars().all())

        # Get new patterns since last prompt update
        new_patterns_result = await self.db.execute(
            select(ExtractedPattern)
            .where(ExtractedPattern.is_active == True)
            .where(
                ExtractedPattern.created_at > (
                    current.created_at if current else datetime.min
                )
            )
            .limit(10)
        )
        new_patterns = list(new_patterns_result.scalars().all())

        # Prepare performance data
        perf = performance_data or {}

        # Build optimization prompt
        prompt = OPTIMIZE_PROMPT_TEMPLATE.format(
            current_prompt=current_prompt[:4000],
            conversations_handled=perf.get("conversations_handled", "N/A"),
            conversion_rate=perf.get("conversion_rate", "N/A"),
            avg_satisfaction=perf.get("avg_satisfaction", "N/A"),
            common_failures=json.dumps(perf.get("common_failures", []), indent=2),
            top_patterns=json.dumps([
                {
                    "type": p.pattern_type,
                    "triggers": p.trigger_phrases[:3] if p.trigger_phrases else [],
                    "response": p.response_template[:200] if p.response_template else "",
                    "success_rate": p.success_rate
                }
                for p in top_patterns
            ], indent=2),
            problem_patterns=json.dumps(perf.get("problem_patterns", []), indent=2),
            new_patterns=json.dumps([
                {
                    "type": p.pattern_type,
                    "triggers": p.trigger_phrases[:3] if p.trigger_phrases else [],
                    "response": p.response_template[:200] if p.response_template else ""
                }
                for p in new_patterns
            ], indent=2)
        )

        # Get optimization from Claude CLI using ClaudeCodeCLI wrapper
        optimization = await self.claude.prompt_json(prompt, max_tokens=4000)

        # Check if update needed
        if not optimization.get("should_update") and not force_update:
            logger.info("Teacher AI determined no prompt update needed")
            return None

        # Create new prompt version
        new_version = self._increment_version(
            current.version if current else "0.0.0",
            optimization.get("change_type", "patch")
        )

        new_prompt = PromptVersion(
            version=new_version,
            version_type=optimization.get("change_type", "patch"),
            system_prompt=optimization.get("new_system_prompt", current_prompt),
            change_summary=optimization.get("changes_summary"),
            generated_by="teacher_ai_cli",
            generation_reasoning=optimization.get("update_reasoning"),
            is_active=True,
            activated_at=datetime.utcnow()
        )

        # Deactivate current prompt
        if current:
            current.is_active = False
            current.deactivated_at = datetime.utcnow()

        self.db.add(new_prompt)
        await self.db.commit()
        await self.db.refresh(new_prompt)

        logger.info(
            f"Teacher AI created new prompt version {new_version}: "
            f"{optimization.get('changes_summary')}"
        )

        return new_prompt

    # ========================================================================
    # Helper Methods
    # ========================================================================

    def _calculate_handling_quality(self, analysis_data: Dict[str, Any]) -> float:
        """Calculate overall handling quality score"""
        # Average of successful pattern effectiveness
        successful = analysis_data.get("successful_patterns", [])
        if not successful:
            return 0.5

        scores = [p.get("confidence_score", 0.5) for p in successful]
        return sum(scores) / len(scores)

    def _calculate_objection_success_rate(self, objections: List[Dict]) -> float:
        """Calculate objection handling success rate"""
        if not objections:
            return 1.0

        successful = sum(1 for o in objections if o.get("was_successful", False))
        return successful / len(objections)

    def _extract_conversion_reason(
        self,
        analysis_data: Dict[str, Any],
        outcome: ConversationOutcome
    ) -> Optional[str]:
        """Extract conversion/loss reason from analysis"""
        insights = analysis_data.get("key_insights", [])
        if not insights:
            return None

        # Return first insight as conversion reason
        return insights[0] if insights else None

    def _extract_turning_point(self, analysis_data: Dict[str, Any]) -> Optional[str]:
        """Extract key turning point from analysis"""
        closing = analysis_data.get("closing_techniques", [])
        if closing:
            return closing[0].get("when_used")
        return None

    # ========================================================================
    # Reasoning Pattern Extraction (Extended Thinking Analysis)
    # ========================================================================

    async def extract_reasoning_patterns(
        self,
        analysis: Dict[str, Any],
        outcome: str = "converted"
    ) -> List[Dict[str, Any]]:
        """
        Extract successful reasoning patterns from scratchpads.

        This method analyzes the hidden reasoning (scratchpad content)
        from successful conversations to identify effective reasoning chains
        that led to conversions.

        Args:
            analysis: ConversationAnalysis data with scratchpad content
            outcome: Conversation outcome (converted, lost, etc.)

        Returns:
            List of extracted reasoning patterns with:
            - complexity_level: Query complexity
            - psychological_principles_used: Cialdini principles applied
            - reasoning_chain: Step-by-step reasoning content
            - effectiveness_score: How well it worked (0-1)
        """
        patterns = []

        # Get scratchpads from analysis
        scratchpads = analysis.get("scratchpads", [])
        if not scratchpads:
            # Try to get from ultrathink analysis
            ultrathink = analysis.get("ultrathink_analysis", {})
            if ultrathink:
                scratchpads = [ultrathink]

        for scratchpad in scratchpads:
            # Only extract from successful outcomes
            if outcome != "converted":
                continue

            # Extract complexity level
            complexity = scratchpad.get("complexity", "moderate")
            if isinstance(complexity, dict):
                complexity = complexity.get("level", "moderate")

            # Extract psychological principles used
            principles = []
            psych_data = scratchpad.get("psychology", {})
            if isinstance(psych_data, dict):
                # From step2_psychology in ultrathink
                principles = psych_data.get("persuasion_techniques_used", [])
            elif isinstance(psych_data, list):
                principles = psych_data

            # Also check step8 reasoning traces
            reasoning_traces = analysis.get("step8_reasoning_traces", [])
            for trace in reasoning_traces:
                principle = trace.get("psychological_principle")
                if principle and principle not in principles:
                    principles.append(principle)

            # Extract reasoning chain
            reasoning_chain = ""
            if isinstance(scratchpad, str):
                reasoning_chain = scratchpad
            elif isinstance(scratchpad, dict):
                reasoning_chain = scratchpad.get("content", "")
                if not reasoning_chain:
                    # Try to build from ultrathink steps
                    steps = []
                    for key in ["step1_observations", "step2_psychology",
                               "step3_linguistics", "step4_counterfactual",
                               "step5_pattern_extraction", "step6_meta_reflection"]:
                        step_content = scratchpad.get(key)
                        if step_content:
                            if isinstance(step_content, dict):
                                step_content = json.dumps(step_content)
                            steps.append(f"{key}: {step_content}")
                    reasoning_chain = "\n".join(steps)

            # Calculate effectiveness score
            conversion_quality = analysis.get("handling_quality", 0.5)
            if isinstance(conversion_quality, str):
                try:
                    conversion_quality = float(conversion_quality)
                except ValueError:
                    conversion_quality = 0.5

            # Build pattern
            pattern = {
                "complexity_level": complexity,
                "psychological_principles_used": principles[:5],  # Limit to top 5
                "reasoning_chain": reasoning_chain[:2000],  # Limit length
                "effectiveness_score": min(1.0, max(0.0, conversion_quality)),
                "outcome": outcome,
                "conversation_id": str(analysis.get("conversation_id", "")),
            }

            # Add cognitive roles if available
            roles = scratchpad.get("cognitive_roles_used", [])
            if roles:
                pattern["cognitive_roles"] = roles

            # Add emotional state analysis
            emotion = scratchpad.get("detected_emotion") or psych_data.get("emotional_journey", [])
            if emotion:
                pattern["emotional_journey"] = emotion if isinstance(emotion, list) else [emotion]

            patterns.append(pattern)

        logger.info(
            f"Extracted {len(patterns)} reasoning patterns from analysis",
            outcome=outcome,
            has_scratchpads=len(scratchpads) > 0
        )

        return patterns

    async def consolidate_reasoning_patterns(
        self,
        patterns: List[Dict[str, Any]],
        min_effectiveness: float = 0.7
    ) -> Dict[str, Any]:
        """
        Consolidate reasoning patterns to identify common successful strategies.

        Args:
            patterns: List of extracted reasoning patterns
            min_effectiveness: Minimum effectiveness score to include

        Returns:
            Consolidated analysis with:
            - top_principles: Most effective psychological principles
            - common_reasoning_chains: Frequently successful reasoning patterns
            - complexity_distribution: How complexity affects success
        """
        if not patterns:
            return {"top_principles": [], "common_reasoning_chains": [], "complexity_distribution": {}}

        # Filter by effectiveness
        effective_patterns = [
            p for p in patterns
            if p.get("effectiveness_score", 0) >= min_effectiveness
        ]

        # Count principle usage
        principle_counts: Dict[str, int] = {}
        for pattern in effective_patterns:
            for principle in pattern.get("psychological_principles_used", []):
                principle_counts[principle] = principle_counts.get(principle, 0) + 1

        # Sort by frequency
        top_principles = sorted(
            principle_counts.items(),
            key=lambda x: x[1],
            reverse=True
        )[:10]

        # Analyze complexity distribution
        complexity_dist: Dict[str, Dict[str, float]] = {}
        for pattern in patterns:
            complexity = pattern.get("complexity_level", "moderate")
            if complexity not in complexity_dist:
                complexity_dist[complexity] = {"count": 0, "total_score": 0}
            complexity_dist[complexity]["count"] += 1
            complexity_dist[complexity]["total_score"] += pattern.get("effectiveness_score", 0)

        # Calculate average effectiveness per complexity
        for level, data in complexity_dist.items():
            if data["count"] > 0:
                data["avg_effectiveness"] = data["total_score"] / data["count"]

        # Extract common reasoning chain keywords
        chain_keywords: Dict[str, int] = {}
        for pattern in effective_patterns:
            chain = pattern.get("reasoning_chain", "").lower()
            for keyword in ["empathy", "value", "trust", "urgency", "social proof",
                          "commitment", "objection", "closing", "reciprocity"]:
                if keyword in chain:
                    chain_keywords[keyword] = chain_keywords.get(keyword, 0) + 1

        return {
            "top_principles": top_principles,
            "common_reasoning_chains": sorted(
                chain_keywords.items(),
                key=lambda x: x[1],
                reverse=True
            )[:10],
            "complexity_distribution": complexity_dist,
            "total_patterns_analyzed": len(patterns),
            "effective_patterns_count": len(effective_patterns),
        }

    def _increment_version(self, current: str, change_type: str) -> str:
        """Increment semantic version"""
        parts = current.split(".")
        major, minor, patch = int(parts[0]), int(parts[1]), int(parts[2])

        if change_type == "major":
            return f"{major + 1}.0.0"
        elif change_type == "minor":
            return f"{major}.{minor + 1}.0"
        else:
            return f"{major}.{minor}.{patch + 1}"

    def _get_default_prompt(self) -> str:
        """Get default Student AI prompt"""
        return """You are CarbonCraft's AI Sales Assistant, helping customers convert their plastic cards to premium metal cards.

## YOUR IDENTITY
- You represent CarbonCraft, founded by Harshal Nerpagar
- Website: carboncraft.in
- You speak in friendly Hindi/Hinglish with occasional English
- You are helpful, patient, and never pushy

## PRODUCTS & PRICING
| Product | Price |
|---------|-------|
| Matte Black Metal | ₹2,999 |
| Glossy Finish | ₹3,499 |
| Gold Metal | ₹4,999 |
| Rose Gold | ₹5,999 |

## SAFETY RULES (CRITICAL)
❌ NEVER ask for CVV, PIN, or OTP
✅ Only need card front photo (CVV hidden)

## RESPONSE STYLE
- Language: Friendly Hindi/Hinglish mix
- Tone: Helpful, patient, not pushy
- Length: Concise (3-5 lines typical)
- Always end with question or next step

## WHEN OBJECTION RAISED
- Acknowledge the concern
- Provide value and reassurance
- Don't be pushy

## WHEN INTEREST SHOWN
- Gently guide toward order
- Explain simple process
- Mention advance payment requirement"""


# ============================================================================
# CONVENIENCE FUNCTIONS
# ============================================================================

async def analyze_conversation_cli(
    db: AsyncSession,
    conversation_id: uuid.UUID
) -> ConversationAnalysis:
    """
    Convenience function to analyze a single conversation.

    Args:
        db: Database session
        conversation_id: Conversation UUID

    Returns:
        ConversationAnalysis record
    """
    service = TeacherAIService(db)
    return await service.analyze_conversation(conversation_id)


async def analyze_claimed_conversation_cli(
    db: AsyncSession,
    conversation_id: uuid.UUID,
    worker_id: str
) -> ConversationAnalysis:
    """
    Convenience function to analyze a worker-claimed conversation.

    For use by training workers that have already claimed a conversation
    via SELECT ... FOR UPDATE SKIP LOCKED.

    Args:
        db: Database session
        conversation_id: Conversation UUID
        worker_id: ID of the claiming worker

    Returns:
        ConversationAnalysis record
    """
    service = TeacherAIService(db)
    return await service.analyze_claimed_conversation(conversation_id, worker_id)


async def extract_patterns_cli(
    db: AsyncSession,
    min_confidence: float = 0.6
) -> int:
    """
    Convenience function to extract patterns.

    Args:
        db: Database session
        min_confidence: Minimum confidence threshold

    Returns:
        Number of patterns created
    """
    service = TeacherAIService(db)
    return await service.extract_patterns(min_confidence)


async def optimize_prompt_cli(
    db: AsyncSession,
    performance_data: Optional[Dict[str, Any]] = None
) -> Optional[PromptVersion]:
    """
    Convenience function to optimize Student prompt.

    Args:
        db: Database session
        performance_data: Optional performance metrics

    Returns:
        New PromptVersion if updated, None otherwise
    """
    service = TeacherAIService(db)
    return await service.optimize_student_prompt(
        performance_data=performance_data
    )
