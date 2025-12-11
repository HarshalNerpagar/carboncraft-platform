"""
CarbonCraft AI System - Claude Intent Router

Routes customer messages to appropriate Claude model based on intent:
- SIMPLE intents → Claude Haiku 4.5 (cheaper, faster)
- SALES intents → Claude Sonnet 4.5 (better reasoning, persuasion)
- ESCALATE intents → Human agent

Cost Optimization:
- ~60-70% of queries go to Haiku ($1/$5 per M tokens)
- ~30-40% of queries go to Sonnet ($3/$15 per M tokens)
- Saves ~50% vs using Sonnet for everything
"""

import re
import structlog
from enum import Enum
from typing import Dict, List, Optional, Tuple, Any

logger = structlog.get_logger(__name__)


class ModelRoute(str, Enum):
    """Target model/action for routing."""
    HAIKU = "haiku"      # Simple queries - Claude Haiku 4.5
    SONNET = "sonnet"    # Sales queries - Claude Sonnet 4.5
    ESCALATE = "escalate"  # Human agent


class IntentCategory(str, Enum):
    """Intent categories for classification."""
    # Simple intents → Haiku (target: 75-80% of traffic)
    GREETING = "greeting"
    FAQ = "faq"
    ORDER_STATUS = "order_status"
    BASIC_PRICING = "basic_pricing"
    THANK_YOU = "thank_you"
    CONFIRMATION = "confirmation"
    PROCESS_QUERY = "process_query"
    DELIVERY_QUERY = "delivery_query"          # NEW: Simple delivery questions
    DESIGN_QUERY = "design_query"              # NEW: Simple design questions
    PAYMENT_INFO = "payment_info"              # NEW: Payment method questions (not buying signal)
    TECHNICAL_SIMPLE = "technical_simple"      # NEW: Simple tech questions (NFC, material)

    # Sales intents → Sonnet (target: 20-25% of traffic)
    OBJECTION_PRICE = "objection_price"
    OBJECTION_TRUST = "objection_trust"
    NEGOTIATION = "negotiation"
    BUYING_SIGNAL = "buying_signal"
    COMPARISON = "comparison"
    CLOSING = "closing"
    OBJECTION_DELAY = "objection_delay"

    # Escalate intents → Human (target: <5% of traffic)
    EXPLICIT_HUMAN_REQUEST = "explicit_human_request"
    COMPLAINT = "complaint"
    REFUND = "refund"
    ANGRY_CUSTOMER = "angry_customer"
    MEDIA_ONLY = "media_only"

    # Default
    GENERAL = "general"


