"""
Psychology Engine

Cialdini-based influence with ethical guardrails.
Analyzes customer psychology, emotional state, and recommends
appropriate influence principles for ethical persuasion.
"""

from dataclasses import dataclass, field
from datetime import datetime, timezone
from enum import Enum
from typing import Dict, List, Optional, Set, Tuple, Any
import re

import structlog

logger = structlog.get_logger(__name__)


class PsychologicalPrinciple(Enum):
    """Cialdini's principles of influence."""
    RECIPROCITY = "reciprocity"
    SCARCITY = "scarcity"
    SOCIAL_PROOF = "social_proof"
    COMMITMENT = "commitment"
    AUTHORITY = "authority"
    LIKING = "liking"
    LOSS_AVERSION = "loss_aversion"


class EmotionalState(Enum):
    """Customer emotional states."""
    CURIOUS = "curious"
    INTERESTED = "interested"
    HESITANT = "hesitant"
    SKEPTICAL = "skeptical"
    EXCITED = "excited"
    FRUSTRATED = "frustrated"
    READY_TO_BUY = "ready_to_buy"
    DEFENSIVE = "defensive"
    NEUTRAL = "neutral"


class DecisionStage(Enum):
    """Customer decision-making stages."""
    AWARENESS = "awareness"
    INTEREST = "interest"
    CONSIDERATION = "consideration"
    INTENT = "intent"
    EVALUATION = "evaluation"
    PURCHASE = "purchase"
    POST_PURCHASE = "post_purchase"


class Region(Enum):
    """Indian regional profiles."""
    DELHI_NCR = "delhi_ncr"
    MUMBAI = "mumbai"
    BANGALORE = "bangalore"
    TIER2_TIER3 = "tier2_tier3"
    OTHER = "other"


@dataclass
class PrincipleConfig:
    """Configuration for an influence principle."""
    principle: PsychologicalPrinciple
    trigger_conditions: List[str]
    example_phrases: List[str]
    effectiveness_score: float  # 0-1
    ethical_weight: float  # 0-1, higher = more ethical
    blocked_situations: List[str]


@dataclass
class RegionalProfile:
    """Regional communication preferences."""
    region: Region
    communication_style: str
    price_sensitivity: str
    trust_signals: List[str]
    preferred_tone: str
    closing_style: str


@dataclass
class EmotionalAnalysis:
    """Result of emotional state analysis."""
    primary_state: EmotionalState
    secondary_state: Optional[EmotionalState]
    confidence: float
    detected_signals: List[str]
    engagement_level: float  # 0-1
    trust_level: float  # 0-1


@dataclass
class PsychologyAnalysis:
    """Complete psychology analysis result."""
    emotional_analysis: EmotionalAnalysis
    decision_stage: DecisionStage
    detected_region: Optional[Region]
    recommended_principles: List[PsychologicalPrinciple]
    blocked_principles: List[PsychologicalPrinciple]
    approach_recommendation: str
    tone_recommendation: str
    timestamp: datetime = field(default_factory=lambda: datetime.now(timezone.utc))


