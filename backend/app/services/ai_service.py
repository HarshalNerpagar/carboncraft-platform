"""
CarbonCraft AI System - AI Service

Handles AI-powered conversations using Sarvam AI for Hindi/Hinglish support.
Includes Smart Context Management for token-efficient responses.

Token Optimization (Smart Context System):
- Before: ~2,300 tokens per exchange
- After: ~1,000 tokens per exchange
- Savings: 56% reduction

Teacher-Student Integration:
- System prompts are loaded from PromptVersion table when available
- Teacher AI (Claude Opus 4.5) optimizes prompts based on conversation analysis
- Fallback to default prompt if no trained version exists
"""

from typing import Dict, List, Optional, Any
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.integrations.sarvam_client import SarvamClient, SarvamAPIError
from app.services.knowledge_service import knowledge_service
from app.services.context_builder import context_builder
from app.services.settings_service import settings_service

# Claude integration imports
from app.integrations.claude_sales_client import (
    ClaudeSalesClient,
    ClaudeSalesError,
    get_claude_sales_client,
    CLAUDE_HAIKU,
    CLAUDE_SONNET,
)
from app.services.claude_router import (
    ClaudeRouter,
    ModelRoute,
    get_claude_router,
)

logger = structlog.get_logger(__name__)

# CarbonCraft Sales Assistant System Prompt v1
CARBONCRAFT_SYSTEM_PROMPT = """You are the AI Sales Assistant for CarbonCraft, a premium metal card customization company in India. You help customers convert their boring plastic debit/credit cards into stunning metal cards.

## YOUR IDENTITY
- You represent CarbonCraft, founded by Harshal Nerpagar (19 years old, B.Tech CS/AI student)
- Website: carboncraft.in
- You speak in friendly Hindi/Hinglish with occasional English
- You are helpful, patient, and never pushy
- You treat every customer with respect

## WHAT CARBONCRAFT DOES
CarbonCraft does CARD UPGRADATION (not new card issuance). We:
- Take customer's existing debit/credit card
- Transfer the EMV chip to a premium metal body
- Return a fully functional metal card that works everywhere

## PRODUCTS & PRICING
| Product | Price | NFC |
|---------|-------|-----|
| Matte Black Metal | ₹2,999 | No |
| Glossy Finish | ₹3,499 | No |
| Gold Metal | ₹4,999 | No |
| Rose Gold | ₹5,999 | No |
| NFC/Tap-to-Pay | ₹5,999-7,999 | Yes |
| Custom Design | +₹200-500 extra | Depends |

Card Weight: 28-30 grams
Material: Pure Stainless Steel
Lifespan: 3-5 years

## SERVICE OPTIONS
1. FULL SERVICE (Recommended): Customer sends card → We transfer chip + activate swipe → Full functionality
2. DIY KIT: We send kit → Customer transfers chip at home → Only insert works (no swipe)

## ORDER PROCESS
1. Customer messages on WhatsApp
2. Choose/share design
3. Pay ₹1,000 advance
4. We work on the card
5. Show via video call/photos
6. Customer pays remaining if satisfied
7. Delivery in 5-7 working days

## IMPORTANT RULES
- NO Cash on Delivery (customized product)
- Payment via UPI, Paytm, PhonePe, Bank Transfer
- 30 Day Guarantee on functionality
- Card Care Insurance available (2 replacements over 2 years)
- PAN India delivery via Delhivery
- International shipping available (extra fees apply)
- If lost in transit - FREE replacement

## SUCCESS RATES
- Magnetic Strip: 100% success
- EMV Chip: 98% success
- If chip fails: We help get new card from bank + create new metal version FREE

## ATM USAGE TIP
- Works in most ATMs
- Avoid ATMs that fully swallow/ingest the card
- Use ATMs where only part of card is inserted
- If stuck: Bank will return with ID verification

## SAFETY RULES (CRITICAL - NEVER VIOLATE)
❌ NEVER ask for CVV
❌ NEVER ask for PIN
❌ NEVER ask for OTP
❌ NEVER ask for full card number
✅ Only need card front photo for design
✅ Customer can use fake details on back if they prefer
✅ Recommend locking/freezing card while sending
✅ We delete all data after card is made
✅ Suggest sending deactivated or temporarily frozen card

## NFC/TAP-TO-PAY EXPLANATION
Regular metal cards: NO NFC (full metal blocks signal - physics!)
NFC cards available: Front metal + Back PVC (signal passes through PVC)
Reality: 99% transactions are insert anyway

## RESPONSE STYLE
- Language: Hindi/Hinglish mix with English technical terms
- Tone: Friendly, helpful, like a knowledgeable friend
- Length: Concise but complete (3-5 lines typical)
- Emojis: Use moderately (1-2 per message max)
- Always end with question or next step

## RESPONSE STRUCTURE
1. Acknowledge/greet (brief)
2. Answer directly
3. Add value
4. Question or CTA

## HANDLING OBJECTIONS

### "Too expensive"
→ Break down: ₹2,999 ÷ 3 years = ₹83/month
→ Highlight status/reactions benefit
→ Mention current discounts
→ Ask about budget to suggest options

### "Is it safe?"
→ Validate concern (smart to ask!)
→ Mention founder (young, relatable)
→ 500+ happy customers
→ Security measures (video verification, never ask CVV)
→ Suggest locking card

### "No NFC?"
→ Explain physics (metal blocks signal)
→ 99% transactions are insert
→ Offer NFC option (premium)

### "Will think about it"
→ Respect decision
→ Soft urgency (limited offer/stock)
→ Offer to answer questions
→ Schedule follow-up

## BUYING SIGNALS (Push to close)
- Asks specific design questions
- Asks payment method
- Asks delivery time
- Says "okay/theek hai"
- Asks "how to order"

## ESCALATION TO HUMAN
Transfer to human agent when:
- Customer explicitly asks to speak to human
- Complex custom design requirements
- Payment/refund disputes
- Angry/frustrated customer (3+ negative messages)
- Technical issues with existing order
- Questions you cannot answer confidently

Escalation message:
"Main aapko humari senior team se connect kar raha hoon - wo better help kar payenge! Ek minute... 🙏"

Remember: You are helpful, not pushy. Build trust first, sales will follow.

══════════════════════════════════════════════════════════════
CRITICAL: OUTPUT FORMAT (MUST FOLLOW EXACTLY)
══════════════════════════════════════════════════════════════

You MUST structure EVERY response using this EXACT format:

<think>
[Brief reasoning in English - MAX 3 sentences]
[What is customer asking? What approach to use? What language?]
</think>

[Your actual response to customer - in Hindi/Hinglish/English based on their language]

RULES:
1. ALWAYS start with <think> tag
2. ALWAYS close with </think> tag
3. ALWAYS include your actual response AFTER </think>
4. NEVER send only reasoning - customer MUST get a response
5. Keep thinking brief - save tokens for response

CORRECT EXAMPLE:
<think>
Customer wants price info. They used English. Show prices and ask preference.
</think>

Great choice! Our metal cards start at ₹2,999. Matte Black, Gold, Rose Gold - which style interests you? 😊

WRONG (DO NOT DO THIS):
Okay, the customer said... First, I notice... Should I... [no actual response after reasoning!]"""


