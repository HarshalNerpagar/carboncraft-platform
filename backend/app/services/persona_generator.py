"""
CarbonCraft AI System - Persona Generator Service

Generates diverse customer personas for self-play training.
Personas vary by region, language, budget sensitivity, and buying stage.

Key Features:
- Regional personas (Delhi, Mumbai, Bangalore, Tier 2/3)
- Language matrix (Hindi, English, Hinglish)
- Budget sensitivity levels
- Buying stage (browsing, interested, ready to buy, objecting)
"""

import random
from typing import Any, Dict, List, Optional

import structlog

from app.services.regional_ab_service import RegionalSegment

logger = structlog.get_logger(__name__)


# Persona Templates
PERSONA_TEMPLATES = [
    # Delhi NCR Personas
    {
        "name": "Delhi Budget-Conscious",
        "region": RegionalSegment.DELHI_NCR,
        "language": "hinglish",
        "language_matrix": {"hindi": 0.4, "english": 0.3, "hinglish": 0.3},
        "budget_sensitivity": "high",
        "buying_stage": "interested",
        "personality": "Direct, price-focused, wants best deal",
        "common_objections": ["Price is too high", "Can I get a discount?", "My friend got it cheaper"],
        "decision_style": "Fast but needs value justification",
    },
    {
        "name": "Delhi Premium",
        "region": RegionalSegment.DELHI_NCR,
        "language": "english",
        "language_matrix": {"hindi": 0.1, "english": 0.7, "hinglish": 0.2},
        "budget_sensitivity": "low",
        "buying_stage": "ready",
        "personality": "Status-conscious, wants premium experience",
        "common_objections": ["Is this the best quality?", "What makes this special?"],
        "decision_style": "Quick if impressed with quality",
    },

    # Mumbai Personas
    {
        "name": "Mumbai Business Owner",
        "region": RegionalSegment.MUMBAI,
        "language": "english",
        "language_matrix": {"hindi": 0.2, "english": 0.6, "hinglish": 0.2},
        "budget_sensitivity": "medium",
        "buying_stage": "interested",
        "personality": "Professional, values ROI and networking potential",
        "common_objections": ["How will this help my business?", "Do other CEOs have this?"],
        "decision_style": "Thorough research before deciding",
    },
    {
        "name": "Mumbai Young Professional",
        "region": RegionalSegment.MUMBAI,
        "language": "hinglish",
        "language_matrix": {"hindi": 0.3, "english": 0.4, "hinglish": 0.3},
        "budget_sensitivity": "medium",
        "buying_stage": "browsing",
        "personality": "Trendy, influenced by social proof",
        "common_objections": ["Is this trending?", "What do influencers say?"],
        "decision_style": "Impulsive if socially validated",
    },

    # Bangalore Personas
    {
        "name": "Bangalore Tech Professional",
        "region": RegionalSegment.BANGALORE,
        "language": "english",
        "language_matrix": {"hindi": 0.1, "english": 0.8, "hinglish": 0.1},
        "budget_sensitivity": "low",
        "buying_stage": "interested",
        "personality": "Tech-savvy, appreciates innovation and customization",
        "common_objections": ["Can I customize the design?", "Do you have NFC cards?"],
        "decision_style": "Feature-focused, detailed questions",
    },
    {
        "name": "Bangalore Startup Founder",
        "region": RegionalSegment.BANGALORE,
        "language": "english",
        "language_matrix": {"hindi": 0.05, "english": 0.85, "hinglish": 0.1},
        "budget_sensitivity": "low",
        "buying_stage": "ready",
        "personality": "Innovative, wants unique networking tool",
        "common_objections": ["How does this compare to digital cards?"],
        "decision_style": "Fast if aligned with brand image",
    },

    # Tier 2 City Personas
    {
        "name": "Tier 2 Aspirational",
        "region": RegionalSegment.TIER2,
        "language": "hindi",
        "language_matrix": {"hindi": 0.7, "english": 0.1, "hinglish": 0.2},
        "budget_sensitivity": "high",
        "buying_stage": "interested",
        "personality": "Aspires to metro lifestyle, value-conscious",
        "common_objections": ["Will delivery reach my city?", "Is EMI available?"],
        "decision_style": "Needs trust building, wants guarantees",
    },
    {
        "name": "Tier 2 Business Owner",
        "region": RegionalSegment.TIER2,
        "language": "hinglish",
        "language_matrix": {"hindi": 0.5, "english": 0.2, "hinglish": 0.3},
        "budget_sensitivity": "medium",
        "buying_stage": "objecting",
        "personality": "Practical, needs clear ROI explanation",
        "common_objections": ["Why do I need metal card?", "Paper cards work fine"],
        "decision_style": "Slow, needs multiple touchpoints",
    },

    # Tier 3 Personas
    {
        "name": "Tier 3 First Timer",
        "region": RegionalSegment.TIER3,
        "language": "hindi",
        "language_matrix": {"hindi": 0.8, "english": 0.05, "hinglish": 0.15},
        "budget_sensitivity": "high",
        "buying_stage": "browsing",
        "personality": "Curious but cautious, first time buying premium product",
        "common_objections": ["Is this real?", "How do I trust online payment?", "Can I pay on delivery?"],
        "decision_style": "Very slow, needs hand-holding",
    },
]

