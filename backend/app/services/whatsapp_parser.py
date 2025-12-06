"""
CarbonCraft AI System - WhatsApp Chat Parser

Parses WhatsApp exported chat files (.txt format) for training the Teacher AI.
Handles multiple date/time formats used by WhatsApp across different regions.

Features:
- Multi-format date/time parsing (US, EU, Indian formats)
- Message type detection (text, media, deleted, system)
- Business vs customer message identification
- Conversation metrics calculation
- Token-efficient output for AI analysis
"""

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Dict, List, Optional, Tuple

logger = logging.getLogger(__name__)


class MessageType(str, Enum):
    """Type of WhatsApp message"""
    TEXT = "text"
    MEDIA = "media"
    DELETED = "deleted"
    SYSTEM = "system"


@dataclass
class ParsedMessage:
    """Represents a single parsed WhatsApp message"""
    timestamp: datetime
    sender: str
    content: str
    message_type: MessageType
    is_customer: bool
    is_business: bool

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization"""
        return {
            "timestamp": self.timestamp.isoformat(),
            "sender": "CUSTOMER" if self.is_customer else "CARBONCRAFT",
            "content": self.content,
            "type": self.message_type.value
        }


@dataclass
class ParsedConversation:
    """Represents a parsed WhatsApp conversation"""
    customer_phone: str
    messages: List[ParsedMessage]
    total_messages: int
    customer_messages: int
    business_messages: int
    duration_days: int
    first_message: Optional[datetime]
    last_message: Optional[datetime]
    has_media: bool

    def to_dict(self) -> dict:
        """Convert to dictionary for JSON serialization"""
        return {
            "customer_phone": self.customer_phone,
            "total_messages": self.total_messages,
            "customer_messages": self.customer_messages,
            "business_messages": self.business_messages,
            "duration_days": self.duration_days,
            "first_message": self.first_message.isoformat() if self.first_message else None,
            "last_message": self.last_message.isoformat() if self.last_message else None,
            "has_media": self.has_media
        }

    def get_conversation_text(self, include_timestamps: bool = True) -> str:
        """
        Get formatted conversation text for AI analysis.

        Args:
            include_timestamps: Whether to include timestamps in output

        Returns:
            Formatted conversation string
        """
        lines = []
        for msg in self.messages:
            if msg.message_type == MessageType.SYSTEM:
                continue

            sender = "CUSTOMER" if msg.is_customer else "CARBONCRAFT"

            if msg.message_type == MessageType.MEDIA:
                content = "[Media/Image sent]"
            elif msg.message_type == MessageType.DELETED:
                content = "[Message deleted]"
            else:
                content = msg.content

            if include_timestamps:
                ts = msg.timestamp.strftime("%m/%d %H:%M")
                lines.append(f"[{ts}] {sender}: {content}")
            else:
                lines.append(f"{sender}: {content}")

        return "\n".join(lines)

    def get_summary_for_compression(self) -> str:
        """
        Get a compressed version for token-efficient processing.

        Groups consecutive messages by same sender to reduce tokens.
        This format is optimized for the summarization step.

        Returns:
            Compressed conversation string
        """
        # Group consecutive messages by same sender
        grouped: List[Tuple[str, List[str]]] = []
        current_sender: Optional[str] = None
        current_messages: List[str] = []

        for msg in self.messages:
            if msg.message_type == MessageType.SYSTEM:
                continue

            sender = "C" if msg.is_customer else "B"  # Short identifiers

            if sender != current_sender:
                if current_messages:
                    grouped.append((current_sender, current_messages))
                current_sender = sender
                current_messages = []

            if msg.message_type == MessageType.MEDIA:
                current_messages.append("[media]")
            elif msg.message_type != MessageType.DELETED:
                # Truncate very long messages to save tokens
                content = msg.content[:200] + "..." if len(msg.content) > 200 else msg.content
                current_messages.append(content)

        if current_messages and current_sender:
            grouped.append((current_sender, current_messages))

        # Format grouped messages
        lines = []
        for sender, messages in grouped:
            combined = " | ".join(messages)
            lines.append(f"{sender}: {combined}")

        return "\n".join(lines)

    def get_customer_messages_only(self) -> List[str]:
        """Get only customer messages for intent analysis"""
        return [
            msg.content for msg in self.messages
            if msg.is_customer and msg.message_type == MessageType.TEXT
        ]

    def get_business_messages_only(self) -> List[str]:
        """Get only business messages for response analysis"""
        return [
            msg.content for msg in self.messages
            if msg.is_business and msg.message_type == MessageType.TEXT
        ]


class WhatsAppParser:
    """
    Parses WhatsApp exported chat files (.txt format).

    Handles multiple date/time formats used by WhatsApp across regions:
    - US format: 9/27/25, 9:07 PM - +91 95695 74409: Hello
    - EU format: 27/09/2025, 21:07 - +91 95695 74409: Hello
    - Format with brackets: [27/09/2025, 21:07] +91 95695 74409: Hello
    """

    # Multiple patterns for different WhatsApp export formats
    MESSAGE_PATTERNS = [
        # US format: 9/27/25, 9:07 PM - +91 95695 74409: Hello
        r'^(\d{1,2}/\d{1,2}/\d{2,4}),?\s+(\d{1,2}:\d{2}(?::\d{2})?\s*(?:AM|PM|am|pm)?)\s*-\s*([^:]+):\s*(.*)$',
        # EU format: 27/09/2025, 21:07 - +91 95695 74409: Hello
        r'^(\d{1,2}/\d{1,2}/\d{2,4}),?\s+(\d{1,2}:\d{2}(?::\d{2})?)\s*-\s*([^:]+):\s*(.*)$',
        # Format with brackets: [27/09/2025, 21:07] +91 95695 74409: Hello
        r'^\[(\d{1,2}/\d{1,2}/\d{2,4}),?\s+(\d{1,2}:\d{2}(?::\d{2})?)\]\s*([^:]+):\s*(.*)$',
        # Indian format: 27-09-2025, 21:07 - +91 95695 74409: Hello
        r'^(\d{1,2}-\d{1,2}-\d{2,4}),?\s+(\d{1,2}:\d{2}(?::\d{2})?\s*(?:AM|PM|am|pm)?)\s*-\s*([^:]+):\s*(.*)$',
    ]

    # Pattern for system messages (no sender name with colon)
    SYSTEM_PATTERN = r'^(\d{1,2}[/-]\d{1,2}[/-]\d{2,4}),?\s+(\d{1,2}:\d{2}(?::\d{2})?\s*(?:AM|PM|am|pm)?)\s*-\s*(.+)$'

    # Identifiers for business (CarbonCraft) messages
    BUSINESS_IDENTIFIERS = [
        'carboncraft', 'carbon craft', 'carbon_craft',
        'business', 'official', 'support', 'harshal',
        'carboncraft.in', '+91 89990 10753', '+918999010753',
        '8999010753', '89990 10753'
    ]

    def __init__(self):
        """Initialize parser with compiled regex patterns"""
        self.compiled_patterns = [
            re.compile(p, re.IGNORECASE | re.MULTILINE)
            for p in self.MESSAGE_PATTERNS
        ]
        self.system_pattern = re.compile(self.SYSTEM_PATTERN, re.IGNORECASE)

    def parse_file(self, file_path: str) -> ParsedConversation:
        """
        Parse a WhatsApp chat export file.

        Args:
            file_path: Path to the .txt file

        Returns:
            ParsedConversation object
        """
        with open(file_path, 'r', encoding='utf-8') as f:
            content = f.read()
        return self.parse_content(content)

    def parse_content(self, content: str) -> ParsedConversation:
        """
        Parse WhatsApp chat content string.

        Args:
            content: Raw WhatsApp export text

        Returns:
            ParsedConversation object
        """
        lines = content.split('\n')
        messages: List[ParsedMessage] = []
        current_message: Optional[ParsedMessage] = None
        customer_phone: Optional[str] = None
        business_phone: Optional[str] = None

        for line in lines:
            line = line.strip()
            if not line:
                continue

            # Try to parse as a new message
            parsed = self._parse_line(line)

            if parsed:
                # Save previous message
                if current_message:
                    messages.append(current_message)
                current_message = parsed

                # Identify customer phone (first non-business sender with phone format)
                if current_message.is_customer and not customer_phone:
                    if self._looks_like_phone(current_message.sender):
                        customer_phone = current_message.sender

                # Identify business phone
                if current_message.is_business and not business_phone:
                    if self._looks_like_phone(current_message.sender):
                        business_phone = current_message.sender

            elif current_message:
                # Multi-line message continuation
                current_message.content += '\n' + line

        # Add last message
        if current_message:
            messages.append(current_message)

        # Filter out system messages for analysis
        chat_messages = [m for m in messages if m.message_type != MessageType.SYSTEM]

        # Calculate metrics
        customer_msgs = [m for m in chat_messages if m.is_customer]
        business_msgs = [m for m in chat_messages if m.is_business]

        return ParsedConversation(
            customer_phone=customer_phone or "Unknown",
            messages=chat_messages,
            total_messages=len(chat_messages),
            customer_messages=len(customer_msgs),
            business_messages=len(business_msgs),
            duration_days=self._calculate_duration(chat_messages),
            first_message=chat_messages[0].timestamp if chat_messages else None,
            last_message=chat_messages[-1].timestamp if chat_messages else None,
            has_media=any(m.message_type == MessageType.MEDIA for m in chat_messages)
        )

    def _parse_line(self, line: str) -> Optional[ParsedMessage]:
        """
        Parse a single line of chat.

        Args:
            line: A line from the WhatsApp export

        Returns:
            ParsedMessage if successfully parsed, None otherwise
        """
        # Try each message pattern
        for pattern in self.compiled_patterns:
            match = pattern.match(line)
            if match:
                date_str, time_str, sender, content = match.groups()
                timestamp = self._parse_timestamp(date_str, time_str)
                message_type = self._determine_message_type(content)

                sender_lower = sender.lower().strip()
                is_business = any(b in sender_lower for b in self.BUSINESS_IDENTIFIERS)
                is_customer = not is_business

                return ParsedMessage(
                    timestamp=timestamp,
                    sender=sender.strip(),
                    content=content.strip(),
                    message_type=message_type,
                    is_customer=is_customer,
                    is_business=is_business
                )

        # Check for system message (no colon after sender)
        system_match = self.system_pattern.match(line)
        if system_match:
            content = system_match.group(3)
            # System messages don't have sender: content format
            if ':' not in content or 'encrypted' in content.lower():
                return ParsedMessage(
                    timestamp=self._parse_timestamp(
                        system_match.group(1),
                        system_match.group(2)
                    ),
                    sender="System",
                    content=content,
                    message_type=MessageType.SYSTEM,
                    is_customer=False,
                    is_business=False
                )

        return None

    def _parse_timestamp(self, date_str: str, time_str: str) -> datetime:
        """
        Parse timestamp from various date/time formats.

        Args:
            date_str: Date portion (e.g., "9/27/25", "27/09/2025")
            time_str: Time portion (e.g., "9:07 PM", "21:07")

        Returns:
            datetime object
        """
        # Normalize the date string (replace - with /)
        date_str = date_str.replace('-', '/')
        datetime_str = f"{date_str} {time_str}".strip()

        formats = [
            # US formats (month/day/year)
            "%m/%d/%y %I:%M %p",
            "%m/%d/%y %I:%M%p",
            "%m/%d/%Y %I:%M %p",
            "%m/%d/%y %H:%M",
            "%m/%d/%Y %H:%M",
            # EU/Indian formats (day/month/year)
            "%d/%m/%y %H:%M",
            "%d/%m/%Y %H:%M",
            "%d/%m/%y %I:%M %p",
            "%d/%m/%Y %I:%M %p",
            # Additional variations
            "%m/%d/%y %I:%M:%S %p",
            "%d/%m/%y %H:%M:%S",
        ]

        for fmt in formats:
            try:
                return datetime.strptime(datetime_str, fmt)
            except ValueError:
                continue

        # Last resort: try to extract numbers and build datetime
        logger.warning(f"Could not parse timestamp: {datetime_str}, using current time")
        return datetime.now()

    def _determine_message_type(self, content: str) -> MessageType:
        """
        Determine the type of message from content.

        Args:
            content: Message content

        Returns:
            MessageType enum value
        """
        content_lower = content.lower()

        if '<media omitted>' in content_lower or 'image omitted' in content_lower:
            return MessageType.MEDIA
        elif 'this message was deleted' in content_lower:
            return MessageType.DELETED
        elif 'messages and calls are end-to-end encrypted' in content_lower:
            return MessageType.SYSTEM
        elif 'you deleted this message' in content_lower:
            return MessageType.DELETED
        elif content_lower.startswith('‎'):  # Special WhatsApp system message prefix
            return MessageType.SYSTEM

        return MessageType.TEXT

    def _calculate_duration(self, messages: List[ParsedMessage]) -> int:
        """
        Calculate conversation duration in days.

        Args:
            messages: List of parsed messages

        Returns:
            Duration in days
        """
        if not messages or len(messages) < 2:
            return 0

        first = messages[0].timestamp
        last = messages[-1].timestamp
        return max(0, (last - first).days)

    def _looks_like_phone(self, sender: str) -> bool:
        """
        Check if sender looks like a phone number.

        Args:
            sender: Sender string

        Returns:
            True if it looks like a phone number
        """
        # Remove common prefixes and spaces
        cleaned = sender.replace('+', '').replace(' ', '').replace('-', '')
        # Check if mostly digits
        digit_count = sum(1 for c in cleaned if c.isdigit())
        return digit_count >= 10

    def parse_multiple_files(
        self,
        file_contents: List[Tuple[str, str]]
    ) -> List[ParsedConversation]:
        """
        Parse multiple WhatsApp exports.

        Args:
            file_contents: List of (filename, content) tuples

        Returns:
            List of ParsedConversation objects
        """
        conversations = []
        for filename, content in file_contents:
            try:
                parsed = self.parse_content(content)
                conversations.append(parsed)
                logger.info(
                    f"Parsed {filename}: {parsed.total_messages} messages, "
                    f"{parsed.customer_messages} customer, {parsed.business_messages} business"
                )
            except Exception as e:
                logger.error(f"Failed to parse {filename}: {e}")

        return conversations


# Singleton instance for convenience
whatsapp_parser = WhatsAppParser()
