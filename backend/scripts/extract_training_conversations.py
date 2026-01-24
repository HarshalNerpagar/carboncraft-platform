"""
Extract diverse conversation patterns for AI training.

This script extracts ~200 conversations with diverse patterns:
- Successful sales (converted customers)
- Failed sales (lost leads)
- Ghost customers (no response)
- Price objections
- Product inquiries
- Escalations
- Various customer journey stages

Usage:
    docker exec carboncraft_backend python scripts/extract_training_conversations.py
"""

import asyncio
import json
from datetime import datetime, timedelta
from typing import List, Dict, Any, Optional
from uuid import UUID

from sqlalchemy import select, func, and_, or_, desc
from sqlalchemy.orm import selectinload

from app.core.database import async_session_maker
from app.models.conversation import Conversation, ConversationStatus
from app.models.customer import Customer, LeadStatus
from app.models.message import Message, SenderType
from app.models.order import Order


class ConversationExtractor:
    """Extract diverse conversation patterns for training."""

    def __init__(self):
        self.conversations = []
        self.pattern_counts = {
            "successful_sale": 0,
            "failed_sale": 0,
            "ghost_customer": 0,
            "price_objection": 0,
            "escalation": 0,
            "product_inquiry": 0,
            "repeat_customer": 0,
            "quick_conversion": 0,
            "long_conversation": 0,
            "short_inquiry": 0,
            "payment_discussion": 0,
            "design_discussion": 0,
            "shipping_inquiry": 0,
            "general_chat": 0,
        }
        # Target counts for each pattern (to ensure diversity)
        self.target_counts = {
            "successful_sale": 35,
            "failed_sale": 25,
            "ghost_customer": 20,
            "price_objection": 20,
            "escalation": 15,
            "product_inquiry": 20,
            "repeat_customer": 10,
            "quick_conversion": 10,
            "long_conversation": 15,
            "short_inquiry": 10,
            "payment_discussion": 10,
            "design_discussion": 10,
            "shipping_inquiry": 10,
            "general_chat": 10,
        }

    def classify_conversation(
        self,
        conversation: Conversation,
        customer: Customer,
        messages: List[Message],
        orders: List[Order]
    ) -> List[str]:
        """Classify conversation into patterns."""
        patterns = []

        if not messages:
            return patterns

        # Get message texts for analysis
        message_texts = [m.content.lower() for m in messages if m.content]
        all_text = " ".join(message_texts)

        customer_messages = [m for m in messages if m.sender_type == SenderType.CUSTOMER]
        ai_messages = [m for m in messages if m.sender_type in [SenderType.AI, SenderType.AGENT]]

        # 1. Successful Sale
        if customer.is_converted or orders:
            patterns.append("successful_sale")

        # 2. Failed Sale
        if customer.lead_status == LeadStatus.CLOSED_LOST:
            patterns.append("failed_sale")

        # 3. Ghost Customer (customer stopped responding)
        if len(customer_messages) >= 2 and len(ai_messages) >= 2:
            if messages[-1].sender_type in [SenderType.AI, SenderType.AGENT]:
                # Last message was from AI/agent, customer didn't respond
                time_since_last = datetime.now(messages[-1].created_at.tzinfo) - messages[-1].created_at
                if time_since_last > timedelta(days=2):
                    patterns.append("ghost_customer")

        # 4. Price Objection
        price_keywords = ["expensive", "costly", "price", "mehenga", "budget", "afford",
                         "discount", "offer", "kam", "zyada", "rate", "cost", "paisa"]
        if any(kw in all_text for kw in price_keywords):
            patterns.append("price_objection")

        # 5. Escalation
        if conversation.status == ConversationStatus.ESCALATED or conversation.needs_attention:
            patterns.append("escalation")

        # 6. Product Inquiry
        product_keywords = ["matte", "glossy", "gold", "rose", "nfc", "metal", "card",
                          "black", "silver", "design", "custom", "material"]
        if any(kw in all_text for kw in product_keywords):
            patterns.append("product_inquiry")

        # 7. Repeat Customer
        if customer.total_orders > 1:
            patterns.append("repeat_customer")

        # 8. Quick Conversion (converted within 10 messages)
        if customer.is_converted and len(messages) <= 15:
            patterns.append("quick_conversion")

        # 9. Long Conversation (20+ messages)
        if len(messages) >= 20:
            patterns.append("long_conversation")

        # 10. Short Inquiry (under 5 messages)
        if len(messages) <= 5:
            patterns.append("short_inquiry")

        # 11. Payment Discussion
        payment_keywords = ["payment", "pay", "upi", "gpay", "phonpe", "paytm",
                          "advance", "remaining", "1000", "paid", "transaction"]
        if any(kw in all_text for kw in payment_keywords):
            patterns.append("payment_discussion")

        # 12. Design Discussion
        design_keywords = ["design", "logo", "photo", "image", "name", "custom",
                          "engraving", "print", "color", "font", "style"]
        if any(kw in all_text for kw in design_keywords):
            patterns.append("design_discussion")

        # 13. Shipping Inquiry
        shipping_keywords = ["delivery", "shipping", "address", "courier", "track",
                           "deliver", "days", "time", "when", "receive", "delhivery"]
        if any(kw in all_text for kw in shipping_keywords):
            patterns.append("shipping_inquiry")

        # 14. General Chat (catch-all for variety)
        if not patterns or (len(patterns) == 1 and patterns[0] in ["short_inquiry", "long_conversation"]):
            patterns.append("general_chat")

        return patterns

    def format_conversation(
        self,
        conversation: Conversation,
        customer: Customer,
        messages: List[Message],
        orders: List[Order],
        patterns: List[str]
    ) -> Dict[str, Any]:
        """Format a conversation for training output."""

        formatted_messages = []
        for msg in sorted(messages, key=lambda m: m.created_at):
            sender = "Customer" if msg.sender_type == SenderType.CUSTOMER else "AI"
            formatted_messages.append({
                "sender": sender,
                "message": msg.content,
                "timestamp": msg.created_at.isoformat() if msg.created_at else None,
                "type": msg.message_type.value if msg.message_type else "text"
            })

        return {
            "conversation_id": str(conversation.id),
            "patterns": patterns,
            "outcome": "converted" if customer.is_converted else ("lost" if customer.lead_status == LeadStatus.CLOSED_LOST else "ongoing"),
            "customer_info": {
                "lead_status": customer.lead_status.value if customer.lead_status else None,
                "is_converted": customer.is_converted,
                "total_orders": customer.total_orders,
                "lead_score": customer.lead_score,
                "preferred_language": customer.preferred_language,
                "preferred_products": customer.preferred_products,
            },
            "conversation_metadata": {
                "channel": conversation.channel.value if conversation.channel else "whatsapp",
                "status": conversation.status.value if conversation.status else None,
                "message_count": len(messages),
                "started_at": conversation.started_at.isoformat() if conversation.started_at else None,
                "tags": conversation.tags or [],
            },
            "has_orders": len(orders) > 0,
            "messages": formatted_messages,
        }

    def needs_pattern(self, patterns: List[str]) -> bool:
        """Check if we still need conversations with these patterns."""
        for pattern in patterns:
            if self.pattern_counts.get(pattern, 0) < self.target_counts.get(pattern, 10):
                return True
        return False

    def update_pattern_counts(self, patterns: List[str]):
        """Update pattern counts."""
        for pattern in patterns:
            self.pattern_counts[pattern] = self.pattern_counts.get(pattern, 0) + 1

    async def extract_conversations(self, target_count: int = 200) -> List[Dict]:
        """Extract diverse conversations from the database."""

        async with async_session_maker() as session:
            # Get total count first
            count_result = await session.execute(
                select(func.count(Conversation.id))
            )
            total_conversations = count_result.scalar()
            print(f"Total conversations in database: {total_conversations}")

            # PRIORITY 1: Fetch conversations from CONVERTED customers first
            converted_query = (
                select(Conversation)
                .join(Customer, Conversation.customer_id == Customer.id)
                .options(
                    selectinload(Conversation.customer),
                    selectinload(Conversation.messages),
                    selectinload(Conversation.orders)
                )
                .where(Customer.is_converted == True)
                .order_by(desc(Conversation.started_at))
                .limit(150)
            )
            converted_result = await session.execute(converted_query)
            converted_conversations = converted_result.scalars().all()
            print(f"Loaded {len(converted_conversations)} conversations from converted customers")

            # PRIORITY 2: Fetch recent conversations for other patterns
            recent_query = (
                select(Conversation)
                .options(
                    selectinload(Conversation.customer),
                    selectinload(Conversation.messages),
                    selectinload(Conversation.orders)
                )
                .order_by(desc(Conversation.started_at))
                .limit(1000)
            )
            recent_result = await session.execute(recent_query)
            recent_conversations = recent_result.scalars().all()

            # Combine: converted first, then recent
            all_conversations = list(converted_conversations) + [
                c for c in recent_conversations
                if c.id not in {cc.id for cc in converted_conversations}
            ]
            print(f"Total unique conversations to analyze: {len(all_conversations)}")

            extracted = []
            seen_ids = set()

            # First pass: prioritize conversations that fill needed patterns
            for conv in all_conversations:
                if len(extracted) >= target_count:
                    break

                if conv.id in seen_ids:
                    continue

                if not conv.customer or not conv.messages:
                    continue

                # Skip conversations with very few messages
                if len(conv.messages) < 3:
                    continue

                messages = sorted(conv.messages, key=lambda m: m.created_at)
                patterns = self.classify_conversation(
                    conv, conv.customer, messages, list(conv.orders)
                )

                if self.needs_pattern(patterns):
                    formatted = self.format_conversation(
                        conv, conv.customer, messages, list(conv.orders), patterns
                    )
                    extracted.append(formatted)
                    seen_ids.add(conv.id)
                    self.update_pattern_counts(patterns)

            # Second pass: fill remaining slots with any diverse conversations
            for conv in all_conversations:
                if len(extracted) >= target_count:
                    break

                if conv.id in seen_ids:
                    continue

                if not conv.customer or not conv.messages:
                    continue

                if len(conv.messages) < 3:
                    continue

                messages = sorted(conv.messages, key=lambda m: m.created_at)
                patterns = self.classify_conversation(
                    conv, conv.customer, messages, list(conv.orders)
                )

                formatted = self.format_conversation(
                    conv, conv.customer, messages, list(conv.orders), patterns
                )
                extracted.append(formatted)
                seen_ids.add(conv.id)
                self.update_pattern_counts(patterns)

            return extracted

    def generate_text_format(self, conversations: List[Dict]) -> str:
        """Generate training-ready text format."""

        output_lines = []
        output_lines.append("=" * 80)
        output_lines.append("CARBONCRAFT AI TRAINING DATASET")
        output_lines.append(f"Generated: {datetime.now().isoformat()}")
        output_lines.append(f"Total Conversations: {len(conversations)}")
        output_lines.append("=" * 80)
        output_lines.append("")

        # Pattern summary
        output_lines.append("PATTERN DISTRIBUTION:")
        output_lines.append("-" * 40)
        for pattern, count in sorted(self.pattern_counts.items(), key=lambda x: -x[1]):
            if count > 0:
                output_lines.append(f"  {pattern}: {count}")
        output_lines.append("")
        output_lines.append("=" * 80)
        output_lines.append("")

        # Each conversation
        for i, conv in enumerate(conversations, 1):
            output_lines.append(f"{'='*80}")
            output_lines.append(f"CONVERSATION {i}/{len(conversations)}")
            output_lines.append(f"{'='*80}")
            output_lines.append(f"ID: {conv['conversation_id']}")
            output_lines.append(f"Patterns: {', '.join(conv['patterns'])}")
            output_lines.append(f"Outcome: {conv['outcome']}")
            output_lines.append(f"Message Count: {conv['conversation_metadata']['message_count']}")
            output_lines.append(f"Lead Status: {conv['customer_info']['lead_status']}")
            output_lines.append(f"Lead Score: {conv['customer_info']['lead_score']}")
            output_lines.append(f"Has Orders: {conv['has_orders']}")
            output_lines.append("")
            output_lines.append("-" * 40)
            output_lines.append("MESSAGES:")
            output_lines.append("-" * 40)

            for msg in conv['messages']:
                sender_label = f"[{msg['sender'].upper()}]"
                # Handle multiline messages
                message_lines = msg['message'].split('\n') if msg['message'] else [""]
                output_lines.append(f"{sender_label}: {message_lines[0]}")
                for line in message_lines[1:]:
                    output_lines.append(f"         {line}")
                output_lines.append("")

            output_lines.append("")

        return "\n".join(output_lines)


