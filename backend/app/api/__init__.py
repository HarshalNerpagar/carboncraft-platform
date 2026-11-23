"""
CarbonCraft AI System - API Router

Main API router that includes all sub-routers.
Routes are organized as:
- /admin/* - Dashboard/Admin API routes (internal)
- /api/v1/* - Website public API routes (for carboncraft.in)
- /webhooks/* - Webhook endpoints
"""

from fastapi import APIRouter

from app.api.webhooks import whatsapp
from app.api.webhooks import instagram
from app.api.webhooks import razorpay as razorpay_webhook
from app.api.webhooks import shiprocket as shiprocket_webhook
from app.api.admin import admin_router
from app.api import auth
from app.api import bridge as bridge_api
from app.api import ads as ads_api

# Main API router (no global prefix - each sub-router has its own)
api_router = APIRouter()

# Include auth router under /admin prefix (auth.router already has /auth prefix)
api_router.include_router(auth.router, prefix="/admin")

# Include webhook routers (both paths for compatibility)
api_router.include_router(whatsapp.router, prefix="/webhooks")
api_router.include_router(instagram.router, prefix="/webhooks")
api_router.include_router(razorpay_webhook.router, prefix="/webhooks")
api_router.include_router(shiprocket_webhook.router, prefix="/webhooks")
# Also mount at /api/v1/webhooks for Meta's configured path
api_router.include_router(whatsapp.router, prefix="/api/v1/webhooks")
api_router.include_router(instagram.router, prefix="/api/v1/webhooks")
api_router.include_router(razorpay_webhook.router, prefix="/api/v1/webhooks")
api_router.include_router(shiprocket_webhook.router, prefix="/api/v1/webhooks")

# Include admin routers under /admin prefix (dashboard, CRM, etc.)
api_router.include_router(admin_router, prefix="/admin")

# Office print bridge (token-auth; router carries its own /api/v1/bridge prefix)
api_router.include_router(bridge_api.router)

# Ads engine label push (bearer-auth; router carries its own /api/v1/ads prefix)
api_router.include_router(ads_api.router)

from app.api.customer_pilot import router as customer_pilot_worker_router
api_router.include_router(customer_pilot_worker_router)

from app.api.upi import admin_router as upi_admin_router, public_router as upi_public_router
api_router.include_router(upi_admin_router)
api_router.include_router(upi_public_router)

# IG Lead Bridge public handoff link (/w/<code> → WhatsApp)
from app.api.ig_handoff import router as ig_handoff_router
api_router.include_router(ig_handoff_router)

# Mira Ops Hub Telegram webhook (secret-header auth; fail-closed without TELEGRAM_OPS_WEBHOOK_SECRET)
from app.services.ops.telegram.webhook import router as ops_telegram_router
api_router.include_router(ops_telegram_router, prefix="/webhooks")

# Ops Board: Telegram Mini App + web (router carries its own /api/v1/ops prefix)
from app.api.ops import router as ops_router
api_router.include_router(ops_router)

# Ops Hub brain worker bridge (bearer-auth; router carries its own /internal/ops/brain prefix)
from app.api.ops_internal import router as ops_brain_worker_router
api_router.include_router(ops_brain_worker_router)