# Buying stages with associated behaviors
BUYING_STAGES = {
    "browsing": {
        "interest_level": 0.2,
        "message_patterns": ["Just checking", "How much?", "Tell me more"],
        "likely_outcome": "may_convert_later",
    },
    "interested": {
        "interest_level": 0.5,
        "message_patterns": ["This looks nice", "I want to know more", "What designs do you have?"],
        "likely_outcome": "may_convert",
    },
    "ready": {
        "interest_level": 0.8,
        "message_patterns": ["How do I order?", "What's the process?", "I want to buy"],
        "likely_outcome": "likely_convert",
    },
    "objecting": {
        "interest_level": 0.4,
        "message_patterns": ["But the price...", "I'm not sure", "Let me think"],
        "likely_outcome": "needs_persuasion",
    },
}

# Common customer messages by category
CUSTOMER_MESSAGES = {
    "greeting": [
        "Hi",
        "Hello",
        "Namaste",
        "Hey there",
        "Good morning",
        "Kaise ho?",
    ],
    "inquiry": [
        "What is this?",
        "Tell me about metal cards",
        "Ye kya hai?",
        "How does this work?",
        "Price kya hai?",
    ],
    "price_objection": [
        "Bahut mehenga hai",
        "Too expensive",
        "Kuch discount milega?",
        "Can I get a discount?",
        "EMI available hai?",
    ],
    "quality_question": [
        "Quality kaisi hai?",
        "Is this durable?",
        "How long will it last?",
        "Kitne saal chalega?",
    ],
    "customization": [
        "Can I add my logo?",
        "Apna design de sakta hoon?",
        "What customization options?",
        "NFC card available hai?",
    ],
    "trust_concern": [
        "How do I know this is real?",
        "Trusted hai aap?",
        "Review dikhao",
        "Any customer feedback?",
    ],
    "ready_to_buy": [
        "Okay I want to order",
        "Process kya hai?",
        "How do I pay?",
        "Order kar do",
    ],
}


