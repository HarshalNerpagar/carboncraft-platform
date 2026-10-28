"""
CarbonCraft AI System - FastAPI Application Entry Point

Main application module that initializes FastAPI with all middleware,
routers, and lifecycle management.

IMPORTANT: Configuration is validated at startup. The application will
FAIL TO START if required environment variables are not set.
"""

import logging
import sys
from contextlib import asynccontextmanager
from typing import AsyncGenerator

import structlog
from pathlib import Path

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from app.core.config import settings, ConfigurationError
from app.core.security import RequestSizeLimitMiddleware
from app.middleware.rate_limiting import RateLimitMiddleware


# ===========================================
# Logging Configuration
# ===========================================
def setup_logging() -> None:
    """Configure structured logging for the application."""
    logging.basicConfig(
        format="%(message)s",
        level=getattr(logging, settings.log_level.upper(), logging.INFO),
    )

    structlog.configure(
        processors=[
            structlog.stdlib.filter_by_level,
            structlog.stdlib.add_logger_name,
            structlog.stdlib.add_log_level,
            structlog.stdlib.PositionalArgumentsFormatter(),
            structlog.processors.TimeStamper(fmt="iso"),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            structlog.processors.UnicodeDecoder(),
            structlog.dev.ConsoleRenderer() if settings.debug else structlog.processors.JSONRenderer(),
        ],
        wrapper_class=structlog.stdlib.BoundLogger,
        context_class=dict,
        logger_factory=structlog.stdlib.LoggerFactory(),
        cache_logger_on_first_use=True,
    )


# Initialize logging
setup_logging()
from app.core.log_redaction import install as _install_log_redaction
_install_log_redaction()
logger = structlog.get_logger(__name__)


# ===========================================
# Startup Configuration Validation
# ===========================================
def validate_startup_configuration() -> None:
    """
    Validate configuration at startup and log summary.

    This is called before the application starts serving requests
    to ensure all required configuration is present and valid.
    """
    logger.info(
        "Configuration validated successfully",
        **settings.get_redacted_summary()
    )

    # Log warnings for missing optional but recommended config
    warnings = []

    if not settings.razorpay_key_id or not settings.razorpay_key_secret:
        if settings.is_production:
            warnings.append("Razorpay not configured - online payments disabled")

    if not settings.website_api_key:
        warnings.append("Website API key not configured - website integration disabled")

    for warning in warnings:
        logger.warning(f"Configuration warning: {warning}")


# Validate configuration immediately at import time
# This ensures the application fails fast if configuration is invalid
try:
    validate_startup_configuration()
except ConfigurationError as e:
    print(f"\n{'='*60}", file=sys.stderr)
    print("CONFIGURATION ERROR - APPLICATION CANNOT START", file=sys.stderr)
    print(f"{'='*60}", file=sys.stderr)
    print(str(e), file=sys.stderr)
    print(f"{'='*60}\n", file=sys.stderr)
    sys.exit(1)


