"""
CarbonCraft AI System - Services

Export all services for easy importing throughout the application.
"""

from app.services.ai_service import ai_service, AIService
from app.services.knowledge_service import knowledge_service, KnowledgeService
from app.services.memory_service import memory_service, MemoryService
from app.services.whatsapp_service import WhatsAppService

# Smart Context Management System services
from app.services.summary_service import summary_service, SummaryService
from app.services.customer_profile_service import customer_profile_service, CustomerProfileService
from app.services.context_builder import context_builder, ContextBuilder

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

__all__ = [
    # Core services
    "ai_service",
    "AIService",
    "knowledge_service",
    "KnowledgeService",
    "memory_service",
    "MemoryService",
    "WhatsAppService",
    # Smart Context Management
    "summary_service",
    "SummaryService",
    "customer_profile_service",
    "CustomerProfileService",
    "context_builder",
    "ContextBuilder",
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
]
