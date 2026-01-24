"""
CarbonCraft AI System - Teacher AI Service

The TEACHER AI (Claude Opus 4.5) that:
1. Analyzes conversations to extract patterns
2. Consolidates patterns across multiple conversations
3. Optimizes the STUDENT (Sarvam-M) system prompt
4. Runs weekly learning cycles autonomously

Cost Optimization:
- Uses Haiku for summarization (cheap)
- Uses Opus for analysis (best quality)
- Uses Batch API for 50% discount
- Uses Prompt Caching for up to 90% savings
"""

import json
import logging
import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.anthropic_client import AnthropicClient, DEFAULT_MODELS
from app.services.progress_emitter import ProgressEmitter
from app.models.training import (
    AnalysisStatus,
    ConversationAnalysis,
    ConversationOutcome,
    ExtractedPattern,
    LearningCycle,
    PromptVersion,
    TrainingConversation,
)
from app.services.whatsapp_parser import WhatsAppParser

logger = logging.getLogger(__name__)


# ============================================================================
# TEACHER AI PROMPTS (Carefully designed for token efficiency)
# ============================================================================

SUMMARIZATION_PROMPT = """You are a conversation summarizer for CarbonCraft, a premium metal card customization business in India.

Summarize this sales conversation, extracting ONLY the essential information:

CONVERSATION:
{conversation}

Create a compressed summary (max 500 words) that captures:
1. Customer's initial request and interest
2. Key price discussions and budget mentions
3. All objections raised and how they were handled
4. Final outcome (bought/didn't buy/pending)
5. Any special requests or concerns

Format as:
SUMMARY: [2-3 sentence overview]
INTEREST: [what they wanted]
BUDGET: [if mentioned]
OBJECTIONS: [list each objection and response]
OUTCOME: [result]
KEY_MOMENTS: [turning points]"""


ANALYSIS_PROMPT = """You are an expert sales conversation analyst for CarbonCraft, India's #1 metal card customization brand.

BUSINESS CONTEXT:
- Products: Convert plastic debit/credit cards to premium metal cards
- Price: ₹2,999 - ₹7,999
- Process: Customer pays advance → sends card → CarbonCraft customizes → delivers
- Common objections: Price too high, trust/safety concerns, delivery timing

CONVERSATION SUMMARY:
{summary}

FULL CONVERSATION (for detail reference):
{conversation}

Analyze and respond with ONLY valid JSON (no markdown, no explanation):

{{
  "customer_profile": {{
    "intent": "purchase|inquiry|support|complaint",
    "budget_mentioned": "exact amount or null",
    "budget_flexibility": "high|medium|low",
    "urgency": "high|medium|low",
    "language": "hindi|english|hinglish",
    "style": "formal|casual|brief"
  }},
  "journey": {{
    "stages": ["list of stages: inquiry, interest, objection, negotiation, closing"],
    "touchpoints": 0,
    "days_to_outcome": null
  }},
  "objections": [
    {{
      "type": "price|trust|process|delivery|timing",
      "customer_said": "exact quote",
      "response_given": "how CarbonCraft responded",
      "resolved": true,
      "effectiveness": 7,
      "better_response": "suggestion if effectiveness < 7"
    }}
  ],
  "patterns": {{
    "winning": [
      {{
        "type": "greeting|price_reveal|objection_handling|closing|follow_up",
        "description": "what worked",
        "example": {{"customer": "...", "business": "..."}},
        "why_effective": "reason"
      }}
    ],
    "losing": [
      {{
        "type": "same types",
        "description": "what failed",
        "example": {{"customer": "...", "business": "..."}},
        "improvement": "better approach"
      }}
    ]
  }},
  "training_recommendations": [
    {{
      "trigger": "when customer says X",
      "response": "AI should say Y",
      "reasoning": "because Z"
    }}
  ],
  "scores": {{
    "price_sensitivity": 0.5,
    "urgency": 0.5,
    "trust": 0.5,
    "engagement": 0.5,
    "handling_quality": 0.5
  }},
  "outcome_analysis": {{
    "outcome": "converted|lost|pending",
    "order_value": null,
    "conversion_reason": "why they bought/didn't",
    "turning_point": "key moment",
    "missed_opportunities": []
  }}
}}"""


PATTERN_CONSOLIDATION_PROMPT = """You are analyzing patterns extracted from {count} CarbonCraft sales conversations.

EXISTING PATTERNS IN KNOWLEDGE BASE:
{existing_patterns}

NEW PATTERNS FROM RECENT ANALYSIS:
{new_patterns}

TASK: Consolidate patterns and identify:
1. NEW patterns not in knowledge base (truly novel insights)
2. REINFORCED patterns (seen again, increase confidence)
3. DEPRECATED patterns (contradicted by new data)
4. MERGED patterns (similar patterns to combine)

Respond with ONLY valid JSON:

{{
  "new_patterns": [
    {{
      "type": "pattern_type",
      "name": "short name",
      "description": "what this pattern is",
      "trigger_phrases": ["customer phrases that trigger this"],
      "recommended_response": "best response template",
      "confidence": 0.8,
      "source_count": 5
    }}
  ],
  "reinforced_patterns": [
    {{
      "pattern_id": "existing pattern UUID",
      "additional_evidence": "new supporting data",
      "confidence_boost": 0.05
    }}
  ],
  "deprecated_patterns": [
    {{
      "pattern_id": "existing pattern UUID",
      "reason": "why this should be deprecated"
    }}
  ],
  "merged_patterns": [
    {{
      "keep_id": "pattern UUID to keep",
      "merge_ids": ["pattern UUIDs to merge into it"],
      "merged_description": "combined description"
    }}
  ]
}}"""


PROMPT_OPTIMIZATION_PROMPT = """You are the TEACHER AI responsible for optimizing CarbonCraft's customer service AI (the STUDENT).

CURRENT STUDENT SYSTEM PROMPT:
{current_prompt}

PERFORMANCE DATA (last 7 days):
- Conversations handled: {conversations_handled}
- Conversion rate: {conversion_rate}%
- Common failures: {common_failures}

TOP PERFORMING PATTERNS:
{top_patterns}

RECENT FAILURES TO ADDRESS:
{recent_failures}

NEW PATTERNS DISCOVERED:
{new_patterns}

TASK: Generate an improved system prompt that:
1. Incorporates successful patterns as explicit response guidelines
2. Addresses identified failures with specific handling instructions
3. Adds new pattern-based responses
4. Maintains the core personality, safety rules, and brand voice

Respond with ONLY valid JSON:

{{
  "should_update": true,
  "update_reasoning": "why update is needed or not",
  "change_type": "major|minor|patch",
  "changes_summary": "brief description of changes",
  "new_system_prompt": "complete new system prompt if should_update is true",
  "new_knowledge_additions": ["new FAQs or responses to add"],
  "expected_improvements": ["what should improve"]
}}"""


# =============================================================================
# THINK MODE OPTIMIZED PROMPTS
# =============================================================================

