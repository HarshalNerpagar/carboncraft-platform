"""
CarbonCraft AI System - Settings Model

Stores system-wide and per-feature settings for the application.
Settings can be modified via API without requiring code changes or restarts.
"""

from datetime import datetime, time
from typing import Optional
from uuid import UUID, uuid4

from sqlalchemy import Boolean, DateTime, Integer, String, Text, Time, func
from sqlalchemy.dialects.postgresql import JSONB, UUID as PGUUID
from sqlalchemy.orm import Mapped, mapped_column

from app.core.database import Base


class SystemSettings(Base):
    """
    System-wide settings that control application behavior.

    This is a single-row table - there's only one settings record.
    Settings are loaded into memory on startup and can be refreshed via API.
    """

    __tablename__ = "system_settings"

    # Primary Key (only one row with id=1)
    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        default=1,
    )

    # Explicit production cutover configuration. NULL means disabled.
    qualification_flow_live: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)
    customer_pilot: Mapped[Optional[dict]] = mapped_column(JSONB, nullable=True)

    # ===========================================
    # AI Settings
    # ===========================================

    ai_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
        comment="Master switch for AI auto-replies",
    )
    ai_model: Mapped[str] = mapped_column(
        String(100),
        default="claude-sonnet-4-20250514",
        nullable=False,
        comment="Claude model to use for AI responses",
    )
    ai_temperature: Mapped[float] = mapped_column(
        default=0.7,
        nullable=False,
        comment="AI response temperature (0.0-1.0)",
    )
    ai_max_tokens: Mapped[int] = mapped_column(
        Integer,
        default=1024,
        nullable=False,
        comment="Maximum tokens for AI responses",
    )
    ai_confidence_threshold: Mapped[float] = mapped_column(
        default=0.7,
        nullable=False,
        comment="Minimum confidence for AI to auto-respond (0.0-1.0)",
    )
    ai_escalation_keywords: Mapped[Optional[list]] = mapped_column(
        JSONB,
        default=["speak to human", "agent", "manager", "complaint", "urgent"],
        nullable=True,
        comment="Keywords that trigger escalation to human agent",
    )

    # ===========================================
    # Business Hours Settings
    # ===========================================

    business_hours_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="Enable business hours restrictions",
    )
    business_hours_start: Mapped[Optional[time]] = mapped_column(
        Time,
        default=time(9, 0),  # 9:00 AM
        nullable=True,
        comment="Business hours start time (IST)",
    )
    business_hours_end: Mapped[Optional[time]] = mapped_column(
        Time,
        default=time(21, 0),  # 9:00 PM
        nullable=True,
        comment="Business hours end time (IST)",
    )
    business_days: Mapped[Optional[list]] = mapped_column(
        JSONB,
        default=[1, 2, 3, 4, 5, 6],  # Monday to Saturday
        nullable=True,
        comment="Business days (1=Monday, 7=Sunday)",
    )
    after_hours_message: Mapped[Optional[str]] = mapped_column(
        Text,
        default="Thanks for reaching out! Our team is currently offline. We'll respond during business hours (9 AM - 9 PM IST, Mon-Sat).",
        nullable=True,
        comment="Message to send outside business hours",
    )

    # ===========================================
    # Greeting & Welcome Settings
    # ===========================================

    welcome_message_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
        comment="Send welcome message to new customers",
    )
    welcome_message: Mapped[Optional[str]] = mapped_column(
        Text,
        default="Welcome to CarbonCraft! 🎉 I'm here to help you with our premium metal cards. How can I assist you today?",
        nullable=True,
        comment="Welcome message for new customers",
    )
    returning_customer_message: Mapped[Optional[str]] = mapped_column(
        Text,
        default="Welcome back! How can I help you today?",
        nullable=True,
        comment="Message for returning customers",
    )

    # ===========================================
    # Response Settings
    # ===========================================

    typing_indicator_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
        comment="Show typing indicator before AI responds",
    )
    typing_delay_ms: Mapped[int] = mapped_column(
        Integer,
        default=1500,
        nullable=False,
        comment="Typing indicator duration in milliseconds",
    )
    response_delay_ms: Mapped[int] = mapped_column(
        Integer,
        default=500,
        nullable=False,
        comment="Delay before sending response (makes AI feel more human)",
    )

    # ===========================================
    # Lead Scoring Settings
    # ===========================================

    lead_scoring_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
        comment="Enable automatic lead scoring",
    )
    hot_lead_threshold: Mapped[int] = mapped_column(
        Integer,
        default=70,
        nullable=False,
        comment="Score threshold for hot lead classification",
    )
    warm_lead_threshold: Mapped[int] = mapped_column(
        Integer,
        default=40,
        nullable=False,
        comment="Score threshold for warm lead classification",
    )
    score_decay_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=True,
        nullable=False,
        comment="Enable automatic score decay for inactive leads",
    )
    score_decay_hours: Mapped[int] = mapped_column(
        Integer,
        default=48,
        nullable=False,
        comment="Hours of inactivity before score decay applies",
    )

    # ===========================================
    # Notification Settings
    # ===========================================

    email_notifications_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="Send email notifications for important events",
    )
    notification_email: Mapped[Optional[str]] = mapped_column(
        String(255),
        nullable=True,
        comment="Email address for notifications",
    )
    slack_notifications_enabled: Mapped[bool] = mapped_column(
        Boolean,
        default=False,
        nullable=False,
        comment="Send Slack notifications for important events",
    )
    slack_webhook_url: Mapped[Optional[str]] = mapped_column(
        String(500),
        nullable=True,
        comment="Slack webhook URL for notifications",
    )

    # ===========================================
    # Comment Moderation Settings (Instagram Comment Sentinel)
    # ===========================================

    comment_brand_denylist: Mapped[Optional[list]] = mapped_column(
        JSONB,
        default=list,
        nullable=True,
        comment="Extra Instagram @handles whose tags trigger auto-deletion "
        "(adds to the built-in brand/bank/regulator list)",
    )

    # ===========================================
    # Audit Fields
    # ===========================================

    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
    )
    updated_by_id: Mapped[Optional[UUID]] = mapped_column(
        PGUUID(as_uuid=True),
        nullable=True,
        comment="Agent who last updated settings",
    )

    def __repr__(self) -> str:
        return f"<SystemSettings(ai_enabled={self.ai_enabled}, business_hours_enabled={self.business_hours_enabled})>"

    def to_dict(self) -> dict:
        """Convert settings to dictionary for API response."""
        return {
            "ai": {
                "enabled": self.ai_enabled,
                "model": self.ai_model,
                "temperature": self.ai_temperature,
                "max_tokens": self.ai_max_tokens,
                "confidence_threshold": self.ai_confidence_threshold,
                "escalation_keywords": self.ai_escalation_keywords or [],
            },
            "business_hours": {
                "enabled": self.business_hours_enabled,
                "start": self.business_hours_start.isoformat() if self.business_hours_start else None,
                "end": self.business_hours_end.isoformat() if self.business_hours_end else None,
                "days": self.business_days or [],
                "after_hours_message": self.after_hours_message,
            },
            "greetings": {
                "welcome_enabled": self.welcome_message_enabled,
                "welcome_message": self.welcome_message,
                "returning_message": self.returning_customer_message,
            },
            "response": {
                "typing_indicator_enabled": self.typing_indicator_enabled,
                "typing_delay_ms": self.typing_delay_ms,
                "response_delay_ms": self.response_delay_ms,
            },
            "lead_scoring": {
                "enabled": self.lead_scoring_enabled,
                "hot_threshold": self.hot_lead_threshold,
                "warm_threshold": self.warm_lead_threshold,
                "decay_enabled": self.score_decay_enabled,
                "decay_hours": self.score_decay_hours,
            },
            "notifications": {
                "email_enabled": self.email_notifications_enabled,
                "email": self.notification_email,
                "slack_enabled": self.slack_notifications_enabled,
                "slack_webhook_url": self.slack_webhook_url,
            },
            "comment_moderation": {
                "brand_denylist": self.comment_brand_denylist or [],
            },
            "updated_at": self.updated_at.isoformat() if self.updated_at else None,
        }
