"""
CarbonCraft - Quick Reply Service

Generates contextual quick reply suggestions based on:
- Customer's last message
- Conversation context
- Detected intent
"""

import logging
from typing import Dict, List, Optional
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class QuickReply:
    """A quick reply suggestion."""
    text: str
    category: str  # pricing, safety, order, greeting, etc.
    confidence: float  # 0.0 to 1.0


class QuickReplyService:
    """
    Generates contextual quick reply suggestions.

    Supports Hindi/Hinglish responses for the CarbonCraft audience.
    """

    # Intent detection patterns
    INTENT_PATTERNS = {
        "pricing": [
            "price", "cost", "rate", "kitna", "kya rate", "how much",
            "mehenga", "expensive", "sasta", "cheap", "discount", "offer",
        ],
        "safety": [
            "safe", "trust", "legit", "real", "original", "fraud", "scam",
            "bharosa", "vishwas", "asli", "nakli", "genuine",
        ],
        "order": [
            "order", "book", "buy", "kharidna", "lena", "chahiye",
            "how to order", "kaise karu", "process", "payment",
        ],
        "delivery": [
            "delivery", "shipping", "time", "kitne din", "kab milega",
            "when", "track", "status",
        ],
        "design": [
            "design", "custom", "logo", "name", "photo", "picture",
            "colour", "color", "finish", "matte", "glossy",
        ],
        "nfc": [
            "nfc", "tap", "chip", "contactless", "upi", "gpay",
            "paytm", "phonepe", "payment chip",
        ],
        "greeting": [
            "hi", "hello", "hey", "namaste", "namaskar", "good morning",
            "good evening", "good night",
        ],
    }

    # Quick replies by intent
    QUICK_REPLIES = {
        "pricing": [
            QuickReply(
                text="Hamare metal cards ₹2,999 se start hote hain! 🎉 Matte Black hamara sabse popular card hai.",
                category="pricing",
                confidence=0.9
            ),
            QuickReply(
                text="Aapko konsa card chahiye - Matte Black (₹2,999) ya Gold finish (₹4,999)?",
                category="pricing",
                confidence=0.85
            ),
            QuickReply(
                text="Advance payment sirf ₹1,000 hai, baaki delivery ke time de sakte ho 💰",
                category="pricing",
                confidence=0.8
            ),
        ],
        "safety": [
            QuickReply(
                text="100% safe hai! 500+ customers ne trust kiya hai ✅ Aap hamare Instagram @carboncraft.in pe reviews dekh sakte ho.",
                category="safety",
                confidence=0.9
            ),
            QuickReply(
                text="Hum sirf card ka front design karte hain, CVV ya PIN kabhi nahi maangte! Aapka card completely safe rehta hai.",
                category="safety",
                confidence=0.85
            ),
            QuickReply(
                text="Kya aap hamare customer reviews dekhna chahenge? 😊",
                category="safety",
                confidence=0.8
            ),
        ],
        "order": [
            QuickReply(
                text="Order ke liye bas apne card ka front photo bhejiye! 📸 Back side (CVV wala) mat bhejiye.",
                category="order",
                confidence=0.9
            ),
            QuickReply(
                text="Process: Card photo bhejo → ₹1,000 advance → Design confirm → Production → Delivery (5-7 din)",
                category="order",
                confidence=0.85
            ),
            QuickReply(
                text="Payment: UPI/Paytm/PhonePe pe ₹1,000 advance de do, baaki delivery pe 💳",
                category="order",
                confidence=0.8
            ),
        ],
        "delivery": [
            QuickReply(
                text="Delivery 5-7 working days mein ho jayegi! Free delivery all over India 🚚",
                category="delivery",
                confidence=0.9
            ),
            QuickReply(
                text="Aapka order track karne ke liye tracking number de denge shipping ke baad 📦",
                category="delivery",
                confidence=0.85
            ),
            QuickReply(
                text="Metro cities mein usually 3-5 din mein mil jaata hai!",
                category="delivery",
                confidence=0.8
            ),
        ],
        "design": [
            QuickReply(
                text="Custom design bhi available hai! Aap apna logo/name add karwa sakte ho ₹500-1000 extra mein 🎨",
                category="design",
                confidence=0.9
            ),
            QuickReply(
                text="Colors available: Matte Black (most popular), Gold, Rose Gold, Silver",
                category="design",
                confidence=0.85
            ),
            QuickReply(
                text="Design approval ke baad production start hoti hai. Ek baar design bhejte hain confirm karne ke liye.",
                category="design",
                confidence=0.8
            ),
        ],
        "nfc": [
            QuickReply(
                text="DIY kit mein NFC chip nahi change hota - sirf card ka look premium metal mein convert hota hai 💳",
                category="nfc",
                confidence=0.9
            ),
            QuickReply(
                text="Full service mein aapka existing NFC chip metal card mein transfer kar dete hain - UPI/GPay sab kaam karega!",
                category="nfc",
                confidence=0.85
            ),
            QuickReply(
                text="DIY = sirf design change (Insert/Swipe). Full Service = complete conversion (Tap bhi kaam karega)",
                category="nfc",
                confidence=0.8
            ),
        ],
        "greeting": [
            QuickReply(
                text="Hello! 👋 CarbonCraft mein aapka swagat hai. Premium metal cards ke liye kaise help kar sakta hoon?",
                category="greeting",
                confidence=0.9
            ),
            QuickReply(
                text="Namaste! 🙏 Metal card ke baare mein jaanna chahte ho?",
                category="greeting",
                confidence=0.85
            ),
        ],
        "default": [
            QuickReply(
                text="Kya aap metal card ke baare mein jaanna chahte ho? Main help kar sakta hoon! 😊",
                category="default",
                confidence=0.7
            ),
            QuickReply(
                text="Aur kuch help chahiye? Price list, design options, ya order process - kuch bhi pucho!",
                category="default",
                confidence=0.65
            ),
        ],
    }

    def detect_intent(self, message: str) -> str:
        """
        Detect the intent from a customer message.

        Args:
            message: Customer message content

        Returns:
            Detected intent category
        """
        if not message:
            return "default"

        message_lower = message.lower()

        # Score each intent
        intent_scores = {}
        for intent, patterns in self.INTENT_PATTERNS.items():
            score = sum(1 for p in patterns if p in message_lower)
            if score > 0:
                intent_scores[intent] = score

        if not intent_scores:
            return "default"

        # Return highest scoring intent
        return max(intent_scores, key=intent_scores.get)

    def generate_replies(
        self,
        last_message: str,
        conversation_context: Optional[Dict] = None,
        max_replies: int = 3
    ) -> List[Dict]:
        """
        Generate quick reply suggestions.

        Args:
            last_message: Customer's last message
            conversation_context: Optional context from conversation
            max_replies: Maximum number of replies to return

        Returns:
            List of quick reply suggestions
        """
        intent = self.detect_intent(last_message)

        # Get replies for detected intent
        replies = self.QUICK_REPLIES.get(intent, self.QUICK_REPLIES["default"])

        # Return top replies
        result = []
        for reply in replies[:max_replies]:
            result.append({
                "text": reply.text,
                "category": reply.category,
                "confidence": reply.confidence,
                "intent": intent,
            })

        return result

    def get_all_intents(self) -> List[str]:
        """Get list of all supported intents."""
        return list(self.INTENT_PATTERNS.keys())


# Global instance
quick_reply_service = QuickReplyService()
