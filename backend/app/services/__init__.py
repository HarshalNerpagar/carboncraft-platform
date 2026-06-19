"""
CarbonCraft AI System - Services

Export all services for easy importing throughout the application.
"""

from app.services.memory_service import memory_service, MemoryService
from app.services.whatsapp_service import WhatsAppService

# Performance tracking
from app.services.performance_service import performance_service, PerformanceService

# Order & Product Management
from app.services.order_service import OrderService
from app.services.product_service import ProductService
from app.services.payment_service import PaymentService
from app.services.file_service import FileService

# Lead Scoring System
from app.services.lead_scoring_service import LeadScoringService, score_order_event
from app.services.scoring_patterns import seed_scoring_patterns

# Notification Service (WhatsApp order confirmations)
from app.services.notification_service import NotificationService, notification_service

# WhatsApp UPI Payment Service
from app.services.whatsapp_payment_service import (
    WhatsAppPaymentService,
    WhatsAppPaymentError,
    get_product_catalog,
)

# Conversation Lock Service
from app.services.conversation_lock_service import (
    conversation_lock_service,
    ConversationLockService,
    LockError,
    LockAcquisitionError,
    LockNotFoundError,
    LockOwnershipError,
)

# Media Security Service
from app.services.media_security_service import (
    get_media_security_service,
    MediaSecurityService,
)

# Message Deduplication Service
from app.services.deduplication_service import (
    deduplication_service,
    MessageDeduplicationService,
    DeduplicationResult,
)

__all__ = [
    # Core services
    "memory_service",
    "MemoryService",
    "WhatsAppService",
    # Performance tracking
    "performance_service",
    "PerformanceService",
    # Order & Product Management
    "OrderService",
    "ProductService",
    "PaymentService",
    "FileService",
    # Lead Scoring System
    "LeadScoringService",
    "score_order_event",
    "seed_scoring_patterns",
    # Notification Service
    "NotificationService",
    "notification_service",
    # WhatsApp UPI Payment Service
    "WhatsAppPaymentService",
    "WhatsAppPaymentError",
    "get_product_catalog",
    # Conversation Lock Service
    "conversation_lock_service",
    "ConversationLockService",
    "LockError",
    "LockAcquisitionError",
    "LockNotFoundError",
    "LockOwnershipError",
    # Media Security Service
    "get_media_security_service",
    "MediaSecurityService",
    # Message Deduplication Service
    "deduplication_service",
    "MessageDeduplicationService",
    "DeduplicationResult",
]
