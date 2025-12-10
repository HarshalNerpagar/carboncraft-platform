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

    # Path prefixes that don't require API key
    EXEMPT_PREFIXES = (
        "/admin/",
        "/webhooks/",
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

            # Check against configured API key
            if not settings.website_api_key:
                # In production/staging, reject requests when no API key is configured
                if settings.is_production or settings.is_staging:
                    logger.error(
                        "Website API key not configured in production/staging - rejecting request",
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
                # In development, allow requests but warn
                logger.warning(
                    "Website API key not configured (dev mode) - allowing request",
                    path=path,
                )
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

            if api_key != settings.website_api_key:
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

        return await call_next(request)
