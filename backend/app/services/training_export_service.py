"""
CarbonCraft AI System - Training Export Service

Exports data in formats suitable for Claude Projects (manual training mode).
Creates ready-to-use training packages for Claude Max users.

Features:
- Rich conversation export with automatic tagging
- All 10 analysis prompts from Manual Training Guide
- Complete training packages for Claude Projects
"""

from datetime import datetime, date
from io import BytesIO
from typing import Dict, List, Optional, Tuple, Any
import json
import re
import zipfile

import structlog
from sqlalchemy import desc, select, and_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.training import (
    ConversationOutcome,
    ExtractedPattern,
    PromptVersion,
    TrainingConversation,
)

logger = structlog.get_logger(__name__)


# =============================================================================
# CONVERSATION TAGGER - Automatic Tag Detection from Raw Text
# =============================================================================

class ConversationTagger:
    """
    Automatically tags conversations based on content analysis.
    Tags help Claude understand patterns faster.

    Works with raw WhatsApp export text format.
    """

    # Outcome tags (mutually exclusive - only one applies)
    OUTCOME_KEYWORDS = {
        "converted": [
            "payment done", "paid", "advance sent", "order placed",
            "booking confirm", "upi done", "paytm done", "gpay done",
            "transferred", "sent advance", "amount sent"
        ],
        "lost_price": [
            "mehenga", "mehnga", "expensive", "costly", "budget nahi",
            "itna costly", "kam karo", "discount", "offer do", "bahut jyada",
            "afford nahi", "price high", "too much"
        ],
        "lost_trust": [
            "scam", "fake", "fraud", "real hai", "legit hai",
            "bharosa nahi", "trust nahi", "dhoka", "cheat",
            "fake company", "reviews dikha", "proof do"
        ],
        "lost_confused": [
            "samjha nahi", "kya?", "matlab?", "confused", "clear nahi",
            "explain", "samjhao", "phir se", "again explain"
        ],
        "lost_delay": [
            "sochta hu", "sochti hu", "think about", "later",
            "baad mein", "next month", "salary aane do",
            "abhi nahi", "baad mein karunga", "will think"
        ],
        "lost_no_money": [
            "paise nahi", "money nahi", "budget nahi hai",
            "afford nahi", "paise khatam", "tight budget",
            "abhi nahi hai", "balance nahi"
        ]
    }

    # Behavior tags (can have multiple)
    BEHAVIOR_KEYWORDS = {
        "casual_tone": [
            "yaar", "bhai", "bro", "dude", "dost",
            "bata na", "bol na", "chal", "acha"
        ],
        "formal_tone": [
            "sir", "aap", "ji", "please", "kindly",
            "kripya", "dhanyavaad", "thank you sir"
        ],
        "frustrated": [
            "kya bakwas", "bekaar", "waste", "irritating",
            "boring", "time waste", "pagal", "😤", "🤬", "😡"
        ],
        "urgent": [
            "urgent", "jaldi", "tomorrow", "kal", "birthday",
            "gift", "asap", "fast", "emergency", "turant"
        ],
        "bulk_inquiry": [
            "bulk", "10 card", "multiple", "team", "office",
            "corporate", "company ke liye", "employees"
        ],
        "returning_customer": [
            "phir se", "again", "pehle bhi", "last time",
            "dobara", "ek aur", "another card"
        ]
    }

    # AI Issue tags (detected from patterns)
    AI_ISSUE_PATTERNS = {
        "ai_pushy": [
            "payment kar do", "jaldi karo", "offer khatam",
            "last chance", "aaj hi", "abhi kar do"
        ],
        "ai_too_long": [],  # Detected by response length
        "ai_too_formal": [
            "kripya", "aapko", "hamare", "sansthan"
        ]
    }

    @classmethod
    def tag_conversation(
        cls,
        raw_text: str,
        outcome: Optional[str] = None,
        order_value: Optional[float] = None
    ) -> Dict[str, Any]:
        """
        Analyze raw WhatsApp export and return tags.

        Args:
            raw_text: Raw WhatsApp conversation text
            outcome: Known outcome (converted, lost, pending)
            order_value: Order value if converted

        Returns:
            Dict with outcome_tags, behavior_tags, ai_issues, and detected_issues
        """
        tags = {
            "outcome": [],
            "behavior": [],
            "ai_issues": [],
            "detected_issues": []
        }

        raw_lower = raw_text.lower()

        # --- Parse messages from raw text ---
        customer_messages = []
        ai_messages = []

        # WhatsApp export format: [timestamp] sender: message
        # Try to identify customer vs business messages
        lines = raw_text.split('\n')
        for line in lines:
            line_lower = line.lower()
            # Skip empty lines and system messages
            if not line.strip() or 'created this group' in line_lower:
                continue

            # Try to identify sender
            if ': ' in line:
                # Extract content after first `: `
                parts = line.split(': ', 1)
                if len(parts) >= 2:
                    content = parts[1].strip()
                    # Heuristic: if sender contains business keywords, it's AI/agent
                    sender_part = parts[0].lower()
                    if any(kw in sender_part for kw in ['carboncraft', 'metal card', 'support', 'bot', 'ai']):
                        ai_messages.append(content)
                    else:
                        customer_messages.append(content)

        customer_text = ' '.join(customer_messages).lower()
        ai_text = ' '.join(ai_messages).lower()

        # --- Outcome Tags ---
        if outcome == "converted" or order_value:
            tags["outcome"].append("converted")
        else:
            # Detect from keywords
            for tag, keywords in cls.OUTCOME_KEYWORDS.items():
                if tag == "converted":
                    continue
                if any(kw in customer_text for kw in keywords):
                    tags["outcome"].append(tag)
                    break  # Only one outcome tag

            # Check for silent exit - if last significant content is from AI
            if not tags["outcome"]:
                # Count messages
                if len(ai_messages) > len(customer_messages):
                    tags["outcome"].append("lost_silent")
                else:
                    tags["outcome"].append("lost_unknown")

        # --- Behavior Tags ---
        for tag, keywords in cls.BEHAVIOR_KEYWORDS.items():
            if any(kw in customer_text for kw in keywords):
                tags["behavior"].append(tag)

        # --- AI Issue Tags ---

        # Check for loops (repeated AI responses)
        ai_unique = set(ai_messages)
        if len(ai_messages) - len(ai_unique) > 2:  # More than 2 duplicates
            tags["ai_issues"].append("ai_loop")
            tags["detected_issues"].append("AI repeated similar responses multiple times")

        # Check for incomplete responses
        for msg in ai_messages:
            if msg and len(msg) < 15:
                if '?' in msg or 'kya' in msg.lower():
                    tags["ai_issues"].append("ai_incomplete")
                    tags["detected_issues"].append(f"AI gave very short/unclear response: '{msg[:50]}'")
                    break

        # Check for tone mismatch
        customer_casual = any(kw in customer_text for kw in cls.BEHAVIOR_KEYWORDS["casual_tone"])
        ai_too_formal = any(kw in ai_text for kw in cls.AI_ISSUE_PATTERNS["ai_too_formal"])
        if customer_casual and ai_too_formal:
            tags["ai_issues"].append("ai_tone_mismatch")
            tags["detected_issues"].append("Customer used casual tone but AI was too formal")

        # Check for pushy behavior
        if any(kw in ai_text for kw in cls.AI_ISSUE_PATTERNS["ai_pushy"]):
            tags["ai_issues"].append("ai_pushy")
            tags["detected_issues"].append("AI was too pushy about payment/urgency")

        # Check for missed buying signals
        buying_signals = ["payment", "address", "delivery", "order karna", "book", "advance"]
        for signal in buying_signals:
            if signal in customer_text:
                # Check if AI's next response was generic
                signal_idx = customer_text.find(signal)
                # This is a simplified check
                if "bataiye" in ai_text or "kya chahiye" in ai_text:
                    tags["ai_issues"].append("ai_missed_signal")
                    tags["detected_issues"].append(f"AI may have missed buying signal: '{signal}'")
                    break

        # Check for very long AI responses
        for msg in ai_messages:
            if len(msg) > 500:
                tags["ai_issues"].append("ai_too_long")
                tags["detected_issues"].append("AI sent very long response (500+ chars)")
                break

        return tags

    @classmethod
    def get_tag_description(cls, tag: str) -> str:
        """Get human-readable description for a tag."""
        descriptions = {
            # Outcome
            "converted": "Customer placed order",
            "lost_price": "Lost due to price objection",
            "lost_trust": "Lost due to trust/scam concerns",
            "lost_confused": "Lost - customer got confused",
            "lost_delay": "Lost - customer said 'later'",
            "lost_no_money": "Lost - customer has no budget",
            "lost_silent": "Lost - customer went silent",
            "lost_unknown": "Lost - reason unknown",
            # Behavior
            "casual_tone": "Customer used casual language (yaar/bhai)",
            "formal_tone": "Customer used formal language (sir/aap)",
            "frustrated": "Customer showed frustration",
            "urgent": "Customer needed urgently",
            "bulk_inquiry": "Inquiry for multiple cards",
            "returning_customer": "Returning/repeat customer",
            # AI Issues
            "ai_loop": "AI got stuck repeating responses",
            "ai_incomplete": "AI gave incomplete/confusing response",
            "ai_tone_mismatch": "AI tone didn't match customer",
            "ai_pushy": "AI was too pushy",
            "ai_missed_signal": "AI missed buying signal",
            "ai_too_long": "AI response was too long"
        }
        return descriptions.get(tag, tag)


