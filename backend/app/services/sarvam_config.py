"""
Sarvam-M Think Mode Configuration for CarbonCraft

THINK MODE STRATEGY:
- Use Think mode for ALL customer conversations (quality > speed)
- reasoning_effort based on query complexity
- Temperature 0.5 for balanced creativity
- Proper handling of <think> tags in response

Trade-off: ~2-4 second latency (acceptable for quality responses)

Reference: Sarvam-M Official Documentation
- Temperature: 0.5 (recommended for think mode)
- reasoning_effort: "low" | "medium" | "high"
- Response format: <think>reasoning</think> final_response
- Thinking is in English, response in target language
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional


class ReasoningEffort(str, Enum):
    """Reasoning depth levels for Think mode"""
    LOW = "low"       # Simple queries, greetings (~1-2s latency)
    MEDIUM = "medium" # Standard sales conversations (~2-3s latency)
    HIGH = "high"     # Complex objections, complaints (~3-4s latency)


class CustomerIntent(str, Enum):
    """Customer intent categories for CarbonCraft sales"""
    GREETING = "greeting"
    PRICING = "pricing"
    PRODUCT_INQUIRY = "product_inquiry"
    OBJECTION_HANDLING = "objection_handling"
    PROCESS_INQUIRY = "process_inquiry"
    SAFETY_CONCERN = "safety_concern"
    READY_TO_BUY = "ready_to_buy"
    COMPLAINT = "complaint"
    COMPLEX_ORDER = "complex_order"
    FOLLOW_UP = "follow_up"
    NEGOTIATION = "negotiation"
    GENERAL = "general"


@dataclass
class SarvamThinkConfig:
    """
    Configuration for Sarvam-M Think Mode API calls.

    All calls use Think mode for maximum quality.
    reasoning_effort varies by intent complexity.
    """
    temperature: float = 0.5      # Think mode recommended
    max_tokens: int = 500         # More tokens for thinking + response
    top_p: float = 0.9
    frequency_penalty: float = 0.2
    presence_penalty: float = 0.1
    reasoning_effort: ReasoningEffort = ReasoningEffort.MEDIUM

    def to_dict(self) -> Dict:
        """Convert config to API-compatible dict"""
        return {
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
            "top_p": self.top_p,
            "frequency_penalty": self.frequency_penalty,
            "presence_penalty": self.presence_penalty,
            "reasoning_effort": self.reasoning_effort.value,
        }


# Intent-specific Think Mode configurations
# Optimized for CarbonCraft sales conversations
INTENT_CONFIGS: Dict[CustomerIntent, SarvamThinkConfig] = {
    # LOW reasoning - Simple, quick thinking needed
    CustomerIntent.GREETING: SarvamThinkConfig(
        reasoning_effort=ReasoningEffort.LOW,
        max_tokens=200,
        temperature=0.6,  # Slightly more creative for friendly greetings
    ),
    CustomerIntent.FOLLOW_UP: SarvamThinkConfig(
        reasoning_effort=ReasoningEffort.LOW,
        max_tokens=250,
    ),

    # MEDIUM reasoning - Standard sales conversations
    CustomerIntent.PRICING: SarvamThinkConfig(
        reasoning_effort=ReasoningEffort.MEDIUM,
        max_tokens=400,
        temperature=0.4,  # More focused for pricing accuracy
    ),
    CustomerIntent.PRODUCT_INQUIRY: SarvamThinkConfig(
        reasoning_effort=ReasoningEffort.MEDIUM,
        max_tokens=450,
    ),
    CustomerIntent.PROCESS_INQUIRY: SarvamThinkConfig(
        reasoning_effort=ReasoningEffort.MEDIUM,
        max_tokens=400,
    ),
    CustomerIntent.READY_TO_BUY: SarvamThinkConfig(
        reasoning_effort=ReasoningEffort.MEDIUM,
        max_tokens=400,
        temperature=0.4,  # Focused for effective closing
    ),
    CustomerIntent.GENERAL: SarvamThinkConfig(
        reasoning_effort=ReasoningEffort.MEDIUM,
        max_tokens=400,
    ),

    # HIGH reasoning - Complex situations need deep thinking
    CustomerIntent.OBJECTION_HANDLING: SarvamThinkConfig(
        reasoning_effort=ReasoningEffort.HIGH,
        max_tokens=600,
        temperature=0.5,  # Balanced for persuasive responses
    ),
    CustomerIntent.NEGOTIATION: SarvamThinkConfig(
        reasoning_effort=ReasoningEffort.HIGH,
        max_tokens=600,
        temperature=0.5,
    ),
    CustomerIntent.SAFETY_CONCERN: SarvamThinkConfig(
        reasoning_effort=ReasoningEffort.HIGH,
        max_tokens=500,
        temperature=0.3,  # Very focused for trust-building
    ),
    CustomerIntent.COMPLAINT: SarvamThinkConfig(
        reasoning_effort=ReasoningEffort.HIGH,
        max_tokens=600,
        temperature=0.4,
    ),
    CustomerIntent.COMPLEX_ORDER: SarvamThinkConfig(
        reasoning_effort=ReasoningEffort.HIGH,
        max_tokens=700,
    ),
}


def get_think_config(intent: CustomerIntent) -> SarvamThinkConfig:
    """
    Get optimal Think Mode configuration for detected intent.

    Args:
        intent: Detected customer intent

    Returns:
        SarvamThinkConfig optimized for the intent
    """
    return INTENT_CONFIGS.get(intent, INTENT_CONFIGS[CustomerIntent.GENERAL])


# Token budget for Sarvam-M's 8192 context limit
# Careful allocation ensures we don't exceed limits
TOKEN_BUDGET = {
    "system_prompt_base": 1000,      # Base system prompt
    "learned_patterns": 1500,        # ~12 patterns with examples
    "customer_context": 300,         # Customer profile
    "conversation_history": 2500,    # ~12 messages
    "current_message": 300,          # Customer input
    "thinking_buffer": 1500,         # For <think> reasoning
    "response_buffer": 1000,         # For final response
}

# Limits for prompt construction
MAX_PATTERNS_IN_PROMPT = 12
MAX_CONVERSATION_HISTORY = 12


class IntentDetector:
    """
    Detect customer intent using Teacher-learned trigger phrases.

    Enhanced for Think mode - better intent detection means
    better reasoning_effort selection, leading to higher quality responses.

    Uses a scoring system:
    - Exact word boundary matches score 3 points
    - Substring matches score 1 point
    - Highest scoring intent wins
    """

    # Default trigger phrases for each intent
    # These are baseline - Teacher AI adds more from real conversations
    DEFAULT_TRIGGERS: Dict[CustomerIntent, List[str]] = {
        CustomerIntent.PRICING: [
            "price", "kitna", "kitne", "cost", "rate", "paisa", "rupees", "rs",
            "kya rate", "amount", "charges", "fees", "कितना", "कितने", "दाम",
            "paise", "rupaye", "kharcha", "budget kitna"
        ],
        CustomerIntent.OBJECTION_HANDLING: [
            "mehenga", "expensive", "costly", "budget", "zyada", "bahut hai",
            "afford nahi", "kam karo", "discount", "महंगा", "ज़्यादा",
            "itna kyun", "bahut zyada", "nahi le sakta", "soch ke batata"
        ],
        CustomerIntent.NEGOTIATION: [
            "kam karo", "discount do", "offer", "deal", "best price",
            "final price", "thoda kam", "कम करो", "kuch offer", "special price",
            "last price", "kitna kam", "aur kam"
        ],
        CustomerIntent.PROCESS_INQUIRY: [
            "kaise", "how", "process", "kab", "when", "kitne din", "delivery",
            "time lagega", "steps", "procedure", "कैसे", "कब", "kaise hota",
            "kya karna padega", "kaise order", "shipping", "dispatch"
        ],
        CustomerIntent.READY_TO_BUY: [
            "order karna", "buy", "lena hai", "chahiye", "kharidna", "book karo",
            "confirm", "payment karna", "advance", "लेना है", "खरीदना",
            "order kar do", "ready hun", "le lunga", "finalize", "done"
        ],
        CustomerIntent.SAFETY_CONCERN: [
            "safe", "security", "trust", "bharosa", "risk", "scam", "fake",
            "genuine", "real hai", "asli", "भरोसा", "सेफ", "dhoka",
            "fraud", "pakka", "guarantee", "warranty", "card safe"
        ],
        CustomerIntent.GREETING: [
            "hi", "hello", "hey", "namaste", "namaskar", "good morning",
            "good evening", "kaise ho", "नमस्ते", "हेलो", "hii", "helo",
            "good afternoon", "shubh", "jai hind", "pranam"
        ],
        CustomerIntent.COMPLAINT: [
            "problem", "issue", "complaint", "wrong", "galat", "kharab",
            "not working", "broken", "disappointed", "समस्या", "गलत",
            "bekaar", "waste", "cheat", "bewakoof", "pagal", "fraud kiya"
        ],
        CustomerIntent.FOLLOW_UP: [
            "update", "status", "track", "kahan pahuncha", "where is",
            "dispatch", "shipped", "delivery status", "tracking",
            "kab aayega", "kitne din aur", "order status", "mera order"
        ],
        CustomerIntent.COMPLEX_ORDER: [
            "multiple", "bulk", "corporate", "company ke liye", "team",
            "customize", "special request", "different design", "5 cards",
            "10 cards", "office ke liye", "gift", "wholesale", "business order"
        ],
        CustomerIntent.PRODUCT_INQUIRY: [
            "konsa", "which", "design", "color", "type", "material",
            "gold wala", "black wala", "rose gold", "matte", "glossy",
            "custom", "personalized", "logo", "photo", "options"
        ],
    }

    def __init__(self, learned_patterns: Optional[List[Dict]] = None):
        """
        Initialize intent detector with optional learned patterns.

        Args:
            learned_patterns: List of pattern dicts from Teacher AI
        """
        # Copy default triggers
        self.triggers: Dict[CustomerIntent, List[str]] = {
            k: list(v) for k, v in self.DEFAULT_TRIGGERS.items()
        }

        # Add learned patterns if provided
        if learned_patterns:
            self._load_learned_triggers(learned_patterns)

    def _load_learned_triggers(self, patterns: List[Dict]):
        """
        Load trigger phrases from Teacher-extracted patterns.

        Args:
            patterns: List of pattern dicts with trigger_phrases
        """
        for pattern in patterns:
            pattern_type = pattern.get("pattern_type") or pattern.get("type")
            triggers = pattern.get("trigger_phrases", [])

            if not pattern_type or not triggers:
                continue

            # Map pattern type to customer intent
            intent = self._map_pattern_to_intent(pattern_type)

            # Get existing triggers (lowercased for comparison)
            existing = set(t.lower() for t in self.triggers.get(intent, []))

            # Add new triggers
            for trigger in triggers:
                trigger_lower = trigger.lower().strip()
                if trigger_lower and trigger_lower not in existing:
                    if intent not in self.triggers:
                        self.triggers[intent] = []
                    self.triggers[intent].append(trigger_lower)
                    existing.add(trigger_lower)

    def _map_pattern_to_intent(self, pattern_type: str) -> CustomerIntent:
        """
        Map Teacher pattern types to Customer intents.

        Args:
            pattern_type: Pattern type string from Teacher AI

        Returns:
            Corresponding CustomerIntent
        """
        mapping = {
            "objection_handling": CustomerIntent.OBJECTION_HANDLING,
            "objection": CustomerIntent.OBJECTION_HANDLING,
            "price_reveal": CustomerIntent.PRICING,
            "pricing": CustomerIntent.PRICING,
            "closing": CustomerIntent.READY_TO_BUY,
            "greeting": CustomerIntent.GREETING,
            "follow_up": CustomerIntent.FOLLOW_UP,
            "process": CustomerIntent.PROCESS_INQUIRY,
            "safety": CustomerIntent.SAFETY_CONCERN,
            "trust_building": CustomerIntent.SAFETY_CONCERN,
            "complaint": CustomerIntent.COMPLAINT,
            "negotiation": CustomerIntent.NEGOTIATION,
            "product_inquiry": CustomerIntent.PRODUCT_INQUIRY,
            "complex_order": CustomerIntent.COMPLEX_ORDER,
            "ai_training": CustomerIntent.GENERAL,
        }
        return mapping.get(pattern_type.lower(), CustomerIntent.GENERAL)

    def detect(self, message: str) -> CustomerIntent:
        """
        Detect intent from customer message using trigger phrase matching.

        Uses a scoring system:
        - Exact word boundary matches: 3 points
        - Substring matches: 1 point

        Args:
            message: Customer's message text

        Returns:
            Detected CustomerIntent
        """
        message_lower = message.lower().strip()

        if not message_lower:
            return CustomerIntent.GENERAL

        scores: Dict[CustomerIntent, int] = {}

        for intent, triggers in self.triggers.items():
            score = 0
            for trigger in triggers:
                if trigger in message_lower:
                    # Check for word boundary match (higher score)
                    padded = f" {message_lower} "
                    if (f" {trigger} " in padded or
                        message_lower.startswith(f"{trigger} ") or
                        message_lower.endswith(f" {trigger}") or
                        message_lower == trigger):
                        score += 3  # Exact word match
                    else:
                        score += 1  # Substring match

            if score > 0:
                scores[intent] = score

        # Return highest scoring intent
        if scores:
            return max(scores, key=scores.get)

        return CustomerIntent.GENERAL

    def get_reasoning_effort(self, intent: CustomerIntent) -> ReasoningEffort:
        """
        Get recommended reasoning effort for intent.

        Args:
            intent: Detected customer intent

        Returns:
            Appropriate ReasoningEffort level
        """
        config = INTENT_CONFIGS.get(intent, INTENT_CONFIGS[CustomerIntent.GENERAL])
        return config.reasoning_effort

    def get_all_triggers(self) -> Dict[str, List[str]]:
        """
        Get all triggers for debugging/inspection.

        Returns:
            Dict mapping intent names to trigger lists
        """
        return {
            intent.value: triggers
            for intent, triggers in self.triggers.items()
        }

    def add_trigger(self, intent: CustomerIntent, trigger: str):
        """
        Dynamically add a trigger phrase.

        Args:
            intent: Target intent
            trigger: Trigger phrase to add
        """
        trigger_lower = trigger.lower().strip()
        if intent not in self.triggers:
            self.triggers[intent] = []
        if trigger_lower not in self.triggers[intent]:
            self.triggers[intent].append(trigger_lower)


# =============================================================================
# SARVAM INTENT ROUTER - Optimized for Sarvam-M's Training
# =============================================================================

class SarvamIntentRouter:
    """
    Route customer messages to optimal Sarvam-M configuration.

    Based on Sarvam-M's training methodology:
    - NON-THINK mode trained first (Hindi/Hinglish focus)
    - THINK mode trained second (reasoning focus)
    - 40% English, 40% Native Hindi, 20% Romanized Hindi distribution

    This pre-processing reduces Sarvam-M's cognitive load and
    ensures appropriate reasoning_effort is used.
    """

    # Intent configurations with patterns to include
    # Patterns are filtered based on intent for token efficiency
    INTENT_ROUTING_CONFIG: Dict[CustomerIntent, Dict] = {
        CustomerIntent.GREETING: {
            "reasoning_effort": ReasoningEffort.LOW,
            "temperature": 0.6,
            "max_tokens": 200,
            "patterns_to_include": ["greeting", "introduction"],
            "description": "Simple greetings, initial contact"
        },
        CustomerIntent.PRICING: {
            "reasoning_effort": ReasoningEffort.MEDIUM,
            "temperature": 0.4,
            "max_tokens": 400,
            "patterns_to_include": ["pricing", "product_info", "value_proposition"],
            "description": "Price inquiries, product costs"
        },
        CustomerIntent.OBJECTION_HANDLING: {
            "reasoning_effort": ReasoningEffort.HIGH,
            "temperature": 0.5,
            "max_tokens": 600,
            "patterns_to_include": ["objection_handling", "discount", "value", "price_objection"],
            "description": "Price objections, value concerns"
        },
        CustomerIntent.SAFETY_CONCERN: {
            "reasoning_effort": ReasoningEffort.HIGH,
            "temperature": 0.3,  # More focused for trust-building
            "max_tokens": 500,
            "patterns_to_include": ["trust_building", "social_proof", "safety"],
            "description": "Trust issues, fraud concerns"
        },
        CustomerIntent.NEGOTIATION: {
            "reasoning_effort": ReasoningEffort.HIGH,
            "temperature": 0.5,
            "max_tokens": 600,
            "patterns_to_include": ["negotiation", "discount", "closing"],
            "description": "Price negotiation, deal making"
        },
        CustomerIntent.READY_TO_BUY: {
            "reasoning_effort": ReasoningEffort.MEDIUM,
            "temperature": 0.3,  # Don't get creative, just close
            "max_tokens": 400,
            "patterns_to_include": ["closing", "payment", "next_steps"],
            "description": "Ready to purchase, order intent"
        },
        CustomerIntent.PROCESS_INQUIRY: {
            "reasoning_effort": ReasoningEffort.MEDIUM,
            "temperature": 0.3,
            "max_tokens": 400,
            "patterns_to_include": ["process", "delivery", "timeline"],
            "description": "How it works, delivery questions"
        },
        CustomerIntent.PRODUCT_INQUIRY: {
            "reasoning_effort": ReasoningEffort.MEDIUM,
            "temperature": 0.4,
            "max_tokens": 450,
            "patterns_to_include": ["product_info", "comparison", "features"],
            "description": "Product details, comparisons"
        },
        CustomerIntent.COMPLAINT: {
            "reasoning_effort": ReasoningEffort.HIGH,
            "temperature": 0.4,
            "max_tokens": 600,
            "patterns_to_include": ["complaint_handling", "empathy", "resolution"],
            "description": "Issues, problems, complaints"
        },
        CustomerIntent.FOLLOW_UP: {
            "reasoning_effort": ReasoningEffort.LOW,
            "temperature": 0.4,
            "max_tokens": 300,
            "patterns_to_include": ["follow_up", "tracking", "status"],
            "description": "Order status, tracking"
        },
        CustomerIntent.COMPLEX_ORDER: {
            "reasoning_effort": ReasoningEffort.HIGH,
            "temperature": 0.5,
            "max_tokens": 700,
            "patterns_to_include": ["complex_order", "bulk", "custom"],
            "description": "Bulk orders, customization"
        },
        CustomerIntent.GENERAL: {
            "reasoning_effort": ReasoningEffort.MEDIUM,
            "temperature": 0.5,
            "max_tokens": 500,
            "patterns_to_include": [],  # Include all patterns
            "description": "General queries"
        },
    }

    def __init__(self):
        """Initialize the intent router."""
        self._intent_detector = IntentDetector()

    def detect_intent(self, message: str) -> CustomerIntent:
        """
        Detect customer intent from message.

        Args:
            message: Customer's message

        Returns:
            Detected CustomerIntent
        """
        return self._intent_detector.detect(message)

    def get_routing_config(self, intent: CustomerIntent) -> Dict:
        """
        Get full routing configuration for intent.

        Args:
            intent: Detected customer intent

        Returns:
            Configuration dict with reasoning_effort, temperature, patterns, etc.
        """
        return self.INTENT_ROUTING_CONFIG.get(
            intent,
            self.INTENT_ROUTING_CONFIG[CustomerIntent.GENERAL]
        )

    def get_sarvam_config(self, intent: CustomerIntent) -> SarvamThinkConfig:
        """
        Get SarvamThinkConfig for intent.

        Args:
            intent: Detected customer intent

        Returns:
            SarvamThinkConfig instance
        """
        routing = self.get_routing_config(intent)
        return SarvamThinkConfig(
            temperature=routing.get("temperature", 0.5),
            max_tokens=routing.get("max_tokens", 500),
            reasoning_effort=routing.get("reasoning_effort", ReasoningEffort.MEDIUM),
        )

    def get_relevant_pattern_types(self, intent: CustomerIntent) -> List[str]:
        """
        Get pattern types relevant for this intent.

        This enables token-efficient prompt building by only
        including patterns relevant to the detected intent.

        Args:
            intent: Detected customer intent

        Returns:
            List of pattern type strings to include
        """
        routing = self.get_routing_config(intent)
        return routing.get("patterns_to_include", [])

    def route_message(self, message: str) -> Dict:
        """
        Full routing: detect intent and return complete config.

        Args:
            message: Customer's message

        Returns:
            Dict with intent, config, and pattern types
        """
        intent = self.detect_intent(message)
        routing = self.get_routing_config(intent)

        return {
            "intent": intent,
            "intent_value": intent.value,
            "reasoning_effort": routing["reasoning_effort"].value,
            "temperature": routing["temperature"],
            "max_tokens": routing["max_tokens"],
            "patterns_to_include": routing["patterns_to_include"],
            "description": routing.get("description", ""),
        }


# =============================================================================
# PATTERN SCORING - Partial Rewards (Based on Sarvam-M's RLVR Training)
# =============================================================================

def calculate_pattern_score(pattern: Dict) -> float:
    """
    Calculate pattern score for selection priority.

    Based on Sarvam-M's RLVR training methodology:
    - ~20% pass rate prompts were most effective for learning
    - Partial rewards (not just binary) improved results
    - Verifiable outcomes are key

    Scoring factors:
    - Success rate (conversion correlation)
    - Observation count (reliability)
    - Recency (fresh patterns)
    - Has example (few-shot learning)
    - Has thinking steps (Think mode alignment)

    Args:
        pattern: Pattern dict from database

    Returns:
        Score between 0.0 and 1.0
    """
    success_rate = pattern.get("success_rate", 0.5) or 0.5
    times_observed = pattern.get("times_observed", 1) or 1
    days_since_created = pattern.get("days_since_created", 30)
    has_example = bool(pattern.get("example_exchange"))
    has_thinking = bool(pattern.get("thinking_steps") or pattern.get("why_effective"))

    # Success rate component (weight: 0.4)
    # Higher weight for proven patterns
    success_weight = success_rate * 0.4

    # Confidence component (weight: 0.2)
    # More observations = more reliable
    confidence = min(times_observed / 10, 1.0)
    confidence_weight = confidence * 0.2

    # Recency component (weight: 0.1)
    # Recent patterns slightly preferred
    recency = max(0, (30 - days_since_created) / 30)
    recency_weight = recency * 0.1

    # Example component (weight: 0.2)
    # Patterns with examples are more useful for Sarvam-M's few-shot learning
    example_weight = (1.0 if has_example else 0.5) * 0.2

    # Thinking component (weight: 0.1)
    # Patterns with thinking steps align with Think mode
    thinking_weight = (1.0 if has_thinking else 0.7) * 0.1

    return (
        success_weight +
        confidence_weight +
        recency_weight +
        example_weight +
        thinking_weight
    )


def calculate_partial_reward(pattern: Dict) -> float:
    """
    Calculate partial reward for pattern (like Sarvam's RLVR).

    Not just binary success/fail, but graduated scoring:
    - 1.0: Led directly to conversion
    - 0.7: Positive customer response
    - 0.5: Neutral (conversation continued)
    - 0.3: Negative response but recovered
    - 0.0: Led to conversation end

    Args:
        pattern: Pattern dict with usage metrics

    Returns:
        Partial reward score between 0.0 and 1.0
    """
    times_used = pattern.get("times_observed", 0) or 0
    conversions = pattern.get("conversion_count", 0) or 0
    positive_responses = pattern.get("positive_response_count", 0) or 0
    engagement_rate = pattern.get("engagement_rate", 0.5) or 0.5

    if times_used == 0:
        return 0.5  # Unknown pattern

    # Conversion rate component (weight: 0.5)
    conversion_score = (conversions / times_used) * 0.5

    # Positive response component (weight: 0.3)
    positive_score = (positive_responses / times_used) * 0.3

    # Engagement component (weight: 0.2)
    # Did customer continue conversation after this response?
    engagement_score = engagement_rate * 0.2

    return min(1.0, conversion_score + positive_score + engagement_score)


def select_patterns_for_prompt(
    all_patterns: List[Dict],
    intent: Optional[CustomerIntent] = None,
    max_patterns: int = 10,
    max_tokens: int = 1500
) -> List[Dict]:
    """
    Select most effective patterns that fit token budget.

    Based on Sarvam-M's training insights:
    - Quality over quantity
    - Diversity across scenarios
    - Token efficiency

    Args:
        all_patterns: All available patterns
        intent: Optional intent to filter by
        max_patterns: Maximum patterns to include
        max_tokens: Token budget for patterns

    Returns:
        Selected patterns sorted by score
    """
    # Filter by intent if specified
    if intent:
        router = SarvamIntentRouter()
        relevant_types = router.get_relevant_pattern_types(intent)
        if relevant_types:
            filtered = [
                p for p in all_patterns
                if p.get("pattern_type") in relevant_types
            ]
            # If we have enough filtered patterns, use them
            if len(filtered) >= 3:
                all_patterns = filtered

    # Score and sort patterns
    scored_patterns = []
    for p in all_patterns:
        score = calculate_pattern_score(p)
        scored_patterns.append((score, p))

    scored_patterns.sort(reverse=True, key=lambda x: x[0])

    # Select top patterns within token budget
    selected = []
    total_tokens = 0

    for score, pattern in scored_patterns:
        # Estimate tokens for this pattern
        pattern_tokens = _estimate_pattern_tokens(pattern)

        if total_tokens + pattern_tokens <= max_tokens:
            selected.append(pattern)
            total_tokens += pattern_tokens

        if len(selected) >= max_patterns:
            break

    return selected


def _estimate_pattern_tokens(pattern: Dict) -> int:
    """
    Estimate token count for a pattern.

    Uses ~3 chars per token for Hindi/Hinglish (conservative).

    Args:
        pattern: Pattern dict

    Returns:
        Estimated token count
    """
    total_chars = 0

    # Pattern name and type
    total_chars += len(pattern.get("pattern_name", "")) + 20

    # Trigger phrases
    triggers = pattern.get("trigger_phrases", [])
    total_chars += sum(len(t) for t in triggers[:4]) + 20

    # Response template
    total_chars += len(pattern.get("response_template", "")[:150])

    # Example exchange
    example = pattern.get("example_exchange", {})
    if example:
        total_chars += len(example.get("customer", "")[:100])
        total_chars += len(example.get("response", "")[:150])

    # Thinking/reasoning
    total_chars += len(pattern.get("why_effective", "")[:100])

    # ~3 chars per token for Hindi/Hinglish
    return int(total_chars / 3) + 20  # Add buffer


# =============================================================================
# ENHANCED TOKEN BUDGET (Based on Deep-Dive Analysis)
# =============================================================================

# Optimized token allocation for 8192 context limit
# Based on detailed analysis of Sarvam-M's capabilities
OPTIMIZED_TOKEN_BUDGET = {
    # Input components
    "system_prompt_base": 800,      # Role + rules + safety
    "product_knowledge": 300,       # Prices + features
    "learned_patterns": 1500,       # ~10 patterns @ 150 tokens each
    "customer_context": 200,        # Profile + history summary
    "conversation_history": 2000,   # ~10 messages @ 200 tokens each
    "current_message": 200,         # Customer's input

    # Output buffers
    "thinking_buffer": 1500,        # <think> content
    "response_buffer": 1500,        # Final response

    # Safety margin
    "safety_margin": 192,           # Prevents overflow
}

# Total: 8192 tokens
TOTAL_INPUT_BUDGET = sum([
    OPTIMIZED_TOKEN_BUDGET["system_prompt_base"],
    OPTIMIZED_TOKEN_BUDGET["product_knowledge"],
    OPTIMIZED_TOKEN_BUDGET["learned_patterns"],
    OPTIMIZED_TOKEN_BUDGET["customer_context"],
    OPTIMIZED_TOKEN_BUDGET["conversation_history"],
    OPTIMIZED_TOKEN_BUDGET["current_message"],
])  # ~5000 tokens

TOTAL_OUTPUT_BUDGET = sum([
    OPTIMIZED_TOKEN_BUDGET["thinking_buffer"],
    OPTIMIZED_TOKEN_BUDGET["response_buffer"],
    OPTIMIZED_TOKEN_BUDGET["safety_margin"],
])  # ~3192 tokens


# =============================================================================
# LANGUAGE DISTRIBUTION TRACKING
# =============================================================================

async def update_pattern_partial_reward(
    pattern_id: str,
    outcome: str,
    customer_responded: bool = True,
    db_session = None
) -> float:
    """
    Update pattern's partial reward based on interaction outcome.

    This function implements RLVR-style partial rewards:
    - Conversion: +1.0 to conversion_count
    - Positive response: +1.0 to positive_response_count
    - Engagement: Updates engagement_rate based on customer_responded

    Should be called after each AI response is sent and outcome is known.

    Args:
        pattern_id: UUID of the pattern
        outcome: One of "converted", "positive", "neutral", "negative", "abandoned"
        customer_responded: Whether customer continued the conversation
        db_session: Optional database session

    Returns:
        Updated partial_reward_score
    """
    from sqlalchemy import select, update
    from app.models.training import ExtractedPattern

    # Outcome weights
    OUTCOME_WEIGHTS = {
        "converted": {"conversion": 1, "positive": 1},
        "positive": {"conversion": 0, "positive": 1},
        "neutral": {"conversion": 0, "positive": 0},
        "negative": {"conversion": 0, "positive": 0},
        "abandoned": {"conversion": 0, "positive": 0},
    }

    weights = OUTCOME_WEIGHTS.get(outcome, OUTCOME_WEIGHTS["neutral"])

    if db_session:
        # Get current pattern
        result = await db_session.execute(
            select(ExtractedPattern).where(ExtractedPattern.id == pattern_id)
        )
        pattern = result.scalar_one_or_none()

        if pattern:
            # Update counts
            pattern.times_observed = (pattern.times_observed or 0) + 1
            pattern.conversion_count = (pattern.conversion_count or 0) + weights["conversion"]
            pattern.positive_response_count = (pattern.positive_response_count or 0) + weights["positive"]

            # Update engagement rate (moving average)
            old_rate = pattern.engagement_rate or 0.5
            new_observation = 1.0 if customer_responded else 0.0
            n = pattern.times_observed
            pattern.engagement_rate = ((old_rate * (n - 1)) + new_observation) / n

            # Recalculate partial reward score
            pattern.partial_reward_score = calculate_partial_reward({
                "times_observed": pattern.times_observed,
                "conversion_count": pattern.conversion_count,
                "positive_response_count": pattern.positive_response_count,
                "engagement_rate": pattern.engagement_rate,
            })

            await db_session.commit()
            return pattern.partial_reward_score

    return 0.5  # Default


class LanguageDistribution:
    """
    Track language distribution for Sarvam-M optimization.

    Sarvam-M was trained on:
    - 40% English
    - 40% Native Hindi (Devanagari script)
    - 20% Romanized Hindi (Hindi in Latin script)

    Prompts should approximately match this distribution
    for optimal performance.
    """

    TARGET_DISTRIBUTION = {
        "english": 0.30,      # Technical terms, some structure
        "hindi_native": 0.30, # Devanagari script
        "hinglish": 0.40,     # Romanized Hindi / code-mixed
    }

    @staticmethod
    def analyze_text(text: str) -> Dict[str, float]:
        """
        Analyze language distribution in text.

        Args:
            text: Text to analyze

        Returns:
            Dict with language proportions
        """
        if not text:
            return {"english": 0, "hindi_native": 0, "hinglish": 0}

        total_chars = len(text)
        devanagari_chars = sum(1 for c in text if '\u0900' <= c <= '\u097F')
        latin_chars = sum(1 for c in text if c.isalpha() and c.isascii())

        # Simple heuristic: Devanagari = native Hindi
        # Latin with Hindi words = Hinglish
        # Pure English words = English

        hindi_native = devanagari_chars / total_chars if total_chars > 0 else 0

        # Check for Hindi words in Latin script
        hindi_romanized_words = [
            "hai", "hain", "kya", "aap", "tum", "mein", "yeh", "wo",
            "nahi", "haan", "accha", "theek", "kaise", "kitna", "kab",
            "abhi", "baad", "pehle", "agar", "lekin", "aur", "bhi"
        ]
        words = text.lower().split()
        hinglish_word_count = sum(1 for w in words if w in hindi_romanized_words)
        hinglish_ratio = hinglish_word_count / len(words) if words else 0

        # Approximate English as remaining
        english = max(0, 1.0 - hindi_native - hinglish_ratio)

        return {
            "english": round(english, 2),
            "hindi_native": round(hindi_native, 2),
            "hinglish": round(hinglish_ratio, 2),
        }

    @classmethod
    def is_balanced(cls, text: str, tolerance: float = 0.2) -> bool:
        """
        Check if text has balanced language distribution.

        Args:
            text: Text to check
            tolerance: Acceptable deviation from target

        Returns:
            True if distribution is within tolerance
        """
        actual = cls.analyze_text(text)

        for lang, target in cls.TARGET_DISTRIBUTION.items():
            if abs(actual.get(lang, 0) - target) > tolerance:
                return False

        return True