# Intent patterns with trigger phrases - Trained from 60 successful sales conversations
# Enhanced patterns from Claude Max Teacher AI training session
# Format: {intent: [list of trigger phrases/patterns]}
INTENT_PATTERNS: Dict[IntentCategory, List[str]] = {
    # ==================== SIMPLE INTENTS (→ Haiku) ====================
    # Expected: 45-50% of traffic

    IntentCategory.GREETING: [
        r"\b(hi|hello|hey|namaste|namaskar|hii+|hllo|hlw)\b",
        r"^(hi|hello|hey|namaste)[\s!.,]*$",
        r"\b(good\s*(morning|afternoon|evening|night))\b",
        r"\b(kaise\s*ho|kya\s*hal|kaisa\s*hai)\b",
        r"\b(hlo|pranam)\b",
    ],

    IntentCategory.FAQ: [
        # Process queries - be specific, avoid catching buying signals
        r"\b(kaise|how)\s*(order|milega)\b",  # "how to order" not "payment kaise karu"
        r"\b(delivery\s*(time|kitna|kab))\b",
        r"\b(process\s*(kya|bata|samjha))\b",
        r"\b(kitne\s*din|kab\s*tak|time\s*lagega)\b",
        r"\b(shipping|dispatch)\b",
        r"\b(tarika|procedure|steps)\b",
        # Payment methods (not buying signals)
        r"\b(payment\s*method|payment\s*option)\b",
        r"\b(cod|cash\s*on\s*delivery)\b",
        # Product specs
        r"\b(warranty|guarantee)\b",
        r"\b(material|steel|metal\s*type)\b",
        r"\b(free\s*delivery|pickup)\b",
        r"\b(address\s*kya\s*hai|location)\b",
    ],

    IntentCategory.ORDER_STATUS: [
        r"\b(order|mera|meri)\s*(status|kahan|kab)\b",
        r"\b(tracking|track\s*kar)\b",
        r"\b(dispatch\s*(hua|ho\s*gaya))\b",
        r"\b(delivery\s*kab)\b",
        r"\b(kahan\s*pahuncha|kahan\s*tak)\b",
        r"\b(shipped|delivered)\b",
    ],

    IntentCategory.BASIC_PRICING: [
        # Simple price inquiry (NOT objection)
        r"^(price|rate|cost|kitna)\s*[\?]*$",
        r"^(kitna|kitne)\s*(hai|hoga|lagega)[\?]*$",
        r"\b(price\s*(list|bata|kya|kitna))\b",
        r"\b(kitna\s*(hai|price|rate|cost))\b",  # "kitna hai", "kitna price"
        r"\b(rate\s*card)\b",
        r"\b(starting\s*price)\b",
        r"\b(charges|fees|kharcha)\b",
        r"\b(kya\s*price\s*hai)\b",
        r"\b(pricing)\b",
    ],

    IntentCategory.THANK_YOU: [
        r"\b(thank|thanks|thanku|dhanyawad|shukriya)\b",
        r"\b(ok\s*thanks|okay\s*thanks)\b",
    ],

    IntentCategory.CONFIRMATION: [
        r"^(ok|okay|theek|thik|achha|accha|haan|yes|ji|hmm)[\s!.,]*$",
        r"^(samajh\s*(gaya|gaye|aa\s*gaya))[\s!.,]*$",
        r"^(got\s*it|understood)[\s!.,]*$",
        r"^(done|chalega|sahi\s*hai)[\s!.,]*$",
        r"^(alright|fine|good)[\s!.,]*$",
    ],

    IntentCategory.PROCESS_QUERY: [
        r"\b(process|procedure|steps)\b.*\b(kya|what|bata)\b",
        r"\b(kaise\s*(hota|hoga|karte))\b",
        r"\b(card\s*(bhejn|send))\b.*\b(kaise|how)\b",
    ],

    # NEW: Delivery questions (simple, no persuasion needed)
    IntentCategory.DELIVERY_QUERY: [
        r"\b(delivery|shipping)\s*(time|kitna|kab|charge)\b",
        r"\b(kab\s*tak\s*(milega|aayega|pahunchega))\b",
        r"\b(kitne\s*din\s*(mein|lagega|lagenge))\b",
        r"\b(delhivery|dtdc|speed\s*post|courier)\b",
        r"\b(free\s*delivery|delivery\s*free)\b",
        r"\b(track|tracking)\s*(number|id)\b",
        r"\b(shipped|dispatch)\b",
    ],

    # NEW: Design questions (simple info, no persuasion)
    IntentCategory.DESIGN_QUERY: [
        r"\b(design|pattern|color)\s*(kya|kaun|which|available)\b",
        r"\b(custom|customiz)\s*(design|kar)\b",
        r"\b(matte|glossy|gold|rose\s*gold|black)\b.*\b(hai|available)\b",
        r"\b(catalogue|catalog|options)\b",
        r"\b(photo|image)\s*(bhej|send|dikha)\b",
        r"\b(sample|example)\b",
    ],

    # NEW: Payment info questions (not buying signals - just asking about methods)
    IntentCategory.PAYMENT_INFO: [
        r"\b(payment\s*(method|option|tarika))\b",
        r"\b(upi|paytm|phonepe|gpay)\s*(accept|chalta|chalega)\b",
        r"\b(card\s*(payment|se\s*payment))\b",
        r"\b(bank\s*transfer|neft|imps)\b",
        r"\b(cod|cash\s*on\s*delivery)\s*(hai|available|milega)\b",
        r"\b(emi\s*available)\b",
    ],

    # NEW: Simple technical questions (NFC, material - factual answers, no persuasion)
    IntentCategory.TECHNICAL_SIMPLE: [
        r"\b(nfc|tap|contactless)\b.*\b(kya|hai|work)\b",
        r"\b(tap\s*(and|to)\s*pay)\b.*\b(chalega|work)\b",
        r"\b(material|steel|metal\s*type)\b",
        r"\b(weight|kitna\s*bhari|heavy)\b",
        r"\b(warranty|guarantee)\s*(kitna|kab\s*tak)\b",
        r"\b(chip\s*(transfer|nikalna|process))\b",
        r"\b(diy|khud\s*kaise|self\s*transfer)\b",
        r"\b(insert|swipe)\s*(chalega|work)\b",
    ],

    # ==================== SALES INTENTS (→ Sonnet) ====================
    # Expected: 20-25% of traffic - Requires persuasion skills

    IntentCategory.OBJECTION_PRICE: [
        # Price objections require negotiation
        r"\b(mehenga|mehnga|expensive|costly)\b",
        r"\b(bahut\s*(zyada|jyada))\b.*\b(price|rate|cost)\b",
        r"\b(itna\s*(kyun|kyu|why))\b",
        r"\b(budget\s*(nahi|kam|low))\b",
        r"\b(afford\s*nahi)\b",
        r"\b(price\s*kam|kam\s*kar)\b",
        r"\b(sasta|cheaper)\b",
        # Specific objections from training data
        r"\b(website\s*pe\s*kam\s*hai)\b",
        r"\b(2999\s*dikhta\s*hai)\b",
        r"\b(last\s*price|final\s*price)\b",
        r"\b(best\s*price)\b",
    ],

    IntentCategory.OBJECTION_TRUST: [
        # Trust concerns require reassurance
        r"\b(safe|secure|trust)\b",
        r"\b(fraud|scam|fake|dhoka)\b",
        r"\b(vishwas|bharosa)\b",
        r"\b(genuine|real|original)\b",
        r"\b(proof|guarantee|pakka)\b",
        r"\b(paisa\s*(doob|waste))\b",
        r"\b(card\s*(safe|secure))\b",
        # Specific from training data
        r"\b(clone|duplicate|copy)\b",
        r"\b(how\s*do\s*i\s*know|kaise\s*pata)\b",
        r"\b(real\s*hai)\b",
    ],

    IntentCategory.NEGOTIATION: [
        # Discount requests
        r"\b(discount|offer)\b",
        r"\b(kam\s*(ho|kar|hoga)\s*(sakta)?)\b",
        r"\b(kuch\s*kam)\b",
        r"\b(special\s*price)\b",
        r"\b(student\s*discount)\b",
        # Multi-card discounts
        r"\b(2\s*cards?|3\s*cards?|multiple)\b",
        r"\b(bulk\s*order|ek\s*se\s*zyada)\b",
        r"\b(friend\s*bhi|group\s*order)\b",
    ],

    IntentCategory.BUYING_SIGNAL: [
        # CRITICAL: These must close immediately
        r"\b(payment\s*(kaise|karu|karna))\b",
        r"\b(pay\s*(kaise|karu))\b",
        r"\b(advance\s*(kitna|de\s*du))\b",
        r"\b(order\s*(karna|kar\s*du|place))\b",
        r"\b(ready\s*(hu|hoon|hai))\b",
        r"\b(le\s*(lu|leta|leti|lenge))\b",
        r"\b(book\s*kar|confirm\s*kar)\b",
        r"\b(upi\s*(id|number|bhej))\b",
        r"\b(qr|qr\s*code|scanner)\b",
        r"\b(account\s*(number|details))\b",
        r"\b(kab\s*bhej\s*sakta)\b",
        r"\b(shipping\s*address)\b",
        r"\b(address\s*de\s*do|bhejo)\b",
        r"\b(kab\s*milega|delivery\s*date)\b",
        r"\b(proceed|ready)\b",
    ],

    IntentCategory.COMPARISON: [
        r"\b(xyz|competitor|dusra|aur\s*koi)\b",
        r"\b(better|best|comparison)\b",
        r"\b(kya\s*farak|difference)\b",
        r"\b(vs|versus)\b",
        r"\b(amazon|flipkart)\b.*\b(card|metal)\b",
        r"\b(dusri\s*company)\b",
    ],

    IntentCategory.CLOSING: [
        r"\b(final|pakka|confirm)\b.*\b(kar|do|de)\b",
        r"\b(done|deal|theek\s*hai)\b.*\b(order|le)\b",
        r"\b(abhi\s*(order|book|payment))\b",
    ],

    IntentCategory.OBJECTION_DELAY: [
        # Delay objections need soft urgency
        r"\b(baad\s*mein|later|abhi\s*nahi)\b",
        r"\b(soch|sochta|sochu|sochna\s*padega)\b",
        r"\b(time\s*(chahiye|do|dena))\b",
        r"\b(family|ghar).*\b(puch|ask|puchna)\b",
        r"\b(decide\s*nahi)\b",
        r"\b(next\s*month)\b",
    ],

    # NOTE: OBJECTION_NFC removed - simple NFC questions handled by TECHNICAL_SIMPLE (Haiku)
    # Only objections with pushback need Sonnet (handled by pattern matches above)

    # ==================== ESCALATE INTENTS (→ Human) ====================
    # Expected: 5-10% of traffic - Human attention required

    IntentCategory.EXPLICIT_HUMAN_REQUEST: [
        # Any language
        r"\b(human|agent|person|real)\b.*\b(baat|talk|connect|speak)\b",
        r"\b(insan\s*se|agent\s*se)\b",
        r"\b(real\s*person)\b",
        r"\b(ai\s*nahi|bot\s*nahi)\b",
        r"\b(manager|owner|boss|supervisor)\b",
        r"\b(call\s*karo|baat\s*karao)\b",
        r"\b(kisi\s*aur\s*se\s*baat)\b",
    ],

    IntentCategory.COMPLAINT: [
        r"\b(complaint|shikayat)\b",
        r"\b(problem|issue|dikkat)\b.*\b(hai|ho\s*gaya)\b",
        r"\b(kharab|broken|damage)\b",
        r"\b(galat|wrong)\b.*\b(bhej|send|aaya)\b",
        # Post-delivery issues
        r"\b(not\s*working|kaam\s*nahi\s*kar\s*raha)\b",
        r"\b(toot\s*gaya|chip\s*nikli)\b",
        r"\b(damaged|galat\s*card|wrong\s*card)\b",
    ],

    IntentCategory.REFUND: [
        r"\b(refund|paisa\s*wapas|money\s*back)\b",
        r"\b(cancel|return)\b.*\b(order|card)\b",
    ],

    IntentCategory.ANGRY_CUSTOMER: [
        # Explicit anger words
        r"\b(bakwas|bekar|wahiyat|ghatiya)\b",
        r"\b(cheat|chor|loot)\b",
        r"\b(never|kabhi\s*nahi)\b.*\b(again|recommend)\b",
        r"\b(worst|terrible|pathetic)\b",
        # Threats
        r"\b(police|consumer\s*court|legal\s*action)\b",
        r"\b(case\s*karunga)\b",
        # Anger signals (pattern-based)
        r"!{2,}",  # Multiple exclamation marks
        r"\?{3,}",  # Multiple question marks
    ],
}

