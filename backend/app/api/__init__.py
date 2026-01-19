"""
CarbonCraft AI System - API Router

Main API router that includes all sub-routers.
Routes are organized as:
- /admin/* - Dashboard/Admin API routes (internal)
- /api/v1/* - Website public API routes (for carboncraft.in)
- /api/internal/* - Internal service communication (claude-agent)
- /webhooks/* - Webhook endpoints
"""

from fastapi import APIRouter

from app.api.webhooks import whatsapp
from app.api.admin import admin_router
from app.api.internal import internal_router
from app.api import auth

# Main API router (no global prefix - each sub-router has its own)
api_router = APIRouter()

# Include auth router under /admin prefix (auth.router already has /auth prefix)
api_router.include_router(auth.router, prefix="/admin")

# Include webhook routers (both paths for compatibility)
api_router.include_router(whatsapp.router, prefix="/webhooks")
# Also mount at /api/v1/webhooks for Meta's configured path
api_router.include_router(whatsapp.router, prefix="/api/v1/webhooks")

# Include admin routers under /admin prefix (dashboard, CRM, etc.)
api_router.include_router(admin_router, prefix="/admin")

# Include internal API for inter-service communication (claude-agent, etc.)
api_router.include_router(internal_router, prefix="/api/internal")
