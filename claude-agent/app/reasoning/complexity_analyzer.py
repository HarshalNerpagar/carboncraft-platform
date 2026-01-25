"""
Query Complexity Analyzer

Dynamic token budget allocation based on query complexity.
Analyzes customer messages to determine appropriate reasoning depth
and allocate optimal token budgets for Claude's response.
"""

import re
from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Set, Tuple
from datetime import datetime, timezone

import structlog

logger = structlog.get_logger(__name__)


class ComplexityLevel(Enum):
    """Query complexity levels with associated token budgets."""
    SIMPLE = "simple"           # Greetings, status checks
    MODERATE = "moderate"       # Product questions
    COMPLEX = "complex"         # Objections, comparisons
    CRITICAL = "critical"       # Closing, price negotiations


@dataclass
class ComplexitySignals:
    """Detected signals that indicate query complexity."""
    objection_signals: List[str] = field(default_factory=list)
    closing_signals: List[str] = field(default_factory=list)
    comparison_signals: List[str] = field(default_factory=list)
    trust_signals: List[str] = field(default_factory=list)
    frustration_signals: List[str] = field(default_factory=list)
    simple_signals: List[str] = field(default_factory=list)

    @property
    def total_signal_count(self) -> int:
        """Total number of detected signals."""
        return (
            len(self.objection_signals) +
            len(self.closing_signals) +
            len(self.comparison_signals) +
            len(self.trust_signals) +
            len(self.frustration_signals)
        )


