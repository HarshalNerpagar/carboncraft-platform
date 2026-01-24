"""
CarbonCraft AI System - Pattern Extraction Service

Processes Teacher AI analysis outputs to extract, deduplicate, and rank conversation patterns.

This service:
1. Extracts patterns from ConversationAnalysis records
2. Identifies successful openings, objection responses, closings
3. Deduplicates similar patterns using semantic similarity
4. Ranks patterns by effectiveness and frequency
5. Stores patterns with confidence scores

NO API CALLS - Pure Python data processing and pattern analysis.
"""

import hashlib
import logging
import re
import uuid
from collections import defaultdict
from datetime import datetime
from typing import Any, Dict, List, Optional, Set, Tuple

from sqlalchemy import and_, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.training import (
    ConversationAnalysis,
    ConversationOutcome,
    ExtractedPattern,
    TrainingConversation,
)

logger = logging.getLogger(__name__)


class PatternType:
    """Pattern type constants"""
    OPENING = "opening"
    GREETING = "greeting"
    OBJECTION_PRICE = "objection_price"
    OBJECTION_TRUST = "objection_trust"
    OBJECTION_TIMING = "objection_timing"
    OBJECTION_NFC = "objection_nfc"
    OBJECTION_PROCESS = "objection_process"
    CLOSING = "closing"
    FOLLOW_UP = "follow_up"
    PRICE_REVEAL = "price_reveal"
    PRODUCT_POSITIONING = "product_positioning"
    TRUST_BUILDING = "trust_building"
    URGENCY_CREATION = "urgency_creation"
    NEGOTIATION = "negotiation"
    GENERAL = "general"


