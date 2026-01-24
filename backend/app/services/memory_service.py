"""
CarbonCraft AI System - Memory Service

Manages conversation memory and context for AI responses.
Stores summaries, loads past context, and maintains customer memory.
"""

import json
from datetime import datetime
from typing import Dict, List, Optional
from uuid import UUID

import structlog
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    Conversation,
    ConversationSummary,
    Customer,
    Message,
    SenderType,
)

logger = structlog.get_logger(__name__)

# Prompt for generating conversation summaries
SUMMARY_PROMPT = """Analyze this conversation and create a concise summary. Extract key information:

1. **Summary**: 2-3 sentences describing what was discussed
2. **Customer Preferences**: Any product preferences mentioned (card type, color, design)
3. **Products Discussed**: List of products talked about
4. **Issues/Concerns**: Any problems or hesitations raised
5. **Action Items**: Next steps or follow-ups needed
6. **Sentiment**: Overall customer sentiment (-2 very negative to +2 very positive)

Respond in JSON format:
{
    "summary": "...",
    "customer_preferences": {"card_type": "...", "color": "...", "design_notes": "..."},
    "discussed_products": ["product1", "product2"],
    "issues_mentioned": ["issue1"],
    "action_items": ["action1"],
    "sentiment_score": 1
}

Conversation:
"""


