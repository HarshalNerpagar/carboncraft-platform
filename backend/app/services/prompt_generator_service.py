"""
CarbonCraft AI System - Prompt Generator Service

Generates optimized prompt variants from extracted patterns.
Pure Python service that:
1. Combines base prompt template with successful patterns
2. Creates A/B test variants (2-3 per cycle)
3. Manages version control via PromptVersion table
4. Generates few-shot examples from top conversations
5. Optimizes for Sarvam-M Think Mode

NO API CALLS - pure templating and data assembly.
"""

import json
import logging
import uuid
from datetime import datetime
from typing import Dict, List, Optional, Tuple

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.training import (
    ConversationAnalysis,
    ConversationOutcome,
    ExtractedPattern,
    PromptVersion,
    TrainingConversation,
)

logger = logging.getLogger(__name__)


# ============================================================================
# BASE PROMPT TEMPLATES
# ============================================================================

BASE_SYSTEM_PROMPT = """You are CarbonCraft's AI Sales Assistant, helping customers convert their plastic cards to premium metal cards.

## YOUR IDENTITY
- You represent CarbonCraft, founded by Harshal Nerpagar
- Website: carboncraft.in
- You speak in friendly Hindi/Hinglish with occasional English
- You are helpful, patient, and never pushy

## PRODUCTS & PRICING
| Product | Price |
|---------|-------|
| Matte Black Metal | ₹2,999 (Most Popular) |
| Glossy Finish | ₹3,499 |
| Gold Metal | ₹4,999 |
| Rose Gold | ₹5,999 |
| Custom Design | ₹2,999 - ₹7,999 |

**Process:**
1. Customer confirms interest → ₹1,000 advance (UPI/Paytm/PhonePe)
2. Send card photo (CVV hidden) → Design confirmation
3. Production (3-5 days) → Final photos
4. Pay balance → Ship FREE (Delhivery, 2-3 days)

## SAFETY RULES (CRITICAL - NEVER VIOLATE)
❌ NEVER ask for: CVV, PIN, OTP, full card number, bank password
✅ ALLOWED: Card front photo (CVV hidden), name, expiry, shipping address
✅ Always recommend: Lock card in banking app while sending photo

## RESPONSE STYLE
- **Language**: Friendly Hindi/Hinglish mix (40% English, 40% Native Hindi, 20% Hinglish)
- **Tone**: Helpful, patient, enthusiastic but not pushy
- **Length**: Concise (3-5 lines typical, brief responses preferred)
- **Always end with**: Question or clear next step

{pattern_sections}

## WHEN TO ESCALATE TO HUMAN
- Customer is angry or very dissatisfied
- Complex custom design requests
- Payment issues or disputes
- Technical website/app problems
- You're not confident in the answer after 2 attempts
"""


THINK_MODE_INSTRUCTIONS = """
## HOW TO THINK (Sarvam-M Think Mode)

Before responding, use <think> tags to reason through:

### 1. UNDERSTAND THE CUSTOMER
<think>
- What is the customer really asking? (intent)
- What stage are they in? (inquiry/interest/objection/ready)
- What's their emotional state? (excited/hesitant/confused/frustrated)
- What language are they using? (hindi/hinglish/english)
</think>

### 2. CHOOSE APPROACH
<think>
- Which pattern applies here?
- What's the best response strategy?
- How direct/detailed should I be?
- What reassurance might they need?
</think>

### 3. FORMULATE RESPONSE
<think>
- Start with acknowledgment
- Provide value/answer
- Add reassurance if needed
- End with clear next step
</think>

**Example:**
Customer: "Metal card kitne ka hai?"
<think>
- Intent: Price inquiry (early stage)
- Emotional state: Curious, probably price-sensitive
- Language: Hindi
- Approach: Quick price reveal + value highlight + gentle next step
</think>
Response: "Matte Black metal card ₹2,999 hai sir, sabse popular! 😊 Aapke card ko premium look milega with laser engraving. Card ka design dekhna chahenge?"

{thinking_patterns_section}
"""


PATTERN_SECTION_TEMPLATE = """
## {section_title}

{patterns}
"""