# =============================================================================
# ANALYSIS PROMPT GENERATOR - All 10 Prompts from Manual Training Guide
# =============================================================================

class AnalysisPromptGenerator:
    """
    Generates all 10 analysis prompts from the Manual Training Guide.

    Prompts:
    A. quick_analysis - Fast weekly insights (5 min)
    B. deep_analysis - Thorough pattern analysis (15 min)
    C. objection_audit - Price/trust/time objection focus (10 min)
    D. tone_calibration - Fix tone mismatches (10 min)
    E. closing_analysis - Improve close rate (10 min)
    F. full_rewrite - Complete prompt regeneration (15 min)
    G. incremental_update - Quick targeted fix (5 min)
    H. ab_test - Generate two approaches to test (10 min)
    I. validation - Pre-deploy prompt validation (5 min)
    J. performance_review - Weekly performance review (10 min)
    """

    PROMPTS = {
        # === PROMPT A: Quick Weekly Analysis ===
        "quick_analysis": {
            "name": "Quick Weekly Analysis",
            "time": "5 min",
            "description": "Fast insights for weekly routine - top issues and quick wins",
            "when_to_use": "Weekly routine, quick check",
            "prompt": """# QUICK ANALYSIS - CARBONCRAFT WEEKLY TRAINING

I've uploaded this week's WhatsApp conversations from my metal card business.

Scan through and give me:

1. **TOP 3 REASONS** customers didn't convert (be specific, quote examples)

2. **WORST AI RESPONSES** - Find 3 responses where AI clearly failed. Quote them exactly.

3. **MISSED OPPORTUNITIES** - Find 3 moments where customer showed buying intent but AI didn't capitalize

4. **QUICK WINS** - 3 simple changes that would immediately improve conversions

Keep it brief and actionable. I have 10 minutes to implement changes."""
        },

        # === PROMPT B: Deep Pattern Analysis ===
        "deep_analysis": {
            "name": "Deep Pattern Analysis",
            "time": "15 min",
            "description": "Thorough analysis of all conversation patterns",
            "when_to_use": "Monthly deep dive, after major issues",
            "prompt": """# DEEP PATTERN ANALYSIS - CARBONCRAFT AI TRAINING

Analyze the uploaded conversations and create a detailed breakdown:

## SECTION 1: CONVERSION PATTERNS
Look at conversations tagged [converted]. What did AI do RIGHT?
- What phrases worked?
- How did AI handle objections?
- What was the closing technique?
- How long did successful conversations take?

## SECTION 2: FAILURE PATTERNS
Look at conversations tagged [lost_*]. Categorize failures:

### Price Failures [lost_price]
- What exactly did customer say?
- How did AI respond?
- What should AI have said instead?

### Trust Failures [lost_trust]
- What triggered the doubt?
- Was AI's trust-building effective?
- What proof points were missing?

### Silent Exits [lost_silent]
- What was the last AI message before silence?
- Was it too pushy? Too passive?
- What follow-up could have worked?

### Confusion Exits [lost_confused]
- What confused the customer?
- Did AI recognize confusion?
- How could AI have simplified?

## SECTION 3: AI BEHAVIOR ISSUES
Find and quote examples of:
1. **Tone Mismatches** - Customer casual, AI formal (or vice versa)
2. **Incomplete Responses** - AI started but didn't finish thought
3. **Loop Situations** - Same exchange repeated
4. **Missed Signals** - Customer ready to buy, AI didn't close
5. **Over-Selling** - AI pushed when customer said stop

## SECTION 4: LANGUAGE ANALYSIS
- What % of customers use Hindi vs Hinglish vs English?
- What casual words do customers use? (yaar, bhai, bro, etc.)
- What formal words do customers use? (sir, aap, etc.)
- Is AI matching these correctly?

## SECTION 5: RECOMMENDED PROMPT CHANGES
Based on ALL the above, give me:
1. New patterns to ADD to the prompt
2. Existing patterns to MODIFY
3. "NEVER DO" rules to ADD
4. Example responses to REPLACE

Format each recommendation as:
- ISSUE: [what's happening]
- EXAMPLE: [quote from conversation]
- FIX: [exact text to add/change in prompt]"""
        },

        # === PROMPT C: Objection Handling Audit ===
        "objection_audit": {
            "name": "Objection Handling Audit",
            "time": "10 min",
            "description": "Deep dive on price, trust, time, money objections",
            "when_to_use": "When objection handling is failing, high lost_price rate",
            "prompt": """# OBJECTION HANDLING AUDIT

Focus ONLY on objection moments in the conversations.

## PRICE OBJECTIONS
Find every instance where customer said anything about price being high.

For each one, create a table:

| Customer Said | AI Responded | Result | Better Response |
|---------------|--------------|--------|-----------------|
| "mehenga hai" | "Sir ₹500 discount..." | Lost | "..." |

Then identify:
- Is AI offering discount too quickly?
- Is AI showing VALUE before discount?
- Is AI differentiating "expensive" from "no money"?

## TRUST OBJECTIONS
Same analysis for trust/scam concerns:
| Customer Said | AI Responded | Result | Better Response |

## TIME OBJECTIONS
Same analysis for "sochta hu" / "baad mein" responses:
| Customer Said | AI Responded | Result | Better Response |

## MONEY OBJECTIONS
Same analysis for "paise nahi hai" / "budget nahi hai" responses.
NOTE: This is DIFFERENT from "mehenga hai" - needs different handling!
| Customer Said | AI Responded | Result | Better Response |

## FINAL OUTPUT
Give me 4 REWRITTEN objection handlers (one for each type) that I can directly paste into my prompt.
Each should be:
- Under 100 words
- In Hinglish
- Include <think> reasoning
- Have example customer triggers"""
        },

        # === PROMPT D: Tone & Language Calibration ===
        "tone_calibration": {
            "name": "Tone & Language Calibration",
            "time": "10 min",
            "description": "Fix tone mismatches between AI and customers",
            "when_to_use": "When customers seem disconnected, tone complaints",
            "prompt": """# TONE & LANGUAGE CALIBRATION

I need my AI to perfectly mirror customer's communication style.

## ANALYSIS NEEDED

### 1. CUSTOMER LANGUAGE PATTERNS
From the conversations, extract:
- Most common greeting styles
- Casual phrases used (yaar, bhai, bro, etc.)
- Formal phrases used (sir, aap, ji, etc.)
- Typical message lengths
- Emoji usage patterns

### 2. AI vs CUSTOMER COMPARISON
For each conversation, rate:
- Tone match: 1-5 (1=complete mismatch, 5=perfect match)
- Formality match: 1-5
- Energy match: 1-5 (enthusiastic vs chill)

### 3. WORST MISMATCHES
Find 5 worst tone mismatches. Show:
- Customer's style
- AI's response
- Why it's a mismatch
- How AI should have responded

### 4. LANGUAGE RULES
Create specific rules like:
- "If customer uses 'yaar' → AI should use 'bhai' not 'sir ji'"
- "If customer sends single word → AI should send short reply not paragraph"
- etc.

Give me 10 such rules I can add to my prompt."""
        },

        # === PROMPT E: Closing Technique Analysis ===
        "closing_analysis": {
            "name": "Closing Technique Analysis",
            "time": "10 min",
            "description": "When conversations go well but don't convert",
            "when_to_use": "Good conversations but low conversion, missed closing signals",
            "prompt": """# CLOSING TECHNIQUE ANALYSIS

Many conversations go well but don't convert. Analyze the CLOSING moments.

## FIND THE PIVOT POINTS
In each conversation, identify the exact message where:
- Customer showed buying intent (asked payment/delivery/address)
- OR customer started disengaging

## SUCCESSFUL CLOSES
From [converted] conversations:
- What did AI say to get commitment?
- How did AI transition from chat to order?
- What was the final push?

## FAILED CLOSES
From [lost_*] conversations where customer showed interest but left:
- What killed the momentum?
- Was AI too slow to close?
- Was AI too fast/pushy?
- Did AI miss the buying signal?

## CLOSING SCRIPTS
Write 5 closing variations for different situations:

1. **Eager Customer Close** (customer asking payment details)
2. **Hesitant Customer Close** (customer interested but unsure)
3. **Price-Conscious Close** (customer likes but thinks expensive)
4. **Urgent Customer Close** (customer needs fast delivery)
5. **Returning Customer Close** (customer ordered before)

Each script should be 2-3 messages max, ready to paste into prompt."""
        },

        # === PROMPT F: Full Prompt Rewrite ===
        "full_rewrite": {
            "name": "Generate New System Prompt",
            "time": "15 min",
            "description": "Complete prompt regeneration based on analysis",
            "when_to_use": "Major prompt overhaul, after comprehensive analysis",
            "prompt": """# GENERATE IMPROVED SYSTEM PROMPT

Based on all the analysis we've done, create an improved version of my AI prompt.

## CURRENT PROMPT
[SYSTEM_PROMPT_PLACEHOLDER]

## REQUIREMENTS FOR NEW PROMPT

1. **Structure**: Keep the same overall structure (sections, format)

2. **Add These**:
   - New patterns for situations that failed
   - New "NEVER DO" rules based on failures
   - Better objection handlers
   - Tone matching rules

3. **Remove/Modify**:
   - Any patterns that aren't working
   - Responses that are too formal/robotic
   - Anything causing loops or confusion

4. **Constraints**:
   - Maximum 3000 tokens (Sarvam-M limit)
   - Must work with Think Mode (<think> tags)
   - Hindi/Hinglish primary, English when customer uses it

5. **Version**: Increment to next version

## OUTPUT FORMAT

Give me the COMPLETE updated prompt that I can directly copy-paste.
Mark changed sections with "// NEW" or "// UPDATED" comments.

Also provide:
- VERSION: New version number
- CHANGELOG: What changed and why (bullet points)
- TEST CASES: 5 messages to test with expected responses"""
        },

        # === PROMPT G: Incremental Update ===
        "incremental_update": {
            "name": "Quick Prompt Patch",
            "time": "5 min",
            "description": "Small targeted fix for specific issue",
            "when_to_use": "Single issue to fix, quick patch needed",
            "prompt": """# QUICK PROMPT UPDATE

I need to add a specific fix to my current prompt WITHOUT rewriting everything.

## CURRENT PROMPT
[SYSTEM_PROMPT_PLACEHOLDER]

## ISSUE TO FIX
Based on the conversations I uploaded, identify the SINGLE biggest issue causing failures.

## WHAT I NEED
1. Exact text to ADD to the prompt
2. WHERE to add it (which section)
3. Any text to REMOVE or MODIFY

Keep changes minimal. Only fix the most critical issue.
Give me copy-paste ready text."""
        },

        # === PROMPT H: A/B Test Generator ===
        "ab_test": {
            "name": "A/B Test Prompt Generation",
            "time": "10 min",
            "description": "Generate two approaches to test against each other",
            "when_to_use": "Uncertain which approach works better, testing new strategies",
            "prompt": """# GENERATE A/B TEST VARIATIONS

I want to test two different approaches based on the failures in these conversations.

## IDENTIFY THE KEY ISSUE
What's the main thing causing failures?

## GENERATE TWO VARIATIONS

### VARIATION A: [Name this approach]
- Philosophy: [e.g., "More empathetic, slower close"]
- Changes to prompt: [specific text]
- Expected behavior: [how AI should respond differently]

### VARIATION B: [Name this approach]
- Philosophy: [e.g., "More direct, faster close"]
- Changes to prompt: [specific text]
- Expected behavior: [how AI should respond differently]

## TESTING CRITERIA
- How many conversations needed for each? (suggest minimum)
- What specific metrics to compare?
- How to decide the winner?

Give me both variations as copy-paste ready prompt sections."""
        },

        # === PROMPT I: Validation ===
        "validation": {
            "name": "Pre-Deploy Validation",
            "time": "5 min",
            "description": "Validate prompt before deploying to production",
            "when_to_use": "Before deploying any new prompt version",
            "prompt": """# VALIDATE NEW PROMPT

I've created/updated my AI prompt. Before I deploy it, validate it.

## NEW/UPDATED PROMPT
[SYSTEM_PROMPT_PLACEHOLDER]

## CHECK FOR

1. **Completeness**: Does it handle all common situations?
   - Greeting ✓/✗
   - Price inquiry ✓/✗
   - Product questions ✓/✗
   - Objections (price, trust, time, money) ✓/✗
   - Closing ✓/✗
   - Confusion handling ✓/✗

2. **Consistency**: Are tone guidelines consistent throughout?

3. **Contradictions**: Any rules that contradict each other?

4. **Token Count**: Is it under 3000 tokens? (estimate)

5. **Think Mode**: Are <think> examples properly formatted?

## SIMULATE RESPONSES
Act as this AI and respond to these test messages:
1. "hi"
2. "price?"
3. "bohot mehenga hai bhai"
4. "kya?"
5. "paise nahi hai abhi"
6. "scam hai kya"
7. "payment kaise karu"

For each, show the <think> process and final response.

## FINAL VERDICT
- Ready to deploy? ✅ YES / ❌ NO
- If NO, what specific issues need fixing?"""
        },

        # === PROMPT J: Performance Review ===
        "performance_review": {
            "name": "Weekly Performance Review",
            "time": "10 min",
            "description": "Compare this week's performance to baseline",
            "when_to_use": "End of week review, tracking improvement",
            "prompt": """# WEEKLY PERFORMANCE REVIEW

Analyze this week's performance based on uploaded conversations.

## FROM THE UPLOADED CONVERSATIONS, CALCULATE:

1. **Conversion Rate**: Converted / Total conversations
2. **Avg Conversation Length**: Messages before outcome
3. **Common Issues**: Frequency of each [ai_*] tag
4. **Loss Reasons**: Breakdown of [lost_*] tags

## PATTERN ANALYSIS

### What's Working
- Which AI responses led to conversions?
- What patterns show high success?

### What's Failing
- Most common failure point?
- What triggers customer exit?

## TRENDS

If this is not the first week:
- What improved compared to baseline?
- What got worse?
- What stayed same?

## RECOMMENDATIONS

Based on this analysis:
1. **Keep Doing**: [what's working]
2. **Stop Doing**: [what's failing]
3. **Start Doing**: [new approaches to try]

## NEXT WEEK FOCUS
Top 3 priorities for next training session:
1. [Priority #1]
2. [Priority #2]
3. [Priority #3]"""
        },

        # === Legacy prompts (for backwards compatibility) ===
        "full_analysis": {
            "name": "Full Analysis (Legacy)",
            "time": "15 min",
            "description": "Original comprehensive analysis prompt",
            "when_to_use": "Legacy - use deep_analysis instead",
            "prompt": None  # Will be populated by _get_full_analysis_prompt()
        },
        "price_focus": {
            "name": "Price Focus (Legacy)",
            "time": "10 min",
            "description": "Original price objection prompt",
            "when_to_use": "Legacy - use objection_audit instead",
            "prompt": None
        },
        "trust_focus": {
            "name": "Trust Focus (Legacy)",
            "time": "10 min",
            "description": "Original trust building prompt",
            "when_to_use": "Legacy - use objection_audit instead",
            "prompt": None
        },
        "closing_focus": {
            "name": "Closing Focus (Legacy)",
            "time": "10 min",
            "description": "Original closing techniques prompt",
            "when_to_use": "Legacy - use closing_analysis instead",
            "prompt": None
        },
        "language_patterns": {
            "name": "Language Patterns (Legacy)",
            "time": "10 min",
            "description": "Original language analysis prompt",
            "when_to_use": "Legacy - use tone_calibration instead",
            "prompt": None
        }
    }

    @classmethod
    def get_prompt(
        cls,
        prompt_type: str,
        current_prompt: Optional[str] = None,
    ) -> Dict[str, Any]:
        """
        Get a specific prompt with optional context insertion.

        Args:
            prompt_type: One of the prompt types (quick_analysis, deep_analysis, etc.)
            current_prompt: Current system prompt to insert into placeholders

        Returns:
            Dict with name, time, description, when_to_use, prompt
        """
        if prompt_type not in cls.PROMPTS:
            raise ValueError(f"Unknown prompt type: {prompt_type}. Available: {list(cls.PROMPTS.keys())}")

        prompt_data = cls.PROMPTS[prompt_type].copy()
        prompt_text = prompt_data.get("prompt")

        # Handle legacy prompts that need to be generated
        if prompt_text is None:
            # This will be handled by the service class
            prompt_data["is_legacy"] = True
            return prompt_data

        # Insert current prompt if placeholder exists
        if current_prompt and "[SYSTEM_PROMPT_PLACEHOLDER]" in prompt_text:
            prompt_text = prompt_text.replace(
                "[SYSTEM_PROMPT_PLACEHOLDER]",
                f"```\n{current_prompt}\n```"
            )

        prompt_data["prompt"] = prompt_text
        return prompt_data

    @classmethod
    def list_prompts(cls, include_legacy: bool = False) -> List[Dict[str, str]]:
        """
        List all available prompts with metadata.

        Args:
            include_legacy: Whether to include legacy prompts

        Returns:
            List of prompt info dicts
        """
        prompts = []
        legacy_types = {"full_analysis", "price_focus", "trust_focus", "closing_focus", "language_patterns"}

        for key, value in cls.PROMPTS.items():
            if key in legacy_types and not include_legacy:
                continue

            prompts.append({
                "type": key,
                "name": value["name"],
                "time": value["time"],
                "description": value["description"],
                "when_to_use": value.get("when_to_use", ""),
                "is_legacy": key in legacy_types
            })

        return prompts

    @classmethod
    def get_recommended_prompt(cls, issue_type: str) -> str:
        """
        Get recommended prompt type based on the issue.

        Args:
            issue_type: Type of issue (price, trust, tone, closing, loop, general)

        Returns:
            Recommended prompt type
        """
        recommendations = {
            "price": "objection_audit",
            "trust": "objection_audit",
            "tone": "tone_calibration",
            "closing": "closing_analysis",
            "loop": "deep_analysis",
            "confusion": "tone_calibration",
            "general": "quick_analysis",
            "major": "full_rewrite",
            "quick": "incremental_update",
            "test": "ab_test",
            "validate": "validation",
            "review": "performance_review"
        }
        return recommendations.get(issue_type, "quick_analysis")


