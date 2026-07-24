"""
CarbonCraft AI System - Pydantic Schemas

Export all schemas for easy importing throughout the application.
"""

from app.schemas.common import (
    APIResponse,
    ErrorResponse,
    HealthCheckResponse,
    PaginatedResponse,
    PaginationParams,
)
from app.schemas.conversation import (
    ConversationBase,
    ConversationCreate,
    ConversationListItem,
    ConversationResponse,
    ConversationSummary,
    ConversationUpdate,
    ConversationWithCustomer,
)
from app.schemas.customer import (
    CustomerBase,
    CustomerCreate,
    CustomerResponse,
    CustomerSummary,
    CustomerUpdate,
)
from app.schemas.message import (
    MessageBase,
    MessageCreate,
    MessageResponse,
    MessageSummary,
    WebhookVerification,
    WhatsAppContact,
    WhatsAppMessage,
    WhatsAppStatusError,
    WhatsAppStatusUpdate,
    WhatsAppWebhookPayload,
)
from app.schemas.order import (
    CARD_PRICING,
    CardPricing,
    CustomerBasic,
    OrderBase,
    OrderCreate,
    OrderListResponse,
    OrderResponse,
    OrderStats,
    OrderStatusUpdate,
    OrderSummary,
    OrderTrackingUpdate,
    OrderUpdate,
    OrderWithCustomer,
    ProductBasic,
    get_card_price,
)
from app.schemas.payment import (
    PaymentCreate,
    PaymentLinkCreate,
    PaymentLinkResponse,
    PaymentResponse,
    PaymentStats,
    PaymentVerify,
    RazorpayOrderCreate,
    RazorpayOrderResponse,
)
from app.schemas.product import (
    ProductCreate,
    ProductResponse,
    ProductSummary,
    ProductUpdate,
)

__all__ = [
    # Common
    "APIResponse",
    "ErrorResponse",
    "HealthCheckResponse",
    "PaginatedResponse",
    "PaginationParams",
    # Customer
    "CustomerBase",
    "CustomerCreate",
    "CustomerUpdate",
    "CustomerResponse",
    "CustomerSummary",
    # Conversation
    "ConversationBase",
    "ConversationCreate",
    "ConversationUpdate",
    "ConversationResponse",
    "ConversationWithCustomer",
    "ConversationSummary",
    "ConversationListItem",
    # Message
    "MessageBase",
    "MessageCreate",
    "MessageResponse",
    "MessageSummary",
    "WhatsAppWebhookPayload",
    "WhatsAppMessage",
    "WhatsAppContact",
    "WhatsAppStatusError",
    "WhatsAppStatusUpdate",
    "WebhookVerification",
    # Order
    "OrderBase",
    "OrderCreate",
    "OrderUpdate",
    "OrderResponse",
    "OrderSummary",
    "OrderWithCustomer",
    "OrderListResponse",
    "OrderStats",
    "OrderStatusUpdate",
    "OrderTrackingUpdate",
    "CustomerBasic",
    "ProductBasic",
    "CardPricing",
    "CARD_PRICING",
    "get_card_price",
    # Product
    "ProductCreate",
    "ProductUpdate",
    "ProductResponse",
    "ProductSummary",
    # Payment
    "PaymentCreate",
    "PaymentVerify",
    "PaymentResponse",
    "PaymentLinkCreate",
    "PaymentLinkResponse",
    "RazorpayOrderCreate",
    "RazorpayOrderResponse",
    "PaymentStats",
]
