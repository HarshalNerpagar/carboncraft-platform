"""
CarbonCraft AI System - Reasoning Trace Service

Service for managing reasoning traces (ULTRATHINK+ Step 8).
Reasoning traces capture the causal chains that explain WHY patterns work.

Key Features:
- Extract reasoning traces from conversation analyses
- Find similar traces for pattern matching
- Synthesize reasoning for patterns
- Validate and score traces
"""

import uuid
from datetime import datetime
from typing import Any, Dict, List, Optional

import structlog
from sqlalchemy import select, func, and_, or_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.reasoning_trace import ReasoningTrace, PsychologicalPrinciple
from app.models.training import ConversationAnalysis, ExtractedPattern
from app.services.claude_cli_wrapper import get_claude_opus

logger = structlog.get_logger(__name__)


# Prompt for synthesizing reasoning for a pattern
SYNTHESIZE_REASONING_PROMPT = """You are an expert sales psychologist analyzing CarbonCraft's successful sales patterns.

PATTERN TO ANALYZE:
- Type: {pattern_type}
- Name: {pattern_name}
- Trigger Phrases: {trigger_phrases}
- Response Template: {response_template}
- Success Rate: {success_rate}

TASK: Extract the CAUSAL CHAIN that explains WHY this pattern works.

1. Identify the PSYCHOLOGICAL TRIGGER:
   - What customer need or emotion does this activate?
   - What mental state is the customer in when this triggers?

2. Map the MECHANISM:
   - How does the response address the trigger?
   - What psychological shift does it create?

3. Identify the PRINCIPLE:
   - Which core principle is at play?
   - Options: reciprocity, scarcity, social_proof, commitment, trust, authority, liking, urgency, loss_aversion

4. Define TRANSFERABILITY:
   - How generalizable is this reasoning?
   - What contexts does it apply to? Not apply to?

Respond in JSON:
{{
  "reasoning_chain": [
    {{"step": 1, "element": "trigger", "content": "Description of trigger"}},
    {{"step": 2, "element": "response", "content": "How we respond"}},
    {{"step": 3, "element": "mechanism", "content": "What psychological shift occurs"}},
    {{"step": 4, "element": "outcome", "content": "Why this leads to success"}}
  ],
  "causal_mechanism": "Plain English explanation of the full causal chain",
  "psychological_principle": "reciprocity|scarcity|social_proof|commitment|trust|authority|liking|urgency|loss_aversion",
  "transferability": "high|medium|low",
  "context_conditions": ["When this applies..."],
  "counter_indications": ["When NOT to use..."],
  "confidence_score": 0.85
}}"""


