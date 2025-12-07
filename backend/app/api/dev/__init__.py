"""
CarbonCraft Development-Only API Routes

IMPORTANT: This module is ONLY loaded in development environment.
These routes are NEVER available in production or staging.

The main.py conditionally includes this router based on settings.is_development.
"""

from fastapi import APIRouter

from app.api.dev.testing import router as testing_router

# Create main dev router
dev_router = APIRouter(prefix="/dev", tags=["Development Only"])

# Include sub-routers
dev_router.include_router(testing_router)

__all__ = ["dev_router"]