# Route mapping - Optimized for cost (75-80% Haiku target)
INTENT_TO_ROUTE: Dict[IntentCategory, ModelRoute] = {
    # Simple → Haiku (11 intents - majority of traffic)
    IntentCategory.GREETING: ModelRoute.HAIKU,
    IntentCategory.FAQ: ModelRoute.HAIKU,
    IntentCategory.ORDER_STATUS: ModelRoute.HAIKU,
    IntentCategory.BASIC_PRICING: ModelRoute.HAIKU,
    IntentCategory.THANK_YOU: ModelRoute.HAIKU,
    IntentCategory.CONFIRMATION: ModelRoute.HAIKU,
    IntentCategory.PROCESS_QUERY: ModelRoute.HAIKU,
    IntentCategory.DELIVERY_QUERY: ModelRoute.HAIKU,      # NEW
    IntentCategory.DESIGN_QUERY: ModelRoute.HAIKU,        # NEW
    IntentCategory.PAYMENT_INFO: ModelRoute.HAIKU,        # NEW
    IntentCategory.TECHNICAL_SIMPLE: ModelRoute.HAIKU,    # NEW (includes NFC questions)

    # Sales → Sonnet (7 intents - only persuasion-heavy cases)
    IntentCategory.OBJECTION_PRICE: ModelRoute.SONNET,
    IntentCategory.OBJECTION_TRUST: ModelRoute.SONNET,
    IntentCategory.NEGOTIATION: ModelRoute.SONNET,
    IntentCategory.BUYING_SIGNAL: ModelRoute.SONNET,
    IntentCategory.COMPARISON: ModelRoute.SONNET,
    IntentCategory.CLOSING: ModelRoute.SONNET,
    IntentCategory.OBJECTION_DELAY: ModelRoute.SONNET,

    # Escalate → Human
    IntentCategory.EXPLICIT_HUMAN_REQUEST: ModelRoute.ESCALATE,
    IntentCategory.COMPLAINT: ModelRoute.ESCALATE,
    IntentCategory.REFUND: ModelRoute.ESCALATE,
    IntentCategory.ANGRY_CUSTOMER: ModelRoute.ESCALATE,
    IntentCategory.MEDIA_ONLY: ModelRoute.ESCALATE,

    # Default → Haiku (cost-effective for unknown)
    IntentCategory.GENERAL: ModelRoute.HAIKU,
}


