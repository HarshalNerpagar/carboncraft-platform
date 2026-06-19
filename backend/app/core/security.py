"""
CarbonCraft AI System - Security Middleware and Utilities

Provides request size limits, rate limiting, and security validations.
"""

import hashlib
import hmac
from typing import Callable

import structlog
from fastapi import HTTPException, Request, status
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

logger = structlog.get_logger(__name__)


# ===========================================
# Meta Webhook Signature Verification
# ===========================================
def verify_meta_webhook_signature(
    raw_body: bytes,
    signature_header: str,
    app_secret: str,
) -> bool:
    """
    Verify Meta's ``X-Hub-Signature-256`` header against the raw request body.

    Meta signs every webhook delivery with an HMAC-SHA256 of the exact raw
    payload bytes keyed by the app secret. The signature MUST be checked against
    the unparsed body — re-serializing parsed JSON can change byte order/spacing
    and break the comparison.

    Fails closed: a missing secret, missing/malformed header, or any mismatch
    returns ``False``. Uses a constant-time comparison to avoid timing leaks.
    """
    if not app_secret or not signature_header:
        return False

    # Expected format: "sha256=<hexdigest>"
    prefix, _, provided = signature_header.partition("=")
    if prefix != "sha256" or not provided:
        return False

    expected = hmac.new(
        app_secret.encode("utf-8"),
        raw_body,
        hashlib.sha256,
    ).hexdigest()

    return hmac.compare_digest(provided, expected)

# ===========================================
# Configuration Constants
# ===========================================

# Maximum request body size (20 MB - to allow 16MB files with overhead)
MAX_REQUEST_BODY_SIZE = 20 * 1024 * 1024  # 20 MB

# Maximum file upload size (16 MB - WhatsApp limit)
MAX_FILE_UPLOAD_SIZE = 16 * 1024 * 1024  # 16 MB

# Maximum message content length
MAX_MESSAGE_LENGTH = 10000  # 10,000 characters

# Maximum webhook payload size (1 MB - WhatsApp webhooks are usually small)
MAX_WEBHOOK_PAYLOAD_SIZE = 1 * 1024 * 1024  # 1 MB

# Rate limiting settings
RATE_LIMIT_REQUESTS = 100  # requests per window
RATE_LIMIT_WINDOW = 60  # seconds


# ===========================================
# Request Size Limit Middleware
# ===========================================
class RequestSizeLimitMiddleware(BaseHTTPMiddleware):
    """
    Middleware to limit request body size and prevent DoS attacks.

    - Limits general requests to MAX_REQUEST_BODY_SIZE
    - Limits webhook requests to MAX_WEBHOOK_PAYLOAD_SIZE
    """

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        # Always allow OPTIONS requests (CORS preflight)
        if request.method == "OPTIONS":
            return await call_next(request)

        # Determine the size limit based on the path
        if "/webhooks/" in request.url.path:
            max_size = MAX_WEBHOOK_PAYLOAD_SIZE
        else:
            max_size = MAX_REQUEST_BODY_SIZE

        # Check Content-Length header if present
        content_length = request.headers.get("content-length")
        if content_length:
            try:
                content_length_int = int(content_length)
                if content_length_int > max_size:
                    logger.warning(
                        "Request body too large",
                        content_length=content_length_int,
                        max_size=max_size,
                        path=request.url.path,
                    )
                    return Response(
                        content='{"detail": "Request body too large"}',
                        status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
                        media_type="application/json",
                    )
            except ValueError:
                pass

        return await call_next(request)


