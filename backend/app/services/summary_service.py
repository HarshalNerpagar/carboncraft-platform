"""
CarbonCraft AI System - Summary Service

Manages rolling summaries for smart context management.
Generates and updates progressive summaries every N messages.
This is key to the 50-60% token reduction strategy.
"""

import json
from typing import Dict, List, Optional, Any
from uuid import UUID

import structlog
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.message import Message, SenderType
from app.models.rolling_summary import RollingSummary
# Sarvam client removed - using Claude Agent for all AI operations

logger = structlog.get_logger(__name__)

# Configuration
SUMMARY_INTERVAL = 10  # Generate/update summary every 10 messages
MIN_MESSAGES_FOR_SUMMARY = 5  # Minimum messages before creating first summary

# Prompt for generating rolling summaries
ROLLING_SUMMARY_PROMPT = """Analyze this CarbonCraft customer conversation and extract key information.

CONTEXT: CarbonCraft converts plastic debit/credit cards to premium metal cards.
Products: Matte Black (₹2,999), Glossy (₹3,499), Gold (₹4,999), Rose Gold (₹5,999), NFC (₹5,999-7,999)

CONVERSATION:
{conversation}

Respond in this exact JSON format (no other text):
{{
    "summary": "2-3 sentence summary of what customer wants and conversation progress",
    "customer_intent": "one of: purchase_inquiry, pricing_question, process_question, support, complaint, follow_up, general",
    "interested_products": ["list products: matte_black, glossy, gold, rose_gold, nfc_card, custom"],
    "mentioned_objections": ["list objections: price, trust, safety, timing, nfc, process, quality"],
    "resolved_objections": ["objections that were satisfactorily addressed"],
    "customer_preferences": {{"budget": "if mentioned", "timeline": "if mentioned", "customization": "if any", "card_type": "if mentioned"}},
    "stage": "one of: inquiry, qualification, objection, closing, converted, lost",
    "sentiment": 0.5,
    "key_points": ["2-3 most important points from conversation"]
}}

RULES:
- sentiment: 0.0 (very negative) to 1.0 (very positive), 0.5 is neutral
- Only include products/objections actually mentioned
- Be concise but capture key details
- Output ONLY valid JSON, no markdown or explanation"""


