"""
CarbonCraft - Sentiment Analysis Service

Analyzes customer messages to detect sentiment and emotional signals.
Uses keyword-based analysis with Hindi/Hinglish support.
"""

import logging
from typing import Dict, List, Tuple
from dataclasses import dataclass

logger = logging.getLogger(__name__)


@dataclass
class SentimentResult:
    """Result of sentiment analysis."""
    sentiment: str  # positive, negative, neutral
    score: float  # 0.0 to 1.0
    positive_signals: int
    negative_signals: int
    detected_keywords: List[str]


class SentimentService:
    """
    Analyzes sentiment in customer messages.

    Supports English, Hindi, and Hinglish (mixed) text.
    """

    # Positive signals (English + Hinglish)
    POSITIVE_SIGNALS = [
        # English
        "great", "thanks", "thank you", "perfect", "awesome", "love",
        "interested", "want to order", "how to pay", "send details",
        "amazing", "excellent", "good", "nice", "beautiful", "wow",
        "yes please", "definitely", "sure", "okay", "ok", "confirm",
        # Hinglish
        "bahut acha", "mast hai", "sahi hai", "theek hai", "haan",
        "bilkul", "zaroor", "chahiye", "bhejdo", "dedo", "karwana hai",
        "order karna hai", "lena hai", "pasand aaya", "accha laga",
        "bahut pasand", "super", "dhanywad", "shukriya", "dhanyavaad",
    ]

    # Negative signals (English + Hinglish)
    NEGATIVE_SIGNALS = [
        # English
        "expensive", "costly", "too much", "no thanks", "not interested",
        "scam", "fraud", "waste", "bad", "poor", "terrible", "worst",
        "not good", "doesn't work", "fake", "cheating", "problem",
        "issue", "complaint", "refund", "cancel", "angry", "frustrated",
        # Hinglish
        "bahut mehenga", "mehenga hai", "nahi chahiye", "nahi lena",
        "fraud hai", "scam hai", "bekaar", "bakwaas", "kharab",
        "problem hai", "issue hai", "refund do", "cancel karo",
        "gussa", "pareshaan", "nahi milega", "trust nahi",
    ]

    # Question signals (need more info)
    QUESTION_SIGNALS = [
        "?", "what", "how", "when", "where", "why", "which", "can",
        "kya", "kaise", "kab", "kahaan", "kyun", "kitna", "konsa",
    ]

    # Urgency signals
    URGENCY_SIGNALS = [
        "urgent", "asap", "today", "now", "immediately", "quickly",
        "jaldi", "abhi", "aaj", "turant", "fauran",
    ]

    def analyze_message(self, content: str) -> SentimentResult:
        """
        Analyze sentiment of a single message.

        Args:
            content: Message content

        Returns:
            SentimentResult with sentiment analysis
        """
        if not content:
            return SentimentResult(
                sentiment="neutral",
                score=0.5,
                positive_signals=0,
                negative_signals=0,
                detected_keywords=[]
            )

        content_lower = content.lower()
        detected_keywords = []

        # Count positive signals
        positive_count = 0
        for signal in self.POSITIVE_SIGNALS:
            if signal in content_lower:
                positive_count += 1
                detected_keywords.append(f"+{signal}")

        # Count negative signals
        negative_count = 0
        for signal in self.NEGATIVE_SIGNALS:
            if signal in content_lower:
                negative_count += 1
                detected_keywords.append(f"-{signal}")

        # Determine sentiment
        if positive_count > negative_count:
            sentiment = "positive"
            score = min(1.0, 0.5 + (positive_count * 0.1))
        elif negative_count > positive_count:
            sentiment = "negative"
            score = max(0.0, 0.5 - (negative_count * 0.1))
        else:
            sentiment = "neutral"
            score = 0.5

        return SentimentResult(
            sentiment=sentiment,
            score=score,
            positive_signals=positive_count,
            negative_signals=negative_count,
            detected_keywords=detected_keywords[:10]  # Limit to 10
        )

    def analyze_conversation(
        self,
        messages: List[Dict]
    ) -> Dict:
        """
        Analyze sentiment trend over a conversation.

        Args:
            messages: List of message dicts with 'content' and 'direction'

        Returns:
            Dict with overall sentiment and trend
        """
        if not messages:
            return {
                "overall_sentiment": "neutral",
                "overall_score": 0.5,
                "trend": "stable",
                "customer_messages_analyzed": 0,
            }

        # Only analyze customer (inbound) messages
        customer_messages = [
            m for m in messages
            if m.get("direction") == "inbound" and m.get("content")
        ]

        if not customer_messages:
            return {
                "overall_sentiment": "neutral",
                "overall_score": 0.5,
                "trend": "stable",
                "customer_messages_analyzed": 0,
            }

        # Analyze each message
        results = [
            self.analyze_message(m["content"])
            for m in customer_messages
        ]

        # Calculate overall sentiment
        avg_score = sum(r.score for r in results) / len(results)
        total_positive = sum(r.positive_signals for r in results)
        total_negative = sum(r.negative_signals for r in results)

        if avg_score > 0.6:
            overall_sentiment = "positive"
        elif avg_score < 0.4:
            overall_sentiment = "negative"
        else:
            overall_sentiment = "neutral"

        # Determine trend (compare first half vs second half)
        trend = "stable"
        if len(results) >= 4:
            mid = len(results) // 2
            first_half_score = sum(r.score for r in results[:mid]) / mid
            second_half_score = sum(r.score for r in results[mid:]) / (len(results) - mid)

            if second_half_score > first_half_score + 0.1:
                trend = "improving"
            elif second_half_score < first_half_score - 0.1:
                trend = "declining"

        return {
            "overall_sentiment": overall_sentiment,
            "overall_score": round(avg_score, 2),
            "trend": trend,
            "customer_messages_analyzed": len(customer_messages),
            "total_positive_signals": total_positive,
            "total_negative_signals": total_negative,
        }

    def get_sentiment_emoji(self, sentiment: str) -> str:
        """Get emoji for sentiment display."""
        return {
            "positive": "😊",
            "negative": "😔",
            "neutral": "😐",
        }.get(sentiment, "😐")


# Global instance
sentiment_service = SentimentService()