class ClaudeRouter:
    """
    Routes messages to appropriate Claude model based on intent.

    Uses pattern matching to classify intents and route to:
    - Haiku: Simple, high-volume queries (cheaper)
    - Sonnet: Complex sales conversations (better quality)
    - Escalate: Human agent required
    """

    def __init__(self):
        """Initialize the router with compiled patterns."""
        self._compiled_patterns: Dict[IntentCategory, List[re.Pattern]] = {}
        self._compile_patterns()

        # Stats tracking
        self.route_counts = {route: 0 for route in ModelRoute}
        self.intent_counts: Dict[IntentCategory, int] = {}

    def _compile_patterns(self):
        """Pre-compile regex patterns for performance."""
        for intent, patterns in INTENT_PATTERNS.items():
            self._compiled_patterns[intent] = [
                re.compile(pattern, re.IGNORECASE | re.UNICODE)
                for pattern in patterns
            ]

    def classify_intent(self, message: str) -> Tuple[IntentCategory, float]:
        """
        Classify the intent of a message.

        Args:
            message: Customer message

        Returns:
            Tuple of (IntentCategory, confidence score 0-1)
        """
        message = message.strip().lower()

        # Track matches with scores
        matches: Dict[IntentCategory, int] = {}

        for intent, patterns in self._compiled_patterns.items():
            for pattern in patterns:
                if pattern.search(message):
                    matches[intent] = matches.get(intent, 0) + 1

        if not matches:
            return IntentCategory.GENERAL, 0.3

        # Get intent with most matches
        best_intent = max(matches.keys(), key=lambda k: matches[k])
        confidence = min(1.0, matches[best_intent] * 0.4)  # Max 1.0

        return best_intent, confidence

    def route(self, message: str, message_type: str = "text") -> Dict[str, Any]:
        """
        Route a message to the appropriate model.

        Args:
            message: Customer message
            message_type: Type of message (text, image, audio, etc.)

        Returns:
            Dict with route, intent, confidence, and reasoning
        """
        # Handle non-text messages
        if message_type != "text":
            if message_type in ("image", "audio", "video", "document"):
                # Media without text context should escalate
                if not message or len(message.strip()) < 5:
                    return {
                        "route": ModelRoute.ESCALATE,
                        "intent": IntentCategory.MEDIA_ONLY,
                        "confidence": 1.0,
                        "reason": f"Media message ({message_type}) without text context",
                    }

        # Classify intent
        intent, confidence = self.classify_intent(message)

        # Get route for intent
        route = INTENT_TO_ROUTE.get(intent, ModelRoute.HAIKU)

        # Update stats
        self.route_counts[route] += 1
        self.intent_counts[intent] = self.intent_counts.get(intent, 0) + 1

        # Build reasoning
        reason = self._get_routing_reason(intent, route, confidence)

        logger.info(
            "Message routed",
            route=route.value,
            intent=intent.value,
            confidence=confidence,
            message_preview=message[:50] if message else "",
        )

        return {
            "route": route,
            "intent": intent,
            "confidence": confidence,
            "reason": reason,
        }

    def _get_routing_reason(
        self, intent: IntentCategory, route: ModelRoute, confidence: float
    ) -> str:
        """Generate a human-readable routing reason."""
        reasons = {
            # Haiku routes (11 intents - cost optimized)
            IntentCategory.GREETING: "Simple greeting - Haiku handles well",
            IntentCategory.FAQ: "FAQ query - Haiku has knowledge",
            IntentCategory.ORDER_STATUS: "Order status check - straightforward query",
            IntentCategory.BASIC_PRICING: "Basic pricing question - Haiku sufficient",
            IntentCategory.THANK_YOU: "Thank you message - simple response needed",
            IntentCategory.CONFIRMATION: "Confirmation - brief acknowledgment",
            IntentCategory.PROCESS_QUERY: "Process explanation - knowledge-based",
            IntentCategory.DELIVERY_QUERY: "Delivery question - factual answer (Haiku)",
            IntentCategory.DESIGN_QUERY: "Design question - catalog info (Haiku)",
            IntentCategory.PAYMENT_INFO: "Payment method info - factual (Haiku)",
            IntentCategory.TECHNICAL_SIMPLE: "Technical question - factual answer (Haiku)",

            # Sonnet routes (7 intents - persuasion needed)
            IntentCategory.OBJECTION_PRICE: "Price objection - needs persuasion (Sonnet)",
            IntentCategory.OBJECTION_TRUST: "Trust concern - needs reassurance (Sonnet)",
            IntentCategory.NEGOTIATION: "Negotiation - needs sales skill (Sonnet)",
            IntentCategory.BUYING_SIGNAL: "Buying signal - critical to close (Sonnet)",
            IntentCategory.COMPARISON: "Competitor comparison - needs differentiation (Sonnet)",
            IntentCategory.CLOSING: "Closing attempt - high value (Sonnet)",
            IntentCategory.OBJECTION_DELAY: "Delay objection - needs urgency (Sonnet)",

            # Escalate routes
            IntentCategory.EXPLICIT_HUMAN_REQUEST: "Customer requested human agent",
            IntentCategory.COMPLAINT: "Complaint - needs human attention",
            IntentCategory.REFUND: "Refund request - human decision needed",
            IntentCategory.ANGRY_CUSTOMER: "Angry customer - human de-escalation needed",
            IntentCategory.MEDIA_ONLY: "Media without context - human review needed",

            # Default
            IntentCategory.GENERAL: "General query - routing to Haiku (cost-effective)",
        }

        base_reason = reasons.get(intent, f"Intent: {intent.value}")
        return f"{base_reason} (confidence: {confidence:.0%})"

    def get_model_for_route(self, route: ModelRoute) -> str:
        """Get the Claude model ID for a route."""
        from app.integrations.claude_sales_client import CLAUDE_HAIKU, CLAUDE_SONNET

        if route == ModelRoute.HAIKU:
            return CLAUDE_HAIKU
        elif route == ModelRoute.SONNET:
            return CLAUDE_SONNET
        else:
            return CLAUDE_HAIKU  # Default for escalate (won't be used)

    def should_escalate(self, route_result: Dict[str, Any]) -> bool:
        """Check if the route result indicates escalation."""
        return route_result.get("route") == ModelRoute.ESCALATE

    def get_stats(self) -> Dict[str, Any]:
        """Get routing statistics."""
        total = sum(self.route_counts.values())

        return {
            "total_routed": total,
            "route_distribution": {
                route.value: {
                    "count": count,
                    "percentage": round(count / max(1, total) * 100, 1),
                }
                for route, count in self.route_counts.items()
            },
            "top_intents": sorted(
                [
                    {"intent": intent.value, "count": count}
                    for intent, count in self.intent_counts.items()
                ],
                key=lambda x: x["count"],
                reverse=True,
            )[:10],
        }

    def reset_stats(self):
        """Reset routing statistics."""
        self.route_counts = {route: 0 for route in ModelRoute}
        self.intent_counts = {}


# Singleton instance
_claude_router: Optional[ClaudeRouter] = None


def get_claude_router() -> ClaudeRouter:
    """Get or create the Claude router singleton."""
    global _claude_router
    if _claude_router is None:
        _claude_router = ClaudeRouter()
    return _claude_router