class SummaryService:
    """
    Service for managing rolling summaries during active conversations.

    Key features:
    - Auto-updates summary every N messages
    - Extracts customer intent, objections, preferences
    - Tracks conversation stage and sentiment
    - Enables massive token reduction in AI context
    """

    def __init__(self):
        """Initialize summary service with Sarvam client."""
        # self.sarvam = SarvamClient()  # DEPRECATED - using Claude Agent

    async def should_update_summary(
        self,
        db: AsyncSession,
        conversation_id: UUID,
    ) -> bool:
        """
        Check if we need to update the rolling summary.

        Rules:
        - Create new summary if none exists and 5+ messages
        - Update existing summary if 10+ new messages since last update

        Args:
            db: Database session
            conversation_id: Conversation UUID

        Returns:
            True if summary should be updated
        """
        # Get current summary
        result = await db.execute(
            select(RollingSummary).where(
                RollingSummary.conversation_id == conversation_id
            )
        )
        summary = result.scalar_one_or_none()

        # Get message count
        msg_result = await db.execute(
            select(func.count(Message.id)).where(
                Message.conversation_id == conversation_id
            )
        )
        message_count = msg_result.scalar() or 0

        if not summary:
            # No summary exists - create if we have minimum messages
            should_create = message_count >= MIN_MESSAGES_FOR_SUMMARY
            logger.debug(
                "Summary check (no existing)",
                conversation_id=str(conversation_id),
                message_count=message_count,
                should_create=should_create,
            )
            return should_create

        # Summary exists - check if enough new messages
        new_messages = message_count - summary.messages_summarized
        should_update = new_messages >= SUMMARY_INTERVAL

        logger.debug(
            "Summary check (existing)",
            conversation_id=str(conversation_id),
            message_count=message_count,
            summarized_count=summary.messages_summarized,
            new_messages=new_messages,
            should_update=should_update,
        )

        return should_update

    async def generate_rolling_summary(
        self,
        db: AsyncSession,
        conversation_id: UUID,
    ) -> Optional[RollingSummary]:
        """
        Generate or update rolling summary for conversation.

        Args:
            db: Database session
            conversation_id: Conversation UUID

        Returns:
            RollingSummary if successful, None otherwise
        """
        # Get all messages
        result = await db.execute(
            select(Message)
            .where(Message.conversation_id == conversation_id)
            .order_by(Message.created_at)
        )
        messages = result.scalars().all()

        if len(messages) < MIN_MESSAGES_FOR_SUMMARY:
            logger.info(
                "Not enough messages for summary",
                conversation_id=str(conversation_id),
                message_count=len(messages),
            )
            return None

        # Build conversation text for summarization
        conversation_text = self._format_messages_for_summary(messages)

        # Generate summary using AI
        summary_prompt = ROLLING_SUMMARY_PROMPT.format(conversation=conversation_text)

        try:
            response = await self.sarvam.chat_completion(
                messages=[{"role": "user", "content": summary_prompt}],
                system_prompt="You are a conversation analyzer. Output only valid JSON, no other text.",
                temperature=0.3,
                max_tokens=600,
            )

            # Parse JSON response
            summary_data = self._parse_summary_response(response)

            # Get or create rolling summary
            existing_result = await db.execute(
                select(RollingSummary).where(
                    RollingSummary.conversation_id == conversation_id
                )
            )
            rolling_summary = existing_result.scalar_one_or_none()

            if not rolling_summary:
                rolling_summary = RollingSummary(conversation_id=conversation_id)
                db.add(rolling_summary)

            # Update summary fields
            rolling_summary.summary_text = summary_data.get("summary", "")
            rolling_summary.customer_intent = summary_data.get("customer_intent", "general")
            rolling_summary.interested_products = summary_data.get("interested_products", [])
            rolling_summary.mentioned_objections = summary_data.get("mentioned_objections", [])
            rolling_summary.resolved_objections = summary_data.get("resolved_objections", [])
            rolling_summary.customer_preferences = summary_data.get("customer_preferences", {})
            rolling_summary.stage = summary_data.get("stage", "inquiry")
            rolling_summary.sentiment_trend = float(summary_data.get("sentiment", 0.5))
            rolling_summary.key_points = summary_data.get("key_points", [])
            rolling_summary.messages_summarized = len(messages)
            rolling_summary.last_message_id = messages[-1].id

            await db.commit()
            await db.refresh(rolling_summary)

            logger.info(
                "Rolling summary updated",
                conversation_id=str(conversation_id),
                messages_summarized=len(messages),
                stage=rolling_summary.stage,
                intent=rolling_summary.customer_intent,
            )

            return rolling_summary

        except Exception as e:  # Was SarvamAPIError
            logger.error(
                "Sarvam API error generating summary",
                error=e.message,
                status_code=e.status_code,
                conversation_id=str(conversation_id),
            )
            return await self._create_basic_summary(db, conversation_id, messages)

        except Exception as e:
            logger.error(
                "Error generating summary",
                error=str(e),
                conversation_id=str(conversation_id),
            )
            return await self._create_basic_summary(db, conversation_id, messages)

    def _format_messages_for_summary(self, messages: List[Message]) -> str:
        """Format messages for the summary prompt."""
        lines = []
        for msg in messages:
            sender = "Customer" if msg.sender_type == SenderType.CUSTOMER else "Assistant"
            # Truncate very long messages
            content = msg.content[:500] if msg.content else "[Media]"
            lines.append(f"{sender}: {content}")
        return "\n".join(lines)

    def _parse_summary_response(self, response: str) -> Dict[str, Any]:
        """Parse JSON response from AI, handling common issues."""
        try:
            # Clean up response
            response = response.strip()

            # Remove markdown code blocks if present
            if response.startswith("```json"):
                response = response[7:]
            if response.startswith("```"):
                response = response[3:]
            if response.endswith("```"):
                response = response[:-3]

            return json.loads(response.strip())

        except json.JSONDecodeError as e:
            logger.warning(
                "Failed to parse summary JSON",
                error=str(e),
                response_preview=response[:200],
            )
            # Return minimal valid structure
            return {
                "summary": response[:300] if response else "Summary generation failed",
                "customer_intent": "general",
                "stage": "inquiry",
                "sentiment": 0.5,
            }

    async def _create_basic_summary(
        self,
        db: AsyncSession,
        conversation_id: UUID,
        messages: List[Message],
    ) -> Optional[RollingSummary]:
        """Create a basic summary when AI fails."""
        try:
            # Get or create rolling summary
            result = await db.execute(
                select(RollingSummary).where(
                    RollingSummary.conversation_id == conversation_id
                )
            )
            rolling_summary = result.scalar_one_or_none()

            if not rolling_summary:
                rolling_summary = RollingSummary(conversation_id=conversation_id)
                db.add(rolling_summary)

            # Basic analysis without AI
            customer_messages = [m for m in messages if m.sender_type == SenderType.CUSTOMER]
            all_content = " ".join(m.content.lower() for m in customer_messages if m.content)

            # Simple intent detection
            intent = "general"
            if any(w in all_content for w in ["price", "kitna", "cost", "rate"]):
                intent = "pricing_question"
            elif any(w in all_content for w in ["order", "buy", "lena", "chahiye"]):
                intent = "purchase_inquiry"

            # Simple objection detection
            objections = []
            if any(w in all_content for w in ["expensive", "mehenga", "costly"]):
                objections.append("price")
            if any(w in all_content for w in ["safe", "trust", "fraud"]):
                objections.append("trust")

            rolling_summary.summary_text = f"Conversation with {len(messages)} messages. Customer intent appears to be {intent}."
            rolling_summary.customer_intent = intent
            rolling_summary.mentioned_objections = objections
            rolling_summary.messages_summarized = len(messages)
            rolling_summary.last_message_id = messages[-1].id
            rolling_summary.stage = "inquiry"
            rolling_summary.sentiment_trend = 0.5

            await db.commit()
            await db.refresh(rolling_summary)

            logger.info(
                "Basic summary created (AI fallback)",
                conversation_id=str(conversation_id),
                messages_summarized=len(messages),
            )

            return rolling_summary

        except Exception as e:
            logger.error("Failed to create basic summary", error=str(e))
            return None

    async def get_rolling_summary(
        self,
        db: AsyncSession,
        conversation_id: UUID,
    ) -> Optional[Dict[str, Any]]:
        """
        Get rolling summary for context building.

        Args:
            db: Database session
            conversation_id: Conversation UUID

        Returns:
            Dict with summary data or None if no summary exists
        """
        result = await db.execute(
            select(RollingSummary).where(
                RollingSummary.conversation_id == conversation_id
            )
        )
        summary = result.scalar_one_or_none()

        if not summary:
            return None

        return summary.to_context_dict()

    async def get_or_create_summary(
        self,
        db: AsyncSession,
        conversation_id: UUID,
        force_update: bool = False,
    ) -> Optional[Dict[str, Any]]:
        """
        Get existing summary or create one if needed.

        This is the main entry point for the context builder.

        Args:
            db: Database session
            conversation_id: Conversation UUID
            force_update: Force regeneration even if not due

        Returns:
            Dict with summary data
        """
        # Check if update is needed
        if force_update or await self.should_update_summary(db, conversation_id):
            await self.generate_rolling_summary(db, conversation_id)

        return await self.get_rolling_summary(db, conversation_id)


# Singleton instance
summary_service = SummaryService()
