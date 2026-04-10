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

    if not settings.anthropic_api_key:
        if settings.is_development:
            warnings.append("ANTHROPIC_API_KEY not configured - CLI tools may not work")

    if not settings.razorpay_key_id or not settings.razorpay_key_secret:
        if settings.is_production:
            warnings.append("Razorpay not configured - online payments disabled")

    if not settings.website_api_key:
        warnings.append("Website API key not configured - website integration disabled")

    if not settings.use_claude_agent:
        warnings.append("Claude Agent is disabled - AI responses will use legacy fallback")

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

    # Start the message batch processor worker
    if settings.message_batch_enabled:
        try:
            from app.workers.batch_processor_worker import batch_processor_worker
            await batch_processor_worker.start()
            logger.info("Message batch processor started")
        except Exception as e:
            logger.warning(f"Failed to start message batch processor: {e}")
    else:
        logger.info("Message batching disabled - immediate processing mode")

    yield

    # Shutdown
    logger.info("Shutting down CarbonCraft API")

    # Stop WebSocket stale connection cleanup task
    try:
        from app.websocket.manager import connection_manager
        await connection_manager.stop_cleanup_task()
    except Exception as e:
        logger.warning(f"Failed to stop WebSocket cleanup task: {e}")

    # Stop the message batch processor worker
    if settings.message_batch_enabled:
        try:
            from app.workers.batch_processor_worker import batch_processor_worker
            await batch_processor_worker.stop()
            logger.info("Message batch processor stopped")
        except Exception as e:
            logger.warning(f"Failed to stop message batch processor: {e}")

    # Stop the scheduler (only if it was started)
    if os.getenv("DISABLE_SCHEDULER", "false").lower() != "true":
        try:
            from app.services.scheduler import stop_scheduler
            stop_scheduler()
            logger.info("Scheduler stopped")
        except Exception as e:
            logger.warning(f"Failed to stop scheduler: {e}")

    # TODO: Close database connections
    # TODO: Close Redis connections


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
