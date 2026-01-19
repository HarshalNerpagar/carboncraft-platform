"""
Pattern Extractor - Identifies success and failure patterns from conversations.

Uses Claude Code CLI (Opus) for deep analysis of grouped conversations to find:
- What made successful conversations work
- What caused hot leads to be lost
- Specific response templates that work
- Missed opportunities
"""

import json
import asyncio
from typing import List, Dict, Any, Union
import structlog

from app.learning.claude_cli import get_claude_opus

logger = structlog.get_logger(__name__)


class PatternExtractor:
    """Extract patterns from scored conversations."""

    def __init__(self):
        self.claude = get_claude_opus()

    async def extract(self, scored_conversations: List[Dict[str, Any]]) -> Dict[str, Any]:
        """
        Extract patterns from all scored conversations.

        Groups conversations by outcome and finds common patterns.
        """
        # Group by outcome
        groups = self._group_by_outcome(scored_conversations)

        # Extract patterns in parallel
        tasks = []

        if groups.get('converted'):
            tasks.append(('success_patterns', self._extract_success_patterns(groups['converted'])))

        if groups.get('hot_lead_lost'):
            tasks.append(('failure_patterns', self._extract_failure_patterns(groups['hot_lead_lost'])))

        if groups.get('warm_lead_lost'):
            tasks.append(('missed_opportunities', self._find_missed_opportunities(groups['warm_lead_lost'])))

        # Run extractions
        results = {
            'success_patterns': [],
            'failure_patterns': [],
            'missed_opportunities': []
        }

        for name, coro in tasks:
            try:
                patterns = await coro
                results[name] = patterns
            except Exception as e:
                logger.error(f"Failed to extract {name}", error=str(e))

        return results

    def _group_by_outcome(self, conversations: List[Dict]) -> Dict[str, List[Dict]]:
        """Group conversations by their outcome."""
        groups = {
            'converted': [],
            'hot_lead_lost': [],
            'warm_lead_lost': [],
            'cold_lead': [],
            'support_only': [],
            'escalated': []
        }

        for conv in conversations:
            outcome = conv.get('score', {}).get('outcome', 'unknown')
            if outcome in groups:
                groups[outcome].append(conv)

        return groups

    async def _extract_success_patterns(self, conversations: List[Dict]) -> List[Dict]:
        """Find what made successful conversations work."""
        if not conversations:
            return []

        conv_summaries = self._summarize_conversations(conversations, max_convs=10)

        prompt = f"""Analyze these SUCCESSFUL sales conversations for CarbonCraft (metal card business).
Find patterns that led to conversion.

**Successful Conversations:**
{conv_summaries}

Extract specific, actionable patterns. Return ONLY valid JSON (no markdown):
[
    {{
        "insight_type": "success_pattern",
        "category": "closing|objection_handling|rapport|timing|response_speed",
        "title": "Short descriptive title (max 50 chars)",
        "description": "Detailed description of what worked and why",
        "example_response": "Actual response text that worked well",
        "trigger": "What customer said/did that triggered this pattern",
        "evidence": ["conv_id1", "conv_id2"],
        "impact_score": 0.7-1.0
    }}
]

Focus on:
1. What exact phrases/approaches led to conversion?
2. How were objections handled successfully?
3. At what moment was the close attempted?
4. What was the response time to buying signals?
5. What language style worked (Hindi/English/Hinglish)?

Return 3-7 patterns, sorted by impact_score descending."""

        try:
            # Use Claude Code CLI instead of API
            patterns = await self.claude.prompt_json(prompt, max_tokens=3000)
            return self._validate_patterns(patterns)

        except Exception as e:
            logger.error("Failed to extract success patterns", error=str(e))
            return []

    async def _extract_failure_patterns(self, conversations: List[Dict]) -> List[Dict]:
        """Find what caused hot leads to be lost."""
        if not conversations:
            return []

        conv_summaries = self._summarize_conversations(conversations, max_convs=10)

        prompt = f"""Analyze these FAILED conversations where customers showed BUYING INTENT but didn't convert.
These are HOT LEADS LOST - the most painful failures.

**Failed Conversations (customers asked for QR/payment but didn't buy):**
{conv_summaries}

Find patterns of failure. Return ONLY valid JSON (no markdown):
[
    {{
        "insight_type": "failure_pattern",
        "category": "missed_signal|poor_response|slow_response|wrong_timing|process_confusion|price_handling",
        "title": "Short descriptive title (max 50 chars)",
        "description": "What went wrong and how it killed the sale",
        "wrong_response": "The response that failed",
        "better_response": "What should have been said instead",
        "trigger": "The customer message/action that was mishandled",
        "evidence": ["conv_id1", "conv_id2"],
        "impact_score": 0.7-1.0
    }}
]

Focus on:
1. What buying signals were MISSED or responded to slowly?
2. What responses killed the momentum?
3. Where exactly did the conversation go wrong?
4. What should have been done differently?
5. How long did customer wait for response after buying signal?

Return 3-7 patterns, sorted by impact_score descending. Be brutally honest."""

        try:
            # Use Claude Code CLI instead of API
            patterns = await self.claude.prompt_json(prompt, max_tokens=3000)
            return self._validate_patterns(patterns)

        except Exception as e:
            logger.error("Failed to extract failure patterns", error=str(e))
            return []

    async def _find_missed_opportunities(self, conversations: List[Dict]) -> List[Dict]:
        """Find opportunities that could have been converted."""
        if not conversations:
            return []

        conv_summaries = self._summarize_conversations(conversations, max_convs=8)

        prompt = f"""Analyze these WARM LEAD conversations where customers showed interest but dropped off.
Find missed opportunities that could have been converted with better handling.

**Warm Lead Conversations:**
{conv_summaries}

Find missed opportunities. Return ONLY valid JSON (no markdown):
[
    {{
        "insight_type": "missed_opportunity",
        "category": "follow_up|engagement|qualifying|objection_prevention",
        "title": "Short title (max 50 chars)",
        "description": "What opportunity was missed",
        "current_handling": "How the agent handled it",
        "better_approach": "How it should have been handled",
        "estimated_conversion_lift": 0.1-0.5,
        "evidence": ["conv_id1"],
        "impact_score": 0.5-0.9
    }}
]

Focus on:
1. Points where interest was shown but not capitalized on
2. Questions that weren't answered proactively
3. Moments where follow-up could have helped
4. Signs of purchase intent that were ignored

Return 2-5 opportunities."""

        try:
            # Use Claude Code CLI instead of API
            patterns = await self.claude.prompt_json(prompt, max_tokens=2000)
            return self._validate_patterns(patterns)

        except Exception as e:
            logger.error("Failed to find missed opportunities", error=str(e))
            return []

    def _summarize_conversations(self, conversations: List[Dict], max_convs: int = 10) -> str:
        """Create concise summaries of conversations for analysis."""
        summaries = []

        for conv in conversations[:max_convs]:
            conv_id = str(conv.get('id', ''))[:8]
            score = conv.get('score', {})
            messages = conv.get('messages') or []

            # Get key stats
            customer_msgs = [m for m in messages if m.get('sender_type') == 'customer']

            summary = f"""
---
**Conv ID:** {conv_id}
**Customer:** {conv.get('name', 'Unknown')}
**Messages:** {len(messages)} total, {len(customer_msgs)} from customer
**Outcome:** {score.get('outcome', 'unknown')}
**Buying Signals:** {', '.join(score.get('buying_signals_detected', [])) or 'None detected'}
**Objections:** {', '.join(score.get('objections_raised', [])) or 'None'}
**Drop-off Point:** {score.get('drop_off_point', 'N/A')}
**What Went Wrong:** {score.get('what_went_wrong', 'N/A')}
**What Went Right:** {score.get('what_went_right', 'N/A')}

**Key Messages (last 15):**
{self._format_key_messages(messages[-15:])}
"""
            summaries.append(summary)

        return "\n".join(summaries)

    def _format_key_messages(self, messages: List[Dict]) -> str:
        """Format messages concisely."""
        lines = []
        for msg in messages:
            sender = msg.get('sender_type', 'unknown')
            content = str(msg.get('content', ''))[:200]
            symbol = "C" if sender == "customer" else "A"
            lines.append(f"  [{symbol}] {content}")
        return "\n".join(lines)

    def _validate_patterns(self, patterns: Any) -> List[Dict]:
        """Validate patterns from Claude CLI response."""
        if not patterns:
            return []

        # Handle case where patterns is a dict with a key containing the list
        if isinstance(patterns, dict):
            # Try common keys
            for key in ['patterns', 'insights', 'results']:
                if key in patterns and isinstance(patterns[key], list):
                    patterns = patterns[key]
                    break
            else:
                return []

        if not isinstance(patterns, list):
            return []

        validated = []
        for p in patterns:
            if not isinstance(p, dict):
                continue
            if not p.get('title') or not p.get('description'):
                continue

            # Ensure required fields
            try:
                validated.append({
                    "insight_type": p.get("insight_type", "pattern"),
                    "category": p.get("category", "general"),
                    "title": str(p.get("title", "Untitled"))[:100],
                    "description": str(p.get("description", ""))[:500],
                    "example_response": str(p.get("example_response", p.get("better_response", ""))),
                    "trigger": str(p.get("trigger", "")),
                    "evidence": list(p.get("evidence", []))[:5],
                    "impact_score": min(1.0, max(0.0, float(p.get("impact_score", 0.5))))
                })
            except (ValueError, TypeError) as e:
                logger.warning("Invalid pattern data", error=str(e))
                continue

        return validated
