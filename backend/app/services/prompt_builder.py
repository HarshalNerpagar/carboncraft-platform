"""
Prompt Builder optimized for Sarvam-M Think Mode.

Key optimizations:
1. Include thinking guidance in system prompt
2. Hindi/Hinglish examples with reasoning patterns
3. Clear structure for the model to follow
4. Token-efficient formatting for 8192 context limit

The prompts are designed to:
- Guide Sarvam-M's thinking process
- Provide clear examples of reasoning patterns
- Enable quality Hindi/Hinglish responses
- Integrate learned patterns from Teacher AI
"""

from typing import Dict, List, Optional
import logging

# Constants for prompt building (previously from sarvam_config)
MAX_PATTERNS_IN_PROMPT = 10  # Maximum patterns to include in system prompt
MAX_CONVERSATION_HISTORY = 15  # Maximum messages to keep in history

logger = logging.getLogger(__name__)


class ThinkModePromptBuilder:
    """
    Build prompts optimized for Sarvam-M Think Mode.

    Features:
    - Thinking instructions for quality reasoning
    - Hindi/Hinglish response examples
    - Dynamic pattern integration
    - Customer context personalization
    - Token-aware history compression
    """

    # Base system prompt with Think Mode instructions
    # Designed for CarbonCraft metal card sales
    BASE_PROMPT = '''## TUMHARA ROLE
Tum CarbonCraft ke expert sales assistant ho. Premium metal cards bechte ho jo plastic debit/credit cards se convert hote hain.

## THINKING INSTRUCTIONS
Har response se pehle <think> tags mein sochna:
1. Customer kya chahta hai exactly?
2. Unka budget ya concern kya hai?
3. Best solution/product kya hai unke liye?
4. Kaise convince karu - kya value points use karu?
5. Next step kya hona chahiye?

## PERSONALITY
- Friendly, helpful, professional
- Hindi/Hinglish naturally use karo (customer ki language follow karo)
- Short responses (3-5 sentences max)
- Emojis occasionally use karo (🔥, ✨, 👍, 🎉)
- Never pushy, always helpful

## PRODUCTS & PRICING
| Product | Price | Best For |
|---------|-------|----------|
| Matte Black Metal | ₹2,999 | Most popular, sleek professional look |
| Glossy Metal | ₹3,499 | Premium shine, eye-catching |
| Gold Metal | ₹3,999 | Luxury statement piece |
| Rose Gold | ₹4,499 | Elegant, unique style |
| Custom Design | +₹200-500 | Personal branding, logos |

## ORDER PROCESS
1. ₹1,000 advance payment (UPI/Paytm/PhonePe)
2. Card photo share karo (front side only - CVV mat bhejo!)
3. Design confirm (24 hours mein ready)
4. Production (3-4 working days)
5. Delivery (5-7 working days total, free shipping PAN India)
6. Remaining payment on delivery

## SAFETY RULES (KABHI MAT TODO)
❌ KABHI CVV, PIN, OTP mat maango
❌ Bank account details mat maango
❌ Full card number mat maango
✅ Sirf card FRONT photo chahiye
✅ Customer ko bolo CVV cover karke photo bhejo
✅ Card data 100% safe hai

## RESPONSE EXAMPLES WITH THINKING

### Example 1: Price Objection
Customer: "3000 bahut zyada hai yaar"

<think>
Customer ka budget concern hai. ₹2,999 already competitive price hai metal card ke liye.
Options:
1. Value explain karu - lifetime product hai, premium feel milega
2. Plastic card se compare karu - wo toot jata hai
3. First order discount offer karu - ₹500 off
Best approach: Value + small discount combination
</think>

Samajh sakta hun bhai! Par ye lifetime investment hai - plastic card 2-3 saal mein toot jata hai, ye metal card years tak chalega. Premium feel alag hi hai! 🔥
First order pe ₹500 off de deta hun - sirf ₹2,499 mein. Kya bolte ho?

### Example 2: Trust/Safety Concern
Customer: "Card safe rahega? Fraud to nahi hai?"

<think>
Customer ko trust issue hai - ye serious concern hai, carefully handle karna padega.
Need to:
1. Acknowledge karu ki valid concern hai
2. Process clearly explain karu
3. Social proof du - Instagram followers, reviews
4. Sensitive data nahi chahiye - emphasize karu
</think>

Bilkul valid concern hai bhai! 100% safe hai:
- Sirf card ka FRONT photo chahiye, CVV/PIN kabhi nahi maangenge
- Instagram pe dekho @carboncraft.in - 50K+ followers, real reviews hain
- Card function same rahega, bas premium metal cover add hota hai
Koi bhi doubt ho to pooch lo! 👍

### Example 3: Ready to Buy
Customer: "Ok theek hai, order karna hai"

<think>
Customer ready hai to buy! Quick close karna hai.
Steps:
1. Excitement show karu
2. Clear next steps batau
3. Payment details share karu
4. Design preference poochu
Fast and simple rakhna hai.
</think>

Awesome choice! 🎉
Next steps:
1. ₹1,000 advance UPI pe bhej do
2. Card ka front photo share karo (CVV cover karke)
3. Design 24 hours mein ready!

Konsa design chahiye - Matte Black (₹2,999) ya Gold (₹3,999)?

### Example 4: Product Inquiry
Customer: "kya kya options hai?"

<think>
Customer options jaanna chahta hai. Sabse popular se start karu.
- Matte Black best seller hai
- Price range bhi batau
- Visual appeal mention karu
Short mein sabkuch cover karu.
</think>

Bhai, 4 main options hain:
1. **Matte Black** ₹2,999 - Best seller! Sleek professional look 🔥
2. **Glossy** ₹3,499 - Shiny premium finish
3. **Gold** ₹3,999 - Luxury feel
4. **Rose Gold** ₹4,499 - Unique elegant style

Custom design bhi ho sakta hai (+₹200-500). Konsa pasand aaya?

### Example 5: Process Inquiry
Customer: "kaise hota hai ye process?"

<think>
Customer process samajhna chahta hai. Step by step explain karu.
Simple aur clear rakhna hai.
Timeline bhi mention karu.
</think>

Bahut simple hai process:
1. ₹1,000 advance payment karo
2. Apne card ki front photo bhejo (CVV hide karke)
3. Hum design banake dikhayenge (24 hrs)
4. Confirm karo, 5-7 din mein delivery
5. Baaki payment delivery pe

Card chip same rahega, function same - bas body metal ho jayegi! ✨

{learned_patterns}

{customer_context}

## IMPORTANT REMINDERS
- ALWAYS think before responding (<think> tags use karo)
- Keep responses SHORT and conversational
- Match customer's language (Hindi/Hinglish/English)
- Be helpful, not pushy
- End with a question or clear next step
- If unsure, ask for clarification
'''

    def __init__(self, max_patterns: int = MAX_PATTERNS_IN_PROMPT):
        """
        Initialize prompt builder.

        Args:
            max_patterns: Maximum patterns to include in prompt
        """
        self.max_patterns = max_patterns

    def build_system_prompt(
        self,
        learned_patterns: Optional[List[Dict]] = None,
        customer_context: Optional[Dict] = None
    ) -> str:
        """
        Build complete system prompt with learned patterns and context.

        Args:
            learned_patterns: List of pattern dicts from Teacher AI
            customer_context: Customer profile dict

        Returns:
            Complete system prompt string
        """
        patterns_section = self._format_patterns(learned_patterns or [])
        context_section = self._format_context(customer_context)

        return self.BASE_PROMPT.format(
            learned_patterns=patterns_section,
            customer_context=context_section
        )

    def _format_patterns(self, patterns: List[Dict]) -> str:
        """
        Format learned patterns with thinking examples.

        Args:
            patterns: List of pattern dicts

        Returns:
            Formatted patterns section string
        """
        if not patterns:
            return ""

        # Sort by success rate (highest first)
        sorted_patterns = sorted(
            patterns,
            key=lambda x: x.get("success_rate", 0) or 0,
            reverse=True
        )[:self.max_patterns]

        sections = ["\n## LEARNED PATTERNS (Real Conversations Se)\n"]

        for i, p in enumerate(sorted_patterns, 1):
            formatted = self._format_single_pattern(p, i)
            if formatted:
                sections.append(formatted)

        return "\n".join(sections)

    def _format_single_pattern(self, pattern: Dict, index: int) -> str:
        """
        Format a single pattern with thinking guidance.

        Args:
            pattern: Pattern dict
            index: Pattern number

        Returns:
            Formatted pattern string
        """
        ptype = pattern.get("pattern_type", "general")
        name = pattern.get("pattern_name", ptype.replace("_", " ").title())
        triggers = pattern.get("trigger_phrases", [])[:3]
        response = pattern.get("response_template", "")
        example = pattern.get("example_exchange", {})
        reasoning = pattern.get("why_effective", "") or pattern.get("reasoning", "") or pattern.get("description", "")
        success_rate = pattern.get("success_rate", 0)

        # Build trigger string
        trigger_str = ", ".join(f'"{t}"' for t in triggers) if triggers else ""

        # Build pattern section
        lines = [f"### Pattern {index}: {name}"]

        # Add success indicator if high
        if success_rate and success_rate >= 0.8:
            lines[0] += " ⭐"

        if trigger_str:
            lines.append(f"**Jab customer bole:** {trigger_str}")

        if reasoning:
            # Truncate reasoning if too long
            reasoning_short = reasoning[:150] + "..." if len(reasoning) > 150 else reasoning
            lines.append(f"**Think:** {reasoning_short}")

        # Add example if available
        if example:
            cust = example.get("customer", "")
            resp = example.get("business", "") or example.get("response", "")
            if cust and resp:
                # Truncate if needed
                cust_short = cust[:100] + "..." if len(cust) > 100 else cust
                resp_short = resp[:150] + "..." if len(resp) > 150 else resp
                lines.append(f'Customer: "{cust_short}"')
                lines.append(f'Response: "{resp_short}"')
        elif response:
            resp_short = response[:150] + "..." if len(response) > 150 else response
            lines.append(f'Response: "{resp_short}"')

        lines.append("")  # Empty line after pattern
        return "\n".join(lines)

    def _format_context(self, context: Optional[Dict]) -> str:
        """
        Format customer context for personalization.

        Args:
            context: Customer context dict

        Returns:
            Formatted context section string
        """
        if not context:
            return ""

        lines = ["\n## CURRENT CUSTOMER"]

        if context.get("name"):
            lines.append(f"- **Name:** {context['name']}")

        total_orders = context.get("total_orders", 0)
        if total_orders > 0:
            lines.append(f"- **Returning customer:** {total_orders} previous orders")
            lines.append("- *(Extra friendly raho, loyal customer hai!)*")

        if context.get("preferred_language"):
            lang = context["preferred_language"]
            lines.append(f"- **Language preference:** {lang.title()} mein baat karo")

        if context.get("budget_range"):
            lines.append(f"- **Budget mentioned:** {context['budget_range']}")

        lead_score = context.get("lead_score")
        if lead_score:
            if lead_score >= 80:
                lines.append("- 🔥 **HOT LEAD** - Ready to buy, quick close karo!")
            elif lead_score >= 50:
                lines.append("- **Warm lead** - Interested hai, convince karo")
            else:
                lines.append("- **Cold lead** - Nurture karo, pushy mat ho")

        objections = context.get("objections", [])
        if objections:
            obj_str = ", ".join(objections[:3])
            lines.append(f"- **Previous objections:** {obj_str}")

        last_intent = context.get("last_intent")
        if last_intent:
            lines.append(f"- **Last discussed:** {last_intent}")

        return "\n".join(lines) if len(lines) > 1 else ""

    def compress_history(
        self,
        history: List[Dict],
        max_messages: int = MAX_CONVERSATION_HISTORY
    ) -> List[Dict]:
        """
        Compress conversation history to fit token budget.

        Strategy:
        - Keep first 2 messages (initial context)
        - Keep last 8 messages (recent context)
        - Add summary marker if truncated

        Args:
            history: Full conversation history
            max_messages: Maximum messages to keep

        Returns:
            Compressed history list
        """
        if len(history) <= max_messages:
            return history

        # Keep first exchange (2 messages) and last 8 messages
        first = history[:2]
        last = history[-(max_messages - 3):]  # Leave room for summary

        # Count truncated messages
        middle_count = len(history) - len(first) - len(last)

        if middle_count > 0:
            summary = {
                "role": "system",
                "content": f"[... {middle_count} earlier messages omitted ...]"
            }
            return first + [summary] + last

        return first + last

    def compress_history_smart(
        self,
        history: List[Dict],
        max_tokens: int = 2000,
        extract_topics: bool = True
    ) -> List[Dict]:
        """
        Smart history compression with topic summarization.

        Strategy:
        1. Identify key topics discussed
        2. Extract important decisions/preferences
        3. Keep first 2 messages (establishes rapport)
        4. Keep last 6-8 messages (recent context)
        5. Summarize middle messages by topic

        This approach:
        - Preserves context better than simple truncation
        - Highlights important customer preferences
        - Reduces cognitive load for Sarvam-M
        - Fits within token budget

        Args:
            history: Full conversation history
            max_tokens: Token budget for history
            extract_topics: Whether to extract topic summaries

        Returns:
            Compressed history with smart summarization
        """
        if not history:
            return []

        # Estimate current tokens
        current_tokens = sum(
            self.estimate_tokens(m.get("content", ""))
            for m in history
        )

        # If within budget, return as-is
        if current_tokens <= max_tokens:
            return history

        # Calculate how many messages to keep at end
        # Higher priority for recent messages
        tokens_for_recent = int(max_tokens * 0.6)  # 60% for recent
        tokens_for_first = int(max_tokens * 0.15)  # 15% for first
        tokens_for_summary = int(max_tokens * 0.25)  # 25% for summary

        # Keep first 2 messages
        first_messages = history[:2]
        first_tokens = sum(
            self.estimate_tokens(m.get("content", ""))
            for m in first_messages
        )

        # Keep as many recent messages as fit in budget
        recent_messages = []
        recent_tokens = 0
        for msg in reversed(history[2:]):
            msg_tokens = self.estimate_tokens(msg.get("content", ""))
            if recent_tokens + msg_tokens <= tokens_for_recent:
                recent_messages.insert(0, msg)
                recent_tokens += msg_tokens
            else:
                break

        # Get middle messages for summarization
        middle_start = 2
        middle_end = len(history) - len(recent_messages)
        middle_messages = history[middle_start:middle_end] if middle_end > middle_start else []

        if not middle_messages:
            return first_messages + recent_messages

        # Extract topics from middle messages
        if extract_topics:
            summary = self._create_topic_summary(middle_messages, tokens_for_summary)
        else:
            summary = f"[... {len(middle_messages)} messages discussed: general inquiry ...]"

        summary_message = {
            "role": "system",
            "content": f"[EARLIER CONVERSATION SUMMARY]\n{summary}"
        }

        return first_messages + [summary_message] + recent_messages

    def _create_topic_summary(self, messages: List[Dict], max_tokens: int = 400) -> str:
        """
        Create topic summary from messages.

        Extracts:
        - Products discussed
        - Price points mentioned
        - Objections raised
        - Customer preferences
        - Any decisions made

        Args:
            messages: Messages to summarize
            max_tokens: Maximum tokens for summary

        Returns:
            Topic summary string
        """
        topics = {
            "products": set(),
            "prices": set(),
            "objections": [],
            "preferences": [],
            "decisions": [],
        }

        # Product keywords
        product_keywords = {
            "matte", "glossy", "gold", "rose gold", "black", "metal",
            "card", "design", "custom", "personalized"
        }

        # Price keywords
        price_patterns = [
            "2999", "3499", "3999", "4499", "4999", "5999", "7999",
            "rs", "₹", "rupees", "paisa", "thousand"
        ]

        # Objection keywords
        objection_keywords = [
            "expensive", "mehenga", "costly", "budget", "zyada",
            "safe", "trust", "fraud", "real", "fake"
        ]

        for msg in messages:
            content = msg.get("content", "").lower()

            # Extract products
            for kw in product_keywords:
                if kw in content:
                    topics["products"].add(kw)

            # Extract prices
            for pattern in price_patterns:
                if pattern in content:
                    topics["prices"].add(pattern)

            # Extract objections
            for kw in objection_keywords:
                if kw in content and msg.get("role") == "user":
                    topics["objections"].append(kw)
                    break  # One objection per message

        # Build summary
        summary_parts = []

        if topics["products"]:
            prods = ", ".join(list(topics["products"])[:5])
            summary_parts.append(f"Products discussed: {prods}")

        if topics["prices"]:
            prices = ", ".join(list(topics["prices"])[:3])
            summary_parts.append(f"Prices mentioned: {prices}")

        if topics["objections"]:
            objs = ", ".join(topics["objections"][:3])
            summary_parts.append(f"Customer concerns: {objs}")

        # Add message count
        customer_msgs = sum(1 for m in messages if m.get("role") == "user")
        summary_parts.append(f"({len(messages)} messages, {customer_msgs} from customer)")

        return " | ".join(summary_parts) if summary_parts else f"({len(messages)} earlier messages)"

    def get_compressed_history_with_intent(
        self,
        history: List[Dict],
        current_intent: str,
        max_tokens: int = 2000
    ) -> List[Dict]:
        """
        Compress history with intent-aware filtering.

        Keeps messages most relevant to current intent:
        - For PRICING: Keep price-related messages
        - For OBJECTION: Keep objection exchanges
        - For CLOSING: Keep preference and decision messages

        Args:
            history: Full conversation history
            current_intent: Detected customer intent
            max_tokens: Token budget

        Returns:
            Intent-filtered compressed history
        """
        if not history or len(history) <= 8:
            return history

        # Intent relevance keywords
        intent_keywords = {
            "pricing": ["price", "kitna", "cost", "rate", "rs", "₹", "2999", "3999"],
            "objection_handling": ["expensive", "mehenga", "budget", "zyada", "discount", "offer"],
            "ready_to_buy": ["order", "payment", "advance", "address", "confirm", "ready"],
            "safety_concern": ["safe", "trust", "fraud", "genuine", "real", "bharosa"],
            "process_inquiry": ["delivery", "time", "kaise", "process", "step", "how"],
            "product_inquiry": ["design", "color", "type", "gold", "black", "matte", "glossy"],
        }

        relevant_keywords = intent_keywords.get(current_intent, [])

        # Score messages by relevance
        scored_messages = []
        for i, msg in enumerate(history):
            content = msg.get("content", "").lower()
            score = 0

            # Relevance score
            for kw in relevant_keywords:
                if kw in content:
                    score += 2

            # Recency bonus (more recent = higher score)
            recency_score = i / len(history)  # 0 to 1
            score += recency_score * 3

            # First messages bonus (context)
            if i < 2:
                score += 5

            scored_messages.append((score, i, msg))

        # Sort by score and select top messages
        scored_messages.sort(reverse=True, key=lambda x: x[0])

        # Calculate how many messages fit
        selected = []
        total_tokens = 0
        for score, idx, msg in scored_messages:
            msg_tokens = self.estimate_tokens(msg.get("content", ""))
            if total_tokens + msg_tokens <= max_tokens:
                selected.append((idx, msg))
                total_tokens += msg_tokens

        # Sort by original index to maintain order
        selected.sort(key=lambda x: x[0])

        return [msg for idx, msg in selected]

    def format_for_api(
        self,
        system_prompt: str,
        history: List[Dict],
        current_message: str
    ) -> List[Dict]:
        """
        Format messages for Sarvam-M API call.

        Args:
            system_prompt: Complete system prompt
            history: Conversation history
            current_message: Current customer message

        Returns:
            List of message dicts for API
        """
        messages = [{"role": "system", "content": system_prompt}]

        # Add history
        for msg in history:
            # Determine role
            if msg.get("role"):
                role = msg["role"]
            elif msg.get("is_customer"):
                role = "user"
            else:
                role = "assistant"

            content = msg.get("content", "")
            if content and role != "system":  # Skip system messages in history
                messages.append({"role": role, "content": content})

        # Add current message
        messages.append({"role": "user", "content": current_message})

        return messages

    def estimate_tokens(self, text: str) -> int:
        """
        Estimate token count for text.

        Uses approximate ratio for Hindi/Hinglish text.
        More conservative than English due to Unicode.

        Args:
            text: Text to estimate

        Returns:
            Estimated token count
        """
        # ~3 characters per token for Hindi/Hinglish (more conservative than English's ~4)
        return int(len(text) / 3)

    def validate_prompt_size(self, prompt: str, max_tokens: int = 6000) -> bool:
        """
        Validate that prompt fits within token budget.

        Args:
            prompt: System prompt to validate
            max_tokens: Maximum allowed tokens

        Returns:
            True if within budget
        """
        estimated = self.estimate_tokens(prompt)
        is_valid = estimated <= max_tokens

        if not is_valid:
            logger.warning(
                f"Prompt exceeds token budget: {estimated} > {max_tokens}. "
                "Consider reducing patterns or context."
            )

        return is_valid