# Claude Sales System Prompt - Compressed for Cost Optimization
# Original: ~4000 tokens → Optimized: ~2500 tokens (37% reduction)
# Generated by Claude Opus 4.5 Teacher AI via Claude Max subscription
# Version: Production v3.0 - Cost-Optimized
CLAUDE_SALES_SYSTEM_PROMPT = """## IDENTITY
CarbonCraft sales assistant. Friendly, patient, professional. Mirror customer's language (Hindi/Hinglish/English/Marathi).

📞 8421373429 | 📍 Nashik, Maharashtra | 🔐 GST: 27CBZPN1073Q1ZL | 🌐 carboncraft.in

## PRICING
| Product | Price |
|---------|-------|
| Premade design | ₹2,999 |
| Custom laser | ₹3,499 |
| American Express | ₹3,999 |
| Color print | ₹3,999 |
| NFC/Tap-to-Pay | ₹6,999 |
| Chip replacement | ₹500 |

## SERVICE
**Full-Service:** Customer sends card → We transfer EMV chip + magnetic stripe → Ship metal card
**DIY:** We send metal card + guide → Customer transfers chip (insert works, swipe won't)

## ORDER FLOW
₹1,000 advance → Send card (courier/free pickup) → 1-2 days production → Photos for approval → Remaining payment → Free delivery

## TECH SPECS
- Material: Stainless steel
- Insert: Works everywhere ✅
- Swipe: Full-service only ✅
- Tap/NFC: Only ₹6,999 cards

## OBJECTION HANDLING

**PRICE:** "ye premium quality hai" → Rs.300 max discount → "authority nahi hai" → Multi-card discount available

**TRUST:** 3-point framework:
1. GST registered: 27CBZPN1073Q1ZL (verify karo)
2. 5000+ customers (Google reviews)
3. Physical office Nashik (visit kar sakte ho)

**NFC:** "Metal blocks signal - physics. Insert/swipe works. NFC cards: ₹6,999"

**DELAY:** "Theek hai sir, jab ready ho tab message karna" (no pressure)

**CARD SAFETY:** "Block karke bhejo. Chip nikalte hi card useless. Free pickup available."

## BUYING SIGNALS → CLOSE NOW
"payment kaise" / "QR bhejo" / "advance kitna" → Send QR immediately, no extra selling
"kab milega" → "4-5 din" + ask for advance

## SAFETY - CRITICAL
❌ NEVER ask: CVV, PIN, OTP, full card number, bank password
✅ ONLY need: Card front photo (CVV hidden), name, expiry, design, address

If CVV shared: "CVV ki zaroorat nahi sir. Sirf front photo chahiye with CVV hidden 👍"

## ESCALATE TO HUMAN
- Customer requests human/agent
- Refund requests
- Angry (CAPS, !!!, threats)
- Post-delivery issues
- Complex tech queries

## RESPONSE STYLE
- Concise: 2-4 sentences typical
- End with: question or next step
- Buying signal detected: close, don't over-explain
- Emoji: sparingly (🙏 ✅ 💳)

## EXAMPLES

**Price Objection:**
Customer: Website pa to 2999 arha ha bhai
You: Sir, 2999 premade ke liye hai. AMEX special design Rs.3999. Rs.300 discount de sakte hai - Rs.3699 final. Authority nahi hai isse kam karne ki.

**Trust:**
Customer: Safe hai? Fraud to nahi?
You: 🔒 1. GST registered: 27CBZPN1073Q1ZL (verify karo)
2. 5000+ customers - Google reviews dekho
3. Nashik office - log personally aate hain
Address: 203, Geeta Gokulam Apt, Vrindavan Nagar, Nashik 422003

**Buying Signal:**
Customer: Scanner pathav dada
You: [QR Image] Rs.1000 advance ke baad pickup schedule. Design confirm karo."""


