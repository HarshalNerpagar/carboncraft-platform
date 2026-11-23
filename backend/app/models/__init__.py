"""
CarbonCraft AI System - SQLAlchemy Models

Export all models for easy importing throughout the application.
"""

from app.models.whatsapp_webhook import WhatsAppWebhookInbox
from app.models.instagram_webhook import InstagramWebhookInbox
from app.models.ig_bridge import IgReel, IgBridgeAction, IgHandoff, IgBridgeState
from app.models.payment_approval import PaymentApproval
from app.models.journey_checkout import JourneyCheckoutIntent
from app.models.ad_referral import AdReferral
from app.models.agent import Agent, AgentRole
from app.models.agent_performance import (
    AgentPerformanceSnapshot,
    AgentPresenceSession,
    AgentTarget,
    ConversationRating,
)
from app.models.brand import Brand
from app.models.channel import Channel
from app.models.comment import Comment, CommentRiskCategory, CommentStatus
from app.models.conversation import Conversation, ConversationChannel, ConversationStatus
from app.models.conversation_lock import ConversationLock, LockType
from app.models.conversation_summary import ConversationSummary
from app.models.customer import Customer, CustomerSource, LeadStatus
from app.models.lead_score import LeadScoreAlert, LeadScoreHistory, ScoreEventType, ScoringPattern
from app.models.message import Message, MessageType, SenderType
from app.models.meta_ad_label import MetaAdLabel
from app.models.order import CardType, Order, OrderCreatedByType, OrderSource, OrderStatus, PaymentStatus, ServiceType
from app.models.order_attachment import AttachmentType, CardSide, OrderAttachment
from app.models.order_audit_log import OrderAuditAction, OrderAuditLog
from app.models.order_item import OrderItem
from app.models.payment import Payment, PaymentMethod, PaymentType, TransactionStatus
from app.models.print_job import PrintJob, PrintJobStatus
from app.models.product import Product, ProductCategory
from app.models.rolling_summary import RollingSummary
from app.models.settings import SystemSettings
from app.models.shipment import Shipment, ShipmentStatus
from app.models.website_event import WebsiteEvent
from app.models.tag import Tag
from app.models.quick_reply import QuickReply
from app.models.error_log import ErrorLog

__all__ = [
    # Ad attribution (click-to-message capture + Meta labels)
    "AdReferral",
    "MetaAdLabel",
    # Agent
    "Agent",
    "AgentRole",
    # Agent Performance
    "AgentPerformanceSnapshot",
    "AgentPresenceSession",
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
    # Brand & Channel (multi-brand inbox)
    "Brand",
    "Channel",
    # Instagram Comment Moderation (Comment Sentinel)
    "Comment",
    "CommentStatus",
    "CommentRiskCategory",
    # Conversation Lock
    "ConversationLock",
    "LockType",
    # Conversation Summary (Memory - on close)
    "ConversationSummary",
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
    "PaymentApproval",
    "PaymentMethod",
    "TransactionStatus",
    # Settings
    "SystemSettings",
    # Shipment (logistics)
    "Shipment",
    "ShipmentStatus",
    # Website analytics events
    "WebsiteEvent",
    # Print Jobs (office label printing)
    "PrintJob",
    "PrintJobStatus",
    # Tags
    "Tag",
    # Quick Replies
    "QuickReply",
    # Error Logging
    "ErrorLog",
]

from app.models.qualification import QualificationSession, QualificationEvent, QualificationOutbox

from app.models.upi_request import UpiProfile, UpiRequest

from app.models.dtdc import DtdcAwb, DtdcIntent
from app.models.customer_pilot import PilotSession, PilotRun, PilotTask, PilotOutbound, PilotDesignJob, PilotFollowup

from app.models.customer_pilot_usage import PilotInferenceAttempt, PilotQuotaSnapshot
from app.models.payment_proof_capture import PaymentProofCapture
from app.models.order_pickup import OrderPickupTask
from app.models.customer_pilot_collaboration import PilotStaffEntry
from app.models.customer_pilot_reengage import PilotReengagement
from app.models.customer_pilot_lessons import PilotLesson

from app.models.dtdc_pickup import DtdcPickupAttempt

from app.models.shiprocket_pickup import ShiprocketPickupIntent, ShiprocketPickupStep, ShiprocketOtpReservation
from app.models.shiprocket_pickup_receipt import ShiprocketPickupReceipt
from app.models.shiprocket_pickup_tracking import ShiprocketPickupTrackingEvent
from app.models.ops import (OpsConfig, OpsStaff, OpsOrderState, OpsOrderEvent, OpsAction, OpsTgMessage, OpsTgUpdate,
                             OpsOutbox, OpsMemory, OpsFile)
from app.models.ops_brain import OpsBrainJob