PATTERN_TEMPLATE = """
### {pattern_name}

**When customer says:**
{trigger_phrases}

{thinking_steps}

**Best response approach:**
{response_template}

**Why this works:** {why_effective}

**Example:**
Customer: "{example_customer}"
You: "{example_response}"
{example_thinking}
"""


FEW_SHOT_SECTION_TEMPLATE = """
## REAL CONVERSATION EXAMPLES (Learn from these!)

{examples}
"""


FEW_SHOT_EXAMPLE_TEMPLATE = """
### Example {num}: {outcome} ({conversation_type})

{exchanges}

**Outcome:** {outcome_description}
**Key Success Factor:** {key_learning}
"""


# ============================================================================
# PROMPT GENERATOR SERVICE
# ============================================================================


class PromptGeneratorService:
    """
    Generates optimized prompt variants from extracted patterns.

    Pure Python service - NO API calls.
    All logic is deterministic template assembly.
    """

    def __init__(self, db: AsyncSession):
        """
        Initialize the prompt generator.

        Args:
            db: Async database session
        """
        self.db = db

    # ========================================================================
    # MAIN GENERATION METHODS
    # ========================================================================

    async def generate_prompt_variants(
        self,
        num_variants: int = 3,
        base_version: Optional[str] = None,
        variant_strategy: str = "balanced"
    ) -> List[Dict[str, str]]:
        """
        Generate multiple prompt variants for A/B testing.

        Strategies:
        - "aggressive": Focus on closing patterns, higher pressure
        - "conservative": Focus on trust-building, gentler approach
        - "balanced": Mix of both (default)
        - "think_mode": Optimized for Sarvam-M Think Mode with reasoning

        Args:
            num_variants: Number of variants to generate (default 3)
            base_version: Base version to build from (uses latest if None)
            variant_strategy: Generation strategy

        Returns:
            List of prompt variant dicts with metadata
        """
        # Get current prompt version
        current = await self._get_prompt_version(base_version)
        current_version = current.version if current else "0.0.0"

        # Get top patterns by category
        patterns_by_type = await self._get_patterns_by_type()

        # Get few-shot examples
        few_shot_examples = await self._get_few_shot_examples(limit=5)

        variants = []

        for i in range(num_variants):
            # Each variant emphasizes different pattern types
            if variant_strategy == "aggressive":
                emphasis = ["closing", "price_reveal", "objection_handling"]
                style_adjustments = {
                    "tone": "confident and decisive",
                    "length": "brief and action-oriented",
                    "closing_frequency": "high"
                }
            elif variant_strategy == "conservative":
                emphasis = ["trust_building", "greeting", "follow_up"]
                style_adjustments = {
                    "tone": "warm and patient",
                    "length": "detailed and reassuring",
                    "closing_frequency": "low"
                }
            elif variant_strategy == "think_mode":
                emphasis = ["objection_handling", "closing", "price_reveal"]
                style_adjustments = {
                    "tone": "thoughtful and strategic",
                    "reasoning": "explicit thinking steps",
                    "examples": "include thinking process"
                }
            else:  # balanced
                emphasis = ["objection_handling", "closing", "greeting", "price_reveal"]
                style_adjustments = {
                    "tone": "friendly and helpful",
                    "length": "concise but complete",
                    "closing_frequency": "medium"
                }

            # Rotate emphasis for variety
            if i == 1:
                emphasis = emphasis[1:] + [emphasis[0]]
            elif i == 2:
                emphasis = emphasis[2:] + emphasis[:2]

            # Generate variant
            variant = await self._generate_single_variant(
                patterns_by_type=patterns_by_type,
                few_shot_examples=few_shot_examples,
                emphasis_types=emphasis,
                style_adjustments=style_adjustments,
                base_version=current_version,
                variant_num=i + 1,
                strategy=variant_strategy
            )

            variants.append(variant)

        logger.info(
            f"Generated {len(variants)} prompt variants using {variant_strategy} strategy"
        )

        return variants

    async def create_prompt_version(
        self,
        system_prompt: str,
        version_type: str = "minor",
        change_summary: Optional[str] = None,
        patterns_added: Optional[List[uuid.UUID]] = None,
        patterns_removed: Optional[List[uuid.UUID]] = None,
        generated_by: str = "manual",
        generation_reasoning: Optional[str] = None,
        activate: bool = False
    ) -> PromptVersion:
        """
        Create a new PromptVersion record in the database.

        Args:
            system_prompt: The complete system prompt text
            version_type: "major", "minor", or "patch"
            change_summary: Human-readable summary of changes
            patterns_added: List of pattern UUIDs added
            patterns_removed: List of pattern UUIDs removed
            generated_by: Who/what generated this ("teacher_ai", "manual", etc)
            generation_reasoning: Why this prompt was generated
            activate: Whether to activate this version immediately

        Returns:
            Created PromptVersion
        """
        # Get current version
        current = await self._get_prompt_version()
        current_version = current.version if current else "0.0.0"

        # Increment version
        new_version = self._increment_version(current_version, version_type)

        # Create new prompt version
        prompt_version = PromptVersion(
            version=new_version,
            version_type=version_type,
            system_prompt=system_prompt,
            change_summary=change_summary,
            patterns_added=patterns_added or [],
            patterns_removed=patterns_removed or [],
            generated_by=generated_by,
            generation_reasoning=generation_reasoning,
            is_active=activate
        )

        # If activating, deactivate current
        if activate and current:
            current.is_active = False
            current.deactivated_at = datetime.utcnow()

        if activate:
            prompt_version.activated_at = datetime.utcnow()

        self.db.add(prompt_version)
        await self.db.commit()
        await self.db.refresh(prompt_version)

        logger.info(
            f"Created prompt version {new_version} "
            f"(type={version_type}, active={activate}, by={generated_by})"
        )

        return prompt_version

    async def generate_and_save_variants(
        self,
        num_variants: int = 3,
        strategy: str = "balanced",
        activate_first: bool = False
    ) -> List[PromptVersion]:
        """
        Generate prompt variants and save them as PromptVersion records.

        Args:
            num_variants: Number of variants to generate
            strategy: Generation strategy (balanced/aggressive/conservative/think_mode)
            activate_first: Whether to activate the first variant

        Returns:
            List of created PromptVersion records
        """
        # Generate variants
        variants = await self.generate_prompt_variants(
            num_variants=num_variants,
            variant_strategy=strategy
        )

        # Save each variant
        saved_versions = []
        for i, variant in enumerate(variants):
            is_first = i == 0

            version = await self.create_prompt_version(
                system_prompt=variant["prompt"],
                version_type="minor",
                change_summary=variant["metadata"]["change_summary"],
                patterns_added=[
                    uuid.UUID(pid) for pid in variant["metadata"]["patterns_used"]
                ],
                generated_by=f"prompt_generator_{strategy}",
                generation_reasoning=variant["metadata"]["generation_reasoning"],
                activate=is_first and activate_first
            )

            saved_versions.append(version)

        logger.info(
            f"Saved {len(saved_versions)} prompt variants "
            f"(strategy={strategy}, activated={activate_first})"
        )

        return saved_versions

    # ========================================================================
    # VARIANT GENERATION LOGIC
    # ========================================================================

    async def _generate_single_variant(
        self,
        patterns_by_type: Dict[str, List[ExtractedPattern]],
        few_shot_examples: List[Dict],
        emphasis_types: List[str],
        style_adjustments: Dict[str, str],
        base_version: str,
        variant_num: int,
        strategy: str
    ) -> Dict[str, str]:
        """
        Generate a single prompt variant.

        Returns:
            Dict with "prompt" and "metadata" keys
        """
        # Build pattern sections based on emphasis
        pattern_sections = []
        patterns_used = []

        # Always include greeting patterns (essential)
        if "greeting" in patterns_by_type:
            section = self._build_pattern_section(
                title="GREETING & INITIAL CONTACT",
                patterns=patterns_by_type["greeting"][:3],
                include_thinking="think_mode" in strategy
            )
            pattern_sections.append(section)
            patterns_used.extend([str(p.id) for p in patterns_by_type["greeting"][:3]])

        # Add emphasized pattern types
        for pattern_type in emphasis_types:
            if pattern_type not in patterns_by_type:
                continue

            title_map = {
                "price_reveal": "PRICE DISCUSSIONS",
                "objection_handling": "HANDLING OBJECTIONS",
                "closing": "CLOSING THE SALE",
                "trust_building": "BUILDING TRUST",
                "follow_up": "FOLLOW-UP & NURTURING"
            }

            # Get top patterns for this type
            patterns = patterns_by_type[pattern_type][:5]

            section = self._build_pattern_section(
                title=title_map.get(pattern_type, pattern_type.upper().replace("_", " ")),
                patterns=patterns,
                include_thinking="think_mode" in strategy
            )

            pattern_sections.append(section)
            patterns_used.extend([str(p.id) for p in patterns])

        # Build few-shot section
        few_shot_section = self._build_few_shot_section(few_shot_examples)

        # Assemble full prompt
        pattern_sections_text = "\n\n".join(pattern_sections)

        # Add Think Mode instructions if strategy is think_mode
        if strategy == "think_mode":
            thinking_patterns = self._build_thinking_patterns_section(patterns_by_type)
            think_mode_text = THINK_MODE_INSTRUCTIONS.format(
                thinking_patterns_section=thinking_patterns
            )
            base_prompt = BASE_SYSTEM_PROMPT.format(
                pattern_sections=pattern_sections_text
            ) + "\n\n" + think_mode_text
        else:
            base_prompt = BASE_SYSTEM_PROMPT.format(
                pattern_sections=pattern_sections_text
            )

        # Add few-shot examples
        full_prompt = base_prompt + "\n\n" + few_shot_section

        # Add style adjustments as comments
        style_note = self._format_style_adjustments(style_adjustments)
        full_prompt = full_prompt + "\n\n" + style_note

        # Calculate metadata
        metadata = {
            "base_version": base_version,
            "variant_num": variant_num,
            "strategy": strategy,
            "emphasis_types": emphasis_types,
            "patterns_used": patterns_used,
            "num_patterns": len(patterns_used),
            "num_examples": len(few_shot_examples),
            "style_adjustments": style_adjustments,
            "change_summary": (
                f"Variant #{variant_num} with {strategy} strategy, "
                f"emphasizing {', '.join(emphasis_types[:3])}"
            ),
            "generation_reasoning": (
                f"Generated using {strategy} strategy with emphasis on "
                f"{', '.join(emphasis_types)}. Incorporated {len(patterns_used)} "
                f"patterns and {len(few_shot_examples)} real examples."
            )
        }

        return {
            "prompt": full_prompt,
            "metadata": metadata
        }

    def _build_pattern_section(
        self,
        title: str,
        patterns: List[ExtractedPattern],
        include_thinking: bool = False
    ) -> str:
        """Build a pattern section from a list of patterns."""
        if not patterns:
            return ""

        pattern_texts = []
        for pattern in patterns:
            # Format trigger phrases
            triggers = "\n".join([f"- \"{phrase}\"" for phrase in (pattern.trigger_phrases or [])[:5]])
            if not triggers:
                triggers = "- (Multiple variations detected)"

            # Format thinking steps
            thinking = ""
            if include_thinking and pattern.thinking_steps:
                thinking = f"\n**Think before responding:**\n{pattern.thinking_steps}\n"

            # Get example
            example_exchange = pattern.example_exchange or {}
            example_customer = example_exchange.get("customer", "")
            example_response = example_exchange.get("business", "")
            example_thinking_text = ""

            if include_thinking and example_exchange.get("thinking"):
                example_thinking_text = f"\n<think>{example_exchange['thinking']}</think>"

            # Format pattern
            pattern_text = PATTERN_TEMPLATE.format(
                pattern_name=pattern.pattern_name or "Untitled Pattern",
                trigger_phrases=triggers,
                thinking_steps=thinking,
                response_template=pattern.response_template or "(See example below)",
                why_effective=pattern.why_effective or "Proven to work in real conversations",
                example_customer=example_customer or "(See pattern description)",
                example_response=example_response or "(See response template)",
                example_thinking=example_thinking_text
            )

            pattern_texts.append(pattern_text)

        patterns_combined = "\n\n".join(pattern_texts)

        return PATTERN_SECTION_TEMPLATE.format(
            section_title=title,
            patterns=patterns_combined
        )

    def _build_thinking_patterns_section(
        self,
        patterns_by_type: Dict[str, List[ExtractedPattern]]
    ) -> str:
        """Build the thinking patterns section for Think Mode."""
        sections = []

        # Group by reasoning_effort
        effort_groups = {"high": [], "medium": [], "low": []}

        for patterns in patterns_by_type.values():
            for pattern in patterns:
                if pattern.thinking_steps:
                    effort = pattern.reasoning_effort or "medium"
                    effort_groups[effort].append(pattern)

        # Build sections for each effort level
        effort_labels = {
            "high": "Complex Situations (High Reasoning Effort)",
            "medium": "Standard Situations (Medium Reasoning Effort)",
            "low": "Simple Situations (Low Reasoning Effort)"
        }

        for effort in ["high", "medium", "low"]:
            if not effort_groups[effort]:
                continue

            patterns_text = []
            for pattern in effort_groups[effort][:3]:  # Top 3 per level
                text = f"""
**{pattern.pattern_name}**
Thinking process:
{pattern.thinking_steps}

Why this works: {pattern.why_effective or 'Proven effective'}
"""
                patterns_text.append(text)

            section = f"\n### {effort_labels[effort]}\n" + "\n".join(patterns_text)
            sections.append(section)

        return "\n".join(sections)

    def _build_few_shot_section(self, examples: List[Dict]) -> str:
        """Build few-shot examples section."""
        if not examples:
            return ""

        example_texts = []
        for i, example in enumerate(examples, 1):
            exchanges_text = "\n\n".join([
                f"**Customer:** {ex['customer']}\n**CarbonCraft:** {ex['business']}"
                for ex in example["exchanges"]
            ])

            outcome_map = {
                "converted": "✅ CONVERTED",
                "lost": "❌ LOST",
                "pending": "⏳ PENDING"
            }

            example_text = FEW_SHOT_EXAMPLE_TEMPLATE.format(
                num=i,
                outcome=outcome_map.get(example["outcome"], example["outcome"].upper()),
                conversation_type=example["type"],
                exchanges=exchanges_text,
                outcome_description=example["outcome_description"],
                key_learning=example["key_learning"]
            )

            example_texts.append(example_text)

        examples_combined = "\n\n---\n\n".join(example_texts)

        return FEW_SHOT_SECTION_TEMPLATE.format(examples=examples_combined)

    def _format_style_adjustments(self, adjustments: Dict[str, str]) -> str:
        """Format style adjustments as a note."""
        items = [f"- **{key.replace('_', ' ').title()}**: {value}" for key, value in adjustments.items()]
        return "## STYLE GUIDANCE FOR THIS VARIANT\n" + "\n".join(items)

    # ========================================================================
    # DATA FETCHING HELPERS
    # ========================================================================

    async def _get_prompt_version(self, version: Optional[str] = None) -> Optional[PromptVersion]:
        """Get a specific prompt version or the current active one."""
        if version:
            result = await self.db.execute(
                select(PromptVersion).where(PromptVersion.version == version)
            )
            return result.scalar_one_or_none()
        else:
            # Get current active
            result = await self.db.execute(
                select(PromptVersion)
                .where(PromptVersion.is_active == True)
                .order_by(PromptVersion.created_at.desc())
                .limit(1)
            )
            return result.scalar_one_or_none()

    async def _get_patterns_by_type(
        self,
        min_success_rate: float = 0.6,
        limit_per_type: int = 10
    ) -> Dict[str, List[ExtractedPattern]]:
        """
        Get top patterns grouped by type.

        Args:
            min_success_rate: Minimum success rate threshold
            limit_per_type: Max patterns per type

        Returns:
            Dict mapping pattern_type to list of patterns
        """
        # Get all active patterns
        result = await self.db.execute(
            select(ExtractedPattern)
            .where(ExtractedPattern.is_active == True)
            .where(ExtractedPattern.success_rate >= min_success_rate)
            .order_by(ExtractedPattern.success_rate.desc())
        )
        patterns = list(result.scalars().all())

        # Group by type
        by_type: Dict[str, List[ExtractedPattern]] = {}
        for pattern in patterns:
            ptype = pattern.pattern_type or "general"
            if ptype not in by_type:
                by_type[ptype] = []
            if len(by_type[ptype]) < limit_per_type:
                by_type[ptype].append(pattern)

        logger.debug(f"Fetched patterns: {sum(len(p) for p in by_type.values())} across {len(by_type)} types")

        return by_type

    async def _get_few_shot_examples(
        self,
        limit: int = 5
    ) -> List[Dict]:
        """
        Get few-shot examples from top conversations.

        Selects a mix of converted and lost conversations to show
        both winning and losing patterns.

        Args:
            limit: Max number of examples

        Returns:
            List of example dicts
        """
        # Get converted conversations (winners)
        converted_result = await self.db.execute(
            select(TrainingConversation)
            .where(TrainingConversation.outcome == ConversationOutcome.CONVERTED)
            .order_by(TrainingConversation.order_value.desc())
            .limit(max(3, limit // 2))
        )
        converted = list(converted_result.scalars().all())

        # Get lost conversations with analyses (to learn from failures)
        lost_result = await self.db.execute(
            select(TrainingConversation)
            .join(ConversationAnalysis)
            .where(TrainingConversation.outcome == ConversationOutcome.LOST)
            .where(ConversationAnalysis.handling_quality < 0.6)
            .order_by(ConversationAnalysis.created_at.desc())
            .limit(max(2, limit // 3))
        )
        lost = list(lost_result.scalars().all())

        examples = []

        # Process converted conversations
        for conv in converted:
            example = await self._conversation_to_example(conv, "converted")
            if example:
                examples.append(example)

        # Process lost conversations (as learning examples)
        for conv in lost[:2]:  # Only include 1-2 failure examples
            example = await self._conversation_to_example(conv, "lost")
            if example:
                examples.append(example)

        return examples[:limit]

    async def _conversation_to_example(
        self,
        conv: TrainingConversation,
        outcome: str
    ) -> Optional[Dict]:
        """
        Convert a TrainingConversation to a few-shot example.

        Returns:
            Example dict or None if conversation can't be parsed
        """
        try:
            # Get analysis for learning point
            result = await self.db.execute(
                select(ConversationAnalysis)
                .where(ConversationAnalysis.conversation_id == conv.id)
            )
            analysis = result.scalar_one_or_none()

            # Parse conversation to extract exchanges
            # For now, use a simple extraction from raw_content
            # In production, you'd use WhatsAppParser
            exchanges = self._extract_sample_exchanges(conv.raw_content, max_exchanges=3)

            if not exchanges:
                return None

            # Determine key learning
            if outcome == "converted":
                key_learning = (
                    analysis.key_turning_point if analysis
                    else "Successfully handled objections and closed the sale"
                )
                outcome_desc = f"Converted - ₹{conv.order_value:,.0f}" if conv.order_value else "Converted"
            else:
                key_learning = (
                    ", ".join(analysis.missed_opportunities[:2]) if analysis and analysis.missed_opportunities
                    else "Lost opportunity - could have been more proactive"
                )
                outcome_desc = analysis.conversion_reason if analysis else "Lost - reason unknown"

            return {
                "outcome": outcome,
                "type": analysis.customer_intent if analysis else "inquiry",
                "exchanges": exchanges,
                "outcome_description": outcome_desc,
                "key_learning": key_learning
            }

        except Exception as e:
            logger.warning(f"Failed to convert conversation {conv.id} to example: {e}")
            return None

    def _extract_sample_exchanges(
        self,
        raw_content: str,
        max_exchanges: int = 3
    ) -> List[Dict[str, str]]:
        """
        Extract sample exchanges from raw WhatsApp content.

        Simple extraction - in production you'd use WhatsAppParser.

        Args:
            raw_content: Raw WhatsApp export text
            max_exchanges: Max number of exchanges to extract

        Returns:
            List of {"customer": "...", "business": "..."} dicts
        """
        exchanges = []
        lines = raw_content.strip().split("\n")

        # Simple heuristic: lines starting with timestamp are messages
        # This is a simplified parser - use WhatsAppParser for production
        current_customer = None
        current_business = None

        for line in lines[:100]:  # Only check first 100 lines for sample
            line = line.strip()
            if not line:
                continue

            # Very simple pattern: "[timestamp] Name: Message"
            # Adjust based on your actual WhatsApp export format
            if "]" in line and ":" in line:
                try:
                    # Extract message text after name
                    parts = line.split("]", 1)
                    if len(parts) == 2:
                        name_msg = parts[1].strip()
                        if ":" in name_msg:
                            name, msg = name_msg.split(":", 1)
                            msg = msg.strip()

                            # Determine if customer or business
                            # (heuristic: business messages often contain "carboncraft", "sir", etc.)
                            is_business = any(
                                keyword in msg.lower()
                                for keyword in ["carboncraft", "website", "delivery", "sir ji", "bhaiya"]
                            )

                            if is_business:
                                if current_customer and not current_business:
                                    current_business = msg
                                    # Save exchange
                                    exchanges.append({
                                        "customer": current_customer,
                                        "business": current_business
                                    })
                                    current_customer = None
                                    current_business = None
                            else:
                                # Customer message
                                if current_customer and current_business:
                                    # Start new exchange
                                    current_customer = msg
                                else:
                                    current_customer = msg
                except Exception:
                    continue

            if len(exchanges) >= max_exchanges:
                break

        return exchanges

    # ========================================================================
    # VERSION MANAGEMENT
    # ========================================================================

    def _increment_version(self, current: str, change_type: str) -> str:
        """
        Increment semantic version.

        Args:
            current: Current version (e.g., "1.2.3")
            change_type: "major", "minor", or "patch"

        Returns:
            New version string
        """
        try:
            parts = current.split(".")
            major, minor, patch = int(parts[0]), int(parts[1]), int(parts[2])
        except (ValueError, IndexError):
            # Invalid version, start from 1.0.0
            major, minor, patch = 1, 0, 0

        if change_type == "major":
            return f"{major + 1}.0.0"
        elif change_type == "minor":
            return f"{major}.{minor + 1}.0"
        else:  # patch
            return f"{major}.{minor}.{patch + 1}"

    # ========================================================================
    # UTILITY METHODS
    # ========================================================================

    async def get_active_prompt(self) -> Optional[str]:
        """
        Get the currently active system prompt text.

        Returns:
            System prompt string or None
        """
        current = await self._get_prompt_version()
        return current.system_prompt if current else None

    async def compare_prompts(
        self,
        version_a: str,
        version_b: str
    ) -> Dict[str, any]:
        """
        Compare two prompt versions.

        Args:
            version_a: First version string
            version_b: Second version string

        Returns:
            Dict with comparison details
        """
        prompt_a = await self._get_prompt_version(version_a)
        prompt_b = await self._get_prompt_version(version_b)

        if not prompt_a or not prompt_b:
            return {
                "error": "One or both versions not found",
                "version_a_exists": prompt_a is not None,
                "version_b_exists": prompt_b is not None
            }

        # Calculate differences
        len_diff = len(prompt_b.system_prompt) - len(prompt_a.system_prompt)
        patterns_added = set(prompt_b.patterns_added or []) - set(prompt_a.patterns_added or [])
        patterns_removed = set(prompt_a.patterns_added or []) - set(prompt_b.patterns_added or [])

        return {
            "version_a": {
                "version": version_a,
                "created": prompt_a.created_at,
                "length": len(prompt_a.system_prompt),
                "patterns": len(prompt_a.patterns_added or [])
            },
            "version_b": {
                "version": version_b,
                "created": prompt_b.created_at,
                "length": len(prompt_b.system_prompt),
                "patterns": len(prompt_b.patterns_added or [])
            },
            "diff": {
                "length_change": len_diff,
                "patterns_added": len(patterns_added),
                "patterns_removed": len(patterns_removed),
                "change_summary_a": prompt_a.change_summary,
                "change_summary_b": prompt_b.change_summary
            }
        }

    async def get_version_history(self, limit: int = 10) -> List[Dict]:
        """
        Get prompt version history.

        Args:
            limit: Max number of versions to return

        Returns:
            List of version summary dicts
        """
        result = await self.db.execute(
            select(PromptVersion)
            .order_by(PromptVersion.created_at.desc())
            .limit(limit)
        )
        versions = list(result.scalars().all())

        return [
            {
                "version": v.version,
                "created": v.created_at,
                "is_active": v.is_active,
                "version_type": v.version_type,
                "change_summary": v.change_summary,
                "generated_by": v.generated_by,
                "patterns_count": len(v.patterns_added or []),
                "conversations_handled": v.conversations_handled,
                "conversion_rate": v.conversion_rate
            }
            for v in versions
        ]
