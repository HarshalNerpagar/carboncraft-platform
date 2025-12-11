"""
CarbonCraft AI System - Smart Context Builder

Builds optimized context for AI with minimal tokens but maximum relevance.
This is the core of the Smart Context Management System.

Two modes:
1. Smart Context (Sarvam): ~800-1200 tokens (for 8K context window)
2. Extended Context (Claude): ~50K tokens (for 200K context window)

Smart Context Result: 50-60% token reduction + better AI response quality
Extended Context Result: Full conversation history + richer context
"""

from typing import Dict, List, Optional, Any
from uuid import UUID

import structlog
from sqlalchemy import select, desc
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.message import Message, SenderType
from app.services.summary_service import summary_service
from app.services.customer_profile_service import customer_profile_service
from app.services.knowledge_service import knowledge_service

logger = structlog.get_logger(__name__)


class ContextBuilder:
    """
    Builds optimized context for AI with minimal tokens but maximum relevance.

    Token budget breakdown:
    - Customer profile: ~100 tokens
    - Rolling summary: ~200 tokens
    - Last 5 messages: ~300 tokens
    - Relevant knowledge: ~200 tokens
    - System prompt base: ~200 tokens
    - Total: ~1000 tokens (vs ~2300 before)

    This enables:
    - 56% token reduction
    - Better context coverage (summary vs limited messages)
    - Personalized responses (customer profile)
    - Focused knowledge (intent-based)
    """

    async def build_context(
        self,
        db: AsyncSession,
        conversation_id: UUID,
        customer_id: UUID,
        new_message: str,
    ) -> Dict[str, Any]:
        """
        Build comprehensive but token-efficient context.

        This is the MAIN entry point for context building.

        Args:
            db: Database session
            conversation_id: Current conversation UUID
            customer_id: Customer UUID
            new_message: The new message from customer

        Returns:
            Dict with structured context for AI prompt building
        """
        # 1. Check if summary needs update (runs in background logic)
        if await summary_service.should_update_summary(db, conversation_id):
            await summary_service.generate_rolling_summary(db, conversation_id)

        # 2. Get customer profile (~100 tokens)
        customer_context = await customer_profile_service.get_customer_context(
            db, customer_id
        )

        # 3. Get rolling summary (~150-200 tokens)
        conversation_summary = await summary_service.get_rolling_summary(
            db, conversation_id
        )

        # 4. Get recent messages (~200-300 tokens) - Only last 5 now!
        recent_messages = await self._get_recent_messages(
            db, conversation_id, limit=5
        )

        # 5. Detect intent and get focused knowledge (~150-200 tokens)
        intent = self._detect_intent(new_message, conversation_summary)
        relevant_knowledge = knowledge_service.get_knowledge_for_intent(intent)

        # 6. Check for buying signals
        is_buying_signal = knowledge_service.is_buying_signal(new_message)

        # 7. Check if should escalate
        should_escalate = knowledge_service.should_escalate(new_message)

        # 8. Build final context
        context = {
            "customer": customer_context,
            "customer_formatted": customer_profile_service.format_customer_context_for_prompt(
                customer_context
            ),
            "conversation_summary": conversation_summary,
            "conversation_formatted": self._format_conversation_context(
                conversation_summary
            ),
            "recent_messages": recent_messages,
            "knowledge": relevant_knowledge,
            "current_message": new_message,
            "detected_intent": intent,
            "is_buying_signal": is_buying_signal,
            "should_escalate": should_escalate,
        }

        # Log token estimate
        estimated_tokens = self._estimate_tokens(context)
        logger.info(
            "Context built",
            conversation_id=str(conversation_id),
            estimated_tokens=estimated_tokens,
            intent=intent,
            has_summary=bool(conversation_summary),
            recent_message_count=len(recent_messages),
            is_buying_signal=is_buying_signal,
        )

        return context

    async def _get_recent_messages(
        self,
        db: AsyncSession,
        conversation_id: UUID,
        limit: int = 5,
    ) -> List[Dict[str, str]]:
        """
        Get last N messages formatted for prompt.

        Key optimization: Only 5 messages instead of 10.
        The rolling summary covers earlier context.

        Args:
            db: Database session
            conversation_id: Conversation UUID
            limit: Number of recent messages (default 5)

        Returns:
            List of message dicts with role and content
        """
        result = await db.execute(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(desc(Message.created_at))
            .limit(limit)
        )
        messages = result.scalars().all()
        messages = list(reversed(messages))  # Chronological order

        formatted = []
        for msg in messages:
            role = "user" if msg.sender_type == SenderType.CUSTOMER else "assistant"
            # Truncate very long messages to save tokens
            content = msg.content[:500] if msg.content else "[Media message]"
            formatted.append({"role": role, "content": content})

        # Merge consecutive messages of same role (API requirement)
        merged = []
        for msg in formatted:
            if not merged:
                merged.append(msg)
            elif merged[-1]["role"] == msg["role"]:
                merged[-1]["content"] += "\n" + msg["content"]
            else:
                merged.append(msg)

        return merged

    def _detect_intent(
        self,
        message: str,
        summary: Optional[Dict[str, Any]],
    ) -> str:
        """
        Detect intent from message + conversation context.

        Uses both message content and summary context for better detection.

        Args:
            message: Current message
            summary: Rolling summary dict (if exists)

        Returns:
            Intent string
        """
        message_lower = message.lower()

        # Price-related
        price_words = ["price", "cost", "kitna", "rate", "paisa", "mehenga", "sasta", "rupee", "₹", "rs"]
        if any(w in message_lower for w in price_words):
            return "pricing"

        # Process-related
        process_words = ["kaise", "how", "process", "order", "time", "delivery", "din", "days", "shipping"]
        if any(w in message_lower for w in process_words):
            return "process"

        # Safety-related
        safety_words = ["safe", "secure", "trust", "fraud", "bharosa", "dhoka", "scam", "cvv", "pin"]
        if any(w in message_lower for w in safety_words):
            return "safety"

        # NFC/Feature-related
        nfc_words = ["nfc", "tap", "contactless", "swipe", "touch", "टैप"]
        if any(w in message_lower for w in nfc_words):
            return "features"

        # If summary shows objection stage, likely need objection handling
        if summary and summary.get("stage") == "objection":
            return "objection_handling"

        # If summary shows unresolved objections
        if summary:
            unresolved = summary.get("objections", {}).get("unresolved", [])
            if unresolved:
                return "objection_handling"

        # Check for objections in message
        objection_words = ["expensive", "costly", "think", "sochna", "later", "baad", "not sure"]
        if any(w in message_lower for w in objection_words):
            return "objection_handling"

        # Default based on summary intent or general
        if summary and summary.get("intent"):
            return summary["intent"]

        return "general"

    def _format_conversation_context(
        self,
        summary: Optional[Dict[str, Any]],
    ) -> str:
        """
        Format conversation summary for prompt.

        Target: ~150 tokens of conversation context.

        Args:
            summary: Rolling summary dict

        Returns:
            Formatted string for prompt
        """
        if not summary:
            return "New conversation - no history yet"

        parts = []

        # Main summary
        if summary.get("summary"):
            parts.append(summary["summary"])

        # Stage
        if summary.get("stage"):
            parts.append(f"Stage: {summary['stage']}")

        # Interested products
        products = summary.get("interested_products", [])
        if products:
            parts.append(f"Interested in: {', '.join(products[:3])}")

        # Objections
        objections = summary.get("objections", {})
        unresolved = objections.get("unresolved", [])
        if unresolved:
            parts.append(f"Unresolved concerns: {', '.join(unresolved[:3])}")

        # Preferences
        prefs = summary.get("preferences", {})
        if prefs:
            pref_parts = [f"{k}: {v}" for k, v in prefs.items() if v]
            if pref_parts:
                parts.append(f"Mentioned: {', '.join(pref_parts[:3])}")

        # Key points
        key_points = summary.get("key_points", [])
        if key_points:
            parts.append(f"Key points: {'; '.join(key_points[:2])}")

        return "\n".join(parts) if parts else "Ongoing conversation"

    def _estimate_tokens(self, context: Dict[str, Any]) -> int:
        """
        Rough token estimate (4 chars ≈ 1 token).

        This is for logging/monitoring purposes.

        Args:
            context: Built context dict

        Returns:
            Estimated token count
        """
        total_chars = 0

        # Customer context
        total_chars += len(context.get("customer_formatted", ""))

        # Conversation context
        total_chars += len(context.get("conversation_formatted", ""))

        # Recent messages
        for msg in context.get("recent_messages", []):
            total_chars += len(msg.get("content", ""))

        # Knowledge
        total_chars += len(context.get("knowledge", ""))

        # Current message
        total_chars += len(context.get("current_message", ""))

        return total_chars // 4

    def build_optimized_prompt(
        self,
        context: Dict[str, Any],
        base_system_prompt: str,
    ) -> str:
        """
        Build optimized system prompt with context.

        Combines base prompt with customer, conversation, and knowledge context.
        Target: ~1000 total tokens including all context.

        Args:
            context: Built context from build_context()
            base_system_prompt: Base system prompt for AI

        Returns:
            Complete system prompt with context
        """
        parts = [base_system_prompt]

        # Customer context section
        customer_formatted = context.get("customer_formatted", "")
        if customer_formatted and customer_formatted != "New customer":
            parts.append(f"\n## Customer Context\n{customer_formatted}")

        # Conversation context section
        conv_formatted = context.get("conversation_formatted", "")
        if conv_formatted and conv_formatted != "New conversation - no history yet":
            parts.append(f"\n## Conversation So Far\n{conv_formatted}")

        # Knowledge section
        knowledge = context.get("knowledge", "")
        if knowledge:
            parts.append(f"\n## Relevant Information\n{knowledge}")

        # Customer name for personalization
        customer = context.get("customer", {})
        if customer.get("customer_name"):
            parts.append(f"\n## Personalization\nCustomer name: {customer['customer_name']}. Use it naturally.")

        # Buying signal alert
        if context.get("is_buying_signal"):
            parts.append("\n## BUYING SIGNAL DETECTED\nPush gently toward closing the sale!")

        return "\n".join(parts)

    def get_dynamic_max_tokens(self, context: Dict[str, Any]) -> int:
        """
        Get dynamic max tokens based on intent.

        NOTE: With Think Mode, we need high token limits to ensure
        reasoning + response never gets truncated. The model will
        naturally use fewer tokens for simple responses.

        Args:
            context: Built context dict

        Returns:
            Max tokens for response generation (5000 for all to prevent truncation)
        """
        # Always return high limit to prevent Think Mode truncation
        # The smart response parser handles any edge cases
        return 5000

    # ===========================================================================
    # EXTENDED CONTEXT (Claude) - Up to 50K tokens for full history
    # ===========================================================================

    async def build_extended_context(
        self,
        db: AsyncSession,
        conversation_id: UUID,
        customer_id: UUID,
        new_message: str,
        max_messages: int = 100,
    ) -> Dict[str, Any]:
        """
        Build extended context for Claude with full conversation history.

        Claude supports 200K tokens, so we can include:
        - Full conversation history (not just 5 messages)
        - Extended customer profile
        - Order history
        - Rich knowledge base context

        Token budget (~50K max):
        - System prompt: ~2,000 tokens
        - Customer profile + history: ~1,000 tokens
        - Full conversation: ~40,000 tokens
        - Product knowledge: ~3,000 tokens
        - Learned patterns: ~2,000 tokens
        - Current context: ~2,000 tokens

        Args:
            db: Database session
            conversation_id: Current conversation UUID
            customer_id: Customer UUID
            new_message: The new message from customer
            max_messages: Max messages to include (default 100)

        Returns:
            Dict with extended context for Claude prompt building
        """
        from app.models.customer import Customer
        from app.models.order import Order

        # 1. Get full conversation history (up to max_messages)
        full_history = await self._get_full_conversation_history(
            db, conversation_id, limit=max_messages
        )

        # 2. Get customer profile with more details
        customer_context = await customer_profile_service.get_customer_context(
            db, customer_id
        )

        # 3. Get customer's order history
        order_history = await self._get_order_history(db, customer_id)

        # 4. Get rolling summary (still useful for quick context)
        conversation_summary = await summary_service.get_rolling_summary(
            db, conversation_id
        )

        # 5. Detect intent and get knowledge
        intent = self._detect_intent(new_message, conversation_summary)
        relevant_knowledge = knowledge_service.get_knowledge_for_intent(intent)

        # 6. Get buying signals and escalation check
        is_buying_signal = knowledge_service.is_buying_signal(new_message)
        should_escalate = knowledge_service.should_escalate(new_message)

        # 7. Build extended context
        context = {
            # Core context
            "customer": customer_context,
            "customer_formatted": self._format_extended_customer_context(
                customer_context, order_history
            ),
            "conversation_summary": conversation_summary,
            "conversation_formatted": self._format_conversation_context(
                conversation_summary
            ),

            # Extended history (full messages)
            "full_history": full_history,
            "recent_messages": full_history[-10:] if full_history else [],  # Last 10 for API

            # Order history
            "order_history": order_history,
            "order_history_formatted": self._format_order_history(order_history),

            # Knowledge and intent
            "knowledge": relevant_knowledge,
            "current_message": new_message,
            "detected_intent": intent,
            "is_buying_signal": is_buying_signal,
            "should_escalate": should_escalate,

            # Meta
            "context_type": "extended",
            "message_count": len(full_history),
        }

        # Log token estimate
        estimated_tokens = self._estimate_extended_tokens(context)
        logger.info(
            "Extended context built for Claude",
            conversation_id=str(conversation_id),
            estimated_tokens=estimated_tokens,
            message_count=len(full_history),
            has_order_history=bool(order_history),
            intent=intent,
            is_buying_signal=is_buying_signal,
        )

        return context

    async def _get_full_conversation_history(
        self,
        db: AsyncSession,
        conversation_id: UUID,
        limit: int = 100,
    ) -> List[Dict[str, str]]:
        """
        Get full conversation history for Claude's extended context.

        Args:
            db: Database session
            conversation_id: Conversation UUID
            limit: Maximum messages to retrieve

        Returns:
            List of message dicts with role and content
        """
        result = await db.execute(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at.asc())  # Chronological
            .limit(limit)
        )
        messages = result.scalars().all()

        formatted = []
        for msg in messages:
            role = "user" if msg.sender_type == SenderType.CUSTOMER else "assistant"
            content = msg.content if msg.content else "[Media message]"
            formatted.append({"role": role, "content": content})

        # Merge consecutive messages of same role (Claude API requirement)
        merged = []
        for msg in formatted:
            if not merged:
                merged.append(msg)
            elif merged[-1]["role"] == msg["role"]:
                merged[-1]["content"] += "\n" + msg["content"]
            else:
                merged.append(msg)

        return merged

    async def _get_order_history(
        self,
        db: AsyncSession,
        customer_id: UUID,
        limit: int = 5,
    ) -> List[Dict[str, Any]]:
        """
        Get customer's order history.

        Args:
            db: Database session
            customer_id: Customer UUID
            limit: Max orders to retrieve

        Returns:
            List of order dicts
        """
        from app.models.order import Order

        try:
            result = await db.execute(
                select(Order)
                .where(Order.customer_id == customer_id)
                .order_by(desc(Order.created_at))
                .limit(limit)
            )
            orders = result.scalars().all()

            return [
                {
                    "order_id": str(order.id)[:8],
                    "status": order.status.value if hasattr(order.status, 'value') else str(order.status),
                    "total": float(order.total_amount) if order.total_amount else 0,
                    "created_at": order.created_at.strftime("%Y-%m-%d") if order.created_at else None,
                    "card_type": order.card_type.value if hasattr(order, 'card_type') and order.card_type else None,
                }
                for order in orders
            ]
        except Exception as e:
            logger.warning(f"Failed to get order history: {e}")
            return []

    def _format_extended_customer_context(
        self,
        customer: Dict[str, Any],
        orders: List[Dict[str, Any]],
    ) -> str:
        """
        Format extended customer context including order history.

        Args:
            customer: Customer context dict
            orders: Order history list

        Returns:
            Formatted string for prompt
        """
        parts = []

        # Basic customer info
        if customer.get("customer_name"):
            parts.append(f"Name: {customer['customer_name']}")

        if customer.get("lifetime_value"):
            parts.append(f"Lifetime value: ₹{customer['lifetime_value']:,.0f}")

        if customer.get("order_count"):
            parts.append(f"Previous orders: {customer['order_count']}")

        # Order history
        if orders:
            parts.append("\nOrder history:")
            for order in orders[:3]:  # Top 3 recent orders
                status = order.get("status", "unknown")
                total = order.get("total", 0)
                date = order.get("created_at", "")
                card_type = order.get("card_type", "")
                parts.append(f"  - {date}: ₹{total:,.0f} ({card_type or 'card'}) - {status}")

        if not parts:
            return "New customer - no history"

        return "\n".join(parts)

    def _format_order_history(self, orders: List[Dict[str, Any]]) -> str:
        """Format order history for prompt."""
        if not orders:
            return "No previous orders"

        lines = ["Previous orders:"]
        for order in orders:
            status = order.get("status", "unknown")
            total = order.get("total", 0)
            date = order.get("created_at", "")
            lines.append(f"- {date}: ₹{total:,.0f} - Status: {status}")

        return "\n".join(lines)

    def _estimate_extended_tokens(self, context: Dict[str, Any]) -> int:
        """
        Estimate tokens for extended context.

        Args:
            context: Extended context dict

        Returns:
            Estimated token count
        """
        total_chars = 0

        # Customer context
        total_chars += len(context.get("customer_formatted", ""))

        # Conversation context
        total_chars += len(context.get("conversation_formatted", ""))

        # Full history
        for msg in context.get("full_history", []):
            total_chars += len(msg.get("content", ""))

        # Order history
        total_chars += len(context.get("order_history_formatted", ""))

        # Knowledge
        total_chars += len(context.get("knowledge", ""))

        # Current message
        total_chars += len(context.get("current_message", ""))

        # Rough estimate: 4 chars ≈ 1 token
        return total_chars // 4

    def build_extended_prompt(
        self,
        context: Dict[str, Any],
        base_system_prompt: str,
    ) -> str:
        """
        Build extended system prompt for Claude.

        Args:
            context: Extended context from build_extended_context()
            base_system_prompt: Base system prompt

        Returns:
            Complete system prompt with extended context
        """
        parts = [base_system_prompt]

        # Customer context section
        customer_formatted = context.get("customer_formatted", "")
        if customer_formatted and customer_formatted != "New customer - no history":
            parts.append(f"\n## Customer Profile\n{customer_formatted}")

        # Order history section
        order_formatted = context.get("order_history_formatted", "")
        if order_formatted and order_formatted != "No previous orders":
            parts.append(f"\n## Order History\n{order_formatted}")

        # Conversation summary (quick context)
        conv_formatted = context.get("conversation_formatted", "")
        if conv_formatted and conv_formatted != "New conversation - no history yet":
            parts.append(f"\n## Conversation Summary\n{conv_formatted}")

        # Knowledge section
        knowledge = context.get("knowledge", "")
        if knowledge:
            parts.append(f"\n## Relevant Product Information\n{knowledge}")

        # Customer name for personalization
        customer = context.get("customer", {})
        if customer.get("customer_name"):
            parts.append(f"\n## Personalization\nCustomer name: {customer['customer_name']}. Use it naturally in conversation.")

        # Buying signal alert
        if context.get("is_buying_signal"):
            parts.append("\n## 🎯 BUYING SIGNAL DETECTED\nThis customer is showing purchase intent! Guide them toward completing the order with clear next steps.")

        return "\n".join(parts)


# Singleton instance
context_builder = ContextBuilder()
