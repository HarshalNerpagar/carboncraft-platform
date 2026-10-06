"""
CarbonCraft AI System - Website API Module

Public endpoints for carboncraft.in (replaces Laravel API).
Maintains same request/response format for backwards compatibility.
"""

from fastapi import APIRouter

from app.api.website.products import router as products_router
from app.api.website.orders import router as orders_router
from app.api.website.files import router as files_router
from app.api.website.shipping import router as shipping_router
from app.api.website.events import router as events_router
from app.api.website.greeting_links import router as greeting_links_router
from app.api.website.qualification_links import router as qualification_links_router

# Note: The /api/v1 prefix is added here. Main app includes this router without additional prefix.
website_router = APIRouter(prefix="/api/v1", tags=["Website API"])

website_router.include_router(products_router)
website_router.include_router(orders_router)
website_router.include_router(files_router)
website_router.include_router(shipping_router)
website_router.include_router(events_router)
website_router.include_router(greeting_links_router)
website_router.include_router(qualification_links_router)

from app.api.website.dtdc import router as dtdc_router
website_router.include_router(dtdc_router)

from app.api.website.forward_pickups import router as forward_pickups_router
website_router.include_router(forward_pickups_router)