THINK_MODE_ANALYSIS_PROMPT = """You are analyzing CarbonCraft sales conversations for Sarvam-M Think Mode training.

IMPORTANT: Sarvam-M uses Think Mode which reasons in <think> tags before responding.
Extract patterns that show HOW to think, not just WHAT to say.

BUSINESS CONTEXT:
- Products: Convert plastic debit/credit cards to premium metal cards
- Price: ₹2,999 - ₹7,999
- Target: Indian customers speaking Hindi/Hinglish/English
- Key objections: Price, trust, delivery timing, NFC concerns

CONVERSATION:
{conversation}

OUTCOME: {outcome}

Analyze and extract THINKING PATTERNS for the AI. Respond with ONLY valid JSON:

{{
  "thinking_patterns": [
    {{
      "pattern_type": "objection_handling|pricing|closing|trust_building|negotiation|greeting",
      "situation": "When customer says/does X",
      "thinking_steps": [
        "Step 1: Identify the customer's actual concern",
        "Step 2: Consider options/alternatives",
        "Step 3: Choose best approach",
        "Step 4: Formulate response"
      ],
      "trigger_phrases": ["exact phrases that trigger this pattern"],
      "example": {{
        "customer": "Exact customer message",
        "thinking": "What the AI should think (reasoning)",
        "response": "Actual response given"
      }},
      "why_effective": "Why this thinking pattern works",
      "success_indicator": "How to know if it worked"
    }}
  ],
  "response_patterns": [
    {{
      "intent": "pricing|process|safety|order|objection",
      "trigger_phrases": ["phrases that trigger this response"],
      "response_template": "Template response in Hindi/Hinglish",
      "reasoning_hint": "What to consider before responding"
    }}
  ],
  "objection_handlers": [
    {{
      "objection_type": "price_high|no_trust|need_time|no_nfc|delivery_concern",
      "customer_signals": ["phrases indicating this objection"],
      "thinking_approach": "How to analyze this objection",
      "response_strategy": "Strategy for handling",
      "example_response": "Best response seen",
      "effectiveness_score": 0.85
    }}
  ],
  "closing_techniques": [
    {{
      "name": "Technique name",
      "when_to_use": "Situation description",
      "customer_readiness_signals": ["signals customer is ready"],
      "thinking_process": "What to consider before closing",
      "closing_message": "Example closing message"
    }}
  ],
  "language_insights": {{
    "preferred_language": "hindi|hinglish|english",
    "effective_phrases": ["phrases that worked well"],
    "phrases_to_avoid": ["phrases that didn't work"],
    "tone_that_worked": "casual|formal|mixed"
  }},
  "conversation_quality": {{
    "overall_score": 0.8,
    "strengths": ["what was done well"],
    "weaknesses": ["what could be improved"],
    "key_learning": "Main takeaway for AI training"
  }}
}}

Focus on extracting the REASONING PROCESS that leads to successful responses.
The Student AI (Sarvam-M) will use these patterns to improve its thinking."""


THINK_MODE_PROMPT_OPTIMIZATION = """You are the TEACHER AI optimizing prompts for Sarvam-M Think Mode.

Sarvam-M uses Think Mode which:
- Reasons inside <think> tags before responding
- Uses reasoning_effort levels: low, medium, high
- Produces better quality responses with deeper thinking
- Works best with Hindi/Hinglish

CURRENT STUDENT PROMPT:
{current_prompt}

EXTRACTED THINKING PATTERNS (from real conversations):
{thinking_patterns}

TOP PERFORMING RESPONSE PATTERNS:
{top_patterns}

OBJECTION HANDLING INSIGHTS:
{objection_insights}

CLOSING TECHNIQUES THAT WORK:
{closing_techniques}

TASK: Generate an optimized system prompt for Think Mode that:
1. Includes clear THINKING INSTRUCTIONS showing HOW to reason
2. Provides examples of good <think> reasoning
3. Maps customer intents to thinking approaches
4. Incorporates the most effective response patterns
5. Maintains CarbonCraft brand voice in Hindi/Hinglish

The prompt should teach Sarvam-M not just WHAT to say, but HOW to THINK.

Respond with ONLY valid JSON:

{{
  "should_update": true,
  "update_reasoning": "why update is needed",
  "change_type": "major|minor|patch",
  "changes_summary": "what changed",
  "new_system_prompt": "complete optimized prompt with thinking instructions",
  "thinking_examples": [
    {{
      "situation": "customer situation",
      "think_content": "what should be in <think> tags",
      "response": "final response"
    }}
  ],
  "intent_reasoning_map": {{
    "pricing": "how to think about pricing questions",
    "objection": "how to think about objections",
    "closing": "how to think when closing"
  }},
  "expected_improvements": ["what should improve"]
}}"""