class TrainingExportService:
    """
    Service for exporting training data in formats suitable for Claude Projects.

    Supports:
    - Exporting conversations as individual text files
    - Generating analysis prompts for different focuses
    - Creating complete training packages (ZIP)
    """

    def __init__(self, db: AsyncSession):
        self.db = db

    async def export_conversations_for_training(
        self,
        converted_only: bool = True,
        date_range: Optional[Tuple[date, date]] = None,
        min_messages: int = 5,
        limit: int = 100
    ) -> List[Dict]:
        """
        Export conversations suitable for training.

        Args:
            converted_only: Only include successful conversions
            date_range: (start_date, end_date) tuple
            min_messages: Minimum message count to include
            limit: Maximum conversations to export

        Returns:
            List of conversation dicts with messages
        """
        query = select(TrainingConversation).where(
            TrainingConversation.message_count >= min_messages
        )

        if converted_only:
            query = query.where(
                TrainingConversation.outcome == ConversationOutcome.CONVERTED
            )

        if date_range:
            start_date, end_date = date_range
            query = query.where(
                and_(
                    TrainingConversation.first_message_at >= start_date,
                    TrainingConversation.last_message_at <= end_date
                )
            )

        query = query.order_by(desc(TrainingConversation.created_at)).limit(limit)

        result = await self.db.execute(query)
        conversations = result.scalars().all()

        exported = []
        for conv in conversations:
            exported.append({
                "id": str(conv.id),
                "phone": conv.customer_phone or "Unknown",
                "message_count": conv.message_count,
                "outcome": conv.outcome.value if conv.outcome else "unknown",
                "date_range_start": conv.first_message_at.isoformat() if conv.first_message_at else None,
                "date_range_end": conv.last_message_at.isoformat() if conv.last_message_at else None,
                "raw_text": conv.raw_content,
            })

        logger.info(
            "Exported conversations for training",
            count=len(exported),
            converted_only=converted_only
        )

        return exported

    def format_conversation_for_claude(
        self,
        conversation: Dict,
        include_tags: bool = True,
        index: int = 0
    ) -> str:
        """
        Format a conversation for Claude Project upload with rich metadata.

        Output format suitable for analysis with automatic tagging.

        Args:
            conversation: Conversation dict with raw_text, outcome, etc.
            include_tags: Whether to auto-detect and include tags
            index: Conversation index for numbering

        Returns:
            Formatted string with rich metadata
        """
        lines = []
        raw_text = conversation.get('raw_text', '')
        outcome = conversation.get('outcome', 'unknown')
        order_value = conversation.get('order_value')

        # Get tags
        tags = {}
        if include_tags and raw_text:
            tags = ConversationTagger.tag_conversation(
                raw_text=raw_text,
                outcome=outcome,
                order_value=order_value
            )

        # Calculate duration from raw text (if timestamps available)
        duration_str = self._calculate_duration_from_text(raw_text)

        # Count messages from raw text
        msg_count = conversation.get('message_count', 0)
        if not msg_count and raw_text:
            msg_count = len([l for l in raw_text.split('\n') if ': ' in l and l.strip()])

        # --- Header ---
        lines.append("━" * 60)
        lines.append(f"CONVERSATION #{index + 1}")
        lines.append("━" * 60)

        # --- Metadata ---
        lines.append(f"ID: {conversation.get('id', 'Unknown')}")

        if conversation.get('date_range_start'):
            lines.append(f"Date: {conversation['date_range_start']}")

        lines.append(f"Duration: {duration_str}")
        lines.append(f"Messages: {msg_count}")

        # --- Outcome with emoji ---
        outcome_emoji = "✅" if outcome == "converted" else "❌"
        lines.append(f"Outcome: {outcome_emoji} {outcome.upper()}")

        # --- Order value if converted ---
        if order_value:
            lines.append(f"Order Value: ₹{order_value:,.0f}")

        # --- Customer Profile ---
        lines.append("")
        lines.append("Customer Profile:")
        lines.append(f"  Phone: {conversation.get('phone', 'Unknown')}")
        lines.append(f"  Name: {conversation.get('customer_name', 'Not provided')}")
        lines.append(f"  City: {conversation.get('city', 'Unknown')}")

        # --- Tags ---
        if tags:
            all_tags = []
            all_tags.extend(tags.get("outcome", []))
            all_tags.extend(tags.get("behavior", []))
            all_tags.extend(tags.get("ai_issues", []))

            if all_tags:
                lines.append("")
                lines.append(f"Tags: {' '.join([f'[{t}]' for t in all_tags])}")

            # Detected issues
            detected = tags.get("detected_issues", [])
            if detected:
                lines.append("")
                lines.append("DETECTED ISSUES:")
                for issue in detected[:3]:  # Limit to 3 issues
                    lines.append(f"  ⚠️ {issue}")

        # --- Separator before messages ---
        lines.append("")
        lines.append("─" * 60)
        lines.append("[CONVERSATION]")
        lines.append("─" * 60)
        lines.append("")

        # --- Messages (raw text) ---
        lines.append(raw_text)

        # --- Ending indicator ---
        lines.append("")
        if outcome == "converted":
            lines.append(">>> ORDER PLACED ✅ <<<")
        else:
            lines.append(">>> CONVERSATION ENDED - NO ORDER <<<")

        lines.append("")
        lines.append("=" * 60)
        lines.append("")

        return "\n".join(lines)

    def _calculate_duration_from_text(self, raw_text: str) -> str:
        """
        Try to calculate conversation duration from WhatsApp timestamps.

        Returns:
            Duration string like "45 minutes" or "Unknown"
        """
        import re
        from datetime import datetime as dt

        # WhatsApp timestamp patterns
        # Format: [12/31/24, 10:30:45 AM] or 31/12/2024, 10:30 -
        patterns = [
            r'\[?(\d{1,2}/\d{1,2}/\d{2,4}),?\s*(\d{1,2}:\d{2}(?::\d{2})?\s*(?:AM|PM)?)\]?',
            r'(\d{1,2}/\d{1,2}/\d{2,4}),?\s*(\d{1,2}:\d{2})',
        ]

        timestamps = []
        for pattern in patterns:
            matches = re.findall(pattern, raw_text, re.IGNORECASE)
            if matches:
                for match in matches:
                    try:
                        # Try to parse various formats
                        date_str = match[0]
                        time_str = match[1].strip()

                        # Normalize date format
                        for fmt in ['%m/%d/%y', '%d/%m/%y', '%m/%d/%Y', '%d/%m/%Y']:
                            try:
                                parsed_date = dt.strptime(date_str, fmt)
                                break
                            except ValueError:
                                continue
                        else:
                            continue

                        # Try to parse time
                        for fmt in ['%I:%M:%S %p', '%I:%M %p', '%H:%M:%S', '%H:%M']:
                            try:
                                parsed_time = dt.strptime(time_str.upper(), fmt)
                                combined = parsed_date.replace(
                                    hour=parsed_time.hour,
                                    minute=parsed_time.minute
                                )
                                timestamps.append(combined)
                                break
                            except ValueError:
                                continue
                    except Exception:
                        continue
                break  # Use first matching pattern

        if len(timestamps) >= 2:
            timestamps.sort()
            duration = timestamps[-1] - timestamps[0]
            total_minutes = int(duration.total_seconds() / 60)

            if total_minutes < 60:
                return f"{total_minutes} minutes"
            elif total_minutes < 1440:  # Less than a day
                hours = total_minutes // 60
                mins = total_minutes % 60
                return f"{hours}h {mins}m"
            else:
                days = total_minutes // 1440
                return f"{days} days"

        return "Unknown"

    async def export_as_claude_project_files(
        self,
        conversations: List[Dict]
    ) -> BytesIO:
        """
        Create ZIP file with individual .txt files for each conversation.
        """
        zip_buffer = BytesIO()

        with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zf:
            for i, conv in enumerate(conversations):
                phone = conv.get('phone', 'Unknown').replace('+', '').replace(' ', '')
                outcome = conv.get('outcome', 'unknown')
                filename = f"conversation_{i+1:03d}_{phone}_{outcome}.txt"
                content = self.format_conversation_for_claude(conv)
                zf.writestr(f"conversations/{filename}", content)

        zip_buffer.seek(0)
        return zip_buffer

    async def export_current_system_prompt(self) -> Dict:
        """
        Get current active system prompt with metadata.
        """
        result = await self.db.execute(
            select(PromptVersion)
            .where(PromptVersion.is_active == True)
            .limit(1)
        )
        prompt = result.scalar_one_or_none()

        if not prompt:
            return {
                "version": "0.0.0",
                "content": "No active system prompt found.",
                "created_at": None,
                "token_count": 0
            }

        content = prompt.system_prompt or ""
        token_count = len(content) // 4  # Rough estimate

        return {
            "version": prompt.version,
            "content": content,
            "created_at": prompt.created_at.isoformat() if prompt.created_at else None,
            "token_count": token_count,
            "conversations_handled": prompt.conversations_handled or 0,
            "conversion_rate": prompt.conversion_rate
        }

    async def export_patterns_summary(self) -> str:
        """
        Export top patterns with success rates.
        """
        result = await self.db.execute(
            select(ExtractedPattern)
            .where(ExtractedPattern.is_active == True)
            .order_by(desc(ExtractedPattern.success_rate))
            .limit(20)
        )
        patterns = result.scalars().all()

        lines = []
        lines.append("# Extracted Patterns Summary")
        lines.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M')}")
        lines.append("")
        lines.append("## Top Performing Patterns")
        lines.append("")

        for i, pattern in enumerate(patterns, 1):
            success_pct = (pattern.success_rate or 0) * 100
            lines.append(f"### {i}. {pattern.pattern_name}")
            lines.append(f"- Type: {pattern.pattern_type}")
            lines.append(f"- Success Rate: {success_pct:.0f}%")
            lines.append(f"- Frequency: {pattern.times_observed or 0} occurrences")

            if pattern.description:
                lines.append(f"- Description: {pattern.description}")

            # Show example exchange if available
            if pattern.example_exchange:
                lines.append("- Example:")
                example = pattern.example_exchange
                if isinstance(example, dict):
                    if example.get('customer_message'):
                        lines.append(f"  - Customer: {example['customer_message'][:100]}")
                    if example.get('business_response'):
                        lines.append(f"  - AI: {example['business_response'][:100]}")

            lines.append("")

        return "\n".join(lines)

    async def generate_analysis_prompt(
        self,
        prompt_type: str = "quick_analysis",
        include_current_prompt: bool = True,
    ) -> Dict[str, Any]:
        """
        Generate ready-to-paste analysis prompt for Claude Project.

        Args:
            prompt_type: One of the 10+ prompt types from AnalysisPromptGenerator
            include_current_prompt: Whether to inject current prompt into placeholders

        Returns:
            Dict with prompt metadata and content
        """
        current_prompt = None
        if include_current_prompt:
            prompt_data = await self.export_current_system_prompt()
            current_prompt = prompt_data.get("content")

        # Handle legacy prompt types
        legacy_prompts = {
            "full_analysis": self._get_full_analysis_prompt(),
            "price_focus": self._get_price_focus_prompt(),
            "trust_focus": self._get_trust_focus_prompt(),
            "closing_focus": self._get_closing_focus_prompt(),
            "language_patterns": self._get_language_patterns_prompt(),
        }

        if prompt_type in legacy_prompts:
            return {
                "type": prompt_type,
                "name": f"{prompt_type.replace('_', ' ').title()} (Legacy)",
                "time": "15 min",
                "description": "Legacy analysis prompt",
                "prompt": legacy_prompts[prompt_type],
                "is_legacy": True
            }

        # Use new AnalysisPromptGenerator
        return AnalysisPromptGenerator.get_prompt(prompt_type, current_prompt)

    def list_analysis_prompts(self, include_legacy: bool = False) -> List[Dict[str, str]]:
        """
        List all available analysis prompts.

        Args:
            include_legacy: Whether to include legacy prompts

        Returns:
            List of prompt metadata
        """
        return AnalysisPromptGenerator.list_prompts(include_legacy=include_legacy)

    def get_recommended_prompt(self, issue_type: str) -> str:
        """
        Get recommended prompt type based on the issue.

        Args:
            issue_type: Type of issue (price, trust, tone, closing, loop, general)

        Returns:
            Recommended prompt type
        """
        return AnalysisPromptGenerator.get_recommended_prompt(issue_type)

    def _get_full_analysis_prompt(self) -> str:
        return '''# CarbonCraft Sales Conversation Analysis & System Prompt Generation

## TASK OVERVIEW
Analyze ALL uploaded WhatsApp chat files to create the most effective system prompt for our Sarvam-M AI sales assistant.

## PHASE 1: DEEP CONVERSATION ANALYSIS

Read through every uploaded chat file and extract:

### A. Customer Journey Mapping
For each conversation, identify:
1. **Entry Point**: How did the conversation start?
2. **Initial Intent**: What did they want to know first?
3. **Objections Raised**: What concerns did they express?
4. **Decision Trigger**: What made them decide to buy?
5. **Conversion Point**: Exact message where they committed

### B. Trigger Phrase Extraction
Extract EXACT phrases customers used, categorized by:

| Category | Hindi | Romanized Hindi | Hinglish | English |
|----------|-------|-----------------|----------|---------|
| Price Concern | | | | |
| Trust Issues | | | | |
| Ready to Buy | | | | |
| Negotiation | | | | |

### C. Winning Response Patterns
For each successful response:
- Customer message before
- Agent response
- Why it worked
- Customer's positive follow-up

### D. Language Analysis
- Response length that works best
- Hindi/English/Hinglish mix ratio
- Emoji usage patterns
- Formality level (sir/bhai)

## PHASE 2: PATTERN SYNTHESIS

### Top 12 Conversion-Critical Patterns
Rank by impact, including:
1. Pattern name + success indicator
2. Multi-language trigger phrases
3. Thinking steps (English)
4. Response template (Hinglish)
5. Psychology of why it works

## PHASE 3: SARVAM-M OPTIMIZED SYSTEM PROMPT

Create complete prompt with:
1. ROLE DEFINITION (100 tokens)
2. PRODUCT KNOWLEDGE (300 tokens)
3. SAFETY RULES (100 tokens)
4. THINK PROTOCOL (150 tokens)
5. HIGH-IMPACT PATTERNS (1500 tokens) - Top 12 with Think mode
6. CONVERSATION FLOW (200 tokens)
7. ESCALATION RULES (100 tokens)

### Pattern Format:
```
[PATTERN NAME] (Think: LOW/MEDIUM/HIGH)
Triggers: [multi-language trigger phrases]
<think>[English reasoning steps]</think>
"[Hinglish response template]"
```

### Token Budget: Under 2,500 tokens total

## DELIVERABLES
1. Executive Summary - Key findings
2. Pattern Library - All patterns with examples
3. Final System Prompt - Ready to use, <2500 tokens
4. Testing Scenarios - 10 sample messages with expected responses

Begin analysis now. Work through systematically.'''

    def _get_price_focus_prompt(self) -> str:
        return '''# CarbonCraft Price Objection Analysis

## FOCUS
Deep analysis of how price objections are handled in successful conversions.

## EXTRACT FROM CONVERSATIONS

### 1. Price Objection Variations
Find all ways customers express price concerns:
- Direct: "too expensive", "mehenga hai"
- Indirect: "budget tight hai", "sochna padega"
- Comparison: "Amazon pe sasta hai"
- Negotiation: "2500 final", "discount do"

### 2. Successful Counter-Responses
For each objection type, find responses that led to conversion:
- Exact response used
- Customer's next message
- How many more messages to conversion

### 3. Discount Patterns
- When is discount offered?
- How much discount works?
- "Employee coupon" technique effectiveness
- When to hold firm?

### 4. Value Reframing
- How is value communicated?
- Lifetime vs one-time framing
- Quality justification language

## OUTPUT
Enhanced Price Objection pattern with:
- 10+ trigger phrase variations (Hindi/English/Hinglish)
- 3 response strategies (value, discount, alternative)
- Follow-up responses for persistence
- Psychology notes on what works and why'''

    def _get_trust_focus_prompt(self) -> str:
        return '''# CarbonCraft Trust Building Analysis

## FOCUS
Deep analysis of trust-building patterns in successful conversions.

## EXTRACT FROM CONVERSATIONS

### 1. Trust Concern Variations
Find all ways customers express trust concerns:
- Fraud fear: "scam toh nahi", "fake hai kya"
- Legitimacy: "company real hai?", "GST number"
- Social proof: "reviews dikha do", "customer photos"
- Safety: "card safe rahega?", "data secure?"

### 2. Successful Trust Responses
For each concern type, find responses that worked:
- Exact response used
- What evidence was provided
- Customer's reaction

### 3. Proactive Trust Building
- When is trust info volunteered without asking?
- What order of credentials works best?
- GST, photos, visit offer - which combo?

## OUTPUT
Enhanced Trust Building pattern with:
- 10+ trigger phrase variations
- Tiered response strategy (light→heavy proof)
- Evidence presentation sequence
- Language that builds confidence without being defensive'''

    def _get_closing_focus_prompt(self) -> str:
        return '''# CarbonCraft Closing Techniques Analysis

## FOCUS
Deep analysis of closing techniques in successful conversions.

## EXTRACT FROM CONVERSATIONS

### 1. Closing Signals
Find phrases indicating readiness to buy:
- Direct: "order kar do", "ready hun"
- Indirect: "kitne din mein aayega?"
- Questions about payment process

### 2. Successful Closing Sequences
For each conversion:
- Last 5 messages before commitment
- What trigger led to the close
- How was payment requested?

### 3. Lost Close Recovery
- What happens when customer hesitates at closing?
- Successful recovery techniques
- When to push vs when to wait

## OUTPUT
Enhanced Closing pattern with:
- Closing signal detection triggers
- Soft close vs hard close techniques
- Payment request language that works
- Follow-up timing for non-closes'''

    def _get_language_patterns_prompt(self) -> str:
        return '''# CarbonCraft Language Pattern Analysis

## FOCUS
Deep analysis of language usage in successful vs unsuccessful conversations.

## EXTRACT FROM CONVERSATIONS

### 1. Language Distribution
For successful conversations:
- % Hindi (Devanagari)
- % Romanized Hindi
- % English
- % Code-mixed (Hinglish)

### 2. Response Length Analysis
- Average word count of agent responses
- Optimal length for different query types
- When long responses work vs hurt

### 3. Tone & Formality
- "Aap" vs "Tum" usage
- "Sir" vs "Bhai" usage
- Emoji frequency and types
- Exclamation marks usage

### 4. Mirroring Analysis
- Do successful agents mirror customer language?
- How quickly do they adapt to customer's style?

## OUTPUT
Language guidelines including:
- Optimal response lengths by query type
- Formality level recommendations
- Code-mixing ratio that works
- Tone adaptation rules'''

    async def create_training_package(self) -> BytesIO:
        """
        Create complete training package ZIP with all 10 analysis prompts.
        """
        # Get all data
        conversations = await self.export_conversations_for_training(
            converted_only=False,
            limit=100
        )
        current_prompt = await self.export_current_system_prompt()
        patterns_summary = await self.export_patterns_summary()

        zip_buffer = BytesIO()

        # Collect tags for statistics header
        all_tags_stats = {
            "outcome": {},
            "behavior": {},
            "ai_issues": {}
        }

        with zipfile.ZipFile(zip_buffer, 'w', zipfile.ZIP_DEFLATED) as zf:
            # Conversations with rich formatting
            for i, conv in enumerate(conversations):
                phone = conv.get('phone', 'Unknown').replace('+', '').replace(' ', '')
                outcome = conv.get('outcome', 'unknown')

                # Get tags for this conversation
                raw_text = conv.get('raw_text', '')
                tags = ConversationTagger.tag_conversation(raw_text, outcome) if raw_text else {}

                # Collect stats
                for tag_type in ['outcome', 'behavior', 'ai_issues']:
                    for tag in tags.get(tag_type, []):
                        all_tags_stats[tag_type][tag] = all_tags_stats[tag_type].get(tag, 0) + 1

                # Build filename with primary tags
                primary_tag = tags.get('outcome', ['unknown'])[0] if tags.get('outcome') else outcome
                filename = f"conversation_{i+1:03d}_{phone}_{primary_tag}.txt"

                # Format with rich metadata
                content = self.format_conversation_for_claude(conv, include_tags=True, index=i)
                zf.writestr(f"conversations/{filename}", content)

            # Export statistics file
            stats_content = self._create_export_stats(conversations, all_tags_stats)
            zf.writestr("STATISTICS.txt", stats_content)

            # Current prompt
            prompt_content = f"""# Current System Prompt
Version: {current_prompt['version']}
Created: {current_prompt['created_at']}
Token Count: ~{current_prompt['token_count']}
Conversations Handled: {current_prompt.get('conversations_handled', 0)}

---

{current_prompt['content']}
"""
            zf.writestr("current_prompt.txt", prompt_content)

            # Patterns summary
            zf.writestr("patterns_summary.txt", patterns_summary)

            # ============================================================
            # All 10 Analysis Prompts from Manual Training Guide
            # ============================================================

            # Get all prompts with current prompt injected
            all_prompts = AnalysisPromptGenerator.list_prompts(include_legacy=False)

            for prompt_info in all_prompts:
                prompt_type = prompt_info["type"]
                prompt_data = AnalysisPromptGenerator.get_prompt(
                    prompt_type,
                    current_prompt.get("content")
                )

                # Create filename from prompt type (e.g., quick_analysis -> A_quick_analysis.txt)
                prefix_map = {
                    "quick_analysis": "A",
                    "deep_analysis": "B",
                    "objection_audit": "C",
                    "tone_calibration": "D",
                    "closing_analysis": "E",
                    "full_rewrite": "F",
                    "incremental_update": "G",
                    "ab_test": "H",
                    "validation": "I",
                    "performance_review": "J"
                }
                prefix = prefix_map.get(prompt_type, "X")

                # Build prompt file content with header
                prompt_file_content = f"""# {prompt_data['name']}
Time Required: {prompt_data['time']}
When to Use: {prompt_data.get('when_to_use', '')}

---

{prompt_data['prompt']}
"""
                filename = f"analysis_prompts/{prefix}_{prompt_type}.txt"
                zf.writestr(filename, prompt_file_content)

            # Also keep legacy prompts for backwards compatibility
            zf.writestr("analysis_prompts/legacy/full_analysis.txt", self._get_full_analysis_prompt())
            zf.writestr("analysis_prompts/legacy/price_focus.txt", self._get_price_focus_prompt())
            zf.writestr("analysis_prompts/legacy/trust_focus.txt", self._get_trust_focus_prompt())
            zf.writestr("analysis_prompts/legacy/closing_focus.txt", self._get_closing_focus_prompt())
            zf.writestr("analysis_prompts/legacy/language_patterns.txt", self._get_language_patterns_prompt())

            # Project instructions
            project_instructions = self._get_project_instructions()
            zf.writestr("project_instructions.txt", project_instructions)

            # README with updated prompt list
            readme = self._get_readme_v2(
                conv_count=len(conversations),
                prompt_version=current_prompt['version'],
                pattern_count=patterns_summary.count("###")
            )
            zf.writestr("README.txt", readme)

            # Prompt selection guide
            prompt_guide = self._get_prompt_selection_guide()
            zf.writestr("WHICH_PROMPT_TO_USE.txt", prompt_guide)

        zip_buffer.seek(0)

        logger.info(
            "Created training package",
            conversation_count=len(conversations),
            prompt_version=current_prompt['version']
        )

        return zip_buffer

    def _create_export_stats(self, conversations: List[Dict], all_tags_stats: Dict) -> str:
        """Create statistics summary file for the export package.

        Args:
            conversations: List of conversation dictionaries
            all_tags_stats: Aggregated tags statistics with 'outcome', 'behavior', 'ai_issues'

        Returns:
            Formatted statistics text
        """
        total = len(conversations)

        # Count outcomes
        converted = sum(1 for c in conversations if c.get('outcome') == 'converted')
        lost = total - converted
        conversion_rate = (converted / total * 100) if total > 0 else 0

        # Calculate order value stats
        order_values = [c.get('order_value', 0) or 0 for c in conversations if c.get('order_value')]
        total_revenue = sum(order_values)
        avg_order_value = total_revenue / len(order_values) if order_values else 0

        # Build statistics content
        lines = [
            "=" * 60,
            "TRAINING EXPORT STATISTICS",
            "=" * 60,
            "",
            "## Overview",
            f"Total Conversations: {total}",
            f"Converted: {converted}",
            f"Lost: {lost}",
            f"Conversion Rate: {conversion_rate:.1f}%",
            "",
            "## Revenue",
            f"Total Order Value: ₹{total_revenue:,.0f}",
            f"Average Order Value: ₹{avg_order_value:,.0f}",
            f"Orders with Value: {len(order_values)}",
            "",
        ]

        # Loss breakdown by reason
        if all_tags_stats.get('outcome'):
            lines.extend([
                "## Loss Breakdown",
                "-" * 40,
            ])
            outcome_stats = all_tags_stats['outcome']
            # Sort by count descending
            sorted_outcomes = sorted(outcome_stats.items(), key=lambda x: x[1], reverse=True)
            for reason, count in sorted_outcomes:
                pct = (count / total * 100) if total > 0 else 0
                lines.append(f"  {reason}: {count} ({pct:.1f}%)")
            lines.append("")

        # AI issues breakdown
        if all_tags_stats.get('ai_issues'):
            lines.extend([
                "## AI Issues Detected",
                "-" * 40,
            ])
            ai_stats = all_tags_stats['ai_issues']
            sorted_issues = sorted(ai_stats.items(), key=lambda x: x[1], reverse=True)
            for issue, count in sorted_issues:
                pct = (count / total * 100) if total > 0 else 0
                lines.append(f"  {issue}: {count} ({pct:.1f}%)")
            lines.append("")

        # Behavior patterns
        if all_tags_stats.get('behavior'):
            lines.extend([
                "## Customer Behavior Patterns",
                "-" * 40,
            ])
            behavior_stats = all_tags_stats['behavior']
            sorted_behavior = sorted(behavior_stats.items(), key=lambda x: x[1], reverse=True)
            for pattern, count in sorted_behavior:
                pct = (count / total * 100) if total > 0 else 0
                lines.append(f"  {pattern}: {count} ({pct:.1f}%)")
            lines.append("")

        # Priority issues for this week
        lines.extend([
            "## Priority Issues (Focus Areas)",
            "-" * 40,
        ])

        # Identify top 3 issues
        priority_issues = []
        if all_tags_stats.get('ai_issues'):
            top_ai = sorted(all_tags_stats['ai_issues'].items(), key=lambda x: x[1], reverse=True)[:2]
            priority_issues.extend([f"AI: {issue}" for issue, _ in top_ai])
        if all_tags_stats.get('outcome'):
            # Get top loss reasons (excluding 'converted')
            loss_reasons = {k: v for k, v in all_tags_stats['outcome'].items() if 'lost' in k.lower()}
            top_loss = sorted(loss_reasons.items(), key=lambda x: x[1], reverse=True)[:2]
            priority_issues.extend([f"Loss: {reason}" for reason, _ in top_loss])

        if priority_issues:
            for i, issue in enumerate(priority_issues[:4], 1):
                lines.append(f"  {i}. {issue}")
        else:
            lines.append("  No critical issues detected")

        lines.extend([
            "",
            "## Recommended Analysis",
            "-" * 40,
        ])

        # Recommend prompts based on issues
        recommendations = []
        ai_issues = all_tags_stats.get('ai_issues', {})
        outcomes = all_tags_stats.get('outcome', {})

        if ai_issues.get('repetitive_response', 0) > 2 or ai_issues.get('missed_buying_signal', 0) > 2:
            recommendations.append("B_deep_analysis.txt - Multiple AI response issues detected")
        if outcomes.get('lost_price', 0) > 2 or ai_issues.get('weak_value_proposition', 0) > 1:
            recommendations.append("C_objection_audit.txt - Price objection handling needs work")
        if ai_issues.get('wrong_tone', 0) > 1:
            recommendations.append("D_tone_calibration.txt - Tone mismatches detected")
        if ai_issues.get('missed_buying_signal', 0) > 2:
            recommendations.append("E_closing_analysis.txt - Buying signals being missed")

        if not recommendations:
            recommendations.append("A_quick_analysis.txt - Start with routine analysis")

        for rec in recommendations:
            lines.append(f"  → {rec}")

        lines.extend([
            "",
            "=" * 60,
            "Generated by CarbonCraft AI Training System",
            "=" * 60,
        ])

        return "\n".join(lines)

    def _get_prompt_selection_guide(self) -> str:
        """Generate a guide for which prompt to use."""
        return '''# Which Analysis Prompt Should I Use?

## Quick Reference Table

| Situation | Use Prompt | Time |
|-----------|------------|------|
| Weekly routine check | A_quick_analysis | 5 min |
| Deep dive after issues | B_deep_analysis | 15 min |
| High price objection failures | C_objection_audit | 10 min |
| Tone/language complaints | D_tone_calibration | 10 min |
| Good chats but no sales | E_closing_analysis | 10 min |
| Major prompt overhaul | F_full_rewrite | 15 min |
| Single quick fix needed | G_incremental_update | 5 min |
| Testing two approaches | H_ab_test | 10 min |
| Before deploying new prompt | I_validation | 5 min |
| End of week review | J_performance_review | 10 min |

## Weekly Workflow (Recommended)

### Sunday Training Session (30-45 min)

1. Start with A_quick_analysis (5 min)
   - Get overview of week's issues

2. Based on findings, run ONE of these:
   - If price issues → C_objection_audit
   - If tone issues → D_tone_calibration
   - If closing issues → E_closing_analysis
   - If multiple issues → B_deep_analysis

3. Generate new prompt:
   - For small fixes → G_incremental_update
   - For big changes → F_full_rewrite

4. Before deploying → I_validation (ALWAYS!)

5. Log results → J_performance_review

## When to Use Each Prompt

### A. Quick Analysis
- Every Sunday
- After noticing conversion drop
- Quick health check

### B. Deep Analysis
- Monthly deep dive
- After major changes
- New team onboarding

### C. Objection Audit
- Conversion rate dropping
- Lots of "mehenga hai" exits
- Price sensitivity increasing

### D. Tone Calibration
- Customers seem disconnected
- Formal vs casual mismatches
- Language complaints

### E. Closing Analysis
- Good conversations but no sales
- Customers interested but leaving
- Missing buying signals

### F. Full Rewrite
- Major prompt overhaul needed
- Current prompt not working
- After comprehensive analysis

### G. Incremental Update
- Single issue identified
- Quick patch needed
- Don't want to change everything

### H. A/B Test
- Unsure which approach works
- Testing new strategy
- Comparing methods

### I. Validation
- ALWAYS before deploying
- After any prompt change
- Sanity check

### J. Performance Review
- End of week tracking
- Comparing to baseline
- Setting next week priorities
'''

    def _get_readme_v2(self, conv_count: int, prompt_version: str, pattern_count: int) -> str:
        """Generate updated README with all 10 prompts."""
        today = datetime.now().strftime("%Y-%m-%d")
        return f'''# CarbonCraft Training Package
Generated: {today}

## Contents
- /conversations/           - {conv_count} WhatsApp chat exports
- current_prompt.txt        - Active system prompt v{prompt_version}
- patterns_summary.txt      - {pattern_count} extracted patterns
- /analysis_prompts/        - All 10 analysis prompts (A-J)
- project_instructions.txt  - Copy this to Claude Project settings
- WHICH_PROMPT_TO_USE.txt   - Guide for selecting the right prompt

## Analysis Prompts (NEW - 10 Prompts!)

| File | Name | Time | Use For |
|------|------|------|---------|
| A_quick_analysis.txt | Quick Weekly Analysis | 5 min | Weekly routine |
| B_deep_analysis.txt | Deep Pattern Analysis | 15 min | Monthly deep dive |
| C_objection_audit.txt | Objection Handling Audit | 10 min | Price/trust issues |
| D_tone_calibration.txt | Tone & Language Calibration | 10 min | Tone mismatches |
| E_closing_analysis.txt | Closing Technique Analysis | 10 min | Low conversion |
| F_full_rewrite.txt | Generate New System Prompt | 15 min | Major overhaul |
| G_incremental_update.txt | Quick Prompt Patch | 5 min | Single fix |
| H_ab_test.txt | A/B Test Generation | 10 min | Testing approaches |
| I_validation.txt | Pre-Deploy Validation | 5 min | Before deploying |
| J_performance_review.txt | Weekly Performance Review | 10 min | Track progress |

## Quick Start Guide

### Step 1: Create Claude Project
1. Go to https://claude.ai
2. Click "Projects" → "New Project"
3. Name it: "CarbonCraft_Training_{today}"

### Step 2: Set Project Instructions
1. Click the settings icon next to your project name
2. Click "Set project instructions"
3. Copy-paste content from: project_instructions.txt
4. Click "Save instructions"

### Step 3: Upload Files
1. Click the + button in your project
2. Select all files from the /conversations/ folder
3. Also upload: current_prompt.txt

### Step 4: Run Analysis
1. Start with A_quick_analysis.txt for weekly check
2. Based on findings, run appropriate prompt (see WHICH_PROMPT_TO_USE.txt)
3. Generate improved prompt with F or G
4. ALWAYS validate with I before deploying!

### Step 5: Import New Prompt
1. Copy the system prompt from Claude's output
2. Go to your CarbonCraft dashboard
3. Navigate to: AI Training → Import
4. Paste and save

## Weekly Workflow (30-45 min)

□ Export data (2 min)
□ Upload to Claude (2 min)
□ Run A_quick_analysis (5 min)
□ Deep dive with B/C/D/E (10 min)
□ Generate new prompt with F/G (10 min)
□ Validate with I (5 min)
□ Deploy (5 min)
□ Log with J (2 min)

## Validation Checklist
Before importing new prompt, verify:
[ ] Token count < 3000
[ ] Has ROLE DEFINITION section
[ ] Has PRODUCT KNOWLEDGE section
[ ] Has THINK PROTOCOL section
[ ] Has HIGH-IMPACT PATTERNS section
[ ] Has ESCALATION section
[ ] No broken characters (₹ not â‚¹)
[ ] Tested with I_validation prompt

## Support
Dashboard: Your CarbonCraft Admin Panel → AI Training
'''

    def _get_project_instructions(self) -> str:
        return '''# CarbonCraft AI Training - Project Instructions

Copy this entire content into your Claude Project's "Project Instructions" setting.

---

You are analyzing WhatsApp sales conversations for CarbonCraft, a premium metal card business.

## CONTEXT
- Product: Converting plastic ATM/Credit cards into premium metal cards
- Price Range: ₹2,999 - ₹7,999
- Market: India (Hindi/English/Hinglish speakers)
- Goal: Create optimized AI sales assistant prompts

## YOUR ROLE
Expert sales conversation analyst who:
1. Identifies winning patterns in conversations
2. Extracts effective response templates
3. Creates Sarvam-M optimized system prompts

## KEY PRODUCT KNOWLEDGE
- Matte Black: ₹2,999 (most popular)
- Gold: ₹4,999
- Rose Gold: ₹5,999
- DIY Kit vs Full Service options
- Advance: ₹1,000, balance on delivery
- Delivery: 5-7 working days

## OUTPUT REQUIREMENTS
- Preserve exact Hindi/Hinglish phrases
- Use tables for structured data
- Provide copy-paste ready outputs
- Token counts must be accurate (<2500 for prompts)
- Test scenarios with expected responses'''

    def _get_readme(self, conv_count: int, prompt_version: str, pattern_count: int) -> str:
        today = datetime.now().strftime("%Y-%m-%d")
        return f'''# CarbonCraft Training Package
Generated: {today}

## Contents
- /conversations/           - {conv_count} WhatsApp chat exports
- current_prompt.txt        - Active system prompt v{prompt_version}
- patterns_summary.txt      - {pattern_count} extracted patterns
- /analysis_prompts/        - Ready-to-use analysis prompts
- project_instructions.txt  - Copy this to Claude Project settings

## Quick Start Guide

### Step 1: Create Claude Project
1. Go to https://claude.ai
2. Click "Projects" → "New Project"
3. Name it: "CarbonCraft_Training_{today}"

### Step 2: Set Project Instructions
1. Click the settings icon next to your project name
2. Click "Set project instructions"
3. Copy-paste content from: project_instructions.txt
4. Click "Save instructions"

### Step 3: Upload Files
1. Click the + button in your project
2. Select all files from the /conversations/ folder
3. Also upload: current_prompt.txt

### Step 4: Run Analysis
1. Start a new chat in the project
2. Open: analysis_prompts/full_analysis.txt
3. Copy the entire content
4. Paste into chat and send
5. Wait for Claude to analyze (may take 2-3 minutes)

### Step 5: Get Your New Prompt
1. Claude will generate a new system prompt
2. Copy the system prompt section
3. Go back to your CarbonCraft dashboard
4. Navigate to: AI Training → Import
5. Paste the prompt and save

## Analysis Prompt Options

| File | Purpose | When to Use |
|------|---------|-------------|
| full_analysis.txt | Complete analysis | Monthly training |
| price_focus.txt | Price objection deep-dive | When conversion drops |
| trust_focus.txt | Trust building patterns | For new customer segments |
| closing_focus.txt | Closing techniques | To improve close rate |
| language_patterns.txt | Language optimization | For response quality |

## Validation Checklist
Before importing new prompt, verify:
[ ] Token count < 2500
[ ] Has ROLE DEFINITION section
[ ] Has PRODUCT KNOWLEDGE section
[ ] Has THINK PROTOCOL section
[ ] Has HIGH-IMPACT PATTERNS section
[ ] Has ESCALATION section
[ ] No broken characters (₹ not â‚¹)
[ ] Tested with sample conversations

## Support
Dashboard: Your CarbonCraft Admin Panel → AI Training
'''
