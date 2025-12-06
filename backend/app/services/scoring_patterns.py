"""
CarbonCraft AI System - Scoring Patterns Configuration

Default scoring patterns for lead scoring system.
These patterns define how lead scores are calculated based on customer behavior.
"""

from typing import List, Dict, Any
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.lead_score import ScoringPattern, ScoreEventType


# Default scoring patterns for CarbonCraft metal card business
DEFAULT_SCORING_PATTERNS: List[Dict[str, Any]] = [
    # ============================================
    # CATEGORY: ENGAGEMENT (Max 30 points)
    # ============================================
    {
        "name": "Sent Card Photo",
        "event_type": ScoreEventType.SENT_CARD_PHOTO.value,
        "category": "engagement",
        "base_points": 15,
        "max_occurrences": 2,
        "cooldown_hours": 0,
        "keywords": None,  # Detected by media type
        "requires_media": True,
        "priority": 90,
    },
    {
        "name": "Asked Specific Design",
        "event_type": ScoreEventType.ASKED_SPECIFIC_DESIGN.value,
        "category": "engagement",
        "base_points": 10,
        "max_occurrences": 3,
        "cooldown_hours": 1,
        "keywords": [
            "matte black", "glossy", "gold card", "rose gold",
            "nfc card", "custom design", "logo card", "name card",
            "ronaldo", "amex", "black card", "premium card",
            "matte black chahiye", "gold wala", "rose gold wala",
            "matte", "glossy finish", "premium finish"
        ],
        "priority": 85,
    },
    {
        "name": "Requested Mockup",
        "event_type": ScoreEventType.REQUESTED_MOCKUP.value,
        "category": "engagement",
        "base_points": 12,
        "max_occurrences": 2,
        "cooldown_hours": 2,
        "keywords": [
            "mockup", "preview", "sample", "design dikha",
            "kaisa dikhega", "demo", "example", "template",
            "pehle dikha do", "design bana ke dikhao",
            "how it will look", "show design"
        ],
        "priority": 88,
    },
    {
        "name": "Shared Custom Design",
        "event_type": ScoreEventType.SHARED_CUSTOM_DESIGN.value,
        "category": "engagement",
        "base_points": 15,
        "max_occurrences": 3,
        "cooldown_hours": 0,
        "keywords": [
            "logo", "company logo", "brand", "custom",
            "apna design", "mera logo", "ye design",
            "iska card", "is photo se", "my logo",
            "this design", "custom artwork"
        ],
        "requires_media": True,
        "priority": 92,
    },
    {
        "name": "Quick Response",
        "event_type": ScoreEventType.QUICK_RESPONSE.value,
        "category": "engagement",
        "base_points": 5,
        "max_occurrences": 5,
        "cooldown_hours": 0,
        "keywords": None,  # Calculated by response time
        "priority": 50,
    },
    {
        "name": "Multiple Messages",
        "event_type": ScoreEventType.MULTIPLE_MESSAGES.value,
        "category": "engagement",
        "base_points": 3,
        "max_occurrences": 3,
        "cooldown_hours": 1,
        "keywords": None,  # Calculated by message count
        "priority": 40,
    },

    # ============================================
    # CATEGORY: PURCHASE INTENT (Max 40 points)
    # ============================================
    {
        "name": "Asked About Payment",
        "event_type": ScoreEventType.ASKED_PAYMENT.value,
        "category": "intent",
        "base_points": 15,
        "max_occurrences": 2,
        "cooldown_hours": 2,
        "keywords": [
            "payment", "pay", "upi", "gpay", "phonepe", "paytm",
            "bank transfer", "account number", "qr code",
            "paise", "kitne dene", "kaise pay", "payment kaise",
            "advance", "booking amount", "token", "rupees",
            "how to pay", "payment method", "payment options",
            "can i pay", "bhugtan"
        ],
        "priority": 95,
    },
    {
        "name": "Asked About Delivery",
        "event_type": ScoreEventType.ASKED_DELIVERY.value,
        "category": "intent",
        "base_points": 10,
        "max_occurrences": 2,
        "cooldown_hours": 2,
        "keywords": [
            "delivery", "shipping", "courier", "kab milega",
            "kitne din", "time lagega", "dispatch", "ship",
            "delivery time", "kab tak", "jaldi mil jayega",
            "urgent delivery", "express", "when will i get",
            "delivery charge", "free delivery"
        ],
        "priority": 85,
    },
    {
        "name": "Discussed Shipping Address",
        "event_type": ScoreEventType.DISCUSSED_SHIPPING.value,
        "category": "intent",
        "base_points": 15,
        "max_occurrences": 1,
        "cooldown_hours": 24,
        "keywords": [
            "address", "pincode", "pin code", "location",
            "city", "state", "pata", "ghar ka address",
            "office address", "deliver karo", "bhej do",
            "mumbai", "delhi", "bangalore", "chennai", "pune",
            "hyderabad", "kolkata", "jaipur", "lucknow",
            "my address", "shipping address"
        ],
        "priority": 93,
    },
    {
        "name": "Mentioned Urgency",
        "event_type": ScoreEventType.MENTIONED_URGENCY.value,
        "category": "intent",
        "base_points": 10,
        "max_occurrences": 2,
        "cooldown_hours": 4,
        "keywords": [
            "urgent", "jaldi", "birthday", "anniversary", "gift",
            "surprise", "tomorrow", "kal tak", "next week",
            "this week", "asap", "jaldi chahiye", "time nahi hai",
            "function", "event", "party", "wedding", "gifting",
            "immediately", "as soon as possible"
        ],
        "priority": 88,
    },
    {
        "name": "Asked COD Option",
        "event_type": ScoreEventType.ASKED_COD.value,
        "category": "intent",
        "base_points": 8,
        "max_occurrences": 1,
        "cooldown_hours": 24,
        "keywords": [
            "cod", "cash on delivery", "delivery pe payment",
            "baad mein payment", "delivery ke baad",
            "pehle dekhna hai", "cash pe", "pay on delivery",
            "payment after delivery"
        ],
        "priority": 75,
    },
    {
        "name": "Comparing Products",
        "event_type": ScoreEventType.COMPARING_PRODUCTS.value,
        "category": "intent",
        "base_points": 5,
        "max_occurrences": 2,
        "cooldown_hours": 2,
        "keywords": [
            "difference", "better", "best", "compare",
            "konsa better", "konsa lu", "which one",
            "matte ya glossy", "gold ya rose gold",
            "nfc ya normal", "recommend", "suggest",
            "what's the difference", "which is better"
        ],
        "priority": 70,
    },

    # ============================================
    # CATEGORY: CUSTOMER PROFILE (Max 20 points)
    # ============================================
    {
        "name": "Returning Customer",
        "event_type": ScoreEventType.RETURNING_CUSTOMER.value,
        "category": "profile",
        "base_points": 15,
        "max_occurrences": 1,
        "cooldown_hours": 0,
        "keywords": [
            "again", "phir se", "one more", "ek aur",
            "dusra card", "another card", "last time",
            "pehle liya tha", "happy with", "satisfied",
            "ordered before", "previous order"
        ],
        "priority": 80,
    },
    {
        "name": "Referral",
        "event_type": ScoreEventType.REFERRAL.value,
        "category": "profile",
        "base_points": 10,
        "max_occurrences": 1,
        "cooldown_hours": 0,
        "keywords": [
            "friend", "dost ne bataya", "reference",
            "someone told", "recommend kiya", "dekha instagram pe",
            "youtube pe dekha", "influencer", "review dekha",
            "referred by", "my friend got", "seen on"
        ],
        "priority": 75,
    },
    {
        "name": "Bulk/Business Inquiry",
        "event_type": ScoreEventType.BULK_INQUIRY.value,
        "category": "profile",
        "base_points": 12,
        "max_occurrences": 1,
        "cooldown_hours": 0,
        "keywords": [
            "bulk", "wholesale", "business", "company",
            "corporate", "team", "employees", "staff",
            "10 cards", "20 cards", "multiple cards",
            "office ke liye", "company ke liye", "gifting",
            "bulk order", "corporate gifting", "100 cards"
        ],
        "priority": 85,
    },
    {
        "name": "Premium Product Interest",
        "event_type": ScoreEventType.PREMIUM_INTEREST.value,
        "category": "profile",
        "base_points": 8,
        "max_occurrences": 2,
        "cooldown_hours": 4,
        "keywords": [
            "gold", "rose gold", "nfc", "premium",
            "best quality", "top model", "expensive wala",
            "sabse accha", "luxury", "high end",
            "24k", "real gold", "highest quality"
        ],
        "priority": 70,
    },

    # ============================================
    # CATEGORY: NEGATIVE SIGNALS (Deductions)
    # ============================================
    {
        "name": "Price Objection",
        "event_type": ScoreEventType.PRICE_OBJECTION.value,
        "category": "negative",
        "base_points": -8,
        "max_occurrences": 2,
        "cooldown_hours": 24,
        "keywords": [
            "expensive", "mehenga", "budget nahi",
            "bahut jyada", "itna costly", "afford nahi",
            "kam karo", "discount do", "price kam",
            "sasta", "cheaper", "budget friendly",
            "too expensive", "too costly", "out of budget"
        ],
        "priority": 80,
    },
    {
        "name": "Delayed Decision",
        "event_type": ScoreEventType.DELAYED_DECISION.value,
        "category": "negative",
        "base_points": -5,
        "max_occurrences": 2,
        "cooldown_hours": 12,
        "keywords": [
            "sochta hu", "think about", "baad mein",
            "later", "next month", "salary aane do",
            "dekhte hai", "decide karunga", "abhi nahi",
            "will think", "let me think", "not now"
        ],
        "priority": 75,
    },
    {
        "name": "Spam Message",
        "event_type": ScoreEventType.SPAM_MESSAGE.value,
        "category": "negative",
        "base_points": -15,
        "max_occurrences": 1,
        "cooldown_hours": 0,
        "keywords": [
            "wrong number", "galat number", "job", "vacancy",
            "loan", "insurance", "investment", "crypto",
            "earn money", "work from home", "mlm",
            "not interested", "stop messaging"
        ],
        "priority": 95,
    },

    # ============================================
    # CATEGORY: CONVERSION EVENTS
    # ============================================
    {
        "name": "Order Created",
        "event_type": ScoreEventType.ORDER_CREATED.value,
        "category": "conversion",
        "base_points": 30,
        "max_occurrences": 1,
        "cooldown_hours": 0,
        "keywords": None,  # Triggered by order creation
        "priority": 100,
    },
    {
        "name": "Payment Received",
        "event_type": ScoreEventType.PAYMENT_RECEIVED.value,
        "category": "conversion",
        "base_points": 20,
        "max_occurrences": 2,
        "cooldown_hours": 0,
        "keywords": None,  # Triggered by payment
        "priority": 100,
    },
]


