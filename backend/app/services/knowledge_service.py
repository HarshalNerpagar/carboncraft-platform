"""
CarbonCraft AI System - Knowledge Service

Manages the knowledge base for AI responses.
Loads FAQ, products, objection handlers, and provides context-aware retrieval.
"""

import json
from pathlib import Path
from typing import Dict, List, Optional, Any

import structlog

logger = structlog.get_logger(__name__)

# Path to knowledge base
KNOWLEDGE_BASE_PATH = Path(__file__).parent.parent / "knowledge" / "carboncraft_knowledge_base.json"


class KnowledgeService:
    """
    Service for managing and querying the CarbonCraft knowledge base.

    Provides:
    - FAQ retrieval based on triggers
    - Product information lookup
    - Objection handling templates
    - Intent-based context retrieval
    """

    def __init__(self):
        """Initialize knowledge service and load knowledge base."""
        self.knowledge_base: Dict[str, Any] = {}
        self._load_knowledge_base()

    def _load_knowledge_base(self) -> None:
        """Load knowledge base from JSON file."""
        try:
            if KNOWLEDGE_BASE_PATH.exists():
                with open(KNOWLEDGE_BASE_PATH, "r", encoding="utf-8") as f:
                    self.knowledge_base = json.load(f)
                logger.info(
                    "Knowledge base loaded",
                    version=self.knowledge_base.get("version"),
                    faq_count=len(self.knowledge_base.get("faq", [])),
                    products_count=len(self.knowledge_base.get("products", [])),
                )
            else:
                logger.warning("Knowledge base file not found", path=str(KNOWLEDGE_BASE_PATH))
        except Exception as e:
            logger.error("Failed to load knowledge base", error=str(e))

    def reload_knowledge_base(self) -> None:
        """Reload knowledge base from file (useful for updates)."""
        self._load_knowledge_base()

    def get_products(self) -> List[Dict]:
        """Get all products from knowledge base."""
        return self.knowledge_base.get("products", [])

    def get_product_by_id(self, product_id: str) -> Optional[Dict]:
        """Get a specific product by ID."""
        products = self.get_products()
        for product in products:
            if product.get("id") == product_id:
                return product
        return None

    def get_pricing_info(self) -> str:
        """Get formatted pricing information for AI context."""
        products = self.get_products()
        if not products:
            return ""

        lines = ["## Product Pricing"]
        for p in products:
            price_display = p.get("price_display", f"₹{p.get('price', 'N/A')}")
            nfc = "✅ NFC" if p.get("nfc") else "❌ No NFC"
            lines.append(f"- {p['name']}: {price_display} ({nfc})")

        return "\n".join(lines)

    def get_faq_by_triggers(self, message: str) -> List[Dict]:
        """
        Find relevant FAQs based on trigger words in the message.

        Args:
            message: User message to match against triggers

        Returns:
            List of matching FAQ entries
        """
        message_lower = message.lower()
        matching_faqs = []

        for faq in self.knowledge_base.get("faq", []):
            triggers = faq.get("triggers", [])
            for trigger in triggers:
                if trigger.lower() in message_lower:
                    matching_faqs.append(faq)
                    break  # Don't add same FAQ multiple times

        return matching_faqs

    def get_objection_handler(self, message: str) -> Optional[Dict]:
        """
        Find relevant objection handler based on trigger phrases.

        Args:
            message: User message to check for objections

        Returns:
            Matching objection handler or None
        """
        message_lower = message.lower()

        for handler in self.knowledge_base.get("objection_handlers", []):
            trigger_phrases = handler.get("trigger_phrases", [])
            for phrase in trigger_phrases:
                if phrase.lower() in message_lower:
                    return handler

        return None

    def detect_intent(self, message: str) -> Dict[str, Any]:
        """
        Enhanced intent detection using knowledge base triggers.

        Args:
            message: User message to analyze

        Returns:
            Dict with detected intents and relevant context
        """
        message_lower = message.lower()

        intent = {
            "primary_intent": "general",
            "is_greeting": False,
            "is_pricing_query": False,
            "is_order_intent": False,
            "is_safety_concern": False,
            "is_nfc_question": False,
            "is_process_question": False,
            "is_objection": False,
            "objection_type": None,
            "mentioned_product": None,
            "relevant_faqs": [],
            "objection_handler": None,
        }

        # Greeting detection
        greetings = ["hi", "hello", "hey", "namaste", "namaskar", "good morning", "good evening", "hii", "hiii"]
        if any(g in message_lower for g in greetings):
            intent["is_greeting"] = True
            intent["primary_intent"] = "greeting"

        # Pricing query detection
        pricing_words = ["price", "cost", "kitna", "rate", "paisa", "rupee", "₹", "rs", "amount", "kitne"]
        if any(w in message_lower for w in pricing_words):
            intent["is_pricing_query"] = True
            intent["primary_intent"] = "pricing"

        # Order intent detection
        order_words = ["order", "buy", "khareedna", "lena", "chahiye", "want", "book", "kaise karu", "how to"]
        if any(w in message_lower for w in order_words):
            intent["is_order_intent"] = True
            intent["primary_intent"] = "order"

        # Safety concern detection
        safety_words = ["safe", "fraud", "trust", "bharosa", "dhoka", "scam", "security", "secure", "cvv", "pin", "otp"]
        if any(w in message_lower for w in safety_words):
            intent["is_safety_concern"] = True
            intent["primary_intent"] = "safety"

        # NFC question detection
        nfc_words = ["nfc", "tap", "contactless", "touch", "tap and pay", "टैप"]
        if any(w in message_lower for w in nfc_words):
            intent["is_nfc_question"] = True
            intent["primary_intent"] = "nfc"

        # Process question detection
        process_words = ["process", "delivery", "days", "kitne din", "kab", "send", "bhejana", "courier"]
        if any(w in message_lower for w in process_words):
            intent["is_process_question"] = True
            intent["primary_intent"] = "process"

        # Product mention detection
        if "matte" in message_lower or "black" in message_lower:
            intent["mentioned_product"] = "matte_black"
        elif "gold" in message_lower and "rose" not in message_lower:
            intent["mentioned_product"] = "gold"
        elif "rose" in message_lower:
            intent["mentioned_product"] = "rose_gold"
        elif "glossy" in message_lower:
            intent["mentioned_product"] = "glossy"
        elif "nfc" in message_lower:
            intent["mentioned_product"] = "nfc_card"

        # Get relevant FAQs
        intent["relevant_faqs"] = self.get_faq_by_triggers(message)

        # Check for objections
        objection_handler = self.get_objection_handler(message)
        if objection_handler:
            intent["is_objection"] = True
            intent["objection_type"] = objection_handler.get("objection_type")
            intent["objection_handler"] = objection_handler

        return intent

    def get_context_for_intent(self, intent: Dict[str, Any]) -> str:
        """
        Build context string for AI based on detected intent.

        Args:
            intent: Dict from detect_intent()

        Returns:
            Formatted context string to inject into AI prompt
        """
        context_parts = []

        # Add pricing info for pricing queries
        if intent.get("is_pricing_query"):
            context_parts.append(self.get_pricing_info())

        # Add product info if specific product mentioned
        if intent.get("mentioned_product"):
            product = self.get_product_by_id(intent["mentioned_product"])
            if product:
                context_parts.append(f"\n## Mentioned Product\n{json.dumps(product, ensure_ascii=False, indent=2)}")

        # Add relevant FAQs
        relevant_faqs = intent.get("relevant_faqs", [])
        if relevant_faqs:
            context_parts.append("\n## Relevant FAQ")
            for faq in relevant_faqs[:3]:  # Limit to 3 most relevant
                context_parts.append(f"\nQ: {faq.get('question_hi', faq.get('question_en'))}")
                context_parts.append(f"A: {faq.get('answer_hi', faq.get('answer_en'))}")

        # Add objection handler if detected
        if intent.get("is_objection") and intent.get("objection_handler"):
            handler = intent["objection_handler"]
            context_parts.append(f"\n## Objection Detected: {handler.get('objection_type')}")
            context_parts.append(f"Strategy: {', '.join(handler.get('response_strategy', []))}")
            context_parts.append(f"Template: {handler.get('template_hi', '')}")

        # Add safety rules for safety concerns
        if intent.get("is_safety_concern"):
            safety = self.knowledge_base.get("safety_rules", {})
            context_parts.append("\n## Safety Rules (CRITICAL)")
            context_parts.append(f"NEVER ask for: {', '.join(safety.get('never_ask', []))}")
            context_parts.append(f"Always do: {', '.join(safety.get('always_do', []))}")

        # Add order process for order/process questions
        if intent.get("is_order_intent") or intent.get("is_process_question"):
            order_process = self.knowledge_base.get("order_process", {})
            if order_process:
                context_parts.append("\n## Order Process")
                for step in order_process.get("steps", []):
                    context_parts.append(f"{step['step']}. {step.get('action_hi', step.get('action_en'))}")
                context_parts.append(f"Advance: ₹{order_process.get('advance_amount', 1000)}")
                context_parts.append(f"Delivery: {order_process.get('delivery_days', '5-7 working days')}")

        return "\n".join(context_parts) if context_parts else ""

    def get_greeting(self, is_returning: bool = False) -> str:
        """Get a random greeting message."""
        greetings = self.knowledge_base.get("greetings", {})
        greeting_list = greetings.get("returning_customer" if is_returning else "initial", [])

        if greeting_list:
            import random
            return random.choice(greeting_list)

        return "Hello! CarbonCraft mein aapka swagat hai!"

    def get_company_info(self) -> Dict:
        """Get company information."""
        return self.knowledge_base.get("company", {})

    def get_service_options(self) -> List[Dict]:
        """Get service options (Full Service vs DIY)."""
        return self.knowledge_base.get("service_options", [])

    def get_payment_info(self) -> Dict:
        """Get payment information."""
        return self.knowledge_base.get("payment_options", {})

    def get_warranty_info(self) -> Dict:
        """Get warranty information."""
        return self.knowledge_base.get("warranty", {})

    def is_buying_signal(self, message: str) -> bool:
        """
        Check if message contains buying signals.

        Args:
            message: User message to check

        Returns:
            True if buying signals detected
        """
        buying_signals = self.knowledge_base.get("conversion_triggers", {}).get("buying_signals", [])
        message_lower = message.lower()

        # Additional buying signal keywords
        buying_keywords = [
            "okay", "theek hai", "thik hai", "ok", "done", "kar do",
            "payment", "pay", "advance", "book", "order", "lena hai"
        ]

        # Check predefined signals
        for signal in buying_signals:
            if signal.lower() in message_lower:
                return True

        # Check additional keywords
        for keyword in buying_keywords:
            if keyword in message_lower:
                return True

        return False

    def should_escalate(self, message: str, negative_count: int = 0) -> bool:
        """
        Check if conversation should be escalated to human agent.

        Args:
            message: User message to check
            negative_count: Number of negative messages in conversation

        Returns:
            True if should escalate to human
        """
        message_lower = message.lower()

        # Direct human request
        human_keywords = ["human", "agent", "real person", "actual person", "manager", "supervisor"]
        if any(k in message_lower for k in human_keywords):
            return True

        # Anger indicators
        anger_keywords = ["angry", "frustrated", "useless", "worst", "complaint", "refund", "cheat"]
        if any(k in message_lower for k in anger_keywords):
            return True

        # Multiple negative messages
        if negative_count >= 3:
            return True

        return False

    # ===== SMART CONTEXT MANAGEMENT - INTENT-BASED KNOWLEDGE RETRIEVAL =====

    def get_knowledge_for_intent(self, intent: str) -> str:
        """
        Get focused knowledge context based on detected intent.

        This is optimized for the Smart Context Management System.
        Returns only relevant knowledge (~150-200 tokens) instead of
        full knowledge base context.

        Args:
            intent: Detected intent string (pricing, process, safety, features, etc.)

        Returns:
            Focused knowledge string for AI prompt (~150-200 tokens)
        """
        intent_lower = intent.lower()

        # Pricing intent
        if intent_lower in ["pricing", "price", "pricing_question"]:
            return self._get_pricing_knowledge()

        # Process/order intent
        if intent_lower in ["process", "order", "process_question", "purchase_inquiry"]:
            return self._get_process_knowledge()

        # Safety/trust intent
        if intent_lower in ["safety", "trust", "safe", "safety_concern"]:
            return self._get_safety_knowledge()

        # NFC/features intent
        if intent_lower in ["features", "nfc", "nfc_question"]:
            return self._get_features_knowledge()

        # Objection handling
        if intent_lower in ["objection_handling", "objection"]:
            return self._get_objection_knowledge()

        # General/default - return minimal context
        return self._get_general_knowledge()

    def _get_pricing_knowledge(self) -> str:
        """Get focused pricing knowledge (~100 tokens)."""
        products = self.get_products()
        if not products:
            return "Matte Black: ₹2,999 | Glossy: ₹3,499 | Gold: ₹4,999 | Rose Gold: ₹5,999 | NFC: ₹5,999-7,999"

        lines = ["PRICING:"]
        for p in products[:5]:  # Limit to 5 products
            price = p.get("price_display", f"₹{p.get('price', 'N/A')}")
            nfc = "✅NFC" if p.get("nfc") else ""
            lines.append(f"• {p['name']}: {price} {nfc}".strip())

        lines.append("Custom designs: +₹200-500")
        lines.append("Value: ₹2,999 ÷ 3 years = ₹83/month")
        return "\n".join(lines)

    def _get_process_knowledge(self) -> str:
        """Get focused process knowledge (~100 tokens)."""
        return """ORDER PROCESS:
1. Choose design → 2. Pay ₹1,000 advance → 3. Send card
4. We create metal card → 5. Show via photos/video
6. Pay balance → 7. Delivery in 5-7 days

SERVICE OPTIONS:
• Full Service (recommended): Send card, we do everything
• DIY Kit: We send kit, customer transfers chip (only insert works)

Payment: UPI, Paytm, PhonePe, Bank Transfer
Delivery: Free PAN India via Delhivery"""

    def _get_safety_knowledge(self) -> str:
        """Get focused safety knowledge (~80 tokens)."""
        return """SAFETY (CRITICAL):
❌ We NEVER ask for: CVV, PIN, OTP, full card number
✅ Only need: Front photo of card (hide CVV)
✅ Customer can: Lock/freeze card while sending

TRUST:
• 500+ happy customers
• Video verification before shipping
• 30-day functionality guarantee
• Founder: Harshal (verifiable)"""

    def _get_features_knowledge(self) -> str:
        """Get focused NFC/features knowledge (~80 tokens)."""
        return """NFC/TAP-TO-PAY:
• Regular metal cards: NO NFC (metal blocks signal - physics)
• NFC option: Front metal + Back PVC (₹5,999-7,999)
• Reality: 99% transactions are insert/swipe anyway

CARD SPECS:
• Weight: 28-30 grams
• Material: Pure stainless steel
• Lifespan: 3-5 years
• Works in: All POS, most ATMs"""

    def _get_objection_knowledge(self) -> str:
        """Get objection handling knowledge (~100 tokens)."""
        return """OBJECTION HANDLING:

"Too expensive":
→ ₹2,999 ÷ 3 years = ₹83/month
→ Premium status, reactions worth it
→ Ask about budget to suggest options

"Is it safe?":
→ We never ask CVV/PIN/OTP
→ 500+ customers trust us
→ Video verification before shipping

"No NFC":
→ Physics: metal blocks signal
→ 99% transactions are insert
→ NFC option available at ₹5,999+"""

    def _get_general_knowledge(self) -> str:
        """Get minimal general knowledge (~50 tokens)."""
        return """CARBONCRAFT:
Premium metal card conversion service
Products: ₹2,999-7,999 range
Process: Advance → Send card → 5-7 days delivery
Safety: Never ask CVV/PIN/OTP"""


# Singleton instance
knowledge_service = KnowledgeService()