@dataclass
class ComplexityResult:
    """Result of complexity analysis."""
    level: ComplexityLevel
    token_budget: int
    signals: ComplexitySignals
    confidence: float  # 0.0-1.0
    reasoning: str
    suggested_roles: List[str] = field(default_factory=list)
    requires_extended_thinking: bool = False
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class QueryComplexityAnalyzer:
    """
    Dynamic token budget allocation based on query complexity.

    Analyzes customer messages to determine:
    - Complexity level (simple/moderate/complex/critical)
    - Optimal token budget
    - Required cognitive roles
    - Whether extended thinking is needed
    """

    # Token budgets by complexity level
    TOKEN_BUDGETS: Dict[ComplexityLevel, int] = {
        ComplexityLevel.SIMPLE: 2048,      # Greetings, status checks
        ComplexityLevel.MODERATE: 4096,    # Product questions
        ComplexityLevel.COMPLEX: 8192,     # Objections, comparisons
        ComplexityLevel.CRITICAL: 16384,   # Closing, price negotiations
    }

    # Signal patterns for complexity detection
    # Hindi/Hinglish patterns are critical for CarbonCraft

    OBJECTION_SIGNALS: Set[str] = {
        # Price objections
        "expensive", "costly", "mehnga", "bohot hai", "zyada hai",
        "budget nahi", "afford nahi", "paise nahi", "kam karo",
        "discount", "offer", "too much", "not sure", "alternatives",
        # General objections
        "nahi chahiye", "sochta hoon", "dekhte hain", "baad mein",
        "think about", "not now", "later", "doubt",
    }

    CLOSING_SIGNALS: Set[str] = {
        # Direct buying intent
        "order", "payment", "qr", "upi", "bhejo", "kar do",
        "final price", "confirm", "book", "done", "theek hai",
        "ready", "karna hai", "lena hai", "chahiye", "de do",
        # Commitment phrases
        "pakka", "confirm", "finalize", "proceed", "go ahead",
    }

    COMPARISON_SIGNALS: Set[str] = {
        # Comparison words
        "vs", "versus", "compare", "comparison", "difference",
        "which is better", "kaunsa", "acha", "best option",
        "konsa le", "farak", "matlab kya", "types",
        # Evaluation
        "worth", "value", "quality", "premium vs",
    }

    TRUST_SIGNALS: Set[str] = {
        # Trust/safety concerns
        "scam", "fraud", "real", "genuine", "safe", "trust",
        "original", "pakka safe", "darr", "guarantee",
        "refund", "return", "proof", "verification",
        # Identity verification
        "company", "office", "address", "gst", "license",
    }

    FRUSTRATION_SIGNALS: Set[str] = {
        # Frustration indicators
        "already said", "maine bola", "reply nahi", "answer nahi",
        "sun nahi rahe", "samajh nahi", "phir se", "again",
        "???", "!!", "slow", "wait", "kitna time",
    }

    SIMPLE_SIGNALS: Set[str] = {
        # Greetings
        "hi", "hello", "hey", "namaste", "good morning",
        "good evening", "good afternoon", "kaise ho",
        # Simple queries
        "price", "rate", "kitna", "cost", "charges",
        "status", "kab", "when", "delivery",
        # Acknowledgments
        "ok", "okay", "hmm", "accha", "theek", "fine",
    }

    def __init__(self):
        """Initialize the complexity analyzer."""
        self._compile_patterns()

    def _compile_patterns(self):
        """Compile regex patterns for efficient matching."""
        def pattern_from_signals(signals: Set[str]) -> re.Pattern:
            """
            Create pattern for Hindi/Hinglish text matching.

            Note: Python's \b word boundaries don't work correctly with
            Unicode/Hindi characters. Instead, we use lookahead/lookbehind
            with whitespace or string boundaries.
            """
            escaped = [re.escape(s) for s in signals]
            # Use Unicode-aware word boundaries:
            # (?:^|\\s) - start of string or whitespace before
            # (?:$|\\s) - end of string or whitespace after
            # This works better with Hindi/Hinglish text than \b
            return re.compile(
                r'(?:^|\s)(' + '|'.join(escaped) + r')(?:$|\s|[,!?।])',
                re.IGNORECASE | re.UNICODE
            )

        self._objection_pattern = pattern_from_signals(self.OBJECTION_SIGNALS)
        self._closing_pattern = pattern_from_signals(self.CLOSING_SIGNALS)
        self._comparison_pattern = pattern_from_signals(self.COMPARISON_SIGNALS)
        self._trust_pattern = pattern_from_signals(self.TRUST_SIGNALS)
        self._frustration_pattern = pattern_from_signals(self.FRUSTRATION_SIGNALS)
        self._simple_pattern = pattern_from_signals(self.SIMPLE_SIGNALS)

    def analyze(
        self,
        message: str,
        conversation_history: Optional[List[Dict]] = None,
        customer_profile: Optional[Dict] = None
    ) -> ComplexityResult:
        """
        Analyze query complexity and determine token budget.

        Args:
            message: Customer's current message
            conversation_history: Previous messages in conversation
            customer_profile: Customer profile data if available

        Returns:
            ComplexityResult with level, budget, and analysis
        """
        # Detect signals in current message
        signals = self._detect_signals(message)

        # Adjust based on conversation history
        if conversation_history:
            signals = self._adjust_for_history(signals, conversation_history)

        # Determine complexity level
        level, confidence, reasoning = self._determine_level(signals, message)

        # Determine required roles
        suggested_roles = self._suggest_roles(signals, level)

        # Check if extended thinking is needed
        requires_extended = level in (ComplexityLevel.COMPLEX, ComplexityLevel.CRITICAL)

        # Get token budget
        token_budget = self.TOKEN_BUDGETS[level]

        # Adjust for customer profile if available
        if customer_profile:
            token_budget = self._adjust_for_profile(token_budget, customer_profile)

        result = ComplexityResult(
            level=level,
            token_budget=token_budget,
            signals=signals,
            confidence=confidence,
            reasoning=reasoning,
            suggested_roles=suggested_roles,
            requires_extended_thinking=requires_extended
        )

        logger.debug(
            "Complexity analyzed",
            level=level.value,
            token_budget=token_budget,
            signal_count=signals.total_signal_count,
            confidence=confidence,
            roles=suggested_roles
        )

        return result

    def _detect_signals(self, message: str) -> ComplexitySignals:
        """Detect complexity signals in a message."""
        signals = ComplexitySignals()

        # Find all signal matches
        signals.objection_signals = self._objection_pattern.findall(message)
        signals.closing_signals = self._closing_pattern.findall(message)
        signals.comparison_signals = self._comparison_pattern.findall(message)
        signals.trust_signals = self._trust_pattern.findall(message)
        signals.frustration_signals = self._frustration_pattern.findall(message)
        signals.simple_signals = self._simple_pattern.findall(message)

        return signals

    def _adjust_for_history(
        self,
        signals: ComplexitySignals,
        history: List[Dict]
    ) -> ComplexitySignals:
        """Adjust signals based on conversation history."""
        # Look at recent messages (last 5)
        recent = history[-5:] if len(history) > 5 else history

        for msg in recent:
            content = msg.get("content", "")
            if msg.get("sender") == "customer":
                # Accumulate historical objection signals
                hist_objections = self._objection_pattern.findall(content)
                signals.objection_signals.extend(hist_objections)

                # Accumulate closing signals (stronger indicator of intent)
                hist_closing = self._closing_pattern.findall(content)
                signals.closing_signals.extend(hist_closing)

        return signals

    def _determine_level(
        self,
        signals: ComplexitySignals,
        message: str
    ) -> Tuple[ComplexityLevel, float, str]:
        """
        Determine complexity level from signals.

        Returns:
            Tuple of (level, confidence, reasoning)
        """
        # Count signal weights
        closing_weight = len(signals.closing_signals) * 3  # Highest priority
        objection_weight = len(signals.objection_signals) * 2
        comparison_weight = len(signals.comparison_signals) * 2
        trust_weight = len(signals.trust_signals) * 2
        frustration_weight = len(signals.frustration_signals) * 2
        simple_weight = len(signals.simple_signals) * 1

        # Special case: closing signals override everything
        if closing_weight >= 3:
            return (
                ComplexityLevel.CRITICAL,
                0.9,
                f"Closing signals detected: {signals.closing_signals[:3]}"
            )

        # Calculate complexity score
        complexity_score = (
            closing_weight +
            objection_weight +
            comparison_weight +
            trust_weight +
            frustration_weight
        )

        # Message length also factors in
        if len(message) > 200:
            complexity_score += 2

        # Determine level based on score
        if complexity_score >= 8:
            level = ComplexityLevel.CRITICAL
            confidence = min(0.95, 0.7 + complexity_score * 0.03)
            reasoning = "Multiple high-priority signals detected"
        elif complexity_score >= 4:
            level = ComplexityLevel.COMPLEX
            confidence = min(0.9, 0.6 + complexity_score * 0.05)
            reasoning = "Objection or comparison handling needed"
        elif complexity_score >= 2 or simple_weight == 0:
            level = ComplexityLevel.MODERATE
            confidence = 0.7
            reasoning = "Standard product inquiry"
        else:
            level = ComplexityLevel.SIMPLE
            confidence = 0.8
            reasoning = "Simple greeting or acknowledgment"

        return level, confidence, reasoning

    def _suggest_roles(
        self,
        signals: ComplexitySignals,
        level: ComplexityLevel
    ) -> List[str]:
        """Suggest cognitive roles based on signals."""
        roles = ["intent_classifier"]  # Always start with intent classification

        if signals.closing_signals:
            roles.append("closing_agent")

        if signals.objection_signals:
            roles.append("objection_handler")

        if signals.trust_signals:
            roles.append("trust_builder")

        if signals.comparison_signals:
            roles.append("product_expert")

        if signals.frustration_signals:
            roles.append("empathy_responder")

        if level == ComplexityLevel.COMPLEX or level == ComplexityLevel.CRITICAL:
            if "psychology_analyzer" not in roles:
                roles.append("psychology_analyzer")

        return roles

    def _adjust_for_profile(
        self,
        token_budget: int,
        customer_profile: Dict
    ) -> int:
        """Adjust token budget based on customer profile."""
        # High-value customers get more reasoning budget
        if customer_profile.get("lifetime_value", 0) > 10000:
            token_budget = int(token_budget * 1.25)

        # Returning customers might need less
        if customer_profile.get("order_count", 0) > 0:
            token_budget = int(token_budget * 0.9)

        # First-time buyers need more careful handling
        if customer_profile.get("is_first_time", True):
            token_budget = int(token_budget * 1.1)

        return token_budget

    def get_budget_for_level(self, level: ComplexityLevel) -> int:
        """Get token budget for a specific level."""
        return self.TOKEN_BUDGETS[level]


# Singleton instance
_analyzer: Optional[QueryComplexityAnalyzer] = None


def get_complexity_analyzer() -> QueryComplexityAnalyzer:
    """Get or create the global complexity analyzer."""
    global _analyzer
    if _analyzer is None:
        _analyzer = QueryComplexityAnalyzer()
    return _analyzer
