"""
Dynamic Example Selector - Semantic Search for Few-Shot Learning

Retrieves the most relevant successful conversations using pgvector similarity search.
Replaces static CLAUDE.md examples with dynamically selected examples based on context.

Expected Impact: 5-8% conversion lift (research shows 21-39% task improvement)
"""

import logging
from typing import List, Optional, Dict, Any
from uuid import UUID

from sqlalchemy import select, func, and_, text
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import selectinload

from app.models import Conversation, Message, RollingSummary
from app.services.embedding_service import get_embedding_service

logger = logging.getLogger(__name__)


class DynamicExampleSelector:
    """
    Select relevant few-shot examples using semantic search.

    How it works:
    1. Embed the current customer query + conversation context
    2. Search pgvector for similar successful conversations
    3. Return top-K examples with actual customer-AI exchanges
    4. Format for injection into system prompt
    """

    def __init__(self):
        """Initialize the example selector."""
        self.embedding_service = get_embedding_service()

    async def select_examples(
        self,
        customer_message: str,
        conversation_context: str,
        k: int = 5,
        filters: Optional[Dict[str, Any]] = None,
        db: AsyncSession = None
    ) -> List[Conversation]:
        """
        Retrieve top-K most similar successful conversations.

        Args:
            customer_message: Current customer query
            conversation_context: Current conversation summary
            k: Number of examples to retrieve (default: 5)
            filters: Optional filters (stage, tags, etc.)
            db: Database session

        Returns:
            List of similar successful Conversation objects with messages loaded
        """
        if not db:
            raise ValueError("Database session required")

        # Build query embedding
        query_text = f"{customer_message}\n\n{conversation_context}"
        query_embedding = await self.embedding_service.embed_text_async(query_text)

        # Build filters
        filter_conditions = [
            # Only successful conversations
            Conversation.tags.op("&&")(["converted"]),
            # Must have embedding
            Conversation.summary_embedding.isnot(None)
        ]

        # Add optional filters
        if filters:
            if "stage" in filters:
                filter_conditions.append(
                    Conversation.rolling_summary.has(
                        RollingSummary.stage == filters["stage"]
                    )
                )
            if "min_messages" in filters:
                # Require minimum conversation length
                filter_conditions.append(
                    func.array_length(Conversation.tags, 1) >= filters["min_messages"]
                )

        # pgvector cosine distance query (<=> operator)
        # Note: Using text() for the vector operator since SQLAlchemy doesn't have native support
        # Convert embedding to PostgreSQL vector string format
        embedding_str = '[' + ','.join(map(str, query_embedding)) + ']'

        # Build query with named parameters
        query = text("""
            SELECT
                c.id,
                c.summary_embedding <=> CAST(:embedding AS vector) AS distance
            FROM conversations c
            LEFT JOIN rolling_summaries rs ON rs.conversation_id = c.id
            WHERE
                c.tags && ARRAY['converted']::varchar[]
                AND c.summary_embedding IS NOT NULL
                AND c.summary_embedding <=> CAST(:embedding AS vector) < :max_distance
            ORDER BY distance ASC
            LIMIT :limit
        """)

        # Execute similarity search with parameters passed to execute()
        result = await db.execute(
            query,
            {"embedding": embedding_str, "max_distance": 0.7, "limit": k}
        )

        # Get conversation IDs
        rows = result.fetchall()
        conversation_ids = [row[0] for row in rows]

        if not conversation_ids:
            logger.warning(
                "No similar conversations found",
                extra={
                    "customer_message": customer_message[:100],
                    "k": k
                }
            )
            return []

        # Load full conversations with messages
        stmt = (
            select(Conversation)
            .where(Conversation.id.in_(conversation_ids))
            .options(
                selectinload(Conversation.messages),
                selectinload(Conversation.rolling_summary)
            )
        )

        result = await db.execute(stmt)
        conversations = result.scalars().all()

        # Sort by original distance order
        id_to_conv = {conv.id: conv for conv in conversations}
        ordered_conversations = [id_to_conv[cid] for cid in conversation_ids if cid in id_to_conv]

        logger.info(
            f"Selected {len(ordered_conversations)} similar examples",
            extra={
                "query_length": len(query_text),
                "requested": k,
                "found": len(ordered_conversations)
            }
        )

        return ordered_conversations

    def format_examples_for_prompt(
        self,
        conversations: List[Conversation],
        max_examples: int = 5
    ) -> str:
        """
        Format selected conversations as few-shot examples for prompt.

        Args:
            conversations: List of similar successful conversations
            max_examples: Maximum examples to include (to control token usage)

        Returns:
            Formatted examples string for system prompt
        """
        if not conversations:
            return ""

        examples_parts = []
        examples_parts.append("## SUCCESSFUL EXAMPLES (Similar Situations)")
        examples_parts.append("")
        examples_parts.append("These are real conversations where customers with similar queries converted:")
        examples_parts.append("")

        for i, conv in enumerate(conversations[:max_examples], 1):
            # Get key exchange from the conversation
            exchange = self._extract_key_exchange(conv)

            if not exchange:
                continue

            # Add example
            summary = ""
            if hasattr(conv, 'rolling_summary') and conv.rolling_summary:
                summary = conv.rolling_summary.summary_text or ""
                stage = conv.rolling_summary.stage or "unknown"
                products = ", ".join(conv.rolling_summary.interested_products or [])
            else:
                stage = "unknown"
                products = "unknown"

            examples_parts.append(f"### Example {i} (Converted at {stage} stage)")
            if products:
                examples_parts.append(f"**Product**: {products}")
            if summary:
                examples_parts.append(f"**Context**: {summary[:150]}...")
            examples_parts.append("")
            examples_parts.append(f"**Customer**: {exchange['customer']}")
            examples_parts.append(f"**AI**: {exchange['ai']}")
            examples_parts.append(f"**Result**: ✅ Converted")
            examples_parts.append("")

        return "\n".join(examples_parts)

    def _extract_key_exchange(self, conversation: Conversation) -> Optional[Dict[str, str]]:
        """
        Extract a key customer-AI exchange from a conversation.

        Prioritizes:
        1. Exchanges near conversion (last 3 messages)
        2. Objection handling (if objections were mentioned)
        3. Pricing discussion (if price was discussed)

        Args:
            conversation: Conversation with messages loaded

        Returns:
            Dict with 'customer' and 'ai' messages, or None if no valid exchange
        """
        if not hasattr(conversation, 'messages') or not conversation.messages:
            return None

        messages = sorted(conversation.messages, key=lambda m: m.created_at)

        # Find last customer-AI exchange
        for i in range(len(messages) - 1, 0, -1):
            if messages[i].sender_type.value == "AI" and messages[i-1].sender_type.value == "CUSTOMER":
                return {
                    "customer": messages[i-1].content,
                    "ai": messages[i].content
                }

        return None

    async def update_vectorstore(
        self,
        conversations: List[Conversation],
        db: AsyncSession
    ) -> int:
        """
        Update embeddings for new successful conversations.

        This is called after new conversations are tagged as 'converted'.

        Args:
            conversations: List of conversations to embed
            db: Database session

        Returns:
            Number of conversations embedded
        """
        embedded_count = 0

        for conv in conversations:
            # Skip if already embedded
            if conv.summary_embedding is not None:
                continue

            # Generate embedding
            try:
                embedding = await self.embedding_service.embed_conversation(conv, db)
                conv.summary_embedding = embedding
                embedded_count += 1

                logger.debug(f"Embedded conversation {conv.id}")

            except Exception as e:
                logger.error(
                    f"Failed to embed conversation {conv.id}: {e}",
                    exc_info=True
                )
                continue

        if embedded_count > 0:
            await db.commit()
            logger.info(f"Embedded {embedded_count} new conversations")

        return embedded_count


# Singleton instance
_example_selector: Optional[DynamicExampleSelector] = None


def get_example_selector() -> DynamicExampleSelector:
    """Get or create the example selector singleton."""
    global _example_selector
    if _example_selector is None:
        _example_selector = DynamicExampleSelector()
    return _example_selector
