"""
Psychology Analyzer - Understands customer psychology from conversations.

Uses Claude Code CLI to analyze:
- Pain points (what concerns customers most)
- Motivations (why they want metal cards)
- Barriers (what stops them from buying)
- Language patterns (Hindi/English/Hinglish preferences)
- Sentiment and trust levels
"""

import json
from typing import List, Dict, Any
import structlog

from app.learning.claude_cli import get_claude_opus

logger = structlog.get_logger(__name__)


class PsychologyAnalyzer:
    """Analyze customer psychology from conversations."""

    def __init__(self):
        self.claude = get_claude_opus()

    async def analyze(self, scored_conversations: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Analyze customer psychology across all conversations.

        Returns insights about pain points, motivations, and barriers.
        """
        # Extract all customer messages
        customer_messages = self._extract_customer_messages(scored_conversations)

        if not customer_messages:
            return self._empty_result()

        # Analyze using Claude Code CLI
        prompt = self._build_psychology_prompt(customer_messages, scored_conversations)

        try:
            # Use Claude Code CLI instead of API
            result = await self.claude.prompt_json(prompt, max_tokens=4000)
            return self._normalize_result(result)

        except Exception as e:
            logger.error("Psychology analysis failed", error=str(e))
            return self._empty_result()

    def _extract_customer_messages(self, conversations: List[Dict]) -> List[str]:
        """Extract all customer messages for analysis."""
        messages = []

        for conv in conversations:
            for msg in (conv.get('messages') or []):
                if msg.get('sender_type') == 'customer':
                    content = str(msg.get('content', '')).strip()
                    if content and len(content) > 3:  # Skip very short messages
                        messages.append(content[:300])

        # Deduplicate and limit
        unique_messages = list(set(messages))
        return unique_messages[:200]

    def _build_psychology_prompt(
        self,
        customer_messages: List[str],
        conversations: List[Dict]
    ) -> str:
        """Build the psychology analysis prompt."""

        # Get conversation stats
        total_convs = len(conversations)
        converted = len([c for c in conversations if c.get('score', {}).get('outcome') == 'converted'])
        conversion_rate = converted / total_convs if total_convs > 0 else 0

        # Sample messages
        sample_messages = "\n".join([f"- {m}" for m in customer_messages[:100]])

        # Get common objections
        all_objections = []
        for conv in conversations:
            all_objections.extend(conv.get('score', {}).get('objections_raised', []))
        objection_counts = {}
        for obj in all_objections:
            objection_counts[obj] = objection_counts.get(obj, 0) + 1

        return f"""Analyze customer psychology for CarbonCraft (metal card customization business in India).

**Business Context:**
- Premium metal card customization
- Price range: Rs.2,999 - Rs.6,999
- Primary audience: Young professionals, status-conscious individuals
- Main platform: WhatsApp

**Data:**
- Total conversations analyzed: {total_convs}
- Conversion rate: {conversion_rate:.1%}
- Common objections: {json.dumps(objection_counts)}

**Customer Messages (sample):**
{sample_messages}

Analyze deeply and return ONLY valid JSON (no markdown):
{{
    "pain_points": [
        {{
            "insight_type": "psychology",
            "category": "pain_point",
            "title": "Short title (max 40 chars)",
            "description": "What customers worry about most",
            "frequency": "common|occasional|rare",
            "example_quotes": ["actual quote 1", "actual quote 2"],
            "recommended_response": "How to address this concern",
            "impact_score": 0.5-1.0
        }}
    ],
    "motivations": [
        {{
            "insight_type": "psychology",
            "category": "motivation",
            "title": "Why they want metal cards",
            "description": "Detailed motivation analysis",
            "frequency": "common|occasional|rare",
            "example_quotes": ["quote showing motivation"],
            "how_to_leverage": "How to use this in sales pitch",
            "impact_score": 0.5-1.0
        }}
    ],
    "barriers": [
        {{
            "insight_type": "psychology",
            "category": "barrier",
            "title": "What stops them from buying",
            "description": "The barrier explained",
            "frequency": "common|occasional|rare",
            "example_quotes": ["quote showing barrier"],
            "how_to_overcome": "Strategy to overcome this barrier",
            "impact_score": 0.5-1.0
        }}
    ],
    "language_patterns": {{
        "preferred_language": "Hindi|English|Hinglish",
        "formality_level": "casual|mixed|formal",
        "common_phrases": ["phrases customers use often"],
        "communication_style": "Brief description of how customers communicate"
    }},
    "sentiment_summary": {{
        "overall": "positive|neutral|negative",
        "trust_level": "high|medium|low",
        "urgency_level": "high|medium|low",
        "price_sensitivity": "high|medium|low"
    }},
    "customer_personas": [
        {{
            "name": "Persona name (e.g., 'Status Seeker')",
            "description": "Brief description",
            "percentage": 10-40,
            "key_motivations": ["motivation1", "motivation2"],
            "key_objections": ["objection1"],
            "best_approach": "How to sell to this persona"
        }}
    ]
}}

Focus on:
1. What are the TOP 3 concerns customers have?
2. Why do customers REALLY want metal cards? (status, uniqueness, etc.)
3. What barriers prevent conversion beyond price?
4. How do customers prefer to communicate?
5. What customer types/personas can you identify?

Return 3-5 pain_points, 3-5 motivations, 3-5 barriers, and 2-4 personas."""

    def _normalize_result(self, result: Dict[str, Any]) -> Dict[str, Any]:
        """Normalize and validate the psychology analysis result."""
        if not result:
            return self._empty_result()

        # Flatten insights for easy access
        all_insights = []
        for pain_point in result.get('pain_points', []):
            pain_point['insight_type'] = 'psychology'
            pain_point['category'] = 'pain_point'
            all_insights.append(pain_point)

        for motivation in result.get('motivations', []):
            motivation['insight_type'] = 'psychology'
            motivation['category'] = 'motivation'
            all_insights.append(motivation)

        for barrier in result.get('barriers', []):
            barrier['insight_type'] = 'psychology'
            barrier['category'] = 'barrier'
            all_insights.append(barrier)

        result['all_insights'] = all_insights

        # Ensure required fields have defaults
        if 'language_patterns' not in result:
            result['language_patterns'] = self._empty_result()['language_patterns']
        if 'sentiment_summary' not in result:
            result['sentiment_summary'] = self._empty_result()['sentiment_summary']
        if 'customer_personas' not in result:
            result['customer_personas'] = []

        return result

    def _empty_result(self) -> Dict[str, Any]:
        """Return empty result on failure."""
        return {
            'pain_points': [],
            'motivations': [],
            'barriers': [],
            'language_patterns': {
                'preferred_language': 'Hinglish',
                'formality_level': 'casual',
                'common_phrases': [],
                'communication_style': 'Unknown'
            },
            'sentiment_summary': {
                'overall': 'neutral',
                'trust_level': 'medium',
                'urgency_level': 'medium',
                'price_sensitivity': 'medium'
            },
            'customer_personas': [],
            'all_insights': []
        }