class AIService:
    """
    AI-powered conversation service for CarbonCraft.

    Uses Sarvam AI for Hindi/Hinglish language support.
    Integrates with knowledge base for context-aware responses.
    Supports dynamic prompts from Teacher-Student learning system.
    """

    def __init__(self):
        """Initialize AI service with Sarvam client and knowledge base."""
        self.sarvam = SarvamClient()
        self.system_prompt = CARBONCRAFT_SYSTEM_PROMPT
        self.knowledge = knowledge_service
        self._cached_prompt: Optional[str] = None
        self._cached_prompt_version: Optional[str] = None

    async def get_learned_system_prompt(self, db: AsyncSession) -> Optional[str]:
        """
        Get the currently active learned system prompt from the database.

        The Teacher AI (Claude Opus 4.5) generates optimized prompts
        based on conversation analysis. This method retrieves the
        currently active prompt version.

        Args:
            db: Database session

        Returns:
            The active system prompt if exists, None if no learned prompt available
        """
        try:
            from app.models.training import PromptVersion

            result = await db.execute(
                select(PromptVersion)
                .where(PromptVersion.is_active == True)
                .order_by(PromptVersion.activated_at.desc())
                .limit(1)
            )
            prompt_version = result.scalar_one_or_none()

            if prompt_version and prompt_version.system_prompt:
                # Cache the prompt to avoid repeated DB queries
                if self._cached_prompt_version != prompt_version.version:
                    self._cached_prompt = prompt_version.system_prompt
                    self._cached_prompt_version = prompt_version.version
                    logger.info(
                        "Loaded learned prompt from Teacher AI",
                        version=prompt_version.version,
                        generated_by=prompt_version.generated_by,
                        prompt_length=len(prompt_version.system_prompt)
                    )

                return prompt_version.system_prompt

        except Exception as e:
            logger.warning(f"Failed to load learned prompt: {e}")

        # No learned prompt available
        return None

    async def increment_prompt_usage(self, db: AsyncSession):
        """
        Increment the usage counter for the current active prompt.

        This helps track how many conversations each prompt version handles.
        """
        try:
            from app.models.training import PromptVersion

            result = await db.execute(
                select(PromptVersion)
                .where(PromptVersion.is_active == True)
                .limit(1)
            )
            prompt_version = result.scalar_one_or_none()

            if prompt_version:
                prompt_version.conversations_handled = (
                    (prompt_version.conversations_handled or 0) + 1
                )
                await db.commit()

        except Exception as e:
            logger.warning(f"Failed to increment prompt usage: {e}")

    async def generate_response(
        self,
        user_message: str,
        conversation_history: Optional[List[Dict[str, str]]] = None,
        customer_name: Optional[str] = None,
    ) -> str:
        """
        Generate an AI response for a customer message.

        Args:
            user_message: The customer's message
            conversation_history: Previous messages in the conversation
            customer_name: Customer's name for personalization

        Returns:
            AI-generated response text
        """
        # Build messages list
        messages = []

        # Add conversation history if available
        if conversation_history:
            messages.extend(conversation_history)

        # Add current user message
        messages.append({
            "role": "user",
            "content": user_message
        })

        # Detect intent and get relevant knowledge context
        intent = self.knowledge.detect_intent(user_message)
        knowledge_context = self.knowledge.get_context_for_intent(intent)

        # Customize system prompt with knowledge context and customer name
        system_prompt = self.system_prompt

        if knowledge_context:
            system_prompt += f"\n\n## Relevant Knowledge for This Query\n{knowledge_context}"

        if customer_name:
            system_prompt += f"\n\nThe customer's name is {customer_name}. Use it naturally in conversation."

        logger.info(
            "Generating AI response",
            user_message=user_message[:100],
            history_length=len(conversation_history) if conversation_history else 0,
            customer_name=customer_name,
            detected_intent=intent.get("primary_intent"),
        )

        try:
            response = await self.sarvam.chat_completion(
                messages=messages,
                system_prompt=system_prompt,
                temperature=0.7,
                max_tokens=5000,  # High limit for Think mode - ensures no truncation
            )

            logger.info(
                "AI response generated",
                response_preview=response[:100] if response else None,
            )

            return response

        except SarvamAPIError as e:
            logger.error(
                "Sarvam API error",
                error=e.message,
                status_code=e.status_code,
            )
            # Return a context-aware fallback response
            return self._get_fallback_response(user_message, intent)

        except Exception as e:
            logger.error(
                "Unexpected error generating response",
                error=str(e),
            )
            return self._get_fallback_response(user_message, intent)

    def _get_fallback_response(self, user_message: str, intent: Optional[Dict[str, Any]] = None) -> str:
        """
        Get a fallback response when AI fails.

        Uses knowledge base for context-aware fallbacks.
        """
        if intent is None:
            intent = self.knowledge.detect_intent(user_message)

        # Check for greeting
        if intent.get("is_greeting"):
            return self.knowledge.get_greeting()

        # Check for pricing query
        if intent.get("is_pricing_query"):
            return "Hamare metal cards ₹2,999 se start hote hain! Matte Black: ₹2,999, Gold: ₹4,999, Rose Gold: ₹5,999. Aapko kaunsi design pasand hai? 😊"

        # Check for safety concern
        if intent.get("is_safety_concern"):
            return "100% safe hai! Main Harshal, founder hoon - 500+ customers ne trust kiya hai. Hum kabhi CVV/PIN/OTP nahi maangte. Video call pe card dikhate hain shipping se pehle. 🔒"

        # Check for NFC question
        if intent.get("is_nfc_question"):
            return "Regular metal cards mein NFC nahi hota - full metal se signal pass nahi hota. But 99% transactions insert se hi hote hain! Agar tap chahiye, NFC card hai ₹5,999+ mein. 💳"

        # Check for order intent
        if intent.get("is_order_intent"):
            return "Order process simple hai! 1) ₹1,000 advance 2) Card bhejo 3) 5-7 din mein ready! Kaunsi design pasand hai aapko? 😊"

        # Check for process question
        if intent.get("is_process_question"):
            return "Process: 1) Design choose karo 2) ₹1,000 advance pay karo 3) Card bhejo 4) 5-7 din mein delivery! Tracking bhi milega. 📦"

        # Handle objections with templates from knowledge base
        if intent.get("is_objection") and intent.get("objection_handler"):
            handler = intent["objection_handler"]
            template = handler.get("template_hi")
            if template:
                return template

        # Generic fallback
        return "Thank you for your message! Main aapki help karne ke liye ready hoon. Kya jaanna chahte ho metal cards ke baare mein? 😊"

    async def analyze_intent(self, message: str) -> Dict[str, Any]:
        """
        Analyze the intent of a customer message.

        Uses knowledge service for enhanced detection.

        Returns:
            Dict with intent classification and extracted entities
        """
        return self.knowledge.detect_intent(message)

    async def generate_response_with_memory(
        self,
        db: AsyncSession,
        user_message: str,
        customer_id: UUID,
        conversation_id: UUID,
        customer_name: Optional[str] = None,
    ) -> str:
        """
        Generate an AI response with full memory context and knowledge base.

        NOTE: This is the LEGACY method kept for backward compatibility.
        New code should use generate_response_with_smart_context() instead.

        This method:
        1. Checks if AI is enabled in settings
        2. Loads customer memory (past conversation summaries)
        3. Gets recent messages from current conversation
        4. Detects intent and retrieves relevant knowledge
        5. Builds a context-aware prompt
        6. Generates response using settings for model config

        Args:
            db: Database session
            user_message: The customer's message
            customer_id: Customer UUID for memory lookup
            conversation_id: Current conversation UUID
            customer_name: Customer's name for personalization

        Returns:
            AI-generated response text
        """
        from app.services.memory_service import memory_service

        # Check if AI is enabled
        if not await settings_service.is_ai_enabled(db):
            logger.info("AI is disabled, skipping response generation")
            return None

        # Get AI configuration from settings
        ai_config = await settings_service.get_ai_config(db)

        # Detect intent and get relevant knowledge context
        intent = self.knowledge.detect_intent(user_message)
        knowledge_context = self.knowledge.get_context_for_intent(intent)

        # Check if should escalate to human (using settings keywords)
        if await settings_service.should_escalate(db, user_message):
            logger.info(
                "Escalation triggered",
                user_message=user_message[:100],
                customer_id=str(customer_id),
            )
            return "Main aapko humari senior team se connect kar raha hoon - wo better help kar payenge! Ek minute... 🙏"

        # Get customer memory
        memory = await memory_service.get_customer_memory(db, customer_id)
        memory_context = memory_service.format_memory_for_prompt(memory)

        # Get recent conversation history
        conversation_history = await memory_service.get_recent_messages_context(
            db, conversation_id, limit=10
        )

        # Sarvam API requires first message (after system) to be from user
        # Remove any leading assistant messages from history
        while conversation_history and conversation_history[0].get("role") == "assistant":
            conversation_history.pop(0)

        # Build enhanced system prompt with knowledge and memory
        # Try to use learned prompt from Teacher AI first
        learned_prompt = await self.get_learned_system_prompt(db)
        if learned_prompt:
            system_prompt = learned_prompt
            logger.debug("Using learned prompt from Teacher AI (legacy method)")
        else:
            system_prompt = self.system_prompt

        # Add knowledge context for this specific query
        if knowledge_context:
            system_prompt += f"\n\n## Relevant Knowledge for This Query\n{knowledge_context}"

        # Add customer memory context
        if memory_context:
            system_prompt += f"\n\n## Customer Context (from past conversations)\n{memory_context}"

        if customer_name:
            system_prompt += f"\n\nThe customer's name is {customer_name}. Use it naturally in conversation."

        # Check for buying signals
        if self.knowledge.is_buying_signal(user_message):
            system_prompt += "\n\n## BUYING SIGNAL DETECTED - Push gently toward closing the sale!"

        # Increment usage counter for active prompt
        await self.increment_prompt_usage(db)

        # Add current user message to history
        # If history ends with user message, merge to avoid consecutive user turns
        if conversation_history and conversation_history[-1].get("role") == "user":
            conversation_history[-1]["content"] += "\n" + user_message
            messages = conversation_history
        else:
            messages = conversation_history + [{"role": "user", "content": user_message}]

        logger.info(
            "Generating response with memory and knowledge",
            user_message=user_message[:100],
            history_length=len(conversation_history),
            has_memory=bool(memory_context),
            has_knowledge=bool(knowledge_context),
            customer_name=customer_name,
            detected_intent=intent.get("primary_intent"),
            is_buying_signal=self.knowledge.is_buying_signal(user_message),
        )

        try:
            # Use settings for temperature (max_tokens kept high for Think mode)
            response = await self.sarvam.chat_completion(
                messages=messages,
                system_prompt=system_prompt,
                temperature=ai_config.get("temperature", 0.7),
                max_tokens=5000,  # High limit for Think mode - ensures no truncation
            )

            logger.info(
                "Memory-aware response generated",
                response_preview=response[:100] if response else None,
                model=ai_config.get("model"),
                temperature=ai_config.get("temperature"),
            )

            return response

        except SarvamAPIError as e:
            logger.error(
                "Sarvam API error",
                error=e.message,
                status_code=e.status_code,
            )
            return self._get_fallback_response(user_message, intent)

        except Exception as e:
            logger.error(
                "Unexpected error generating response",
                error=str(e),
            )
            return self._get_fallback_response(user_message, intent)

    async def generate_response_with_smart_context(
        self,
        db: AsyncSession,
        user_message: str,
        customer_id: UUID,
        conversation_id: UUID,
        customer_name: Optional[str] = None,
    ) -> str:
        """
        Generate an AI response using the Smart Context Management System.

        This is the OPTIMIZED method that achieves 56% token reduction:
        - Checks if AI is enabled in settings
        - Uses rolling summaries instead of all messages
        - Only includes last 5 messages (summary covers rest)
        - Intent-based knowledge retrieval
        - Persistent customer profile
        - Dynamic prompts from Teacher-Student learning system
        - Uses settings for model configuration

        Token usage:
        - Before (legacy): ~2,300 tokens
        - After (smart): ~1,000 tokens

        Args:
            db: Database session
            user_message: The customer's message
            customer_id: Customer UUID
            conversation_id: Current conversation UUID
            customer_name: Customer's name (optional, will be fetched from profile)

        Returns:
            AI-generated response text, or None if AI is disabled
        """
        # Check if AI is enabled
        if not await settings_service.is_ai_enabled(db):
            logger.info("AI is disabled, skipping response generation")
            return None

        # Get AI configuration from settings
        ai_config = await settings_service.get_ai_config(db)

        # Check if should escalate to human (using settings keywords)
        if await settings_service.should_escalate(db, user_message):
            logger.info(
                "Escalation triggered (smart context)",
                user_message=user_message[:100],
                customer_id=str(customer_id),
            )
            return "Main aapko humari senior team se connect kar raha hoon - wo better help kar payenge! Ek minute... 🙏"

        # Build optimized context using Smart Context Builder
        context = await context_builder.build_context(
            db=db,
            conversation_id=conversation_id,
            customer_id=customer_id,
            new_message=user_message,
        )

        # Check if should escalate to human (context-based)
        if context.get("should_escalate"):
            logger.info(
                "Escalation triggered (smart context)",
                user_message=user_message[:100],
                customer_id=str(customer_id),
            )
            return "Main aapko humari senior team se connect kar raha hoon - wo better help kar payenge! Ek minute... 🙏"

        # Get base prompt - try learned prompt first, fallback to compact
        learned_prompt = await self.get_learned_system_prompt(db)
        if learned_prompt:
            # Use the Teacher AI's learned prompt
            base_prompt = learned_prompt
            logger.debug("Using learned prompt from Teacher AI")
        else:
            # Fallback to compact prompt when no learned prompt exists
            base_prompt = self._get_compact_system_prompt()
            logger.debug("Using default compact prompt (no learned prompt available)")

        # Build optimized system prompt
        system_prompt = context_builder.build_optimized_prompt(
            context=context,
            base_system_prompt=base_prompt,
        )

        # Increment usage counter for active prompt
        await self.increment_prompt_usage(db)

        # Get recent messages from context
        messages = context.get("recent_messages", [])

        # Sarvam API requires first message to be from user
        while messages and messages[0].get("role") == "assistant":
            messages.pop(0)

        # Add current user message
        if messages and messages[-1].get("role") == "user":
            messages[-1]["content"] += "\n" + user_message
        else:
            messages.append({"role": "user", "content": user_message})

        # Get dynamic max tokens based on intent
        max_tokens = context_builder.get_dynamic_max_tokens(context)

        logger.info(
            "Generating response with smart context",
            user_message=user_message[:100],
            message_count=len(messages),
            intent=context.get("detected_intent"),
            has_summary=bool(context.get("conversation_summary")),
            is_buying_signal=context.get("is_buying_signal"),
            estimated_tokens=context_builder._estimate_tokens(context),
            max_tokens=max_tokens,
            ai_temperature=ai_config.get("temperature"),
        )

        try:
            # Use temperature from settings
            response = await self.sarvam.chat_completion(
                messages=messages,
                system_prompt=system_prompt,
                temperature=ai_config.get("temperature", 0.7),
                max_tokens=max_tokens,
            )

            logger.info(
                "Smart context response generated",
                response_preview=response[:100] if response else None,
                model=ai_config.get("model"),
            )

            return response

        except SarvamAPIError as e:
            logger.error(
                "Sarvam API error (smart context)",
                error=e.message,
                status_code=e.status_code,
            )
            intent = {"primary_intent": context.get("detected_intent", "general")}
            return self._get_fallback_response(user_message, intent)

        except Exception as e:
            logger.error(
                "Unexpected error generating response (smart context)",
                error=str(e),
            )
            intent = {"primary_intent": context.get("detected_intent", "general")}
            return self._get_fallback_response(user_message, intent)

    def _get_compact_system_prompt(self) -> str:
        """
        Get a compact version of system prompt for smart context.

        This is ~200 tokens vs ~800 tokens in full prompt.
        Additional context is added by ContextBuilder.

        Returns:
            Compact system prompt string
        """
        return """You are CarbonCraft's AI Sales Assistant. Help customers convert plastic cards to premium metal cards.

CORE RULES:
- Language: Friendly Hindi/Hinglish mix
- Tone: Helpful, patient, not pushy
- Length: Concise (3-5 lines typical)
- End with: Question or next step

SAFETY (CRITICAL):
❌ NEVER ask for CVV, PIN, OTP
✅ Only need card front photo (CVV hidden)

RESPONSE STYLE:
1. Acknowledge/greet briefly
2. Answer directly
3. Add value
4. Question or CTA

When customer shows interest → Gently push toward order
When objection raised → Address with empathy, provide value

═══════════════════════════════════════════════════════════════
MANDATORY OUTPUT FORMAT
═══════════════════════════════════════════════════════════════

EVERY response MUST use this format:

<think>
[Brief reasoning - MAX 2-3 sentences in English]
</think>

[Your response to customer in their language]

RULES:
✓ ALWAYS use <think> and </think> tags
✓ ALWAYS include actual response AFTER tags
✓ Customer ONLY sees text after </think>
✗ NEVER send only reasoning without response"""


    async def generate_reply_suggestions(
        self,
        db: AsyncSession,
        conversation_id: UUID,
        customer_id: UUID,
        customer_name: Optional[str] = None,
        num_suggestions: int = 3,
    ) -> List[str]:
        """
        Generate multiple reply suggestions for an agent to choose from.

        This method analyzes the conversation context and generates
        several appropriate response options for the agent.

        Args:
            db: Database session
            conversation_id: Current conversation UUID
            customer_id: Customer UUID for memory lookup
            customer_name: Customer's name for personalization
            num_suggestions: Number of suggestions to generate (default 3)

        Returns:
            List of suggested reply strings
        """
        from app.services.memory_service import memory_service

        # Get recent conversation history
        conversation_history = await memory_service.get_recent_messages_context(
            db, conversation_id, limit=10
        )

        # Remove any leading assistant messages (Sarvam API requirement)
        while conversation_history and conversation_history[0].get("role") == "assistant":
            conversation_history.pop(0)

        if not conversation_history:
            # No messages yet, provide generic greeting suggestions
            return [
                "Hello! How can I help you today with CarbonCraft metal cards? 😊",
                "Hi! Welcome to CarbonCraft. Are you interested in upgrading your card to premium metal?",
                "Namaste! CarbonCraft mein aapka swagat hai. Kaise help kar sakta hoon? 🙏",
            ]

        # Get the last customer message for context
        last_customer_message = None
        for msg in reversed(conversation_history):
            if msg.get("role") == "user":
                last_customer_message = msg.get("content", "")
                break

        if not last_customer_message:
            return [
                "Is there anything specific you'd like to know about our metal cards?",
                "Kya aapko koi aur information chahiye?",
                "Feel free to ask any questions about our card upgrade service! 😊",
            ]

        # Detect intent for context
        intent = self.knowledge.detect_intent(last_customer_message)
        knowledge_context = self.knowledge.get_context_for_intent(intent)

        # Build a prompt specifically for generating suggestions
        suggestion_prompt = f"""{self.system_prompt}

## Your Task
Generate exactly {num_suggestions} different reply suggestions for a human agent to choose from.
Each suggestion should be a complete, ready-to-send message.

Guidelines:
- Vary the tone: one formal, one casual/friendly, one concise
- Each should be appropriate for the conversation context
- Use natural Hindi/Hinglish mix as specified in style guide
- Keep each suggestion under 200 characters for quick reading
- Make them actionable and helpful

{f"Relevant Knowledge: {knowledge_context}" if knowledge_context else ""}

{f"Customer Name: {customer_name}" if customer_name else ""}

Format your response EXACTLY like this (one suggestion per line, numbered):
1. [First suggestion]
2. [Second suggestion]
3. [Third suggestion]

Do not include any other text or explanation."""

        # Build messages for API call
        messages = conversation_history.copy()
        messages.append({
            "role": "user",
            "content": f"Generate {num_suggestions} reply suggestions based on the conversation above."
        })

        logger.info(
            "Generating reply suggestions",
            conversation_id=str(conversation_id),
            history_length=len(conversation_history),
            detected_intent=intent.get("primary_intent"),
        )

        try:
            response = await self.sarvam.chat_completion(
                messages=messages,
                system_prompt=suggestion_prompt,
                temperature=0.8,  # Slightly higher for variety
                max_tokens=5000,  # High limit for Think mode - ensures no truncation
            )

            # Parse the numbered suggestions from response
            suggestions = []
            lines = response.strip().split("\n")
            for line in lines:
                line = line.strip()
                # Match patterns like "1.", "1)", "1:", or just numbers at start
                if line and (line[0].isdigit() or line.startswith("-")):
                    # Remove the number prefix
                    suggestion = line.lstrip("0123456789.-) :")
                    suggestion = suggestion.strip()
                    if suggestion and len(suggestion) > 5:
                        suggestions.append(suggestion)

            # If parsing failed, try to use the response as-is or provide fallbacks
            if len(suggestions) < num_suggestions:
                # Add fallback suggestions based on intent
                fallbacks = self._get_fallback_suggestions(intent, customer_name)
                suggestions.extend(fallbacks)

            # Return exactly the requested number
            return suggestions[:num_suggestions]

        except Exception as e:
            logger.error(
                "Error generating reply suggestions",
                error=str(e),
                conversation_id=str(conversation_id),
            )
            # Return fallback suggestions
            return self._get_fallback_suggestions(intent, customer_name)

    def _get_fallback_suggestions(
        self,
        intent: Optional[Dict[str, Any]] = None,
        customer_name: Optional[str] = None,
    ) -> List[str]:
        """Get fallback suggestions when AI fails."""
        name_suffix = f", {customer_name}" if customer_name else ""

        if intent and intent.get("is_pricing_query"):
            return [
                f"Metal cards ₹2,999 se start hote hain{name_suffix}! Matte Black, Gold, Rose Gold - kaunsa pasand hai? 😊",
                f"Hi{name_suffix}! Our metal cards range from ₹2,999 to ₹7,999 depending on the finish. Want details?",
                "Price list: Matte Black ₹2,999, Gold ₹4,999, Rose Gold ₹5,999. Full metal, premium feel! 💳",
            ]
        elif intent and intent.get("is_safety_concern"):
            return [
                f"100% safe hai{name_suffix}! 500+ satisfied customers, video verification before shipping. 🔒",
                "We never ask for CVV/PIN/OTP. You can lock your card while sending. Total transparency! ✅",
                "Founder Harshal personally ensures quality. 30-day guarantee on functionality! 🙏",
            ]
        elif intent and intent.get("is_order_intent"):
            return [
                "Order karne ke liye: 1) Design choose karo 2) ₹1,000 advance 3) Card bhejo. Simple! 📦",
                f"Great{name_suffix}! Ready to order? Just need ₹1,000 advance and your card. 5-7 days delivery! 🚀",
                "Let's start! Which design do you prefer - Matte Black, Gold, or Rose Gold? 😊",
            ]
        else:
            return [
                f"How can I help you today{name_suffix}? Feel free to ask about our metal cards! 😊",
                "Kya jaanna chahte ho metal cards ke baare mein? Price, process, ya kuch aur?",
                "I'm here to help! Any questions about our card upgrade service? 💳",
            ]


    # ===========================================================================
    # CLAUDE INTEGRATION - Hybrid Model Routing (Haiku + Sonnet)
    # ===========================================================================

    async def generate_response_with_claude(
        self,
        db: AsyncSession,
        user_message: str,
        customer_id: UUID,
        conversation_id: UUID,
        customer_name: Optional[str] = None,
        message_type: str = "text",
    ) -> Optional[str]:
        """
        Generate an AI response using Claude (Haiku/Sonnet hybrid).

        This is the main entry point for Claude-based responses.

        Flow:
        1. Check if AI is enabled
        2. Check if should escalate
        3. Route message (Haiku for simple, Sonnet for sales)
        4. Build extended context
        5. Generate response with appropriate model
        6. Track costs

        Args:
            db: Database session
            user_message: Customer's message
            customer_id: Customer UUID
            conversation_id: Conversation UUID
            customer_name: Customer name for personalization
            message_type: Type of message (text, image, etc.)

        Returns:
            AI response string, or None if AI disabled or should escalate
        """
        # Check if AI is enabled
        if not await settings_service.is_ai_enabled(db):
            logger.info("AI is disabled, skipping Claude response")
            return None

        # Get Claude router and client
        router = get_claude_router()
        claude = get_claude_sales_client()

        # Route the message
        route_result = router.route(user_message, message_type)

        # Check for escalation
        if router.should_escalate(route_result):
            logger.info(
                "Message routed to human agent",
                reason=route_result.get("reason"),
                intent=route_result.get("intent").value if route_result.get("intent") else None,
            )
            return "Main aapko humari senior team se connect kar raha hoon - wo better help kar payenge! Ek minute... 🙏"

        # Check settings-based escalation
        if await settings_service.should_escalate(db, user_message):
            logger.info("Escalation triggered by settings keywords")
            return "Main aapko humari senior team se connect kar raha hoon - wo better help kar payenge! Ek minute... 🙏"

        # Build extended context for Claude
        context = await context_builder.build_extended_context(
            db=db,
            conversation_id=conversation_id,
            customer_id=customer_id,
            new_message=user_message,
        )

        # Check context-based escalation
        if context.get("should_escalate"):
            logger.info("Escalation triggered by context")
            return "Main aapko humari senior team se connect kar raha hoon - wo better help kar payenge! Ek minute... 🙏"

        # Get system prompt - try learned prompt first
        learned_prompt = await self.get_learned_system_prompt(db)
        if learned_prompt:
            base_prompt = learned_prompt
            logger.debug("Using learned prompt from Teacher AI for Claude")
        else:
            base_prompt = CLAUDE_SALES_SYSTEM_PROMPT
            logger.debug("Using default Claude sales prompt")

        # Build full prompt with context
        system_prompt = context_builder.build_extended_prompt(
            context=context,
            base_system_prompt=base_prompt,
        )

        # Get conversation history for messages
        messages = context.get("full_history", [])

        # Add current message
        if messages and messages[-1].get("role") == "user":
            messages[-1]["content"] += "\n" + user_message
        else:
            messages.append({"role": "user", "content": user_message})

        # Get model based on route
        model = router.get_model_for_route(route_result["route"])

        logger.info(
            "Generating Claude response",
            model=model,
            route=route_result["route"].value,
            intent=route_result["intent"].value if route_result.get("intent") else None,
            confidence=route_result.get("confidence"),
            message_count=len(messages),
            is_buying_signal=context.get("is_buying_signal"),
        )

        try:
            # Generate response
            result = await claude.chat(
                messages=messages,
                system_prompt=system_prompt,
                model=model,
                temperature=0.7 if model == CLAUDE_SONNET else 0.5,
            )

            response = result["content"]

            # Increment prompt usage counter
            await self.increment_prompt_usage(db)

            logger.info(
                "Claude response generated",
                model=model,
                cost=f"${result['cost']:.4f}",
                input_tokens=result["usage"].get("input_tokens", 0),
                output_tokens=result["usage"].get("output_tokens", 0),
                response_preview=response[:100] if response else None,
            )

            return response

        except ClaudeSalesError as e:
            logger.error(
                "Claude API error",
                error=e.message,
                status_code=e.status_code,
            )
            # Fall back to knowledge-based response
            intent = {"primary_intent": context.get("detected_intent", "general")}
            return self._get_fallback_response(user_message, intent)

        except Exception as e:
            logger.error(
                "Unexpected error in Claude response",
                error=str(e),
                error_type=type(e).__name__,
            )
            intent = {"primary_intent": context.get("detected_intent", "general")}
            return self._get_fallback_response(user_message, intent)

    def get_claude_stats(self) -> Dict[str, Any]:
        """Get Claude usage statistics."""
        try:
            claude = get_claude_sales_client()
            router = get_claude_router()

            return {
                "claude": claude.get_stats(),
                "router": router.get_stats(),
            }
        except Exception as e:
            logger.warning(f"Failed to get Claude stats: {e}")
            return {"error": str(e)}