class ReasoningTraceService:
    """
    Service for managing reasoning traces.

    Reasoning traces capture WHY patterns work through causal chains,
    enabling better generalization and explanation.
    """

    def __init__(self, db: AsyncSession):
        """
        Initialize Reasoning Trace service.

        Args:
            db: Async database session
        """
        self.db = db
        self.claude = get_claude_opus()

    async def extract_traces_from_analysis(
        self,
        analysis: ConversationAnalysis
    ) -> List[ReasoningTrace]:
        """
        Extract reasoning traces from a conversation analysis.

        Reads the step8_reasoning_traces field and creates ReasoningTrace records.

        Args:
            analysis: ConversationAnalysis with reasoning_traces field populated

        Returns:
            List of created ReasoningTrace records
        """
        traces = []

        if not analysis.reasoning_traces:
            logger.debug(
                "No reasoning traces in analysis",
                analysis_id=str(analysis.id)
            )
            return traces

        for trace_data in analysis.reasoning_traces:
            trace = ReasoningTrace(
                analysis_id=analysis.id,
                reasoning_chain=trace_data.get("reasoning_chain", []),
                causal_mechanism=trace_data.get("causal_mechanism", ""),
                psychological_principle=trace_data.get("psychological_principle"),
                context_conditions=trace_data.get("context_conditions", []),
                counter_indications=trace_data.get("counter_indications", []),
                confidence_score=trace_data.get("confidence_score", 0.7),
                transferability=trace_data.get("transferability"),
            )
            self.db.add(trace)
            traces.append(trace)

        await self.db.commit()

        logger.info(
            "Extracted reasoning traces from analysis",
            analysis_id=str(analysis.id),
            count=len(traces)
        )

        return traces

    async def synthesize_reasoning_for_pattern(
        self,
        pattern: ExtractedPattern
    ) -> Optional[ReasoningTrace]:
        """
        Generate a reasoning trace for a pattern using Claude.

        Creates a new ReasoningTrace and also updates the pattern's
        reasoning_trace field.

        Args:
            pattern: The ExtractedPattern to analyze

        Returns:
            Created ReasoningTrace or None if failed
        """
        prompt = SYNTHESIZE_REASONING_PROMPT.format(
            pattern_type=pattern.pattern_type,
            pattern_name=pattern.pattern_name,
            trigger_phrases=", ".join(pattern.trigger_phrases or []),
            response_template=pattern.response_template or "",
            success_rate=f"{(pattern.success_rate or 0) * 100:.1f}%"
        )

        try:
            result = await self.claude.prompt_json(prompt, max_tokens=2000)
        except Exception as e:
            logger.error(
                "Failed to synthesize reasoning",
                pattern_id=str(pattern.id),
                error=str(e)
            )
            return None

        trace = ReasoningTrace(
            pattern_id=pattern.id,
            reasoning_chain=result.get("reasoning_chain", []),
            causal_mechanism=result.get("causal_mechanism", ""),
            psychological_principle=result.get("psychological_principle"),
            context_conditions=result.get("context_conditions", []),
            counter_indications=result.get("counter_indications", []),
            confidence_score=result.get("confidence_score", 0.7),
            transferability=result.get("transferability"),
        )
        self.db.add(trace)

        # Update pattern's reasoning_trace field
        pattern.reasoning_trace = result.get("causal_mechanism", "")

        await self.db.commit()

        logger.info(
            "Synthesized reasoning for pattern",
            pattern_id=str(pattern.id),
            principle=trace.psychological_principle
        )

        return trace

    async def find_similar_traces(
        self,
        context: str,
        principle: Optional[str] = None,
        limit: int = 5
    ) -> List[ReasoningTrace]:
        """
        Find reasoning traces similar to a given context.

        Used to find applicable reasoning for novel situations.

        Args:
            context: Description of the current context
            principle: Optional filter by psychological principle
            limit: Maximum results

        Returns:
            List of matching ReasoningTrace records
        """
        query = select(ReasoningTrace).where(
            ReasoningTrace.confidence_score >= 0.5
        )

        if principle:
            query = query.where(
                ReasoningTrace.psychological_principle == principle
            )

        # Prioritize validated traces
        query = query.order_by(
            ReasoningTrace.validated.desc(),
            ReasoningTrace.confidence_score.desc()
        ).limit(limit)

        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def get_reasoning_traces(
        self,
        limit: int = 50,
        pattern_id: Optional[uuid.UUID] = None,
        principle: Optional[str] = None,
        validated_only: bool = False
    ) -> List[ReasoningTrace]:
        """
        Get reasoning traces with optional filters.

        Args:
            limit: Maximum results
            pattern_id: Filter by pattern
            principle: Filter by psychological principle
            validated_only: Only return validated traces

        Returns:
            List of ReasoningTrace records
        """
        query = select(ReasoningTrace)

        if pattern_id:
            query = query.where(ReasoningTrace.pattern_id == pattern_id)

        if principle:
            query = query.where(
                ReasoningTrace.psychological_principle == principle
            )

        if validated_only:
            query = query.where(ReasoningTrace.validated == True)

        query = query.order_by(
            ReasoningTrace.created_at.desc()
        ).limit(limit)

        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def validate_trace(
        self,
        trace_id: uuid.UUID,
        validated: bool = True
    ) -> Optional[ReasoningTrace]:
        """
        Mark a reasoning trace as validated.

        Args:
            trace_id: The trace to validate
            validated: Whether the trace is valid

        Returns:
            Updated ReasoningTrace or None if not found
        """
        result = await self.db.execute(
            select(ReasoningTrace).where(ReasoningTrace.id == trace_id)
        )
        trace = result.scalar_one_or_none()

        if not trace:
            return None

        trace.validated = validated
        await self.db.commit()

        return trace

    async def get_principle_stats(self) -> Dict[str, int]:
        """
        Get statistics on psychological principles.

        Returns:
            Dict mapping principle to count
        """
        result = await self.db.execute(
            select(
                ReasoningTrace.psychological_principle,
                func.count(ReasoningTrace.id)
            ).group_by(
                ReasoningTrace.psychological_principle
            )
        )

        return {row[0]: row[1] for row in result.all() if row[0]}

    async def get_transferability_stats(self) -> Dict[str, int]:
        """
        Get statistics on transferability levels.

        Returns:
            Dict mapping transferability to count
        """
        result = await self.db.execute(
            select(
                ReasoningTrace.transferability,
                func.count(ReasoningTrace.id)
            ).group_by(
                ReasoningTrace.transferability
            )
        )

        return {row[0]: row[1] for row in result.all() if row[0]}


# Convenience functions
async def extract_reasoning_traces_from_analysis(
    db: AsyncSession,
    analysis: ConversationAnalysis
) -> List[ReasoningTrace]:
    """Convenience function to extract reasoning traces from an analysis."""
    service = ReasoningTraceService(db)
    return await service.extract_traces_from_analysis(analysis)


async def synthesize_reasoning_for_pattern(
    db: AsyncSession,
    pattern: ExtractedPattern
) -> Optional[ReasoningTrace]:
    """Convenience function to synthesize reasoning for a pattern."""
    service = ReasoningTraceService(db)
    return await service.synthesize_reasoning_for_pattern(pattern)