class TeacherService:
    """
    The TEACHER AI (Claude Opus 4.5) that:
    1. Analyzes conversations to extract patterns
    2. Consolidates patterns across multiple conversations
    3. Optimizes the STUDENT (Sarvam-M) system prompt
    4. Runs weekly learning cycles autonomously
    """

    def __init__(self, db: AsyncSession):
        """
        Initialize the Teacher service.

        Args:
            db: Async database session
        """
        self.db = db
        self.client = AnthropicClient()
        self.parser = WhatsAppParser()

    # ========================================================================
    # STEP 1: Import and summarize conversations (token-efficient)
    # ========================================================================

    async def import_conversations(
        self,
        file_contents: List[tuple],  # [(filename, content), ...]
        outcomes: Dict[str, str],  # {phone: "converted"|"lost"}
        order_values: Optional[Dict[str, float]] = None
    ) -> str:
        """
        Import WhatsApp conversations for training.

        Args:
            file_contents: List of (filename, content) tuples
            outcomes: Dict mapping phone to outcome
            order_values: Optional dict mapping phone to order value

        Returns:
            import_batch_id for tracking
        """
        import_batch_id = uuid.uuid4()
        order_values = order_values or {}

        imported = []
        for filename, content in file_contents:
            try:
                parsed = self.parser.parse_content(content)

                # Determine outcome from phone number
                outcome = ConversationOutcome.PENDING
                for phone, outcome_str in outcomes.items():
                    # Check if phone matches (handles different formats)
                    if phone in parsed.customer_phone or parsed.customer_phone in phone:
                        outcome = ConversationOutcome(outcome_str)
                        break

                # Get order value
                order_value = None
                for phone, value in order_values.items():
                    if phone in parsed.customer_phone or parsed.customer_phone in phone:
                        order_value = value
                        break

                # Create training conversation record
                training_conv = TrainingConversation(
                    source_file=filename,
                    customer_phone=parsed.customer_phone,
                    import_batch_id=import_batch_id,
                    raw_content=content,
                    message_count=parsed.total_messages,
                    customer_message_count=parsed.customer_messages,
                    business_message_count=parsed.business_messages,
                    first_message_at=parsed.first_message,
                    last_message_at=parsed.last_message,
                    duration_days=parsed.duration_days,
                    outcome=outcome,
                    order_value=order_value,
                    analysis_status=AnalysisStatus.PENDING
                )

                self.db.add(training_conv)
                imported.append(training_conv)

            except Exception as e:
                logger.error(f"Failed to import {filename}: {e}")

        await self.db.commit()
        logger.info(f"Imported {len(imported)} conversations in batch {import_batch_id}")

        return str(import_batch_id)

    async def summarize_conversations_batch(self, batch_id: str) -> int:
        """
        Create compressed summaries for all conversations in a batch.

        Uses Haiku model via batch API for cost efficiency:
        - Haiku: $1/M input tokens
        - Batch discount: 50%
        - Effective: $0.50/M input tokens

        Args:
            batch_id: Import batch ID

        Returns:
            Number of conversations summarized
        """
        # Get pending conversations
        result = await self.db.execute(
            select(TrainingConversation)
            .where(TrainingConversation.import_batch_id == uuid.UUID(batch_id))
            .where(TrainingConversation.summary.is_(None))
        )
        conversations = list(result.scalars().all())

        if not conversations:
            logger.info(f"No conversations to summarize in batch {batch_id}")
            return 0

        # Prepare batch requests
        requests = []
        for conv in conversations:
            parsed = self.parser.parse_content(conv.raw_content)
            # Use compressed format for summarization
            conv_text = parsed.get_summary_for_compression()

            requests.append({
                "custom_id": str(conv.id),
                "content": SUMMARIZATION_PROMPT.format(conversation=conv_text)
            })

        # Create batch (50% discount!)
        batch_id_api = self.client.create_batch(
            requests=requests,
            model=DEFAULT_MODELS["summarization"],
            max_tokens=1024,
            use_cache=True
        )

        # Wait for completion
        results = await self.client.wait_for_batch(batch_id_api)

        # Update conversations with summaries
        summarized = 0
        for result in results:
            if result.get("error"):
                logger.warning(f"Summary failed for {result['custom_id']}: {result['error']}")
                continue

            conv_id = result["custom_id"]
            for conv in conversations:
                if str(conv.id) == conv_id:
                    conv.summary = result["content"]
                    conv.summary_tokens = (
                        result.get("usage", {}).get("input_tokens", 0) +
                        result.get("usage", {}).get("output_tokens", 0)
                    )
                    summarized += 1
                    break

        await self.db.commit()

        logger.info(f"Summarized {summarized} conversations in batch {batch_id}")
        return summarized

    # ========================================================================
    # STEP 2: Analyze conversations (Teacher's main job)
    # ========================================================================

    async def analyze_conversations_batch(self, batch_id: str) -> int:
        """
        Analyze all conversations in a batch using Claude Opus.

        Uses Opus for highest quality pattern extraction:
        - Opus: $15/M input tokens
        - Batch discount: 50%
        - Effective: $7.50/M input tokens

        Args:
            batch_id: Import batch ID

        Returns:
            Number of conversations analyzed
        """
        # Get conversations with summaries but not analyzed
        result = await self.db.execute(
            select(TrainingConversation)
            .where(TrainingConversation.import_batch_id == uuid.UUID(batch_id))
            .where(TrainingConversation.summary.isnot(None))
            .where(TrainingConversation.analysis_status == AnalysisStatus.PENDING)
        )
        conversations = list(result.scalars().all())

        if not conversations:
            logger.info(f"No conversations to analyze in batch {batch_id}")
            return 0

        # Mark as processing
        for conv in conversations:
            conv.analysis_status = AnalysisStatus.PROCESSING
        await self.db.commit()

        # Prepare batch requests
        requests = []
        for conv in conversations:
            parsed = self.parser.parse_content(conv.raw_content)

            requests.append({
                "custom_id": str(conv.id),
                "content": ANALYSIS_PROMPT.format(
                    summary=conv.summary or "",
                    conversation=parsed.get_conversation_text(include_timestamps=False)[:8000]
                )
            })

        # Create batch with Opus for best analysis quality
        batch_id_api = self.client.create_batch(
            requests=requests,
            model=DEFAULT_MODELS["analysis"],
            max_tokens=4096,
            use_cache=True
        )

        # Wait for completion
        results = await self.client.wait_for_batch(batch_id_api)

        # Process results
        analyzed_count = 0
        for result in results:
            conv_id = result["custom_id"]
            conv = next((c for c in conversations if str(c.id) == conv_id), None)
            if not conv:
                continue

            if result.get("error"):
                conv.analysis_status = AnalysisStatus.FAILED
                logger.warning(f"Analysis failed for {conv_id}: {result['error']}")
                continue

            try:
                # Parse JSON response
                analysis_data = self._parse_json_response(result["content"])

                # Create analysis record
                analysis = ConversationAnalysis(
                    conversation_id=conv.id,
                    customer_intent=analysis_data.get("customer_profile", {}).get("intent"),
                    customer_budget=analysis_data.get("customer_profile", {}).get("budget_mentioned"),
                    budget_flexibility=analysis_data.get("customer_profile", {}).get("budget_flexibility"),
                    urgency_level=analysis_data.get("customer_profile", {}).get("urgency"),
                    language_preference=analysis_data.get("customer_profile", {}).get("language"),
                    communication_style=analysis_data.get("customer_profile", {}).get("style"),
                    journey_stages=analysis_data.get("journey", {}).get("stages", []),
                    touchpoints_count=analysis_data.get("journey", {}).get("touchpoints", 0),
                    days_to_convert=analysis_data.get("journey", {}).get("days_to_outcome"),
                    objections=analysis_data.get("objections", []),
                    objection_success_rate=self._calc_objection_success_rate(
                        analysis_data.get("objections", [])
                    ),
                    winning_patterns=analysis_data.get("patterns", {}).get("winning", []),
                    losing_patterns=analysis_data.get("patterns", {}).get("losing", []),
                    training_recommendations=analysis_data.get("training_recommendations", []),
                    price_sensitivity=analysis_data.get("scores", {}).get("price_sensitivity"),
                    urgency_score=analysis_data.get("scores", {}).get("urgency"),
                    trust_score=analysis_data.get("scores", {}).get("trust"),
                    engagement_score=analysis_data.get("scores", {}).get("engagement"),
                    handling_quality=analysis_data.get("scores", {}).get("handling_quality"),
                    conversion_reason=analysis_data.get("outcome_analysis", {}).get("conversion_reason"),
                    key_turning_point=analysis_data.get("outcome_analysis", {}).get("turning_point"),
                    missed_opportunities=analysis_data.get("outcome_analysis", {}).get(
                        "missed_opportunities", []
                    ),
                    analysis_tokens_used=(
                        result.get("usage", {}).get("input_tokens", 0) +
                        result.get("usage", {}).get("output_tokens", 0)
                    )
                )

                self.db.add(analysis)
                conv.analysis_status = AnalysisStatus.COMPLETED
                conv.analyzed_at = datetime.utcnow()
                analyzed_count += 1

            except Exception as e:
                logger.error(f"Failed to process analysis for {conv_id}: {e}")
                conv.analysis_status = AnalysisStatus.FAILED

        await self.db.commit()

        logger.info(f"Analyzed {analyzed_count} conversations in batch {batch_id}")
        return analyzed_count

    # ========================================================================
    # STEP 3: Extract and consolidate patterns
    # ========================================================================

    async def extract_patterns_from_analyses(self, min_confidence: float = 0.6) -> int:
        """
        Extract patterns from all completed analyses.

        Consolidates with existing patterns to avoid duplicates.

        Args:
            min_confidence: Minimum confidence score for new patterns

        Returns:
            Number of new patterns created
        """
        # Get all analyses with patterns
        result = await self.db.execute(
            select(ConversationAnalysis)
            .where(ConversationAnalysis.winning_patterns.isnot(None))
        )
        analyses = list(result.scalars().all())

        if not analyses:
            logger.info("No analyses with patterns to extract")
            return 0

        # Get existing patterns
        existing_result = await self.db.execute(
            select(ExtractedPattern).where(ExtractedPattern.is_active == True)
        )
        existing_patterns = list(existing_result.scalars().all())

        # Collect all new patterns from analyses
        new_patterns = []
        for analysis in analyses:
            for pattern in (analysis.winning_patterns or []):
                pattern["source_id"] = str(analysis.conversation_id)
                pattern["effectiveness"] = "high"
                new_patterns.append(pattern)

            for rec in (analysis.training_recommendations or []):
                new_patterns.append({
                    "type": "ai_training",
                    "description": rec.get("trigger", ""),
                    "example": {"customer": rec.get("trigger"), "business": rec.get("response")},
                    "why_effective": rec.get("reasoning"),
                    "source_id": str(analysis.conversation_id)
                })

        if not new_patterns:
            logger.info("No new patterns to extract")
            return 0

        # Use Claude to consolidate patterns
        response = await self.client.chat_with_structured_output(
            messages=[{
                "role": "user",
                "content": PATTERN_CONSOLIDATION_PROMPT.format(
                    count=len(analyses),
                    existing_patterns=json.dumps([{
                        "id": str(p.id),
                        "type": p.pattern_type,
                        "name": p.pattern_name,
                        "triggers": p.trigger_phrases
                    } for p in existing_patterns[:50]], indent=2),
                    new_patterns=json.dumps(new_patterns[:100], indent=2)
                )
            }],
            system_prompt="You are a pattern consolidation expert. Analyze patterns and identify new, reinforced, deprecated, and merged patterns. Respond with valid JSON only.",
            model=DEFAULT_MODELS["consolidation"],
            max_tokens=4096
        )

        consolidation = response.get("parsed_content", {})
        if not consolidation:
            logger.warning("Failed to parse pattern consolidation response")
            return 0

        # Create new patterns
        created_count = 0
        for pattern_data in consolidation.get("new_patterns", []):
            if pattern_data.get("confidence", 0) >= min_confidence:
                # Collect source conversation IDs
                source_ids = []
                source_id = pattern_data.get("source_id")
                if source_id:
                    try:
                        source_ids.append(uuid.UUID(source_id))
                    except (ValueError, TypeError):
                        pass
                # Also check for source_ids array if provided by consolidation
                for sid in pattern_data.get("source_ids", []):
                    try:
                        source_ids.append(uuid.UUID(sid))
                    except (ValueError, TypeError):
                        pass

                pattern = ExtractedPattern(
                    pattern_type=pattern_data.get("type", "general"),
                    pattern_name=pattern_data.get("name", "")[:200],
                    description=pattern_data.get("description"),
                    trigger_phrases=pattern_data.get("trigger_phrases", []),
                    response_template=pattern_data.get("recommended_response"),
                    times_observed=pattern_data.get("source_count", 1),
                    success_rate=pattern_data.get("confidence"),
                    avg_effectiveness_score=pattern_data.get("confidence"),
                    source_conversation_ids=source_ids if source_ids else None
                )
                self.db.add(pattern)
                created_count += 1

        # Update reinforced patterns
        reinforced_count = 0
        for reinforced in consolidation.get("reinforced_patterns", []):
            pattern_id = reinforced.get("pattern_id")
            for existing in existing_patterns:
                if str(existing.id) == pattern_id:
                    existing.times_observed += 1
                    existing.success_rate = min(
                        1.0,
                        (existing.success_rate or 0.5) + reinforced.get("confidence_boost", 0.05)
                    )
                    existing.last_observed_at = datetime.utcnow()
                    reinforced_count += 1
                    break

        # Mark deprecated patterns
        deprecated_count = 0
        for deprecated in consolidation.get("deprecated_patterns", []):
            pattern_id = deprecated.get("pattern_id")
            for existing in existing_patterns:
                if str(existing.id) == pattern_id:
                    existing.is_active = False
                    deprecated_count += 1
                    break

        await self.db.commit()

        logger.info(
            f"Pattern extraction complete: {created_count} new, "
            f"{reinforced_count} reinforced, {deprecated_count} deprecated"
        )
        return created_count

    # ========================================================================
    # STEP 4: Optimize Student (Sarvam-M) prompt
    # ========================================================================

    async def get_current_student_prompt(self) -> Optional[PromptVersion]:
        """Get the currently active Sarvam-M prompt"""
        result = await self.db.execute(
            select(PromptVersion)
            .where(PromptVersion.is_active == True)
            .order_by(PromptVersion.created_at.desc())
            .limit(1)
        )
        return result.scalar_one_or_none()

    async def optimize_student_prompt(
        self,
        force_update: bool = False,
        performance_data: Optional[Dict] = None
    ) -> Optional[PromptVersion]:
        """
        Have Teacher AI analyze and potentially update Student's prompt.

        Args:
            force_update: If True, generate new prompt even if no issues detected
            performance_data: Optional performance metrics to consider

        Returns:
            New PromptVersion if updated, None otherwise
        """
        # Get current prompt
        current = await self.get_current_student_prompt()
        current_prompt = current.system_prompt if current else self._get_default_prompt()

        # Get top performing patterns
        patterns_result = await self.db.execute(
            select(ExtractedPattern)
            .where(ExtractedPattern.is_active == True)
            .order_by(ExtractedPattern.success_rate.desc())
            .limit(20)
        )
        top_patterns = list(patterns_result.scalars().all())

        # Get recent failures (low handling_quality scores)
        failures_result = await self.db.execute(
            select(ConversationAnalysis)
            .where(ConversationAnalysis.handling_quality < 0.5)
            .order_by(ConversationAnalysis.created_at.desc())
            .limit(10)
        )
        recent_failures = list(failures_result.scalars().all())

        # Get new patterns not yet in prompt
        new_patterns_result = await self.db.execute(
            select(ExtractedPattern)
            .where(ExtractedPattern.is_active == True)
            .where(ExtractedPattern.created_at > (current.created_at if current else datetime.min))
            .limit(10)
        )
        new_patterns = list(new_patterns_result.scalars().all())

        # Prepare performance data
        perf_data = performance_data or {}

        # Ask Teacher to optimize
        response = await self.client.chat_with_structured_output(
            messages=[{
                "role": "user",
                "content": PROMPT_OPTIMIZATION_PROMPT.format(
                    current_prompt=current_prompt[:4000],
                    conversations_handled=perf_data.get("conversations_handled", "N/A"),
                    conversion_rate=perf_data.get("conversion_rate", "N/A"),
                    common_failures=json.dumps([{
                        "reason": f.conversion_reason,
                        "missed": f.missed_opportunities
                    } for f in recent_failures[:5]], indent=2),
                    top_patterns=json.dumps([{
                        "type": p.pattern_type,
                        "trigger": p.trigger_phrases[:3] if p.trigger_phrases else [],
                        "response": p.response_template[:200] if p.response_template else "",
                        "success_rate": p.success_rate
                    } for p in top_patterns[:10]], indent=2),
                    recent_failures=json.dumps([{
                        "objections_failed": [
                            o for o in (f.objections or []) if not o.get("resolved")
                        ],
                        "missed": f.missed_opportunities
                    } for f in recent_failures[:5]], indent=2),
                    new_patterns=json.dumps([{
                        "type": p.pattern_type,
                        "trigger": p.trigger_phrases[:3] if p.trigger_phrases else [],
                        "response": p.response_template[:200] if p.response_template else ""
                    } for p in new_patterns], indent=2)
                )
            }],
            system_prompt="You are the TEACHER AI. Your job is to optimize the STUDENT AI's prompt. Be decisive - if improvements are needed, make them. Respond with valid JSON only.",
            model=DEFAULT_MODELS["optimization"],
            max_tokens=8192
        )

        optimization = response.get("parsed_content", {})
        if not optimization:
            logger.warning("Failed to parse prompt optimization response")
            return None

        # Check if update is needed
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
            generated_by="teacher_ai",
            generation_reasoning=optimization.get("update_reasoning"),
            is_active=True
        )

        # Deactivate current prompt
        if current:
            current.is_active = False
            current.deactivated_at = datetime.utcnow()

        new_prompt.activated_at = datetime.utcnow()
        self.db.add(new_prompt)
        await self.db.commit()

        logger.info(
            f"Teacher AI created new prompt version {new_version}: "
            f"{optimization.get('changes_summary')}"
        )

        return new_prompt

    # ========================================================================
    # STEP 5: Run complete learning cycle
    # ========================================================================

    async def run_learning_cycle(
        self,
        cycle_type: str = "weekly",
        batch_id: Optional[str] = None,
        conversation_id: Optional[str] = None,
        progress_emitter: Optional[ProgressEmitter] = None
    ) -> LearningCycle:
        """
        Run a complete learning cycle:
        1. Summarize new conversations
        2. Analyze with Teacher AI
        3. Extract patterns
        4. Optimize Student prompt if needed

        Args:
            cycle_type: Type of cycle (initial, weekly, triggered)
            batch_id: Optional specific batch to process
            conversation_id: Optional single conversation ID for testing
            progress_emitter: Optional emitter for real-time progress updates

        Returns:
            LearningCycle record with results
        """
        # Create cycle record
        cycle_count_result = await self.db.execute(select(func.count(LearningCycle.id)))
        cycle_number = cycle_count_result.scalar() + 1

        cycle = LearningCycle(
            cycle_number=cycle_number,
            cycle_type=cycle_type,
            status="processing",
            started_at=datetime.utcnow()
        )
        self.db.add(cycle)
        await self.db.commit()
        await self.db.refresh(cycle)

        # Create progress emitter if not provided
        emitter = progress_emitter or ProgressEmitter.get_or_create(str(cycle.id))

        self.client.reset_cost_tracking()

        try:
            # ===== STEP 1: Load conversations =====
            await emitter.emit(
                step="init",
                message=f"Starting Learning Cycle #{cycle_number}",
                progress=0,
                details={"cycle_type": cycle_type}
            )

            # Build query based on what's provided
            if conversation_id:
                # Single conversation test mode
                query = select(TrainingConversation).where(
                    TrainingConversation.id == uuid.UUID(conversation_id)
                )
            elif batch_id:
                query = select(TrainingConversation).where(
                    TrainingConversation.import_batch_id == uuid.UUID(batch_id)
                )
            else:
                query = select(TrainingConversation).where(
                    TrainingConversation.analysis_status == AnalysisStatus.PENDING
                )

            result = await self.db.execute(query)
            conversations = list(result.scalars().all())

            if not conversations:
                await emitter.emit_complete(
                    "No new conversations to process",
                    details={"conversations": 0}
                )
                cycle.status = "completed"
                cycle.completed_at = datetime.utcnow()
                cycle.cycle_summary = "No new conversations to process"
                await self.db.commit()
                return cycle

            await emitter.emit(
                step="loading",
                message=f"Found {len(conversations)} conversations to analyze",
                progress=5,
                details={
                    "count": len(conversations),
                    "total_messages": sum(c.message_count for c in conversations)
                }
            )

            # Track metrics
            cycle.conversations_analyzed = len(conversations)
            cycle.converted_count = len([
                c for c in conversations if c.outcome == ConversationOutcome.CONVERTED
            ])
            cycle.lost_count = len([
                c for c in conversations if c.outcome == ConversationOutcome.LOST
            ])
            cycle.total_messages = sum(c.message_count for c in conversations)

            # ===== STEP 2: Summarize conversations =====
            await emitter.emit(
                step="summarizing",
                message="Summarizing conversations with Claude Haiku...",
                progress=10,
                details={"model": "claude-haiku-4-5", "purpose": "cost-efficient compression"}
            )

            await emitter.emit_thinking(
                "Using Haiku model for summarization - it's fast and cheap, "
                "perfect for compressing conversations before deep analysis"
            )

            summarized_count = 0

            # For single conversation, use direct API call instead of batch
            if conversation_id and len(conversations) == 1:
                conv = conversations[0]
                if not conv.summary:
                    await emitter.emit(
                        step="summarizing",
                        message="Summarizing single conversation...",
                        progress=15,
                    )
                    parsed = self.parser.parse_content(conv.raw_content)
                    conv_text = parsed.get_summary_for_compression()

                    response = await self.client.chat(
                        messages=[{"role": "user", "content": SUMMARIZATION_PROMPT.format(conversation=conv_text)}],
                        system_prompt="You are a conversation summarizer. Create concise summaries.",
                        model=DEFAULT_MODELS["summarization"],
                        max_tokens=1024
                    )
                    conv.summary = response["content"]
                    conv.summary_tokens = response.get("usage", {}).get("input_tokens", 0) + response.get("usage", {}).get("output_tokens", 0)
                    await self.db.commit()
                    summarized_count = 1
            else:
                # Use batch API for multiple conversations
                batch_ids = list(set(str(c.import_batch_id) for c in conversations if c.import_batch_id))
                for i, bid in enumerate(batch_ids):
                    await emitter.emit(
                        step="summarizing",
                        message=f"Summarizing batch {i + 1}/{len(batch_ids)}...",
                        progress=10 + (20 * (i + 1) / len(batch_ids)),
                    )
                    count = await self.summarize_conversations_batch(bid)
                    summarized_count += count

            await emitter.emit(
                step="summarizing",
                message=f"Summarized {summarized_count} conversations",
                status="completed",
                progress=30,
            )

            # ===== STEP 3: Deep Analysis with Sonnet =====
            analysis_model = DEFAULT_MODELS["analysis"]
            model_name = "Sonnet" if "sonnet" in analysis_model.lower() else "Opus" if "opus" in analysis_model.lower() else "Haiku"
            await emitter.emit(
                step="analyzing",
                message=f"Deep analysis with Claude {model_name} (Teacher AI)...",
                progress=35,
                details={"model": analysis_model, "purpose": "pattern extraction"}
            )

            await emitter.emit_thinking(
                "Now using Sonnet 4.5 - excellent quality at lower cost - to deeply analyze "
                "each conversation for winning patterns, objection handling, and insights"
            )

            analyzed_count = 0

            # For single conversation, use direct API call instead of batch
            if conversation_id and len(conversations) == 1:
                conv = conversations[0]
                if conv.summary and conv.analysis_status != AnalysisStatus.COMPLETED:
                    await emitter.emit(
                        step="analyzing",
                        message="Analyzing single conversation with Sonnet...",
                        progress=45,
                    )

                    conv.analysis_status = AnalysisStatus.PROCESSING
                    await self.db.commit()

                    parsed = self.parser.parse_content(conv.raw_content)

                    response = await self.client.chat_with_structured_output(
                        messages=[{
                            "role": "user",
                            "content": ANALYSIS_PROMPT.format(
                                summary=conv.summary or "",
                                conversation=parsed.get_conversation_text(include_timestamps=False)[:8000]
                            )
                        }],
                        system_prompt="You are an expert sales conversation analyst. Respond with valid JSON only.",
                        model=DEFAULT_MODELS["analysis"],
                        max_tokens=4096
                    )

                    analysis_data = response.get("parsed_content", {})
                    if analysis_data:
                        analysis = ConversationAnalysis(
                            conversation_id=conv.id,
                            customer_intent=analysis_data.get("customer_profile", {}).get("intent"),
                            customer_budget=analysis_data.get("customer_profile", {}).get("budget_mentioned"),
                            budget_flexibility=analysis_data.get("customer_profile", {}).get("budget_flexibility"),
                            urgency_level=analysis_data.get("customer_profile", {}).get("urgency"),
                            language_preference=analysis_data.get("customer_profile", {}).get("language"),
                            communication_style=analysis_data.get("customer_profile", {}).get("style"),
                            journey_stages=analysis_data.get("journey", {}).get("stages", []),
                            touchpoints_count=analysis_data.get("journey", {}).get("touchpoints", 0),
                            days_to_convert=analysis_data.get("journey", {}).get("days_to_outcome"),
                            objections=analysis_data.get("objections", []),
                            objection_success_rate=self._calc_objection_success_rate(analysis_data.get("objections", [])),
                            winning_patterns=analysis_data.get("patterns", {}).get("winning", []),
                            losing_patterns=analysis_data.get("patterns", {}).get("losing", []),
                            training_recommendations=analysis_data.get("training_recommendations", []),
                            price_sensitivity=analysis_data.get("scores", {}).get("price_sensitivity"),
                            urgency_score=analysis_data.get("scores", {}).get("urgency"),
                            trust_score=analysis_data.get("scores", {}).get("trust"),
                            engagement_score=analysis_data.get("scores", {}).get("engagement"),
                            handling_quality=analysis_data.get("scores", {}).get("handling_quality"),
                            conversion_reason=analysis_data.get("outcome_analysis", {}).get("conversion_reason"),
                            key_turning_point=analysis_data.get("outcome_analysis", {}).get("turning_point"),
                            missed_opportunities=analysis_data.get("outcome_analysis", {}).get("missed_opportunities", []),
                            analysis_tokens_used=response.get("usage", {}).get("input_tokens", 0) + response.get("usage", {}).get("output_tokens", 0)
                        )
                        self.db.add(analysis)
                        conv.analysis_status = AnalysisStatus.COMPLETED
                        conv.analyzed_at = datetime.utcnow()
                        await self.db.commit()
                        analyzed_count = 1
                    else:
                        conv.analysis_status = AnalysisStatus.FAILED
                        await self.db.commit()
            else:
                # Use batch API for multiple conversations
                batch_ids = list(set(str(c.import_batch_id) for c in conversations if c.import_batch_id))
                for i, bid in enumerate(batch_ids):
                    await emitter.emit(
                        step="analyzing",
                        message=f"Analyzing batch {i + 1}/{len(batch_ids)} with Sonnet...",
                        progress=35 + (25 * (i + 1) / len(batch_ids)),
                    )
                    count = await self.analyze_conversations_batch(bid)
                    analyzed_count += count

            await emitter.emit(
                step="analyzing",
                message=f"Analyzed {analyzed_count} conversations",
                status="completed",
                progress=60,
            )

            # ===== STEP 4: Extract Patterns =====
            await emitter.emit(
                step="patterns",
                message="Extracting and consolidating patterns...",
                progress=65,
            )

            await emitter.emit_thinking(
                "Consolidating patterns across all conversations... "
                "Looking for recurring winning strategies and common failure points"
            )

            new_patterns = await self.extract_patterns_from_analyses()
            cycle.new_patterns_discovered = new_patterns

            await emitter.emit(
                step="patterns",
                message=f"Discovered {new_patterns} new patterns",
                status="completed",
                progress=75,
                details={"new_patterns": new_patterns}
            )

            # ===== STEP 5: Detect Drift =====
            await emitter.emit(
                step="drift",
                message="Checking for conversation drift...",
                progress=80,
            )

            drift_info = await self._detect_drift()
            cycle.drift_detected = drift_info["detected"]
            cycle.drift_severity = drift_info.get("severity")
            cycle.drift_details = drift_info

            if drift_info["detected"]:
                await emitter.emit(
                    step="drift",
                    message=f"⚠️ Drift detected: {drift_info.get('reason', 'Performance change detected')}",
                    status="info",
                    progress=82,
                    details=drift_info
                )
            else:
                await emitter.emit(
                    step="drift",
                    message="No significant drift detected",
                    status="completed",
                    progress=82,
                )

            # ===== STEP 6: Optimize Prompt =====
            await emitter.emit(
                step="optimizing",
                message="Checking if Student AI prompt needs optimization...",
                progress=85,
            )

            current_prompt = await self.get_current_student_prompt()
            old_version = current_prompt.version if current_prompt else "0.0.0"

            should_force = drift_info["detected"] and drift_info.get("severity") == "high"

            if should_force:
                await emitter.emit_thinking(
                    "High drift severity detected - forcing prompt optimization "
                    "to incorporate new patterns and fix issues"
                )

            new_prompt = await self.optimize_student_prompt(force_update=should_force)

            if new_prompt:
                cycle.prompt_updated = True
                cycle.old_prompt_version = old_version
                cycle.new_prompt_version = new_prompt.version
                cycle.update_reasoning = new_prompt.generation_reasoning

                await emitter.emit(
                    step="optimizing",
                    message=f"Generated new prompt version {new_prompt.version}",
                    status="completed",
                    progress=95,
                    details={
                        "old_version": old_version,
                        "new_version": new_prompt.version,
                        "changes": new_prompt.change_summary
                    }
                )
            else:
                await emitter.emit(
                    step="optimizing",
                    message="Prompt is optimal, no changes needed",
                    status="completed",
                    progress=95,
                )

            # ===== FINALIZE =====
            cost_summary = self.client.get_cost_summary()
            cycle.total_tokens_used = (
                cost_summary["total_input_tokens"] + cost_summary["total_output_tokens"]
            )
            cycle.total_cost_usd = cost_summary["total_cost_usd"]
            cycle.status = "completed"
            cycle.completed_at = datetime.utcnow()

            cycle.cycle_summary = f"""
Learning Cycle #{cycle_number} Complete:
- Conversations analyzed: {cycle.conversations_analyzed}
- Converted: {cycle.converted_count}, Lost: {cycle.lost_count}
- New patterns discovered: {new_patterns}
- Drift detected: {cycle.drift_detected} ({drift_info.get('severity', 'none')})
- Prompt updated: {cycle.prompt_updated}
- Total cost: ${cycle.total_cost_usd:.4f}
"""

            await self.db.commit()

            await emitter.emit_complete(
                f"Learning Cycle #{cycle_number} completed successfully!",
                details={
                    "conversations_analyzed": cycle.conversations_analyzed,
                    "patterns_discovered": new_patterns,
                    "prompt_updated": cycle.prompt_updated,
                    "cost_usd": round(cycle.total_cost_usd, 4),
                    "tokens_used": cycle.total_tokens_used
                }
            )

            logger.info(f"Learning cycle #{cycle_number} completed: ${cycle.total_cost_usd:.4f}")
            return cycle

        except Exception as e:
            import traceback
            error_details = traceback.format_exc()

            cycle.status = "failed"
            cycle.cycle_summary = f"Error: {type(e).__name__}: {str(e)}"
            await self.db.commit()

            await emitter.emit_error(
                f"Learning cycle failed: {str(e)}",
                details={"error": str(e), "type": type(e).__name__, "traceback": error_details[:2000]}
            )

            logger.error(f"Learning cycle failed: {type(e).__name__}: {e}\n{error_details}")
            raise

    # ========================================================================
    # Helper methods
    # ========================================================================

    async def _detect_drift(self) -> Dict[str, Any]:
        """
        Detect if conversation patterns are drifting from baseline.

        Checks for:
        - Declining handling quality
        - Increasing objection failure rate
        - New types of questions not being handled well
        """
        # Get recent analyses
        recent_result = await self.db.execute(
            select(ConversationAnalysis)
            .order_by(ConversationAnalysis.created_at.desc())
            .limit(50)
        )
        recent = list(recent_result.scalars().all())

        if len(recent) < 10:
            return {"detected": False, "reason": "Not enough data"}

        # Calculate average scores
        avg_trust = sum(a.trust_score or 0.5 for a in recent) / len(recent)
        avg_handling = sum(a.handling_quality or 0.5 for a in recent) / len(recent)

        # Check for concerning patterns
        drift: Dict[str, Any] = {
            "detected": False,
            "severity": "none",
            "metrics": {
                "avg_trust": avg_trust,
                "avg_handling": avg_handling
            }
        }

        if avg_handling < 0.4:
            drift["detected"] = True
            drift["severity"] = "high"
            drift["reason"] = "Handling quality dropped significantly"
        elif avg_handling < 0.5:
            drift["detected"] = True
            drift["severity"] = "medium"
            drift["reason"] = "Handling quality below threshold"
        elif avg_trust < 0.4:
            drift["detected"] = True
            drift["severity"] = "medium"
            drift["reason"] = "Trust scores declining"

        return drift

    def _parse_json_response(self, content: str) -> Dict:
        """Parse JSON from Claude response, handling markdown code blocks"""
        # Remove markdown code blocks if present
        if "```json" in content:
            content = content.split("```json")[1].split("```")[0]
        elif "```" in content:
            content = content.split("```")[1].split("```")[0]

        return json.loads(content.strip())

    def _calc_objection_success_rate(self, objections: List[Dict]) -> float:
        """Calculate objection handling success rate"""
        if not objections:
            return 1.0
        resolved = sum(1 for o in objections if o.get("resolved"))
        return resolved / len(objections)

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

    # ========================================================================
    # THINK MODE PATTERN EXTRACTION
    # ========================================================================

    async def analyze_for_think_mode(
        self,
        conversation_id: str,
        progress_emitter: Optional[ProgressEmitter] = None
    ) -> Dict[str, Any]:
        """
        Analyze a conversation specifically for Think Mode pattern extraction.

        This extracts HOW to think, not just WHAT to say:
        - Thinking steps for each pattern
        - Reasoning approaches for different intents
        - Objection handling strategies
        - Closing techniques

        Args:
            conversation_id: UUID of the conversation to analyze
            progress_emitter: Optional progress emitter

        Returns:
            Dict with extracted thinking patterns
        """
        # Local language analysis function (replaces removed sarvam_config.LanguageDistribution)
        def analyze_language_distribution(text: str) -> Dict[str, float]:
            """Simple language distribution analysis for Hindi/English/Hinglish."""
            if not text:
                return {"hinglish": 1.0}

            text_lower = text.lower()
            hindi_indicators = ["hai", "nahi", "kya", "mein", "ke", "ki", "ho", "bhai", "sir", "ji", "aap"]
            english_indicators = ["the", "is", "are", "you", "we", "can", "will", "how", "what", "please"]

            hindi_count = sum(1 for w in hindi_indicators if f" {w} " in f" {text_lower} ")
            english_count = sum(1 for w in english_indicators if f" {w} " in f" {text_lower} ")
            total = hindi_count + english_count + 1  # +1 to avoid division by zero

            if hindi_count > english_count * 2:
                return {"hindi": 0.7, "hinglish": 0.2, "english": 0.1}
            elif english_count > hindi_count * 2:
                return {"english": 0.7, "hinglish": 0.2, "hindi": 0.1}
            else:
                return {"hinglish": 0.6, "hindi": 0.2, "english": 0.2}

        # Get conversation
        result = await self.db.execute(
            select(TrainingConversation)
            .where(TrainingConversation.id == uuid.UUID(conversation_id))
        )
        conv = result.scalar_one_or_none()

        if not conv:
            raise ValueError(f"Conversation {conversation_id} not found")

        emitter = progress_emitter or ProgressEmitter.get_or_create(conversation_id)

        await emitter.emit(
            step="think_mode_analysis",
            message="Analyzing conversation for Think Mode patterns...",
            progress=10,
        )

        # Parse conversation
        parsed = self.parser.parse_content(conv.raw_content)
        conversation_text = parsed.get_conversation_text(include_timestamps=False)

        # Call Claude with Think Mode analysis prompt
        response = await self.client.chat_with_structured_output(
            messages=[{
                "role": "user",
                "content": THINK_MODE_ANALYSIS_PROMPT.format(
                    conversation=conversation_text[:10000],
                    outcome=conv.outcome.value if conv.outcome else "unknown"
                )
            }],
            system_prompt="You are analyzing sales conversations for Sarvam-M Think Mode training. Extract thinking patterns, not just response templates. Respond with valid JSON only.",
            model=DEFAULT_MODELS["analysis"],
            max_tokens=4096
        )

        analysis_data = response.get("parsed_content", {})

        if not analysis_data:
            await emitter.emit_error("Failed to parse Think Mode analysis response")
            return {}

        await emitter.emit(
            step="think_mode_analysis",
            message="Extracting thinking patterns...",
            progress=50,
        )

        # Store extracted patterns with thinking steps
        patterns_created = 0
        for pattern_data in analysis_data.get("thinking_patterns", []):
            # Analyze language distribution
            example = pattern_data.get("example", {})
            response_text = example.get("response", "")
            lang_dist = analyze_language_distribution(response_text)

            # Create pattern with Think Mode fields
            pattern = ExtractedPattern(
                pattern_type=pattern_data.get("pattern_type", "general"),
                pattern_name=pattern_data.get("situation", "")[:200],
                description=pattern_data.get("why_effective"),
                trigger_phrases=pattern_data.get("trigger_phrases", []),
                response_template=example.get("response"),
                example_exchange={
                    "customer": example.get("customer", ""),
                    "business": example.get("response", ""),
                    "thinking": example.get("thinking", "")
                },
                # Think Mode specific fields
                thinking_steps="\n".join(pattern_data.get("thinking_steps", [])),
                why_effective=pattern_data.get("why_effective"),
                reasoning_effort=self._determine_reasoning_effort(pattern_data.get("pattern_type")),
                # Language distribution
                language_distribution=lang_dist,
                primary_language=max(lang_dist, key=lang_dist.get) if lang_dist else "hinglish",
                # Source tracking
                source_conversation_ids=[conv.id],
                times_observed=1,
                success_rate=0.7 if conv.outcome == ConversationOutcome.CONVERTED else 0.3
            )

            self.db.add(pattern)
            patterns_created += 1

        # Store objection handlers
        for handler in analysis_data.get("objection_handlers", []):
            pattern = ExtractedPattern(
                pattern_type="objection_handling",
                pattern_name=f"Handle: {handler.get('objection_type', 'unknown')}",
                description=handler.get("thinking_approach"),
                trigger_phrases=handler.get("customer_signals", []),
                response_template=handler.get("example_response"),
                thinking_steps=handler.get("thinking_approach"),
                why_effective=handler.get("response_strategy"),
                avg_effectiveness_score=handler.get("effectiveness_score", 0.5),
                source_conversation_ids=[conv.id],
                times_observed=1
            )
            self.db.add(pattern)
            patterns_created += 1

        # Store closing techniques
        for technique in analysis_data.get("closing_techniques", []):
            pattern = ExtractedPattern(
                pattern_type="closing",
                pattern_name=technique.get("name", "Closing Technique"),
                description=technique.get("when_to_use"),
                trigger_phrases=technique.get("customer_readiness_signals", []),
                response_template=technique.get("closing_message"),
                thinking_steps=technique.get("thinking_process"),
                source_conversation_ids=[conv.id],
                times_observed=1
            )
            self.db.add(pattern)
            patterns_created += 1

        await self.db.commit()

        await emitter.emit(
            step="think_mode_analysis",
            message=f"Extracted {patterns_created} Think Mode patterns",
            status="completed",
            progress=100,
            details={
                "patterns_created": patterns_created,
                "thinking_patterns": len(analysis_data.get("thinking_patterns", [])),
                "objection_handlers": len(analysis_data.get("objection_handlers", [])),
                "closing_techniques": len(analysis_data.get("closing_techniques", [])),
                "language_insights": analysis_data.get("language_insights", {}),
                "quality_score": analysis_data.get("conversation_quality", {}).get("overall_score", 0)
            }
        )

        return {
            "patterns_created": patterns_created,
            "analysis": analysis_data,
            "conversation_quality": analysis_data.get("conversation_quality", {})
        }

    def _determine_reasoning_effort(self, pattern_type: str) -> str:
        """
        Determine appropriate reasoning_effort for a pattern type.

        Args:
            pattern_type: Type of pattern

        Returns:
            One of "low", "medium", "high"
        """
        high_effort_types = [
            "objection_handling", "negotiation", "complaint",
            "trust_building", "complex_order"
        ]
        low_effort_types = ["greeting", "follow_up", "status"]

        if pattern_type in high_effort_types:
            return "high"
        elif pattern_type in low_effort_types:
            return "low"
        return "medium"

    async def optimize_prompt_for_think_mode(
        self,
        force_update: bool = False
    ) -> Optional[PromptVersion]:
        """
        Optimize the Student prompt specifically for Sarvam-M Think Mode.

        Uses the THINK_MODE_PROMPT_OPTIMIZATION prompt to generate
        a prompt that teaches HOW to think, not just WHAT to say.

        Args:
            force_update: Force prompt generation even if no issues detected

        Returns:
            New PromptVersion if updated, None otherwise
        """
        # Get current prompt
        current = await self.get_current_student_prompt()
        current_prompt = current.system_prompt if current else self._get_default_prompt()

        # Get patterns with thinking steps
        patterns_result = await self.db.execute(
            select(ExtractedPattern)
            .where(ExtractedPattern.is_active == True)
            .where(ExtractedPattern.thinking_steps.isnot(None))
            .order_by(ExtractedPattern.success_rate.desc())
            .limit(20)
        )
        thinking_patterns = list(patterns_result.scalars().all())

        # Get top performing patterns (any type)
        top_result = await self.db.execute(
            select(ExtractedPattern)
            .where(ExtractedPattern.is_active == True)
            .order_by(ExtractedPattern.success_rate.desc())
            .limit(15)
        )
        top_patterns = list(top_result.scalars().all())

        # Get objection handling patterns
        objection_result = await self.db.execute(
            select(ExtractedPattern)
            .where(ExtractedPattern.is_active == True)
            .where(ExtractedPattern.pattern_type == "objection_handling")
            .order_by(ExtractedPattern.success_rate.desc())
            .limit(10)
        )
        objection_patterns = list(objection_result.scalars().all())

        # Get closing patterns
        closing_result = await self.db.execute(
            select(ExtractedPattern)
            .where(ExtractedPattern.is_active == True)
            .where(ExtractedPattern.pattern_type == "closing")
            .order_by(ExtractedPattern.success_rate.desc())
            .limit(5)
        )
        closing_patterns = list(closing_result.scalars().all())

        # Call Claude with Think Mode optimization prompt
        response = await self.client.chat_with_structured_output(
            messages=[{
                "role": "user",
                "content": THINK_MODE_PROMPT_OPTIMIZATION.format(
                    current_prompt=current_prompt[:4000],
                    thinking_patterns=json.dumps([{
                        "type": p.pattern_type,
                        "situation": p.pattern_name,
                        "thinking_steps": p.thinking_steps,
                        "triggers": p.trigger_phrases[:3] if p.trigger_phrases else [],
                        "response": p.response_template[:200] if p.response_template else "",
                        "why_effective": p.why_effective
                    } for p in thinking_patterns[:10]], indent=2),
                    top_patterns=json.dumps([{
                        "type": p.pattern_type,
                        "triggers": p.trigger_phrases[:3] if p.trigger_phrases else [],
                        "response": p.response_template[:200] if p.response_template else "",
                        "success_rate": p.success_rate
                    } for p in top_patterns[:10]], indent=2),
                    objection_insights=json.dumps([{
                        "type": p.pattern_name,
                        "triggers": p.trigger_phrases[:3] if p.trigger_phrases else [],
                        "approach": p.thinking_steps,
                        "response": p.response_template[:150] if p.response_template else ""
                    } for p in objection_patterns[:5]], indent=2),
                    closing_techniques=json.dumps([{
                        "name": p.pattern_name,
                        "triggers": p.trigger_phrases[:3] if p.trigger_phrases else [],
                        "process": p.thinking_steps,
                        "message": p.response_template[:150] if p.response_template else ""
                    } for p in closing_patterns[:3]], indent=2)
                )
            }],
            system_prompt="You are the TEACHER AI optimizing Sarvam-M's Think Mode prompt. Generate prompts that teach HOW to think. Respond with valid JSON only.",
            model=DEFAULT_MODELS["optimization"],
            max_tokens=8192
        )

        optimization = response.get("parsed_content", {})
        if not optimization:
            logger.warning("Failed to parse Think Mode prompt optimization response")
            return None

        if not optimization.get("should_update") and not force_update:
            logger.info("Teacher AI determined no Think Mode prompt update needed")
            return None

        # Create new prompt version
        new_version = self._increment_version(
            current.version if current else "0.0.0",
            optimization.get("change_type", "minor")
        )

        new_prompt = PromptVersion(
            version=new_version,
            version_type=optimization.get("change_type", "minor"),
            system_prompt=optimization.get("new_system_prompt", current_prompt),
            change_summary=optimization.get("changes_summary"),
            generated_by="teacher_ai_think_mode",
            generation_reasoning=optimization.get("update_reasoning"),
            is_active=True
        )

        # Deactivate current prompt
        if current:
            current.is_active = False
            current.deactivated_at = datetime.utcnow()

        new_prompt.activated_at = datetime.utcnow()
        self.db.add(new_prompt)
        await self.db.commit()

        logger.info(
            f"Teacher AI created Think Mode optimized prompt v{new_version}: "
            f"{optimization.get('changes_summary')}"
        )

        return new_prompt

    def _get_default_prompt(self) -> str:
        """Get default Sarvam-M prompt if none exists"""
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
| Custom Design | +₹200-500 extra |

## SAFETY RULES (CRITICAL)
❌ NEVER ask for CVV, PIN, or OTP
✅ Only need card front photo (CVV hidden)
✅ Recommend locking card while sending

## RESPONSE STYLE
- Language: Friendly Hindi/Hinglish mix
- Tone: Helpful, patient, not pushy
- Length: Concise (3-5 lines typical)
- Always end with question or next step

## WHEN OBJECTION RAISED
- Acknowledge the concern
- Provide value and reassurance
- Offer to address specific worries
- Don't be pushy

## WHEN INTEREST SHOWN
- Gently guide toward order
- Explain simple process
- Mention advance payment requirement"""