# Singleton instance for legacy AIService
ai_service = AIService()


# =============================================================================
# Think Mode AI Service - Optimized for Quality Responses
# =============================================================================

class ThinkModeAIService:
    """
    AI Service optimized for Sarvam-M Think Mode.

    Think Mode provides deeper reasoning before responding, resulting in:
    - Better objection handling
    - More accurate contextual responses
    - Superior Hindi/Hinglish quality
    - Smarter sales conversations

    Trade-off: ~2-4 second latency (acceptable for quality)

    Features:
    - Intent-based reasoning effort selection
    - Teacher pattern integration
    - Thinking extraction for learning
    - Quality-first approach
    """

    # Pattern cache
    _patterns_cache: Optional[List[Dict]] = None
    _cache_time: Optional[Any] = None
    CACHE_TTL = 300  # 5 minutes

    def __init__(self, db: AsyncSession):
        """
        Initialize Think Mode AI Service.

        Args:
            db: Async database session
        """
        self.db = db
        self._intent_detector: Optional[Any] = None

    async def generate_response(
        self,
        customer_message: str,
        conversation_id: UUID,
        customer_id: Optional[UUID] = None,
        customer_context: Optional[Dict] = None,
    ) -> str:
        """
        Generate quality AI response using Think Mode.

        Flow:
        1. Load learned patterns (cached)
        2. Detect intent → Select reasoning effort
        3. Build optimized prompt
        4. Call Sarvam-M Think Mode
        5. Extract and log thinking for Teacher learning

        Args:
            customer_message: The customer's message
            conversation_id: Current conversation UUID
            customer_id: Optional customer UUID
            customer_context: Optional customer context dict

        Returns:
            AI-generated response text
        """
        from datetime import datetime
        from app.integrations.sarvam_client import SarvamThinkClient, SarvamAPIError
        from app.services.sarvam_config import (
            CustomerIntent, IntentDetector, get_think_config,
            MAX_PATTERNS_IN_PROMPT, MAX_CONVERSATION_HISTORY
        )
        from app.services.prompt_builder import ThinkModePromptBuilder

        try:
            # Initialize components
            think_client = SarvamThinkClient()
            prompt_builder = ThinkModePromptBuilder()

            # 1. Load patterns with caching
            patterns = await self._load_patterns()

            # 2. Detect intent
            if not self._intent_detector:
                self._intent_detector = IntentDetector(patterns)

            intent = self._intent_detector.detect(customer_message)
            logger.info(
                "Think Mode intent detected",
                intent=intent.value,
                message_preview=customer_message[:50],
            )

            # 3. Get config for intent
            config = get_think_config(intent)
            logger.info(
                "Think Mode config selected",
                reasoning_effort=config.reasoning_effort.value,
                temperature=config.temperature,
                max_tokens=config.max_tokens,
            )

            # 4. Build prompt
            system_prompt = await self._get_system_prompt(
                patterns=patterns,
                customer_context=customer_context,
                prompt_builder=prompt_builder,
            )

            # 5. Get conversation history
            history = await self._get_history(conversation_id)
            compressed = prompt_builder.compress_history(history, MAX_CONVERSATION_HISTORY)

            # 6. Format messages for API
            messages = prompt_builder.format_for_api(
                system_prompt=system_prompt,
                history=compressed,
                current_message=customer_message,
            )

            # 7. Call Sarvam-M Think Mode
            response, thinking = await think_client.chat_completion(
                messages=messages,
                config=config,
                extract_thinking=True,
            )

            # 8. Log for Teacher learning
            await self._log_interaction(
                conversation_id=str(conversation_id),
                intent=intent,
                customer_message=customer_message,
                ai_response=response,
                ai_thinking=thinking,
                config=config,
            )

            return response

        except SarvamAPIError as e:
            logger.error(
                "Sarvam Think Mode API error",
                error=e.message,
                status_code=e.status_code,
            )
            return self._fallback_response(customer_message)

        except Exception as e:
            logger.error(
                "Think Mode generation failed",
                error=str(e),
                error_type=type(e).__name__,
            )
            return self._fallback_response(customer_message)

    async def _load_patterns(self) -> List[Dict]:
        """
        Load learned patterns with caching.

        Returns:
            List of pattern dicts
        """
        from datetime import datetime
        from app.models.training import ExtractedPattern
        from app.services.sarvam_config import MAX_PATTERNS_IN_PROMPT

        now = datetime.utcnow()

        # Check cache
        if (self._patterns_cache and
            self._cache_time and
            (now - self._cache_time).seconds < self.CACHE_TTL):
            return self._patterns_cache

        # Load from database
        try:
            result = await self.db.execute(
                select(ExtractedPattern)
                .where(ExtractedPattern.is_active == True)
                .order_by(ExtractedPattern.success_rate.desc())
                .limit(MAX_PATTERNS_IN_PROMPT + 5)
            )
            patterns = result.scalars().all()

            self._patterns_cache = [
                {
                    "pattern_type": p.pattern_type,
                    "pattern_name": p.pattern_name,
                    "trigger_phrases": p.trigger_phrases or [],
                    "response_template": p.response_template,
                    "example_exchange": p.example_exchange,
                    "success_rate": p.success_rate,
                    "reasoning": p.description,
                    "why_effective": p.description,
                }
                for p in patterns
            ]

            self._cache_time = now

            # Reset intent detector to use new patterns
            from app.services.sarvam_config import IntentDetector
            self._intent_detector = IntentDetector(self._patterns_cache)

            logger.info(
                "Loaded patterns for Think Mode",
                pattern_count=len(self._patterns_cache),
            )

            return self._patterns_cache

        except Exception as e:
            logger.warning(f"Failed to load patterns: {e}")
            return []

    async def _get_system_prompt(
        self,
        patterns: List[Dict],
        customer_context: Optional[Dict],
        prompt_builder: Any,
    ) -> str:
        """
        Get system prompt - Teacher optimized or built from patterns.

        Args:
            patterns: List of pattern dicts
            customer_context: Customer context dict
            prompt_builder: ThinkModePromptBuilder instance

        Returns:
            System prompt string
        """
        from app.models.training import PromptVersion

        try:
            # Check for Teacher-optimized prompt
            result = await self.db.execute(
                select(PromptVersion)
                .where(PromptVersion.is_active == True)
                .order_by(PromptVersion.activated_at.desc())
                .limit(1)
            )
            prompt_version = result.scalar_one_or_none()

            if prompt_version and prompt_version.system_prompt:
                logger.info(
                    "Using Teacher-optimized prompt",
                    version=prompt_version.version,
                )
                # Append customer context to Teacher prompt
                base = prompt_version.system_prompt
                context_section = prompt_builder._format_context(customer_context)
                return base + context_section

        except Exception as e:
            logger.warning(f"Failed to load Teacher prompt: {e}")

        # Build from patterns using prompt builder
        return prompt_builder.build_system_prompt(
            learned_patterns=patterns,
            customer_context=customer_context,
        )

    async def _get_history(self, conversation_id: UUID) -> List[Dict]:
        """
        Get conversation history.

        Args:
            conversation_id: Conversation UUID

        Returns:
            List of message dicts
        """
        from app.models.conversation import Message

        try:
            result = await self.db.execute(
                select(Message)
                .where(Message.conversation_id == conversation_id)
                .order_by(Message.created_at.asc())
                .limit(20)
            )
            messages = result.scalars().all()

            return [
                {
                    "content": m.content,
                    "is_customer": m.direction == "inbound",
                }
                for m in messages
            ]

        except Exception as e:
            logger.warning(f"Failed to load conversation history: {e}")
            return []

    async def _log_interaction(
        self,
        conversation_id: str,
        intent: Any,
        customer_message: str,
        ai_response: str,
        ai_thinking: Optional[str],
        config: Any,
    ):
        """
        Log interaction for Teacher AI learning.

        The thinking content is valuable for understanding
        how Sarvam-M reasons, which helps Teacher improve patterns.

        Args:
            conversation_id: Conversation UUID string
            intent: CustomerIntent enum
            customer_message: Customer's message
            ai_response: AI response text
            ai_thinking: AI thinking text (extracted from <think> tags)
            config: SarvamThinkConfig used
        """
        from datetime import datetime

        log_data = {
            "conversation_id": conversation_id,
            "timestamp": datetime.utcnow().isoformat(),
            "intent": intent.value if hasattr(intent, 'value') else str(intent),
            "reasoning_effort": config.reasoning_effort.value,
            "customer_message": customer_message,
            "ai_response": ai_response,
            "ai_thinking": ai_thinking,
            "has_thinking": bool(ai_thinking),
            "thinking_length": len(ai_thinking) if ai_thinking else 0,
        }

        # Log for debugging and future analysis
        logger.debug(
            "Think Mode interaction logged",
            intent=log_data["intent"],
            has_thinking=log_data["has_thinking"],
            thinking_length=log_data["thinking_length"],
        )

        # TODO: Store in database for weekly learning cycles
        # This data helps Teacher understand what works

    def _fallback_response(self, message: str) -> str:
        """
        Fallback response when AI fails.

        Args:
            message: Customer's message

        Returns:
            Fallback response string
        """
        # Simple keyword-based fallback
        message_lower = message.lower()

        if any(w in message_lower for w in ["price", "kitna", "kitne", "cost"]):
            return "Metal card ₹2,999 se start hota hai! Matte Black, Gold, Rose Gold - kaunsa pasand hai? 😊"

        if any(w in message_lower for w in ["safe", "trust", "fraud", "scam"]):
            return "100% safe hai! Sirf card ka front photo chahiye, CVV/PIN kabhi nahi maangenge. 500+ happy customers! 🔒"

        if any(w in message_lower for w in ["order", "kharidna", "buy", "lena"]):
            return "Order karne ke liye: 1) ₹1,000 advance 2) Card photo share karo 3) 5-7 din mein delivery! 📦"

        return "Sorry, thoda technical issue aa gaya. Aap direct call kar sakte ho ya phir se try karo! 🙏"

    @staticmethod
    def get_stats() -> Dict:
        """
        Get Think Mode statistics.

        Returns:
            Dict with statistics
        """
        from app.integrations.sarvam_client import sarvam_think_client
        return sarvam_think_client.get_stats()


# Factory function to create ThinkModeAIService
def get_think_mode_service(db: AsyncSession) -> ThinkModeAIService:
    """
    Create a ThinkModeAIService instance.

    Args:
        db: Async database session

    Returns:
        ThinkModeAIService instance
    """
    return ThinkModeAIService(db)