class PersonaGenerator:
    """
    Generates diverse customer personas for self-play training.

    Creates realistic Indian customer profiles with regional,
    linguistic, and behavioral variations.
    """

    def __init__(self):
        """Initialize persona generator."""
        self.templates = PERSONA_TEMPLATES
        self.buying_stages = BUYING_STAGES
        self.messages = CUSTOMER_MESSAGES

    def generate_persona(
        self,
        region: Optional[str] = None,
        buying_stage: Optional[str] = None,
        budget_sensitivity: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Generate a customer persona.

        Args:
            region: Optional specific region
            buying_stage: Optional specific buying stage
            budget_sensitivity: Optional budget sensitivity level

        Returns:
            Dict with persona details
        """
        # Filter templates
        candidates = self.templates.copy()

        if region:
            candidates = [t for t in candidates if t["region"] == region]
        if buying_stage:
            candidates = [t for t in candidates if t["buying_stage"] == buying_stage]
        if budget_sensitivity:
            candidates = [t for t in candidates if t["budget_sensitivity"] == budget_sensitivity]

        if not candidates:
            candidates = self.templates

        # Select random template
        template = random.choice(candidates)

        # Add random variations
        persona = {
            **template,
            "phone": self._generate_phone(template["region"]),
            "city": self._get_city_for_region(template["region"]),
            "buying_temperature": self._calculate_buying_temperature(template["buying_stage"]),
            "opening_message": self._generate_opening_message(template),
            "follow_up_messages": self._generate_follow_up_messages(template),
        }

        logger.debug(
            "Generated persona",
            name=persona["name"],
            region=persona["region"],
            buying_stage=persona["buying_stage"]
        )

        return persona

    def generate_diverse_personas(self, count: int = 10) -> List[Dict[str, Any]]:
        """
        Generate a diverse set of personas.

        Ensures coverage across regions, stages, and sensitivities.

        Args:
            count: Number of personas to generate

        Returns:
            List of persona dictionaries
        """
        personas = []

        # Ensure diversity by cycling through attributes
        regions = [None] + list(set(t["region"] for t in self.templates))
        stages = [None, "browsing", "interested", "ready", "objecting"]

        for i in range(count):
            region = regions[i % len(regions)]
            stage = stages[i % len(stages)]

            persona = self.generate_persona(region=region, buying_stage=stage)
            personas.append(persona)

        logger.info(
            "Generated diverse personas",
            count=len(personas),
            regions=list(set(p["region"] for p in personas)),
            stages=list(set(p["buying_stage"] for p in personas))
        )

        return personas

    def _generate_phone(self, region: str) -> str:
        """Generate a realistic phone number for region."""
        # Region-specific prefixes
        prefixes = {
            RegionalSegment.DELHI_NCR: ["98", "99", "70", "88"],
            RegionalSegment.MUMBAI: ["72", "79", "86", "93"],
            RegionalSegment.BANGALORE: ["80", "81", "96"],
            RegionalSegment.TIER2: ["83", "84", "75"],
            RegionalSegment.TIER3: ["76", "77", "78"],
        }

        prefix_options = prefixes.get(region, ["98", "99"])
        prefix = random.choice(prefix_options)
        rest = "".join([str(random.randint(0, 9)) for _ in range(8)])

        return f"{prefix}{rest}"

    def _get_city_for_region(self, region: str) -> str:
        """Get a city name for the region."""
        cities = {
            RegionalSegment.DELHI_NCR: ["Delhi", "Noida", "Gurgaon", "Faridabad"],
            RegionalSegment.MUMBAI: ["Mumbai", "Navi Mumbai", "Thane"],
            RegionalSegment.BANGALORE: ["Bangalore"],
            RegionalSegment.TIER2: ["Jaipur", "Lucknow", "Chandigarh", "Indore"],
            RegionalSegment.TIER3: ["Varanasi", "Agra", "Jodhpur", "Patna"],
        }

        return random.choice(cities.get(region, ["Unknown"]))

    def _calculate_buying_temperature(self, stage: str) -> float:
        """Calculate buying temperature from stage."""
        stage_info = self.buying_stages.get(stage, {})
        base = stage_info.get("interest_level", 0.5)

        # Add some randomness
        variation = random.uniform(-0.1, 0.1)
        return max(0.0, min(1.0, base + variation))

    def _generate_opening_message(self, template: Dict[str, Any]) -> str:
        """Generate an opening message based on persona."""
        language = template.get("language", "english")

        if language == "hindi":
            greetings = ["Namaste", "Hello ji", "Haan bhai"]
        elif language == "hinglish":
            greetings = ["Hi", "Hello", "Hey"]
        else:
            greetings = ["Hi", "Hello", "Good morning"]

        greeting = random.choice(greetings)

        stage = template.get("buying_stage", "interested")
        stage_info = self.buying_stages.get(stage, {})
        pattern = random.choice(stage_info.get("message_patterns", ["Hi"]))

        return f"{greeting}. {pattern}"

    def _generate_follow_up_messages(self, template: Dict[str, Any]) -> List[str]:
        """Generate potential follow-up messages."""
        messages = []

        # Add objection if relevant
        objections = template.get("common_objections", [])
        if objections:
            messages.append(random.choice(objections))

        # Add category-appropriate messages
        stage = template.get("buying_stage")
        if stage == "ready":
            messages.extend(random.sample(self.messages["ready_to_buy"], min(2, len(self.messages["ready_to_buy"]))))
        elif stage == "objecting":
            messages.extend(random.sample(self.messages["price_objection"], min(2, len(self.messages["price_objection"]))))
        else:
            messages.extend(random.sample(self.messages["inquiry"], min(2, len(self.messages["inquiry"]))))

        return messages


# Convenience function
def generate_persona(region: Optional[str] = None) -> Dict[str, Any]:
    """Generate a random persona, optionally filtered by region."""
    generator = PersonaGenerator()
    return generator.generate_persona(region=region)


def generate_diverse_personas(count: int = 10) -> List[Dict[str, Any]]:
    """Generate diverse set of personas."""
    generator = PersonaGenerator()
    return generator.generate_diverse_personas(count=count)