# ===========================================
# Application Lifespan
# ===========================================
@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator[None, None]:
    """
    Manage application lifecycle - startup and shutdown events.

    Startup:
        - Initialize database connections
        - Initialize Redis connections
        - Start scheduler for learning cycles
        - Log startup message

    Shutdown:
        - Stop scheduler
        - Close database connections
        - Close Redis connections
        - Log shutdown message
    """
    # Startup
    logger.info(
        "Starting CarbonCraft API",
        environment=settings.environment,
        debug=settings.debug,
    )

    # Refuse a release with unmigrated enum values before it serves requests.
    # Deployment also runs this read-only check before replacing the live API.
    from app.core.database import async_session_maker
    from app.core.schema_compatibility import assert_compatible
    async with async_session_maker() as db:
        await assert_compatible(db)

    # TODO: Initialize database connection pool
    # TODO: Initialize Redis connection pool

    # Start the scheduler for weekly learning cycles
    # Only start if DISABLE_SCHEDULER is not set (allows dedicated scheduler container)
    import os
    if os.getenv("DISABLE_SCHEDULER", "false").lower() != "true":
        try:
            from app.services.scheduler import start_scheduler
            start_scheduler()
            logger.info("Scheduler started for weekly learning cycles")
        except Exception as e:
            logger.warning(f"Failed to start scheduler: {e}")
    else:
        logger.info("Scheduler disabled - running in dedicated container mode")

    # Start WebSocket stale connection cleanup task
    try:
        from app.websocket.manager import connection_manager
        await connection_manager.start_cleanup_task()
    except Exception as e:
        logger.warning(f"Failed to start WebSocket cleanup task: {e}")

    # Start the WebSocket Redis fan-out backplane (no-op unless WS_BACKPLANE_ENABLED;
    # required before running more than one uvicorn worker).
    try:
        from app.websocket.manager import connection_manager
        await connection_manager.start_backplane()
    except Exception as e:
        logger.warning(f"Failed to start WebSocket backplane: {e}")

    # Start cross-worker settings-cache invalidation listener (multi-worker safety).
    try:
        from app.services.settings_service import settings_service
        await settings_service.start_invalidation_listener()
    except Exception as e:
        logger.warning(f"Failed to start settings invalidation listener: {e}")

    yield

    # Shutdown
    logger.info("Shutting down CarbonCraft API")

    # Stop WebSocket stale connection cleanup task
    try:
        from app.websocket.manager import connection_manager
        await connection_manager.stop_cleanup_task()
    except Exception as e:
        logger.warning(f"Failed to stop WebSocket cleanup task: {e}")

    # Stop the WebSocket Redis fan-out backplane
    try:
        from app.websocket.manager import connection_manager
        await connection_manager.stop_backplane()
    except Exception as e:
        logger.warning(f"Failed to stop WebSocket backplane: {e}")

    # Stop settings invalidation listener
    try:
        from app.services.settings_service import settings_service
        await settings_service.stop_invalidation_listener()
    except Exception as e:
        logger.warning(f"Failed to stop settings invalidation listener: {e}")

    # Close the arq queue pool
    try:
        from app.queue.client import close_arq_pool
        await close_arq_pool()
    except Exception as e:
        logger.warning(f"Failed to close arq pool: {e}")

    # Close the shared outbound HTTP client pool
    try:
        from app.integrations.http_pool import close_http_pool
        await close_http_pool()
    except Exception as e:
        logger.warning(f"Failed to close HTTP pool: {e}")

    # Stop the scheduler (only if it was started)
    if os.getenv("DISABLE_SCHEDULER", "false").lower() != "true":
        try:
            from app.services.scheduler import stop_scheduler
            stop_scheduler()
            logger.info("Scheduler stopped")
        except Exception as e:
            logger.warning(f"Failed to stop scheduler: {e}")

    # Close database connection pool
    try:
        from app.core.database import close_db
        await close_db()
        logger.info("Database connections closed")
    except Exception as e:
        logger.warning(f"Failed to close database connections: {e}")


# ===========================================
# FastAPI Application
# ===========================================
app = FastAPI(
    title="CarbonCraft API",
    description="AI-powered WhatsApp/Instagram chat automation & Order Management for premium metal card business",
    version="2.0.0",
    docs_url="/api/docs" if settings.debug else None,
    redoc_url="/api/redoc" if settings.debug else None,
    openapi_url="/api/openapi.json" if settings.debug else None,
    lifespan=lifespan,
)


# ===========================================
# CORS Middleware
# ===========================================
# Note: When allow_credentials=True, allow_origins cannot be ["*"]
# Uses allowed_origins_list which includes website domains and dev origins
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.allowed_origins_list,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


# ===========================================
# Security Middleware
# ===========================================
# API Key middleware for website routes (/api/v1/*)
from app.middleware.api_key import APIKeyMiddleware
app.add_middleware(APIKeyMiddleware)

# Rate limiting - prevents abuse and DoS attacks
app.add_middleware(RateLimitMiddleware)

# Request size limiting - prevents large payload attacks
app.add_middleware(RequestSizeLimitMiddleware)