class MemoryService:
    """
    Service for managing conversation memory and customer context.

    Provides:
    - Conversation summarization
    - Memory retrieval for AI context
    - Customer preference tracking
    """

    def __init__(self):
        """Initialize memory service with AI client."""
        # self.sarvam = SarvamClient()  # DEPRECATED - using Claude Agent

    async def get_customer_memory(
        self,
        db: AsyncSession,
        customer_id: UUID,
        limit: int = 5,
    ) -> Dict:
        """
        Get memory context for a customer.

        Retrieves recent conversation summaries and customer info
        to provide context for AI responses.

        Args:
            db: Database session
            customer_id: Customer UUID
            limit: Max number of summaries to retrieve

        Returns:
            Dict with memory context
        """
        # Get customer info
        customer = await db.get(Customer, customer_id)
        if not customer:
            return {"summaries": [], "customer_info": None}

        # Get recent conversation summaries
        result = await db.execute(
            select(ConversationSummary)
            .where(ConversationSummary.customer_id == customer_id)
            .order_by(ConversationSummary.created_at.desc())
            .limit(limit)
        )
        summaries = result.scalars().all()

        # Build memory context
        memory = {
            "customer_info": {
                "name": customer.name,
                "phone": customer.phone,
                "lead_status": customer.lead_status.value if customer.lead_status else None,
                "city": customer.city,
                "source": customer.source.value if customer.source else None,
            },
            "summaries": [
                {
                    "date": s.conversation_started_at.strftime("%Y-%m-%d") if s.conversation_started_at else None,
                    "summary": s.summary,
                    "preferences": s.customer_preferences,
                    "products": s.discussed_products,
                    "issues": s.issues_mentioned,
                    "sentiment": s.sentiment_score,
                }
                for s in summaries
            ],
            "aggregated_preferences": self._aggregate_preferences(summaries),
        }

        logger.info(
            "Retrieved customer memory",
            customer_id=str(customer_id),
            summary_count=len(summaries),
        )

        return memory

    def _aggregate_preferences(
        self,
        summaries: List[ConversationSummary],
    ) -> Dict:
        """
        Aggregate preferences from multiple conversation summaries.

        Args:
            summaries: List of conversation summaries

        Returns:
            Dict with aggregated preferences
        """
        aggregated = {
            "preferred_products": [],
            "concerns": [],
            "all_products_discussed": set(),
        }

        for summary in summaries:
            if summary.customer_preferences:
                prefs = summary.customer_preferences
                if prefs.get("card_type"):
                    aggregated["preferred_products"].append(prefs["card_type"])

            if summary.discussed_products:
                aggregated["all_products_discussed"].update(summary.discussed_products)

            if summary.issues_mentioned:
                aggregated["concerns"].extend(summary.issues_mentioned)

        # Convert set to list for JSON serialization
        aggregated["all_products_discussed"] = list(aggregated["all_products_discussed"])

        # Get most common preference
        if aggregated["preferred_products"]:
            from collections import Counter
            counts = Counter(aggregated["preferred_products"])
            aggregated["top_preference"] = counts.most_common(1)[0][0]

        return aggregated

    def format_memory_for_prompt(self, memory: Dict) -> str:
        """
        Format memory context for inclusion in AI prompt.

        Args:
            memory: Memory dict from get_customer_memory

        Returns:
            Formatted string for prompt injection
        """
        if not memory.get("summaries") and not memory.get("customer_info"):
            return ""

        parts = []

        # Add customer info
        info = memory.get("customer_info", {})
        if info.get("name"):
            parts.append(f"Customer: {info['name']}")
        if info.get("city"):
            parts.append(f"Location: {info['city']}")
        if info.get("lead_status"):
            parts.append(f"Status: {info['lead_status']}")

        # Add aggregated preferences
        prefs = memory.get("aggregated_preferences", {})
        if prefs.get("top_preference"):
            parts.append(f"Preferred product: {prefs['top_preference']}")
        if prefs.get("concerns"):
            parts.append(f"Past concerns: {', '.join(prefs['concerns'][:3])}")

        # Add recent conversation summaries
        summaries = memory.get("summaries", [])
        if summaries:
            parts.append("\n--- Past Conversations ---")
            for i, s in enumerate(summaries[:3], 1):
                date = s.get("date", "Unknown date")
                summary = s.get("summary", "No summary")
                parts.append(f"{i}. [{date}] {summary}")

        return "\n".join(parts)

    async def summarize_conversation(
        self,
        db: AsyncSession,
        conversation_id: UUID,
    ) -> Optional[ConversationSummary]:
        """
        Generate and save a summary for a conversation.

        Args:
            db: Database session
            conversation_id: Conversation UUID

        Returns:
            ConversationSummary if successful, None otherwise
        """
        # Get conversation with messages
        conv = await db.get(Conversation, conversation_id)
        if not conv:
            logger.warning("Conversation not found", conversation_id=str(conversation_id))
            return None

        # Get messages
        result = await db.execute(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at.asc())
        )
        messages = result.scalars().all()

        if len(messages) < 2:
            logger.info("Not enough messages to summarize", message_count=len(messages))
            return None

        # Check if summary already exists
        existing = await db.execute(
            select(ConversationSummary)
            .where(ConversationSummary.conversation_id == conversation_id)
        )
        if existing.scalar_one_or_none():
            logger.info("Summary already exists", conversation_id=str(conversation_id))
            return None

        # Format conversation for summarization
        conversation_text = self._format_messages_for_summary(messages)

        # Generate summary using AI
        try:
            summary_data = await self._generate_summary(conversation_text)
        except Exception as e:
            logger.error("Failed to generate summary", error=str(e))
            # Create basic summary without AI
            summary_data = {
                "summary": f"Conversation with {len(messages)} messages.",
                "customer_preferences": None,
                "discussed_products": None,
                "issues_mentioned": None,
                "action_items": None,
                "sentiment_score": 0,
            }

        # Create summary record
        summary = ConversationSummary(
            customer_id=conv.customer_id,
            conversation_id=conversation_id,
            summary=summary_data.get("summary", "No summary available"),
            customer_preferences=summary_data.get("customer_preferences"),
            discussed_products=summary_data.get("discussed_products"),
            issues_mentioned=summary_data.get("issues_mentioned"),
            action_items=summary_data.get("action_items"),
            message_count=len(messages),
            sentiment_score=summary_data.get("sentiment_score"),
            conversation_started_at=messages[0].created_at if messages else datetime.utcnow(),
            conversation_ended_at=messages[-1].created_at if messages else None,
        )

        db.add(summary)
        await db.commit()
        await db.refresh(summary)

        logger.info(
            "Conversation summary created",
            conversation_id=str(conversation_id),
            summary_id=str(summary.id),
        )

        return summary

    def _format_messages_for_summary(self, messages: List[Message]) -> str:
        """
        Format messages for summarization prompt.

        Args:
            messages: List of Message objects

        Returns:
            Formatted conversation string
        """
        lines = []
        for msg in messages:
            sender = "Customer" if msg.sender_type == SenderType.CUSTOMER else "Assistant"
            content = msg.content[:500] if msg.content else "[Media]"
            lines.append(f"{sender}: {content}")

        return "\n".join(lines)

    async def _generate_summary(self, conversation_text: str) -> Dict:
        """
        Generate summary using local analysis.

        Note: Sarvam AI integration removed. Using basic local extraction.
        For AI-powered summaries, use the Claude Agent or Teacher AI service.

        Args:
            conversation_text: Formatted conversation

        Returns:
            Dict with summary data
        """
        # Basic local analysis (Sarvam AI removed)
        # Extract simple features from conversation text
        text_lower = conversation_text.lower()

        # Detect basic intent
        intent = "general"
        if any(w in text_lower for w in ["price", "kitna", "cost", "rate"]):
            intent = "pricing_question"
        elif any(w in text_lower for w in ["order", "buy", "lena", "chahiye"]):
            intent = "purchase_inquiry"
        elif any(w in text_lower for w in ["safe", "trust", "fraud"]):
            intent = "trust_concern"

        # Count messages
        lines = conversation_text.strip().split("\n")
        message_count = len([l for l in lines if l.strip()])

        return {
            "summary": f"Conversation with {message_count} messages. Intent: {intent}.",
            "customer_preferences": None,
            "discussed_products": None,
            "issues_mentioned": None,
            "action_items": None,
            "sentiment_score": 0,
        }

    async def get_recent_messages_context(
        self,
        db: AsyncSession,
        conversation_id: UUID,
        limit: int = 10,
    ) -> List[Dict[str, str]]:
        """
        Get recent messages from current conversation for context.

        Ensures messages alternate between user/assistant roles as required
        by Sarvam API. Consecutive messages of the same role are merged.

        Args:
            db: Database session
            conversation_id: Conversation UUID
            limit: Max messages to retrieve

        Returns:
            List of message dicts for AI context with alternating roles
        """
        result = await db.execute(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at.desc())
            .limit(limit)
        )
        messages = result.scalars().all()

        # Reverse to get chronological order
        messages = list(reversed(messages))

        # Convert to role-based format
        raw_messages = [
            {
                "role": "user" if msg.sender_type == SenderType.CUSTOMER else "assistant",
                "content": msg.content or "[Media message]",
            }
            for msg in messages
        ]

        # Merge consecutive messages of the same role to satisfy API requirements
        # Sarvam API requires: "User and assistant turns must alternate"
        merged_messages = []
        for msg in raw_messages:
            if not merged_messages:
                merged_messages.append(msg)
            elif merged_messages[-1]["role"] == msg["role"]:
                # Same role as previous - merge content
                merged_messages[-1]["content"] += "\n" + msg["content"]
            else:
                # Different role - add as new message
                merged_messages.append(msg)

        return merged_messages


# Singleton instance
memory_service = MemoryService()