class PsychologyEngine:
    """
    Cialdini-based influence with ethical guardrails.

    Analyzes customer psychology and recommends appropriate
    influence strategies while respecting ethical boundaries.
    """

    # Influence principle configurations
    PRINCIPLES: Dict[PsychologicalPrinciple, PrincipleConfig] = {
        PsychologicalPrinciple.RECIPROCITY: PrincipleConfig(
            principle=PsychologicalPrinciple.RECIPROCITY,
            trigger_conditions=["early_stage", "first_contact", "inquiry"],
            example_phrases=[
                "Free design consultation worth ₹500 included",
                "Aapke liye special design preview bhi bhejta hoon",
                "No extra charge for custom fonts"
            ],
            effectiveness_score=0.8,
            ethical_weight=0.9,
            blocked_situations=[]
        ),
        PsychologicalPrinciple.SCARCITY: PrincipleConfig(
            principle=PsychologicalPrinciple.SCARCITY,
            trigger_conditions=["hesitation_detected", "closing_phase"],
            example_phrases=[
                "Only 3 slots left for this week delivery",
                "Is design ke liye limited stock hai",
                "Current price sirf 2 din aur valid hai"
            ],
            effectiveness_score=0.85,
            ethical_weight=0.5,  # Lower because easily misused
            blocked_situations=["never_fabricate", "financial_distress"]
        ),
        PsychologicalPrinciple.SOCIAL_PROOF: PrincipleConfig(
            principle=PsychologicalPrinciple.SOCIAL_PROOF,
            trigger_conditions=["trust_building", "skeptical_customer"],
            example_phrases=[
                "6000+ professionals already trust us",
                "CAs, doctors, lawyers - sab use karte hain",
                "Last week 50+ orders aye same design ke"
            ],
            effectiveness_score=0.75,
            ethical_weight=0.85,
            blocked_situations=["never_fake_testimonials"]
        ),
        PsychologicalPrinciple.COMMITMENT: PrincipleConfig(
            principle=PsychologicalPrinciple.COMMITMENT,
            trigger_conditions=["post_interest", "shown_preference"],
            example_phrases=[
                "Aapne bataya tha meetings mein impress karna hai...",
                "Like you mentioned, gold suits your style...",
                "Jaise aapne choose kiya matte black..."
            ],
            effectiveness_score=0.8,
            ethical_weight=0.9,
            blocked_situations=[]
        ),
        PsychologicalPrinciple.AUTHORITY: PrincipleConfig(
            principle=PsychologicalPrinciple.AUTHORITY,
            trigger_conditions=["quality_concerns", "comparison_shopping"],
            example_phrases=[
                "Same steel grade as Apple Card",
                "316L aerospace-grade stainless steel",
                "Bank-certified chip transfer process"
            ],
            effectiveness_score=0.7,
            ethical_weight=0.9,
            blocked_situations=[]
        ),
        PsychologicalPrinciple.LIKING: PrincipleConfig(
            principle=PsychologicalPrinciple.LIKING,
            trigger_conditions=["always_applicable"],
            example_phrases=[
                "Great choice yaar!",
                "Tumhara taste ekdum premium hai",
                "Same design maine bhi apne bhai ke liye liya tha"
            ],
            effectiveness_score=0.65,
            ethical_weight=0.95,
            blocked_situations=[]
        ),
        PsychologicalPrinciple.LOSS_AVERSION: PrincipleConfig(
            principle=PsychologicalPrinciple.LOSS_AVERSION,
            trigger_conditions=["closing_attempt", "final_push"],
            example_phrases=[
                "Current 15% discount expires tonight",
                "Is price pe phir nahi milega",
                "Weekend ke baad rate badh jayenge"
            ],
            effectiveness_score=0.9,
            ethical_weight=0.4,  # Very low - easily misused
            blocked_situations=["financial_distress", "first_time_buyer", "cooling_off"]
        ),
    }

    # Regional profile configurations
    REGIONAL_PROFILES: Dict[Region, RegionalProfile] = {
        Region.DELHI_NCR: RegionalProfile(
            region=Region.DELHI_NCR,
            communication_style="direct, confident",
            price_sensitivity="moderate",
            trust_signals=["brand names", "celebrity references", "status symbols"],
            preferred_tone="bold",
            closing_style="direct ask"
        ),
        Region.MUMBAI: RegionalProfile(
            region=Region.MUMBAI,
            communication_style="business-focused, time-efficient",
            price_sensitivity="value-conscious",
            trust_signals=["ROI", "networking value", "professional image"],
            preferred_tone="efficient",
            closing_style="value proposition"
        ),
        Region.BANGALORE: RegionalProfile(
            region=Region.BANGALORE,
            communication_style="tech-savvy, detail-oriented",
            price_sensitivity="feature-focused",
            trust_signals=["tech specs", "innovation", "quality metrics"],
            preferred_tone="informative",
            closing_style="feature summary"
        ),
        Region.TIER2_TIER3: RegionalProfile(
            region=Region.TIER2_TIER3,
            communication_style="relationship-first, warm",
            price_sensitivity="high",
            trust_signals=["local references", "family values", "word-of-mouth"],
            preferred_tone="friendly",
            closing_style="relationship-based"
        ),
        Region.OTHER: RegionalProfile(
            region=Region.OTHER,
            communication_style="balanced",
            price_sensitivity="moderate",
            trust_signals=["quality", "service", "warranty"],
            preferred_tone="professional",
            closing_style="consultative"
        ),
    }

    # Emotional state detection patterns
    EMOTION_PATTERNS: Dict[EmotionalState, List[str]] = {
        EmotionalState.EXCITED: [
            "wow", "amazing", "sahi hai", "mast", "superb",
            "🔥", "❤️", "😍", "ekdum", "zabardast"
        ],
        EmotionalState.HESITANT: [
            "sochta", "dekhte hain", "baad mein", "maybe",
            "hmm", "accha", "theek hai", "ok"
        ],
        EmotionalState.SKEPTICAL: [
            "pakka", "guarantee", "scam", "real", "genuine",
            "sach mein", "trust", "safe", "proof"
        ],
        EmotionalState.FRUSTRATED: [
            "???", "!!", "reply nahi", "sun nahi",
            "already bola", "phir se", "kitna time"
        ],
        EmotionalState.READY_TO_BUY: [
            "order", "payment", "qr", "bhejo", "kar do",
            "book", "confirm", "done", "ready"
        ],
        EmotionalState.INTERESTED: [
            "batao", "dikhao", "aur", "more", "details",
            "kaise", "process", "options"
        ],
        EmotionalState.CURIOUS: [
            "kya hai", "what", "how", "price", "kitna"
        ],
    }

    def __init__(self):
        """Initialize the psychology engine."""
        self._compile_patterns()

    def _compile_patterns(self):
        """Compile regex patterns for efficient matching."""
        self._emotion_patterns = {}
        for state, keywords in self.EMOTION_PATTERNS.items():
            pattern = re.compile(
                r'\b(' + '|'.join(re.escape(k) for k in keywords) + r')\b',
                re.IGNORECASE
            )
            self._emotion_patterns[state] = pattern

    def analyze(
        self,
        message: str,
        conversation_history: Optional[List[Dict]] = None,
        customer_profile: Optional[Dict] = None
    ) -> PsychologyAnalysis:
        """
        Analyze customer psychology from message and context.

        Args:
            message: Current customer message
            conversation_history: Previous messages
            customer_profile: Customer profile data

        Returns:
            Complete psychology analysis
        """
        # Analyze emotional state
        emotional_analysis = self._analyze_emotion(message, conversation_history)

        # Determine decision stage
        decision_stage = self._determine_decision_stage(
            message, conversation_history, emotional_analysis
        )

        # Detect region
        detected_region = self._detect_region(message, conversation_history)

        # Select appropriate principles
        recommended, blocked = self._select_principles(
            emotional_analysis, decision_stage, customer_profile
        )

        # Generate recommendations
        approach = self._recommend_approach(
            emotional_analysis, decision_stage, detected_region
        )
        tone = self._recommend_tone(emotional_analysis, detected_region)

        analysis = PsychologyAnalysis(
            emotional_analysis=emotional_analysis,
            decision_stage=decision_stage,
            detected_region=detected_region,
            recommended_principles=recommended,
            blocked_principles=blocked,
            approach_recommendation=approach,
            tone_recommendation=tone
        )

        logger.debug(
            "Psychology analyzed",
            emotion=emotional_analysis.primary_state.value,
            stage=decision_stage.value,
            region=detected_region.value if detected_region else None,
            principles=[p.value for p in recommended]
        )

        return analysis

    def _analyze_emotion(
        self,
        message: str,
        history: Optional[List[Dict]]
    ) -> EmotionalAnalysis:
        """Analyze emotional state from message and history."""
        detected_signals = []
        state_scores: Dict[EmotionalState, int] = {}

        # Check current message
        for state, pattern in self._emotion_patterns.items():
            matches = pattern.findall(message)
            if matches:
                state_scores[state] = len(matches)
                detected_signals.extend(matches)

        # Determine primary state
        if state_scores:
            sorted_states = sorted(
                state_scores.items(),
                key=lambda x: x[1],
                reverse=True
            )
            primary = sorted_states[0][0]
            secondary = sorted_states[1][0] if len(sorted_states) > 1 else None
            confidence = min(0.9, 0.5 + (sorted_states[0][1] * 0.1))
        else:
            primary = EmotionalState.NEUTRAL
            secondary = None
            confidence = 0.5

        # Calculate engagement (based on message length and detail)
        engagement = min(1.0, len(message) / 200)

        # Calculate trust (based on history)
        trust = 0.5
        if history:
            # More messages = more trust generally
            trust = min(0.9, 0.3 + (len(history) * 0.05))

        return EmotionalAnalysis(
            primary_state=primary,
            secondary_state=secondary,
            confidence=confidence,
            detected_signals=detected_signals[:10],
            engagement_level=engagement,
            trust_level=trust
        )

    def _determine_decision_stage(
        self,
        message: str,
        history: Optional[List[Dict]],
        emotion: EmotionalAnalysis
    ) -> DecisionStage:
        """Determine customer's decision-making stage."""
        msg_lower = message.lower()

        # Check for purchase signals
        if emotion.primary_state == EmotionalState.READY_TO_BUY:
            return DecisionStage.PURCHASE

        if any(w in msg_lower for w in ["order", "payment", "book", "confirm"]):
            return DecisionStage.INTENT

        if any(w in msg_lower for w in ["compare", "vs", "better", "which"]):
            return DecisionStage.EVALUATION

        if any(w in msg_lower for w in ["price", "cost", "kitna", "details"]):
            return DecisionStage.CONSIDERATION

        if history and len(history) > 3:
            return DecisionStage.CONSIDERATION

        if any(w in msg_lower for w in ["what", "kya", "how", "kaise"]):
            return DecisionStage.INTEREST

        return DecisionStage.AWARENESS

    def _detect_region(
        self,
        message: str,
        history: Optional[List[Dict]]
    ) -> Optional[Region]:
        """Detect customer's region from language patterns."""
        msg_lower = message.lower()
        all_text = msg_lower

        if history:
            for msg in history[-5:]:
                if msg.get("sender") == "customer":
                    all_text += " " + msg.get("content", "").lower()

        # Delhi NCR patterns
        if any(w in all_text for w in ["yaar", "bhai", "delhi", "noida", "gurugram", "gurgaon"]):
            return Region.DELHI_NCR

        # Mumbai patterns
        if any(w in all_text for w in ["re", "kya re", "mumbai", "bandra", "thane"]):
            return Region.MUMBAI

        # Bangalore patterns
        if any(w in all_text for w in ["bangalore", "bengaluru", "btm", "koramangala"]):
            return Region.BANGALORE

        # Tier 2/3 indicators (more formal Hindi)
        if any(w in all_text for w in ["ji", "sahab", "aap kaise", "dhanyawad"]):
            return Region.TIER2_TIER3

        return None

    def _select_principles(
        self,
        emotion: EmotionalAnalysis,
        stage: DecisionStage,
        profile: Optional[Dict]
    ) -> Tuple[List[PsychologicalPrinciple], List[PsychologicalPrinciple]]:
        """
        Select appropriate influence principles.

        Returns:
            Tuple of (recommended principles, blocked principles)
        """
        recommended = []
        blocked = []

        # Check each principle
        for principle, config in self.PRINCIPLES.items():
            # Check if blocked by situation
            is_blocked = False

            if "financial_distress" in config.blocked_situations:
                if profile and profile.get("budget_constrained"):
                    is_blocked = True

            if "first_time_buyer" in config.blocked_situations:
                if profile and profile.get("order_count", 0) == 0:
                    is_blocked = True

            if is_blocked:
                blocked.append(principle)
                continue

            # Check trigger conditions
            should_recommend = False

            if "early_stage" in config.trigger_conditions:
                if stage in (DecisionStage.AWARENESS, DecisionStage.INTEREST):
                    should_recommend = True

            if "hesitation_detected" in config.trigger_conditions:
                if emotion.primary_state == EmotionalState.HESITANT:
                    should_recommend = True

            if "trust_building" in config.trigger_conditions:
                if emotion.primary_state == EmotionalState.SKEPTICAL:
                    should_recommend = True

            if "closing_phase" in config.trigger_conditions:
                if stage in (DecisionStage.INTENT, DecisionStage.PURCHASE):
                    should_recommend = True

            if "always_applicable" in config.trigger_conditions:
                should_recommend = True

            if should_recommend:
                recommended.append(principle)

        # Sort by ethical weight (prefer more ethical principles)
        recommended.sort(
            key=lambda p: self.PRINCIPLES[p].ethical_weight,
            reverse=True
        )

        return recommended[:4], blocked

    def _recommend_approach(
        self,
        emotion: EmotionalAnalysis,
        stage: DecisionStage,
        region: Optional[Region]
    ) -> str:
        """Recommend communication approach."""
        approaches = {
            EmotionalState.EXCITED: "Match their enthusiasm, guide to purchase",
            EmotionalState.HESITANT: "Don't push, address underlying concerns gently",
            EmotionalState.SKEPTICAL: "Provide verifiable proof, be transparent",
            EmotionalState.FRUSTRATED: "Acknowledge, apologize if needed, be direct",
            EmotionalState.READY_TO_BUY: "Don't over-explain, just facilitate purchase",
            EmotionalState.INTERESTED: "Provide information, ask qualifying questions",
            EmotionalState.CURIOUS: "Answer directly, then qualify further",
            EmotionalState.NEUTRAL: "Engage with value proposition"
        }

        base = approaches.get(emotion.primary_state, "Be helpful and natural")

        # Add regional adaptation
        if region and region in self.REGIONAL_PROFILES:
            profile = self.REGIONAL_PROFILES[region]
            base += f". Tone: {profile.preferred_tone}"

        return base

    def _recommend_tone(
        self,
        emotion: EmotionalAnalysis,
        region: Optional[Region]
    ) -> str:
        """Recommend communication tone."""
        # Base tone on emotion
        tone_map = {
            EmotionalState.EXCITED: "enthusiastic",
            EmotionalState.HESITANT: "reassuring",
            EmotionalState.SKEPTICAL: "factual",
            EmotionalState.FRUSTRATED: "calm, empathetic",
            EmotionalState.READY_TO_BUY: "efficient",
            EmotionalState.INTERESTED: "informative",
            EmotionalState.CURIOUS: "friendly",
            EmotionalState.NEUTRAL: "warm, professional"
        }

        tone = tone_map.get(emotion.primary_state, "professional")

        # Adapt for region
        if region and region in self.REGIONAL_PROFILES:
            regional_tone = self.REGIONAL_PROFILES[region].preferred_tone
            tone = f"{tone}, {regional_tone}"

        return tone

    def get_principle_phrases(
        self,
        principle: PsychologicalPrinciple
    ) -> List[str]:
        """Get example phrases for a principle."""
        config = self.PRINCIPLES.get(principle)
        return config.example_phrases if config else []

    def get_regional_profile(self, region: Region) -> RegionalProfile:
        """Get profile for a region."""
        return self.REGIONAL_PROFILES.get(region, self.REGIONAL_PROFILES[Region.OTHER])


# Singleton instance
_engine: Optional[PsychologyEngine] = None


def get_psychology_engine() -> PsychologyEngine:
    """Get or create the global psychology engine."""
    global _engine
    if _engine is None:
        _engine = PsychologyEngine()
    return _engine