class PatternExtractionService:
    """
    Extracts and manages conversation patterns from Teacher AI analysis.

    Process:
    1. Load analyses from database
    2. Extract patterns from winning/losing analysis
    3. Deduplicate using text similarity
    4. Calculate confidence scores
    5. Rank by effectiveness
    6. Store in ExtractedPattern table
    """

    def __init__(self, db: AsyncSession):
        """
        Initialize the Pattern Extraction service.

        Args:
            db: Async database session
        """
        self.db = db

    # ========================================================================
    # MAIN EXTRACTION PIPELINE
    # ========================================================================

    async def extract_patterns_from_analyses(
        self,
        batch_id: Optional[str] = None,
        min_confidence: float = 0.6,
        max_patterns_per_type: int = 50
    ) -> Dict[str, int]:
        """
        Extract patterns from conversation analyses.

        Args:
            batch_id: Optional batch ID to process specific batch
            min_confidence: Minimum confidence score (0.0-1.0) to store pattern
            max_patterns_per_type: Maximum patterns to keep per type

        Returns:
            Dict with extraction statistics
        """
        logger.info(f"Starting pattern extraction (batch_id={batch_id}, min_confidence={min_confidence})")

        # Step 1: Load analyses
        analyses = await self._load_analyses(batch_id)
        if not analyses:
            logger.info("No analyses found to extract patterns from")
            return {"total_patterns": 0, "new_patterns": 0, "reinforced_patterns": 0}

        logger.info(f"Loaded {len(analyses)} analyses for pattern extraction")

        # Step 2: Extract raw patterns
        raw_patterns = self._extract_raw_patterns(analyses)
        logger.info(f"Extracted {len(raw_patterns)} raw patterns")

        # Step 3: Deduplicate patterns
        deduplicated = self._deduplicate_patterns(raw_patterns)
        logger.info(f"After deduplication: {len(deduplicated)} unique patterns")

        # Step 4: Calculate confidence scores
        scored_patterns = self._calculate_confidence_scores(deduplicated, analyses)
        logger.info(f"Calculated confidence scores for {len(scored_patterns)} patterns")

        # Step 5: Merge with existing patterns
        stats = await self._merge_with_existing(scored_patterns, min_confidence)
        logger.info(f"Merge complete: {stats['new_patterns']} new, {stats['reinforced_patterns']} reinforced")

        # Step 6: Prune low-confidence patterns
        await self._prune_patterns(max_patterns_per_type)

        await self.db.commit()

        logger.info(f"Pattern extraction complete: {stats}")
        return stats

    # ========================================================================
    # STEP 1: Load Analyses
    # ========================================================================

    async def _load_analyses(self, batch_id: Optional[str] = None) -> List[ConversationAnalysis]:
        """
        Load conversation analyses from database.

        Args:
            batch_id: Optional batch ID to filter by

        Returns:
            List of ConversationAnalysis records
        """
        query = select(ConversationAnalysis).join(
            TrainingConversation,
            ConversationAnalysis.conversation_id == TrainingConversation.id
        )

        if batch_id:
            query = query.where(TrainingConversation.import_batch_id == uuid.UUID(batch_id))

        result = await self.db.execute(query)
        return list(result.scalars().all())

    # ========================================================================
    # STEP 2: Extract Raw Patterns
    # ========================================================================

    def _extract_raw_patterns(self, analyses: List[ConversationAnalysis]) -> List[Dict[str, Any]]:
        """
        Extract all patterns from analyses into structured format.

        Args:
            analyses: List of conversation analyses

        Returns:
            List of raw pattern dictionaries
        """
        patterns = []

        for analysis in analyses:
            # Get conversation outcome for scoring
            conversation_id = analysis.conversation_id
            outcome = None
            if hasattr(analysis, 'conversation') and analysis.conversation:
                outcome = analysis.conversation.outcome

            # Extract winning patterns
            for pattern in (analysis.winning_patterns or []):
                patterns.append(self._structure_pattern(
                    pattern_data=pattern,
                    source_analysis=analysis,
                    is_winning=True,
                    outcome=outcome
                ))

            # Extract from objections (successful objection handling)
            for objection in (analysis.objections or []):
                if objection.get("resolved") and objection.get("effectiveness", 0) >= 7:
                    patterns.append(self._structure_objection_pattern(
                        objection=objection,
                        source_analysis=analysis,
                        outcome=outcome
                    ))

            # Extract from training recommendations
            for rec in (analysis.training_recommendations or []):
                patterns.append(self._structure_training_pattern(
                    recommendation=rec,
                    source_analysis=analysis,
                    outcome=outcome
                ))

        return patterns

    def _structure_pattern(
        self,
        pattern_data: Dict,
        source_analysis: ConversationAnalysis,
        is_winning: bool,
        outcome: Optional[ConversationOutcome]
    ) -> Dict[str, Any]:
        """
        Structure a pattern into standard format.

        Args:
            pattern_data: Raw pattern data from analysis
            source_analysis: Source ConversationAnalysis
            is_winning: Whether this is a winning pattern
            outcome: Conversation outcome

        Returns:
            Structured pattern dictionary
        """
        pattern_type = self._classify_pattern_type(pattern_data.get("type", "general"))

        return {
            "type": pattern_type,
            "name": self._generate_pattern_name(pattern_data),
            "description": pattern_data.get("description", ""),
            "trigger_phrases": self._extract_trigger_phrases(pattern_data),
            "response_template": self._extract_response_template(pattern_data),
            "example": pattern_data.get("example", {}),
            "why_effective": pattern_data.get("why_effective", ""),
            "source_conversation_id": source_analysis.conversation_id,
            "is_winning": is_winning,
            "outcome": outcome,
            "effectiveness_hint": pattern_data.get("effectiveness", "medium"),
            "language": source_analysis.language_preference or "hinglish",
            "customer_style": source_analysis.communication_style or "casual"
        }

    def _structure_objection_pattern(
        self,
        objection: Dict,
        source_analysis: ConversationAnalysis,
        outcome: Optional[ConversationOutcome]
    ) -> Dict[str, Any]:
        """
        Structure an objection handling pattern.

        Args:
            objection: Objection data from analysis
            source_analysis: Source ConversationAnalysis
            outcome: Conversation outcome

        Returns:
            Structured pattern dictionary
        """
        objection_type = objection.get("type", "general")
        pattern_type = self._map_objection_to_pattern_type(objection_type)

        return {
            "type": pattern_type,
            "name": f"Handle {objection_type} objection",
            "description": f"Effective response to {objection_type} objection",
            "trigger_phrases": [objection.get("customer_said", "")],
            "response_template": objection.get("response_given", ""),
            "example": {
                "customer": objection.get("customer_said", ""),
                "business": objection.get("response_given", "")
            },
            "why_effective": objection.get("better_response", "") or "Successfully resolved objection",
            "source_conversation_id": source_analysis.conversation_id,
            "is_winning": True,
            "outcome": outcome,
            "effectiveness_hint": str(objection.get("effectiveness", 7)),
            "language": source_analysis.language_preference or "hinglish",
            "customer_style": source_analysis.communication_style or "casual"
        }

    def _structure_training_pattern(
        self,
        recommendation: Dict,
        source_analysis: ConversationAnalysis,
        outcome: Optional[ConversationOutcome]
    ) -> Dict[str, Any]:
        """
        Structure a training recommendation pattern.

        Args:
            recommendation: Training recommendation from analysis
            source_analysis: Source ConversationAnalysis
            outcome: Conversation outcome

        Returns:
            Structured pattern dictionary
        """
        return {
            "type": PatternType.GENERAL,
            "name": f"Response to: {recommendation.get('trigger', '')[:50]}",
            "description": recommendation.get("reasoning", ""),
            "trigger_phrases": [recommendation.get("trigger", "")],
            "response_template": recommendation.get("response", ""),
            "example": {
                "customer": recommendation.get("trigger", ""),
                "business": recommendation.get("response", "")
            },
            "why_effective": recommendation.get("reasoning", ""),
            "source_conversation_id": source_analysis.conversation_id,
            "is_winning": outcome == ConversationOutcome.CONVERTED,
            "outcome": outcome,
            "effectiveness_hint": "medium",
            "language": source_analysis.language_preference or "hinglish",
            "customer_style": source_analysis.communication_style or "casual"
        }

    # ========================================================================
    # STEP 3: Deduplication
    # ========================================================================

    def _deduplicate_patterns(self, patterns: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Deduplicate similar patterns using text similarity.

        Args:
            patterns: List of raw patterns

        Returns:
            List of unique patterns (with merged metadata)
        """
        if not patterns:
            return []

        # Group by pattern type first
        by_type = defaultdict(list)
        for pattern in patterns:
            by_type[pattern["type"]].append(pattern)

        deduplicated = []
        for pattern_type, type_patterns in by_type.items():
            unique = self._deduplicate_group(type_patterns)
            deduplicated.extend(unique)

        return deduplicated

    def _deduplicate_group(self, patterns: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """
        Deduplicate patterns within a type group.

        Uses:
        1. Exact match on response template (normalized)
        2. High similarity on trigger phrases
        3. Content hash for quick comparison

        Args:
            patterns: Patterns of same type

        Returns:
            Deduplicated patterns
        """
        unique_patterns: Dict[str, Dict[str, Any]] = {}
        merged_sources: Dict[str, Set[uuid.UUID]] = {}

        for pattern in patterns:
            # Create content hash for quick comparison
            content_hash = self._compute_pattern_hash(pattern)

            if content_hash not in unique_patterns:
                # New unique pattern
                unique_patterns[content_hash] = pattern
                merged_sources[content_hash] = {pattern["source_conversation_id"]}
            else:
                # Duplicate - merge metadata
                existing = unique_patterns[content_hash]
                merged_sources[content_hash].add(pattern["source_conversation_id"])

                # Merge trigger phrases
                existing_triggers = set(existing.get("trigger_phrases", []))
                new_triggers = set(pattern.get("trigger_phrases", []))
                existing["trigger_phrases"] = list(existing_triggers | new_triggers)

                # Update if this version has better description
                if len(pattern.get("why_effective", "")) > len(existing.get("why_effective", "")):
                    existing["why_effective"] = pattern["why_effective"]

        # Add merged source counts
        for content_hash, pattern in unique_patterns.items():
            pattern["source_conversation_ids"] = list(merged_sources[content_hash])
            pattern["times_observed"] = len(merged_sources[content_hash])

        return list(unique_patterns.values())

    def _compute_pattern_hash(self, pattern: Dict[str, Any]) -> str:
        """
        Compute a hash for pattern deduplication.

        Uses normalized response template and pattern type.

        Args:
            pattern: Pattern dictionary

        Returns:
            Hash string
        """
        # Normalize response template
        response = pattern.get("response_template", "").lower().strip()
        response = re.sub(r'\s+', ' ', response)  # Normalize whitespace
        response = re.sub(r'[^\w\s]', '', response)  # Remove punctuation

        # Combine type + normalized response
        content = f"{pattern['type']}:{response}"
        return hashlib.md5(content.encode()).hexdigest()

    # ========================================================================
    # STEP 4: Calculate Confidence Scores
    # ========================================================================

    def _calculate_confidence_scores(
        self,
        patterns: List[Dict[str, Any]],
        analyses: List[ConversationAnalysis]
    ) -> List[Dict[str, Any]]:
        """
        Calculate confidence scores for each pattern.

        Confidence based on:
        1. Frequency (how many times observed)
        2. Conversion correlation (converted vs lost)
        3. Effectiveness hint from analysis
        4. Response quality (length, detail)

        Args:
            patterns: List of deduplicated patterns
            analyses: All analyses (for conversion rate context)

        Returns:
            Patterns with confidence scores added
        """
        # Calculate baseline conversion rate
        total_conversations = len(analyses)
        converted_count = len([a for a in analyses if hasattr(a, 'conversation') and
                              a.conversation and a.conversation.outcome == ConversationOutcome.CONVERTED])
        baseline_conversion = converted_count / total_conversations if total_conversations > 0 else 0.5

        for pattern in patterns:
            score = self._compute_confidence_score(pattern, baseline_conversion)
            pattern["confidence_score"] = score
            pattern["success_rate"] = self._compute_success_rate(pattern)

        return patterns

    def _compute_confidence_score(self, pattern: Dict[str, Any], baseline_conversion: float) -> float:
        """
        Compute confidence score for a single pattern.

        Factors:
        - Frequency: More observations = higher confidence
        - Conversion lift: Pattern's conversion rate vs baseline
        - Effectiveness hint: From Teacher AI analysis
        - Response quality: Detail and completeness

        Args:
            pattern: Pattern dictionary
            baseline_conversion: Baseline conversion rate

        Returns:
            Confidence score (0.0 - 1.0)
        """
        scores = []

        # 1. Frequency score (0.0 - 1.0)
        times_observed = pattern.get("times_observed", 1)
        frequency_score = min(times_observed / 10.0, 1.0)  # Cap at 10 observations
        scores.append(frequency_score * 0.3)  # 30% weight

        # 2. Conversion correlation (0.0 - 1.0)
        if pattern.get("outcome") == ConversationOutcome.CONVERTED:
            conversion_score = 1.0
        elif pattern.get("outcome") == ConversationOutcome.LOST:
            conversion_score = 0.3
        else:
            conversion_score = 0.5
        scores.append(conversion_score * 0.4)  # 40% weight

        # 3. Effectiveness hint (0.0 - 1.0)
        effectiveness = pattern.get("effectiveness_hint", "medium")
        if isinstance(effectiveness, str):
            effectiveness_map = {"high": 0.9, "medium": 0.6, "low": 0.3}
            effectiveness_score = effectiveness_map.get(effectiveness, 0.6)
        else:
            # Numeric (1-10)
            effectiveness_score = min(float(effectiveness) / 10.0, 1.0)
        scores.append(effectiveness_score * 0.2)  # 20% weight

        # 4. Response quality (0.0 - 1.0)
        quality_score = self._assess_response_quality(pattern)
        scores.append(quality_score * 0.1)  # 10% weight

        return sum(scores)

    def _compute_success_rate(self, pattern: Dict[str, Any]) -> float:
        """
        Compute success rate for pattern.

        Simple version: 1.0 if converted, 0.3 if lost, 0.5 if unknown.

        Args:
            pattern: Pattern dictionary

        Returns:
            Success rate (0.0 - 1.0)
        """
        if pattern.get("outcome") == ConversationOutcome.CONVERTED:
            return 1.0
        elif pattern.get("outcome") == ConversationOutcome.LOST:
            return 0.3
        return 0.5

    def _assess_response_quality(self, pattern: Dict[str, Any]) -> float:
        """
        Assess quality of response template.

        Higher score for:
        - Longer, more detailed responses
        - Contains specific information
        - Has reasoning/explanation

        Args:
            pattern: Pattern dictionary

        Returns:
            Quality score (0.0 - 1.0)
        """
        response = pattern.get("response_template", "")
        why_effective = pattern.get("why_effective", "")

        score = 0.5  # Base score

        # Length bonus
        if len(response) > 100:
            score += 0.2
        elif len(response) > 50:
            score += 0.1

        # Has reasoning
        if len(why_effective) > 20:
            score += 0.2

        # Contains specific numbers or details
        if re.search(r'₹\d+|Rs\.?\s*\d+|\d+\s*rupees', response):
            score += 0.1

        return min(score, 1.0)

    # ========================================================================
    # STEP 5: Merge with Existing Patterns
    # ========================================================================

    async def _merge_with_existing(
        self,
        new_patterns: List[Dict[str, Any]],
        min_confidence: float
    ) -> Dict[str, int]:
        """
        Merge new patterns with existing patterns in database.

        For each pattern:
        - If similar pattern exists: Reinforce (update counts, confidence)
        - If new pattern: Create new record

        Args:
            new_patterns: New patterns to merge
            min_confidence: Minimum confidence to store

        Returns:
            Statistics dict
        """
        stats = {
            "total_patterns": len(new_patterns),
            "new_patterns": 0,
            "reinforced_patterns": 0,
            "skipped_low_confidence": 0
        }

        # Load existing patterns
        result = await self.db.execute(
            select(ExtractedPattern).where(ExtractedPattern.is_active == True)
        )
        existing_patterns = list(result.scalars().all())

        for new_pattern in new_patterns:
            # Skip low confidence
            if new_pattern.get("confidence_score", 0) < min_confidence:
                stats["skipped_low_confidence"] += 1
                continue

            # Check for existing similar pattern
            similar = self._find_similar_existing(new_pattern, existing_patterns)

            if similar:
                # Reinforce existing pattern
                self._reinforce_pattern(similar, new_pattern)
                stats["reinforced_patterns"] += 1
            else:
                # Create new pattern
                await self._create_new_pattern(new_pattern)
                stats["new_patterns"] += 1

        return stats

    def _find_similar_existing(
        self,
        new_pattern: Dict[str, Any],
        existing_patterns: List[ExtractedPattern]
    ) -> Optional[ExtractedPattern]:
        """
        Find similar pattern in existing patterns.

        Args:
            new_pattern: New pattern to match
            existing_patterns: List of existing patterns

        Returns:
            Matching ExtractedPattern or None
        """
        new_hash = self._compute_pattern_hash(new_pattern)

        for existing in existing_patterns:
            # Must be same type
            if existing.pattern_type != new_pattern["type"]:
                continue

            # Check hash match
            existing_dict = {
                "type": existing.pattern_type,
                "response_template": existing.response_template or ""
            }
            existing_hash = self._compute_pattern_hash(existing_dict)

            if existing_hash == new_hash:
                return existing

        return None

    def _reinforce_pattern(self, existing: ExtractedPattern, new_pattern: Dict[str, Any]) -> None:
        """
        Reinforce an existing pattern with new evidence.

        Updates:
        - times_observed (increment)
        - success_rate (weighted average)
        - trigger_phrases (merge)
        - source_conversation_ids (append)

        Args:
            existing: Existing ExtractedPattern
            new_pattern: New pattern data
        """
        # Increment observation count
        existing.times_observed += new_pattern.get("times_observed", 1)

        # Update success rate (weighted average)
        old_success = existing.success_rate or 0.5
        new_success = new_pattern.get("success_rate", 0.5)
        old_weight = existing.times_observed - new_pattern.get("times_observed", 1)
        new_weight = new_pattern.get("times_observed", 1)
        total_weight = old_weight + new_weight

        existing.success_rate = (old_success * old_weight + new_success * new_weight) / total_weight

        # Merge trigger phrases
        existing_triggers = set(existing.trigger_phrases or [])
        new_triggers = set(new_pattern.get("trigger_phrases", []))
        existing.trigger_phrases = list(existing_triggers | new_triggers)

        # Append source conversation IDs
        existing_sources = set(existing.source_conversation_ids or [])
        new_sources = set(new_pattern.get("source_conversation_ids", []))
        existing.source_conversation_ids = list(existing_sources | new_sources)

        # Update timestamp
        existing.last_observed_at = datetime.utcnow()

        logger.debug(f"Reinforced pattern: {existing.pattern_name} (now {existing.times_observed} observations)")

    async def _create_new_pattern(self, pattern: Dict[str, Any]) -> ExtractedPattern:
        """
        Create new ExtractedPattern record.

        Args:
            pattern: Pattern dictionary

        Returns:
            Created ExtractedPattern
        """
        new_pattern = ExtractedPattern(
            pattern_type=pattern["type"],
            pattern_name=pattern["name"][:200],
            description=pattern.get("description"),
            trigger_phrases=pattern.get("trigger_phrases", []),
            response_template=pattern.get("response_template"),
            response_variations=[],  # Can be added later
            example_exchange=pattern.get("example"),
            source_conversation_ids=pattern.get("source_conversation_ids", []),
            times_observed=pattern.get("times_observed", 1),
            success_rate=pattern.get("success_rate"),
            avg_effectiveness_score=pattern.get("confidence_score"),
            why_effective=pattern.get("why_effective"),
            primary_language=pattern.get("language", "hinglish"),
            is_active=True,
            first_observed_at=datetime.utcnow(),
            last_observed_at=datetime.utcnow()
        )

        self.db.add(new_pattern)
        logger.debug(f"Created new pattern: {new_pattern.pattern_name}")

        return new_pattern

    # ========================================================================
    # STEP 6: Pruning
    # ========================================================================

    async def _prune_patterns(self, max_per_type: int = 50) -> int:
        """
        Prune low-confidence patterns to keep top N per type.

        Args:
            max_per_type: Maximum patterns to keep per type

        Returns:
            Number of patterns pruned
        """
        # Get all active patterns grouped by type
        result = await self.db.execute(
            select(ExtractedPattern)
            .where(ExtractedPattern.is_active == True)
            .order_by(ExtractedPattern.pattern_type, ExtractedPattern.success_rate.desc())
        )
        all_patterns = list(result.scalars().all())

        # Group by type
        by_type = defaultdict(list)
        for pattern in all_patterns:
            by_type[pattern.pattern_type].append(pattern)

        # Deactivate excess patterns
        pruned_count = 0
        for pattern_type, patterns in by_type.items():
            if len(patterns) > max_per_type:
                # Keep top max_per_type, deactivate rest
                to_deactivate = patterns[max_per_type:]
                for pattern in to_deactivate:
                    pattern.is_active = False
                    pruned_count += 1

        if pruned_count > 0:
            logger.info(f"Pruned {pruned_count} low-confidence patterns")

        return pruned_count

    # ========================================================================
    # HELPER METHODS
    # ========================================================================

    def _classify_pattern_type(self, raw_type: str) -> str:
        """
        Classify raw pattern type into standardized type.

        Args:
            raw_type: Raw type from analysis

        Returns:
            Standardized pattern type
        """
        type_mapping = {
            "greeting": PatternType.GREETING,
            "opening": PatternType.OPENING,
            "objection_handling": PatternType.OBJECTION_PRICE,  # Default objection type
            "closing": PatternType.CLOSING,
            "follow_up": PatternType.FOLLOW_UP,
            "price_reveal": PatternType.PRICE_REVEAL,
            "product_positioning": PatternType.PRODUCT_POSITIONING,
            "trust_building": PatternType.TRUST_BUILDING,
            "negotiation": PatternType.NEGOTIATION,
            "urgency": PatternType.URGENCY_CREATION,
        }

        normalized = raw_type.lower().replace("-", "_").replace(" ", "_")
        return type_mapping.get(normalized, PatternType.GENERAL)

    def _map_objection_to_pattern_type(self, objection_type: str) -> str:
        """
        Map objection type to pattern type.

        Args:
            objection_type: Objection type (price, trust, etc.)

        Returns:
            Pattern type
        """
        mapping = {
            "price": PatternType.OBJECTION_PRICE,
            "trust": PatternType.OBJECTION_TRUST,
            "timing": PatternType.OBJECTION_TIMING,
            "delivery": PatternType.OBJECTION_TIMING,
            "nfc": PatternType.OBJECTION_NFC,
            "process": PatternType.OBJECTION_PROCESS,
        }

        normalized = objection_type.lower()
        return mapping.get(normalized, PatternType.OBJECTION_PRICE)

    def _generate_pattern_name(self, pattern_data: Dict) -> str:
        """
        Generate a descriptive pattern name.

        Args:
            pattern_data: Pattern data dictionary

        Returns:
            Pattern name (max 200 chars)
        """
        description = pattern_data.get("description", "")
        pattern_type = pattern_data.get("type", "general")

        if description:
            # Use first 150 chars of description
            name = description[:150]
        else:
            # Fallback: Use type + example
            example = pattern_data.get("example", {})
            business_msg = example.get("business", "")
            if business_msg:
                name = f"{pattern_type}: {business_msg[:100]}"
            else:
                name = f"{pattern_type} pattern"

        return name[:200]

    def _extract_trigger_phrases(self, pattern_data: Dict) -> List[str]:
        """
        Extract trigger phrases from pattern.

        Args:
            pattern_data: Pattern data dictionary

        Returns:
            List of trigger phrases
        """
        triggers = []

        # Explicit triggers
        if "trigger_phrases" in pattern_data:
            triggers.extend(pattern_data["trigger_phrases"])

        # Extract from example
        example = pattern_data.get("example", {})
        customer_msg = example.get("customer", "")
        if customer_msg and customer_msg not in triggers:
            triggers.append(customer_msg)

        # Clean and deduplicate
        triggers = [t.strip() for t in triggers if t and t.strip()]
        return list(dict.fromkeys(triggers))  # Preserve order, remove duplicates

    def _extract_response_template(self, pattern_data: Dict) -> str:
        """
        Extract response template from pattern.

        Args:
            pattern_data: Pattern data dictionary

        Returns:
            Response template string
        """
        # Explicit response
        if "response_template" in pattern_data:
            return pattern_data["response_template"]

        # From example
        example = pattern_data.get("example", {})
        return example.get("business", "")

    # ========================================================================
    # ANALYSIS & RANKING
    # ========================================================================

    async def get_top_patterns(
        self,
        pattern_type: Optional[str] = None,
        limit: int = 20,
        min_observations: int = 2
    ) -> List[ExtractedPattern]:
        """
        Get top-performing patterns.

        Args:
            pattern_type: Optional type filter
            limit: Maximum patterns to return
            min_observations: Minimum times observed

        Returns:
            List of top patterns ordered by success rate
        """
        query = select(ExtractedPattern).where(
            and_(
                ExtractedPattern.is_active == True,
                ExtractedPattern.times_observed >= min_observations
            )
        )

        if pattern_type:
            query = query.where(ExtractedPattern.pattern_type == pattern_type)

        query = query.order_by(
            ExtractedPattern.success_rate.desc(),
            ExtractedPattern.times_observed.desc()
        ).limit(limit)

        result = await self.db.execute(query)
        return list(result.scalars().all())

    async def get_pattern_statistics(self) -> Dict[str, Any]:
        """
        Get overall pattern statistics.

        Returns:
            Statistics dictionary
        """
        # Total patterns
        total_result = await self.db.execute(
            select(func.count(ExtractedPattern.id)).where(ExtractedPattern.is_active == True)
        )
        total_patterns = total_result.scalar() or 0

        # Patterns by type
        type_result = await self.db.execute(
            select(
                ExtractedPattern.pattern_type,
                func.count(ExtractedPattern.id).label("count"),
                func.avg(ExtractedPattern.success_rate).label("avg_success_rate")
            )
            .where(ExtractedPattern.is_active == True)
            .group_by(ExtractedPattern.pattern_type)
        )
        by_type = [
            {
                "type": row.pattern_type,
                "count": row.count,
                "avg_success_rate": float(row.avg_success_rate) if row.avg_success_rate else 0.0
            }
            for row in type_result
        ]

        # Top patterns
        top_patterns = await self.get_top_patterns(limit=5)

        return {
            "total_active_patterns": total_patterns,
            "patterns_by_type": by_type,
            "top_5_patterns": [
                {
                    "name": p.pattern_name,
                    "type": p.pattern_type,
                    "success_rate": p.success_rate,
                    "times_observed": p.times_observed
                }
                for p in top_patterns
            ]
        }
