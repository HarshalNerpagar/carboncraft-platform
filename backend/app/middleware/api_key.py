"""
CarbonCraft AI System - API Key Middleware

Validates X-API-Key header for website API calls.
Same validation as Laravel's ApiKeyMiddleware.
"""

import structlog
from fastapi import Request
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import JSONResponse

from app.core.config import settings

logger = structlog.get_logger(__name__)


class APIKeyMiddleware(BaseHTTPMiddleware):
    """
    Validates X-API-Key header for /api/v1/* routes.
    Allows internal /admin/* and /webhooks/* routes without API key.
    """

    # Paths that don't require API key validation
    EXEMPT_PATHS = {
        "/health",
        "/",
        "/docs",
        "/redoc",
        "/openapi.json",
        "/api/docs",
        "/api/redoc",
        "/api/openapi.json",
    }

    # Path prefixes that don't require the website API key. Webhook routes do their
    # own verification (Meta/Razorpay signatures, Shiprocket x-api-key) so both the
    # /webhooks/* and /api/v1/webhooks/* mounts are exempt — otherwise an inbound
    # provider's own auth header (e.g. Shiprocket's x-api-key) collides with this
    # website-key check and is wrongly rejected.
    EXEMPT_PREFIXES = (
        "/admin/",
        "/webhooks/",
        "/api/v1/webhooks/",
        # Office print bridge does its own token auth (x-api-key = print_bridge_token);
        # exempt so its header doesn't collide with the website-key check.
        "/api/v1/bridge/",
        # Ads engine label push authenticates itself with a bearer token
        # (Authorization: Bearer ads_bridge_token), so it needs no website API key.
        "/api/v1/ads/",
        # Signed order-guide links are public redirects; reports have their own
        # administrator authentication. Browsers cannot send a website API key.
        "/api/v1/greeting-links/",
        # Live qualification links validate their own signature and fixed target.
        "/api/v1/flow-links/",
        # Private high-entropy checkout tokens authorize public UPI pages.
        "/api/v1/upi/",
        "/uploads/",
    )

    async def dispatch(self, request: Request, call_next):
        path = request.url.path

        # Always allow OPTIONS requests (CORS preflight)
        if request.method == "OPTIONS":
            return await call_next(request)

        # Skip exempt paths
        if path in self.EXEMPT_PATHS:
            return await call_next(request)

        # Skip exempt prefixes
        if path.startswith(self.EXEMPT_PREFIXES):
            return await call_next(request)

        # Only check API key for website endpoints (/api/v1/*)
        if path.startswith("/api/v1/"):
            api_key = request.headers.get("X-API-Key")

            # Map each configured website key to the brand it authenticates.
            # The key identifies the brand — we never trust a client-sent brand.
            valid_keys = {}
            if settings.website_api_key:
                valid_keys[settings.website_api_key] = "carboncraft"
            if settings.metalexpress_website_api_key:
                valid_keys[settings.metalexpress_website_api_key] = "metalexpress"

            # No keys configured at all
            if not valid_keys:
                if settings.is_production or settings.is_staging:
                    logger.error(
                        "No website API keys configured in production/staging - rejecting request",
                        path=path,
                    )
                    return JSONResponse(
                        status_code=500,
                        content={
                            "success": False,
                            "error": "Server configuration error",
                            "message": "API key not configured",
                        },
                    )
                # In development, allow requests but warn; default to CarbonCraft.
                logger.warning(
                    "No website API keys configured (dev mode) - allowing request",
                    path=path,
                )
                request.state.brand_slug = "carboncraft"
                return await call_next(request)

            if not api_key:
                logger.warning(
                    "Missing API key for website endpoint",
                    path=path,
                    client_ip=request.client.host if request.client else "unknown",
                )
                return JSONResponse(
                    status_code=401,
                    content={
                        "success": False,
                        "error": "Missing API key",
                        "message": "X-API-Key header is required",
                    },
                )

            brand_slug = valid_keys.get(api_key)
            if brand_slug is None:
                logger.warning(
                    "Invalid API key for website endpoint",
                    path=path,
                    client_ip=request.client.host if request.client else "unknown",
                )
                return JSONResponse(
                    status_code=401,
                    content={
                        "success": False,
                        "error": "Invalid API key",
                        "message": "The provided API key is invalid",
                    },
                )

            # Authenticated: tag the request with the brand its key belongs to.
            request.state.brand_slug = brand_slug

        return await call_next(request)
