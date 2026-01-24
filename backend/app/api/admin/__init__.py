"""
CarbonCraft AI System - Admin API

Admin endpoints for the dashboard.
"""

from fastapi import APIRouter

from app.api.admin import (
    dashboard,
    conversations,
    conversation_locks,
    customers,
    orders,
    products,
    payments,
    files,
    performance,
    training,
    scoring,
    whatsapp_payments,
    analytics,
    settings,
    tags,
    quick_replies,
    llm_judge,
    learning_monitoring,
)

admin_router = APIRouter()

admin_router.include_router(dashboard.router, prefix="/dashboard")
admin_router.include_router(conversations.router, prefix="/conversations")
admin_router.include_router(conversation_locks.router, prefix="/conversations")
admin_router.include_router(customers.router, prefix="/customers")
admin_router.include_router(orders.router, prefix="/orders")
admin_router.include_router(products.router, prefix="/products")
admin_router.include_router(payments.router, prefix="/payments")
admin_router.include_router(files.router, prefix="/files")
admin_router.include_router(performance.router, tags=["performance"])
admin_router.include_router(training.router)
admin_router.include_router(scoring.router)
admin_router.include_router(whatsapp_payments.router)
admin_router.include_router(analytics.router)
admin_router.include_router(settings.router)
admin_router.include_router(tags.router)
admin_router.include_router(quick_replies.router)
admin_router.include_router(llm_judge.router, prefix="/llm-judge", tags=["llm-judge"])
admin_router.include_router(learning_monitoring.router)
