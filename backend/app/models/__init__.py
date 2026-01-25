"""
CarbonCraft AI System - SQLAlchemy Models

Export all models for easy importing throughout the application.
"""

from app.models.agent import Agent, AgentRole
from app.models.agent_performance import AgentPerformanceSnapshot, AgentTarget, ConversationRating
from app.models.conversation import Conversation, ConversationChannel, ConversationStatus
from app.models.conversation_analysis import ProductionConversationAnalysis
from app.models.conversation_lock import ConversationLock, LockType
from app.models.conversation_summary import ConversationSummary
from app.models.conversation_value import ConversationValue, ValueEventType
from app.models.customer import Customer, CustomerSource, LeadStatus
from app.models.lead_score import LeadScoreAlert, LeadScoreHistory, ScoreEventType, ScoringPattern
from app.models.message import Message, MessageType, SenderType
from app.models.order import CardType, Order, OrderCreatedByType, OrderSource, OrderStatus, PaymentStatus, ServiceType
from app.models.order_attachment import AttachmentType, CardSide, OrderAttachment
from app.models.order_audit_log import OrderAuditAction, OrderAuditLog
from app.models.order_item import OrderItem
from app.models.payment import Payment, PaymentMethod, PaymentType, TransactionStatus
from app.models.product import Product, ProductCategory
from app.models.rolling_summary import RollingSummary
from app.models.settings import SystemSettings
from app.models.tag import Tag
from app.models.quick_reply import QuickReply
from app.models.rubric_score import RubricScore
from app.models.training import (
    AnalysisStatus,
    ConversationAnalysis,
    ConversationOutcome,
    DailyMetrics,
    ExtractedPattern,
    LearningCycle,
    PromptVersion,
    TrainingConversation,
    TrainingSession,
)
from app.models.prompt_variant import PromptVariant
from app.models.learning_alert import (
    AlertChannel,
    AlertSeverity,
    AlertStatus,
    AlertType,
    LearningAlert,
)
from app.models.error_log import ErrorLog
from app.models.analysis_retry_queue import AnalysisRetryQueue, RetryStatus
from app.models.hard_negative import HardNegative, FailureType
from app.models.reasoning_trace import ReasoningTrace, PsychologicalPrinciple, Transferability
from app.models.conversation_scratchpad import ConversationScratchpad, MarkerType, ComplexityLevel

__all__ = [
    # Agent
    "Agent",
    "AgentRole",
    # Agent Performance
    "AgentPerformanceSnapshot",
    "AgentTarget",
    "ConversationRating",
    # Customer
    "Customer",
    "LeadStatus",
    "CustomerSource",
    # Conversation
    "Conversation",
    "ConversationStatus",
    "ConversationChannel",
    # Conversation Lock
    "ConversationLock",
    "LockType",
    # Conversation Analysis (Teacher AI - production conversations)
    "ProductionConversationAnalysis",
    # Conversation Summary (Memory - on close)
    "ConversationSummary",
    # Conversation Value (Credit Assignment)
    "ConversationValue",
    "ValueEventType",
    # Rolling Summary (Smart Context - progressive)
    "RollingSummary",
    # Lead Scoring
    "LeadScoreHistory",
    "LeadScoreAlert",
    "ScoringPattern",
    "ScoreEventType",
    # Message
    "Message",
    "SenderType",
    "MessageType",
    # Order
    "Order",
    "OrderStatus",
    "CardType",
    "ServiceType",
    "PaymentStatus",
    "OrderSource",
    "OrderCreatedByType",
    # Order Audit Log
    "OrderAuditLog",
    "OrderAuditAction",
    # Order Item
    "OrderItem",
    # Order Attachment
    "OrderAttachment",
    "AttachmentType",
    "CardSide",
    # Product
    "Product",
    "ProductCategory",
    # Payment
    "Payment",
    "PaymentType",
    "PaymentMethod",
    "TransactionStatus",
    # Training (Teacher-Student System)
    "TrainingConversation",
    "ConversationAnalysis",
    "ExtractedPattern",
    "PromptVersion",
    "PromptVariant",
    "LearningCycle",
    "ConversationOutcome",
    "AnalysisStatus",
    # Training Metrics
    "DailyMetrics",
    "TrainingSession",
    # Settings
    "SystemSettings",
    # Tags
    "Tag",
    # Quick Replies
    "QuickReply",
    # Rubric Scoring
    "RubricScore",
    # Learning Alerts
    "LearningAlert",
    "AlertType",
    "AlertSeverity",
    "AlertStatus",
    "AlertChannel",
    # Error Logging
    "ErrorLog",
    # Retry Queue
    "AnalysisRetryQueue",
    "RetryStatus",
    # ULTRATHINK+ Hard Negatives
    "HardNegative",
    "FailureType",
    # ULTRATHINK+ Reasoning Traces
    "ReasoningTrace",
    "PsychologicalPrinciple",
    "Transferability",
    # Conversation Scratchpad (Extended Thinking Storage)
    "ConversationScratchpad",
    "MarkerType",
    "ComplexityLevel",
]