async def main():
    """Main extraction function."""
    print("Starting conversation extraction for AI training...")
    print("=" * 60)

    extractor = ConversationExtractor()

    try:
        conversations = await extractor.extract_conversations(target_count=200)

        print(f"\nExtracted {len(conversations)} conversations")
        print("\nPattern distribution:")
        for pattern, count in sorted(extractor.pattern_counts.items(), key=lambda x: -x[1]):
            if count > 0:
                print(f"  {pattern}: {count}")

        # Generate outputs
        # 1. JSON format (structured data)
        json_output_path = "/app/scripts/output/training_conversations.json"
        with open(json_output_path, 'w', encoding='utf-8') as f:
            json.dump(conversations, f, ensure_ascii=False, indent=2)
        print(f"\nJSON saved to: {json_output_path}")

        # 2. Text format (human-readable for Claude web)
        text_output = extractor.generate_text_format(conversations)
        text_output_path = "/app/scripts/output/training_conversations.txt"
        with open(text_output_path, 'w', encoding='utf-8') as f:
            f.write(text_output)
        print(f"Text saved to: {text_output_path}")

        print("\n" + "=" * 60)
        print("EXTRACTION COMPLETE!")
        print("=" * 60)
        print(f"Files generated:")
        print(f"  1. {json_output_path} - Structured JSON format")
        print(f"  2. {text_output_path} - Human-readable text format")
        print("\nUse the .txt file for Claude web training.")

    except Exception as e:
        print(f"Error during extraction: {e}")
        import traceback
        traceback.print_exc()
        raise


if __name__ == "__main__":
    asyncio.run(main())