async def seed_scoring_patterns(db: AsyncSession) -> int:
    """
    Seed default scoring patterns into database.

    Args:
        db: Database session

    Returns:
        Number of patterns created
    """
    created_count = 0

    for pattern_data in DEFAULT_SCORING_PATTERNS:
        # Check if pattern exists
        result = await db.execute(
            select(ScoringPattern).where(ScoringPattern.name == pattern_data["name"])
        )
        existing = result.scalar_one_or_none()

        if not existing:
            pattern = ScoringPattern(
                name=pattern_data["name"],
                event_type=pattern_data["event_type"],
                category=pattern_data["category"],
                base_points=pattern_data["base_points"],
                max_occurrences=pattern_data.get("max_occurrences", 1),
                cooldown_hours=pattern_data.get("cooldown_hours", 0),
                keywords=pattern_data.get("keywords"),
                requires_media=pattern_data.get("requires_media", False),
                priority=pattern_data.get("priority", 50),
                is_active=True
            )
            db.add(pattern)
            created_count += 1

    await db.commit()
    print(f"Seeded {created_count} scoring patterns ({len(DEFAULT_SCORING_PATTERNS)} total)")
    return created_count


async def update_pattern_keywords(
    db: AsyncSession,
    pattern_name: str,
    new_keywords: List[str]
) -> bool:
    """
    Update keywords for a specific pattern.

    Args:
        db: Database session
        pattern_name: Name of the pattern to update
        new_keywords: New list of keywords

    Returns:
        True if updated, False if pattern not found
    """
    result = await db.execute(
        select(ScoringPattern).where(ScoringPattern.name == pattern_name)
    )
    pattern = result.scalar_one_or_none()

    if not pattern:
        return False

    pattern.keywords = new_keywords
    await db.commit()
    return True
