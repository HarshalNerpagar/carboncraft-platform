"""
Conversation Scorer - Analyzes and scores each conversation.

Uses Claude Code CLI to evaluate:
- Outcome (converted, hot_lead_lost, warm_lead_lost, cold_lead)
- Buying signals detected and response quality
- Objections raised and handling quality
- Drop-off points
- What went right/wrong
"""

import json
import asyncio
from enum import Enum
from typing import List, Dict, Any, Optional
from dataclasses import dataclass
import structlog

from app.learning.claude_cli import get_claude_sonnet

logger = structlog.get_logger(__name__)


class ConversationOutcome(Enum):
    """Possible outcomes for a conversation."""
    CONVERTED = "converted"              # Placed order
    HOT_LEAD_LOST = "hot_lead_lost"      # Asked for payment/QR but didn't convert
    WARM_LEAD_LOST = "warm_lead_lost"    # Showed interest but dropped off
    COLD_LEAD = "cold_lead"              # Just inquiry, no real interest
    SUPPORT_ONLY = "support_only"        # Existing customer support question
    ESCALATED = "escalated"              # Handed to human agent
    UNKNOWN = "unknown"                   # Could not determine


@dataclass
class ConversationScore:
    """Score and analysis for a single conversation."""
    outcome: ConversationOutcome
    buying_signals_detected: List[str]
    buying_signals_missed: bool
    objections_raised: List[str]
    objection_handling_quality: float  # 0.0 to 1.0
    drop_off_point: Optional[str]
    key_moments: List[Dict[str, Any]]
    ai_response_quality: float  # 0.0 to 1.0
    conversion_probability_at_peak: float  # 0.0 to 1.0
    what_went_wrong: Optional[str]
    what_went_right: Optional[str]
    sentiment: str  # positive, neutral, negative
    raw_analysis: Dict[str, Any]