# ===========================================
# Request Validation Exception Handler
# ===========================================
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse


@app.exception_handler(RequestValidationError)
async def validation_exception_handler(request, exc: RequestValidationError):
    """
    Custom handler for validation errors to provide better logging.
    """
    if request.url.path.startswith("/api/v1/pickups/") or "/forward-pickups" in request.url.path:
        # Courier codes and collection addresses must not enter generic error logs.
        # Validation errors include raw input/body by default, including invalid OTPs.
        return JSONResponse(status_code=422, content={"detail":
            "Enter the six-digit courier code" if request.url.path.endswith("/otp/verify")
            else "Check the pickup form fields and try again"})
    logger.error(
        "Request validation failed",
        path=str(request.url.path),
        method=request.method,
        content_type=request.headers.get("content-type"),
        errors=exc.errors(),
    )
    return JSONResponse(
        status_code=422,
        content={
            "detail": exc.errors(),
            "body": str(exc.body)[:500] if exc.body else None,
        },
    )


# ===========================================
# Health Check Endpoint
# ===========================================
@app.get("/health", tags=["Health"])
async def health_check() -> dict:
    """
    Health check endpoint for monitoring and load balancers.

    Returns:
        dict: Service health status
    """
    return {
        "status": "healthy",
        "version": "2.0.0",
        "service": "carboncraft-api",
    }


@app.get("/ready", tags=["Health"])
async def readiness_check():
    """
    Readiness probe: returns 200 only if the app can reach its hard dependencies
    (Postgres + Redis), else 503. Used by deploy orchestration / load balancers so
    traffic is never routed to an instance that can't serve. `/health` stays a pure
    liveness check (process up).
    """
    from sqlalchemy import text
    from app.core.database import async_session_maker
    import redis.asyncio as aioredis

    checks: dict = {}
    ready = True

    # Postgres
    try:
        async with async_session_maker() as session:
            await session.execute(text("SELECT 1"))
        checks["database"] = "ok"
    except Exception as e:
        checks["database"] = "error"
        ready = False
        logger.warning("Readiness: database check failed", error=str(e))

    # Redis
    redis_client = None
    try:
        redis_client = aioredis.from_url(settings.redis_url)
        await redis_client.ping()
        checks["redis"] = "ok"
    except Exception as e:
        checks["redis"] = "error"
        ready = False
        logger.warning("Readiness: redis check failed", error=str(e))
    finally:
        if redis_client is not None:
            try:
                await redis_client.aclose()
            except Exception:
                pass

    if not ready:
        return JSONResponse(status_code=503, content={"status": "not_ready", "checks": checks})
    return {"status": "ready", "checks": checks}


# ===========================================
# Static File Serving (for uploads)
# ===========================================
uploads_dir = Path("uploads")
uploads_dir.mkdir(parents=True, exist_ok=True)
app.mount("/uploads", StaticFiles(directory="uploads"), name="uploads")


# ===========================================
# API Routers
# ===========================================
# Admin/Internal routes
from app.api import api_router
app.include_router(api_router)

# Website public API routes (/api/v1/*)
from app.api.website import website_router
app.include_router(website_router)

# WebSocket routes for real-time communication
from app.websocket.routes import router as websocket_router
app.include_router(websocket_router)


# ===========================================
# Development-Only Routes (NEVER in production)
# ===========================================
if settings.is_development:
    logger.info("Loading development-only routes")
    try:
        from app.api.dev import dev_router
        app.include_router(dev_router)
        logger.info("Development routes loaded: /dev/*")
    except ImportError as e:
        logger.warning(f"Could not load dev routes: {e}")
else:
    logger.info(
        "Skipping development routes",
        environment=settings.environment,
    )


# ===========================================
# Root Endpoint
# ===========================================
@app.get("/", tags=["Root"])
async def root() -> dict:
    """Root endpoint with API information."""
    return {
        "message": "Welcome to CarbonCraft API",
        "docs": "/api/docs" if settings.debug else "Disabled in production",
        "health": "/health",
        "environment": settings.environment,
    }