# ===========================================
# Simple In-Memory Rate Limiter
# ===========================================
class RateLimitMiddleware(BaseHTTPMiddleware):
    """
    Simple in-memory rate limiter.

    Note: For production, use Redis-based rate limiting for distributed systems.
    """

    def __init__(self, app, requests_per_minute: int = RATE_LIMIT_REQUESTS):
        super().__init__(app)
        self.requests_per_minute = requests_per_minute
        self.request_counts: dict = {}  # IP -> (count, window_start)

    async def dispatch(self, request: Request, call_next: Callable) -> Response:
        import time

        # Always allow OPTIONS requests (CORS preflight)
        if request.method == "OPTIONS":
            return await call_next(request)

        # Get client IP
        client_ip = request.client.host if request.client else "unknown"

        # Skip rate limiting for health checks
        if request.url.path in ["/health", "/"]:
            return await call_next(request)

        current_time = time.time()
        window_start = current_time - RATE_LIMIT_WINDOW

        # Get or initialize request count for this IP
        if client_ip in self.request_counts:
            count, start_time = self.request_counts[client_ip]
            if start_time < window_start:
                # Reset window
                self.request_counts[client_ip] = (1, current_time)
            else:
                # Increment count
                if count >= self.requests_per_minute:
                    logger.warning(
                        "Rate limit exceeded",
                        client_ip=client_ip,
                        count=count,
                        path=request.url.path,
                    )
                    return Response(
                        content='{"detail": "Too many requests. Please slow down."}',
                        status_code=status.HTTP_429_TOO_MANY_REQUESTS,
                        media_type="application/json",
                        headers={"Retry-After": str(RATE_LIMIT_WINDOW)},
                    )
                self.request_counts[client_ip] = (count + 1, start_time)
        else:
            self.request_counts[client_ip] = (1, current_time)

        # Clean up old entries periodically (every 100 requests)
        if len(self.request_counts) > 1000:
            self._cleanup_old_entries(window_start)

        return await call_next(request)

    def _cleanup_old_entries(self, window_start: float) -> None:
        """Remove expired entries from the rate limit tracker."""
        self.request_counts = {
            ip: (count, start)
            for ip, (count, start) in self.request_counts.items()
            if start >= window_start
        }


# ===========================================
# Validation Utilities
# ===========================================
def validate_message_content(content: str) -> str:
    """
    Validate and sanitize message content.

    Args:
        content: Message content to validate

    Returns:
        Sanitized content

    Raises:
        HTTPException: If content is invalid
    """
    if not content:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Message content cannot be empty",
        )

    if len(content) > MAX_MESSAGE_LENGTH:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Message content exceeds maximum length of {MAX_MESSAGE_LENGTH} characters",
        )

    # Strip excessive whitespace
    content = content.strip()

    return content


def validate_phone_number(phone: str) -> str:
    """
    Validate and normalize phone number.

    Args:
        phone: Phone number to validate

    Returns:
        Normalized phone number

    Raises:
        HTTPException: If phone number is invalid
    """
    import re

    # Remove all non-digit characters except +
    cleaned = re.sub(r'[^\d+]', '', phone)

    # Remove leading +
    cleaned = cleaned.lstrip('+')

    # Validate length (should be 10-15 digits)
    if len(cleaned) < 10 or len(cleaned) > 15:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid phone number format",
        )

    # Check if it's all digits
    if not cleaned.isdigit():
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Phone number must contain only digits",
        )

    return cleaned


def validate_file_size(file_size: int, max_size: int = MAX_FILE_UPLOAD_SIZE) -> None:
    """
    Validate file size.

    Args:
        file_size: Size of the file in bytes
        max_size: Maximum allowed size in bytes

    Raises:
        HTTPException: If file is too large
    """
    if file_size > max_size:
        max_mb = max_size / (1024 * 1024)
        raise HTTPException(
            status_code=status.HTTP_413_REQUEST_ENTITY_TOO_LARGE,
            detail=f"File size exceeds maximum allowed size of {max_mb:.1f} MB",
        )


def validate_file_type(content_type: str, allowed_types: list[str]) -> None:
    """
    Validate file content type.

    Args:
        content_type: MIME type of the file
        allowed_types: List of allowed MIME types

    Raises:
        HTTPException: If file type is not allowed
    """
    if content_type not in allowed_types:
        raise HTTPException(
            status_code=status.HTTP_415_UNSUPPORTED_MEDIA_TYPE,
            detail=f"File type '{content_type}' is not allowed. Allowed types: {', '.join(allowed_types)}",
        )


# Allowed file types for uploads
ALLOWED_IMAGE_TYPES = [
    "image/jpeg",
    "image/png",
    "image/gif",
    "image/webp",
]

ALLOWED_DOCUMENT_TYPES = [
    "application/pdf",
    "application/msword",
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    "application/vnd.ms-excel",
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
]

ALLOWED_MEDIA_TYPES = ALLOWED_IMAGE_TYPES + ALLOWED_DOCUMENT_TYPES + [
    "audio/mpeg",
    "audio/ogg",
    "video/mp4",
]
