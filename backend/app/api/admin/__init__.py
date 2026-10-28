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
    shipments,
    products,
    payments,
    files,
    performance,
    scoring,
    whatsapp_payments,
    analytics,
    website_analytics,
    settings,
    tags,
    quick_replies,
    brands,
    comments,
    qualification,
)

admin_router = APIRouter()

admin_router.include_router(dashboard.router, prefix="/dashboard")
admin_router.include_router(conversations.router, prefix="/conversations")
admin_router.include_router(conversation_locks.router, prefix="/conversations")
admin_router.include_router(customers.router, prefix="/customers")
admin_router.include_router(orders.router, prefix="/orders")
admin_router.include_router(shipments.router, prefix="/shipments")
admin_router.include_router(products.router, prefix="/products")
admin_router.include_router(payments.router, prefix="/payments")
admin_router.include_router(files.router, prefix="/files")
admin_router.include_router(performance.router, tags=["performance"])
admin_router.include_router(scoring.router)
admin_router.include_router(whatsapp_payments.router)
admin_router.include_router(analytics.router)
admin_router.include_router(website_analytics.router)
admin_router.include_router(settings.router)
admin_router.include_router(tags.router)
admin_router.include_router(quick_replies.router)
admin_router.include_router(brands.router)
admin_router.include_router(comments.router)
admin_router.include_router(qualification.router)

from app.api.admin.dtdc import router as dtdc_router
admin_router.include_router(dtdc_router)

# Desk before the broader /customer-pilot router: more specific prefix first.
from app.api.admin.mira_desk import router as mira_desk_router
admin_router.include_router(mira_desk_router)
from app.api.admin.customer_pilot_reengage import router as reengage_router
admin_router.include_router(reengage_router)

from app.api.admin.customer_pilot import router as customer_pilot_router
admin_router.include_router(customer_pilot_router)

from app.api.admin.customer_pilot_collaboration import router as customer_pilot_collaboration_router
admin_router.include_router(customer_pilot_collaboration_router)

from app.api.admin.forward_pickups import router as forward_pickups_router
admin_router.include_router(forward_pickups_router)

from app.api.admin.ig_bridge import router as ig_bridge_router
admin_router.include_router(ig_bridge_router)