class ConversationScorer:
    """Score and analyze conversations using Claude."""

    # Buying signal keywords to detect
    BUYING_SIGNALS = [
        "qr bhejo", "qr do", "qr share", "payment kaise",
        "advance kitna", "1000", "kab milega", "delivery",
        "address", "ready hu", "proceed", "order karna",
        "confirm", "book", "lena hai"
    ]

    # Objection keywords
    OBJECTION_KEYWORDS = {
        "price": ["mehnga", "expensive", "costly", "price", "discount", "kam karo", "zyada"],
        "trust": ["fraud", "fake", "trust", "real", "scam", "legit", "genuine"],
        "nfc": ["nfc", "tap", "contactless"],
        "process": ["courier", "kaise bhejun", "process", "confused"],
        "think": ["sochta", "sochenge", "baad", "think", "later"]
    }

    def __init__(self):
        self.claude = get_claude_sonnet()

    async def score_all(
        self,
        conversations: List[Dict[str, Any]],
        batch_size: int = 5
    ) -> List[Dict[str, Any]]:
        """
        Score all conversations, adding score to each.

        Processes in batches to avoid rate limits.
        """
        scored = []

        for i in range(0, len(conversations), batch_size):
            batch = conversations[i:i + batch_size]

            # Process batch concurrently
            tasks = [self.score_one(conv) for conv in batch]
            scores = await asyncio.gather(*tasks, return_exceptions=True)

            for conv, score in zip(batch, scores):
                if isinstance(score, Exception):
                    logger.error("Failed to score conversation",
                               conversation_id=conv.get('id'),
                               error=str(score))
                    conv['score'] = self._empty_score()
                else:
                    conv['score'] = score
                scored.append(conv)

            # Small delay between batches to avoid rate limits
            if i + batch_size < len(conversations):
                await asyncio.sleep(1)

        return scored

    async def score_one(self, conversation: Dict[str, Any]) -> Dict[str, Any]:
        """
        Score a single conversation using Claude.

        Returns a dictionary with the analysis.
        """
        messages = conversation.get('messages') or []
        converted = conversation.get('conversions_today', 0) > 0
        customer_name = conversation.get('name', 'Unknown')

        if not messages:
            return self._empty_score()

        # Quick pre-analysis using keywords
        pre_analysis = self._quick_analysis(messages)

        # Use Claude for detailed analysis
        analysis_prompt = self._build_analysis_prompt(
            messages, converted, customer_name, pre_analysis
        )

        try:
            # Use Claude Code CLI instead of API
            analysis = await self.claude.prompt_json(
                prompt=analysis_prompt,
                max_tokens=1500
            )

            # Validate and normalize the response
            return self._normalize_analysis(analysis)

        except Exception as e:
            logger.error("Claude CLI analysis failed", error=str(e))
            return self._empty_score()

    def _quick_analysis(self, messages: List[Dict]) -> Dict[str, Any]:
        """Quick keyword-based pre-analysis."""
        customer_messages = [
            m.get('content', '').lower()
            for m in messages
            if m.get('sender_type') == 'customer'
        ]
        all_customer_text = ' '.join(customer_messages)

        # Detect buying signals
        signals = []
        for signal in self.BUYING_SIGNALS:
            if signal in all_customer_text:
                signals.append(signal)

        # Detect objections
        objections = []
        for obj_type, keywords in self.OBJECTION_KEYWORDS.items():
            for keyword in keywords:
                if keyword in all_customer_text:
                    objections.append(obj_type)
                    break

        return {
            "buying_signals_found": signals,
            "objections_found": list(set(objections)),
            "message_count": len(messages),
            "customer_message_count": len(customer_messages)
        }

    def _build_analysis_prompt(
        self,
        messages: List[Dict],
        converted: bool,
        customer_name: str,
        pre_analysis: Dict
    ) -> str:
        """Build the analysis prompt for Claude."""

        formatted_messages = self._format_messages(messages)

        return f"""Analyze this WhatsApp sales conversation for CarbonCraft (metal card customization business).

**Customer:** {customer_name}
**Converted:** {converted}
**Pre-analysis:** {json.dumps(pre_analysis)}

**Conversation:**
{formatted_messages}

Analyze deeply and return ONLY valid JSON (no markdown, no explanation):
{{
    "outcome": "converted|hot_lead_lost|warm_lead_lost|cold_lead|support_only|escalated",
    "buying_signals_detected": ["list of buying signals customer showed"],
    "buying_signals_missed": true/false,
    "objections_raised": ["price", "trust", "nfc", "process", "think", etc.],
    "objection_handling_quality": 0.0-1.0,
    "drop_off_point": "after_greeting|after_price|after_objection|after_payment_request|process_confusion|null",
    "key_moments": [
        {{"message_idx": N, "type": "buying_signal|objection|confusion|close_attempt", "response_quality": "excellent|good|fair|poor", "note": "brief note"}}
    ],
    "ai_response_quality": 0.0-1.0,
    "conversion_probability_at_peak": 0.0-1.0,
    "what_went_wrong": "specific explanation if not converted, null if converted",
    "what_went_right": "what the agent did well",
    "sentiment": "positive|neutral|negative"
}}

Focus on:
1. Did the agent detect and act on buying signals immediately?
2. How well were objections handled?
3. What specific moment caused the customer to drop off?
4. What could have been done differently?"""

    def _format_messages(self, messages: List[Dict], max_messages: int = 50) -> str:
        """Format messages for analysis."""
        # Take last N messages if too many
        msgs = messages[-max_messages:] if len(messages) > max_messages else messages

        lines = []
        for i, msg in enumerate(msgs):
            sender = msg.get('sender_type', 'unknown').upper()
            content = str(msg.get('content', ''))[:500]  # Truncate long messages
            msg_type = msg.get('message_type', 'text')

            if msg_type == 'image':
                content = "[Image sent]"
            elif msg_type == 'document':
                content = "[Document sent]"

            lines.append(f"[{i}] {sender}: {content}")

        return "\n".join(lines)

    def _normalize_analysis(self, analysis: Dict[str, Any]) -> Dict[str, Any]:
        """Validate and normalize the analysis from Claude CLI."""
        if not analysis:
            return self._empty_score()

        return {
            "outcome": analysis.get("outcome", "unknown"),
            "buying_signals_detected": analysis.get("buying_signals_detected", []),
            "buying_signals_missed": analysis.get("buying_signals_missed", False),
            "objections_raised": analysis.get("objections_raised", []),
            "objection_handling_quality": float(analysis.get("objection_handling_quality", 0.5)),
            "drop_off_point": analysis.get("drop_off_point"),
            "key_moments": analysis.get("key_moments", []),
            "ai_response_quality": float(analysis.get("ai_response_quality", 0.5)),
            "conversion_probability_at_peak": float(analysis.get("conversion_probability_at_peak", 0.3)),
            "what_went_wrong": analysis.get("what_went_wrong"),
            "what_went_right": analysis.get("what_went_right"),
            "sentiment": analysis.get("sentiment", "neutral"),
            "raw_analysis": analysis
        }

    def _empty_score(self) -> Dict[str, Any]:
        """Return an empty score for failed analyses."""
        return {
            "outcome": "unknown",
            "buying_signals_detected": [],
            "buying_signals_missed": False,
            "objections_raised": [],
            "objection_handling_quality": 0.5,
            "drop_off_point": None,
            "key_moments": [],
            "ai_response_quality": 0.5,
            "conversion_probability_at_peak": 0.3,
            "what_went_wrong": None,
            "what_went_right": None,
            "sentiment": "neutral",
            "raw_analysis": {}
        }
