"""
CarbonCraft - Rate Limiting Middleware

Implements production-grade rate limiting using Redis for distributed limiting
or in-memory fallback for single-instance deployments.

Features:
- Sliding window rate limiting
- Per-endpoint tier configuration
- Rate limit headers in responses
- Graceful degradation without Redis
"""

import time
import logging
from typing import Dict, Tuple, Optional
from collections import defaultdict
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.requests import Request
from starlette.responses import Response, JSONResponse

from app.core.rate_limits import RATE_LIMITS, get_tier_for_endpoint

logger = logging.getLogger(__name__)


class InMemoryRateLimiter:
    """
    In-memory rate limiter using sliding window.
    Suitable for single-instance deployments.
    """

    def __init__(self):
        # Structure: {key: [(timestamp, count), ...]}
        self._requests: Dict[str, list] = defaultdict(list)

    def is_rate_limited(
        self,
        key: str,
        tier: str
    ) -> Tuple[bool, int, int]:
        """
        Check if a request should be rate limited.

        Args:
            key: Unique identifier (e.g., "agent_id:ip")
            tier: Rate limit tier

        Returns:
            Tuple of (is_limited, remaining, reset_at)
        """
        config = RATE_LIMITS.get(tier, RATE_LIMITS["high"])
        now = time.time()
        window_start = now - config.window_seconds

        # Get requests for this key
        requests = self._requests[f"{key}:{tier}"]

        # Remove old requests outside the window
        requests = [r for r in requests if r > window_start]
        self._requests[f"{key}:{tier}"] = requests

        # Count current requests
        current_count = len(requests)

        # Calculate remaining and reset time
        remaining = max(0, config.requests - current_count)
        reset_at = int(now + config.window_seconds)

        # Check if limited
        if current_count >= config.requests:
            return True, 0, reset_at

        # Add this request
        requests.append(now)
        self._requests[f"{key}:{tier}"] = requests

        return False, remaining - 1, reset_at


# Global in-memory limiter instance
_memory_limiter = InMemoryRateLimiter()


async def get_redis_client():
    """
    Get Redis client if available.
    Returns None if Redis is not configured.
    """
    try:
        from app.core.config import settings
        if not settings.redis_url:
            return None

        import redis.asyncio as redis
        client = redis.from_url(settings.redis_url)
        await client.ping()
        return client
    except Exception as e:
        logger.warning(f"Redis not available for rate limiting: {e}")
        return None


async def check_redis_limit(
    client,
    key: str,
    tier: str
) -> Tuple[bool, int, int]:
    """
    Check rate limit using Redis sliding window.

    Args:
        client: Redis client
        key: Unique identifier
        tier: Rate limit tier

    Returns:
        Tuple of (is_limited, remaining, reset_at)
    """
    config = RATE_LIMITS.get(tier, RATE_LIMITS["high"])
    now = time.time()
    window_start = now - config.window_seconds

    redis_key = f"ratelimit:{key}:{tier}"

    # Use pipeline for atomic operations
    pipe = client.pipeline()

    # Remove old entries
    pipe.zremrangebyscore(redis_key, 0, window_start)
    # Count current window
    pipe.zcard(redis_key)
    # Add current request
    pipe.zadd(redis_key, {str(now): now})
    # Set expiry
    pipe.expire(redis_key, config.window_seconds)

    results = await pipe.execute()
    current_count = results[1]

    remaining = max(0, config.requests - current_count - 1)
    reset_at = int(now + config.window_seconds)
    is_limited = current_count >= config.requests

    return is_limited, remaining, reset_at


def get_rate_limit_key(request: Request) -> str:
    """
    Generate a rate-limit key, preferring a stable PER-AGENT identity.

    Authenticated requests are keyed on the agent's JWT subject (from the
    HTTP-only auth cookie, or an Authorization: Bearer header for API clients).
    This is essential because every agent reaches us through one shared office
    NAT / Cloudflare edge IP — keying on IP collapses them all into one bucket
    and makes the dashboard rate-limit itself under load.

    Unauthenticated requests (e.g. login) fall back to the real client IP. Behind
    Cloudflare the true client is in Cf-Connecting-Ip; Caddy rewrites
    X-Forwarded-For to the CF edge IP, so prefer Cf-Connecting-Ip.

    Args:
        request: Starlette request

    Returns:
        Rate limit key string ("agent:<uuid>" or "ip:<addr>")
    """
    # An upstream auth layer may set this; honour it if present.
    agent_id = getattr(request.state, 'agent_id', None)

    # Otherwise derive identity from the JWT (cookie first, then Bearer header).
    if not agent_id:
        token = request.cookies.get('carboncraft_token')
        if not token:
            auth_header = request.headers.get('authorization', '')
            if auth_header.lower().startswith('bearer '):
                token = auth_header[7:].strip()
        if token:
            # Fail-open to IP keying if the token can't be decoded — a bad/expired
            # token must never break request handling (matches the limiter's
            # graceful-degradation design below).
            try:
                from app.services.auth_service import auth_service
                payload = auth_service.verify_token(token)
                if payload and payload.get('sub'):
                    agent_id = payload['sub']
            except Exception as e:  # noqa: BLE001 - deliberate fail-open
                logger.debug(f"Rate-limit key: token decode failed, using IP: {e}")

    if agent_id:
        return f"agent:{agent_id}"

    # Unauthenticated: key by the real client IP.
    ip = (
        request.headers.get('cf-connecting-ip')
        or request.headers.get('x-forwarded-for', '').split(',')[0].strip()
        or (request.client.host if request.client else 'unknown')
    )
    return f"ip:{ip}"


class RateLimitMiddleware(BaseHTTPMiddleware):
    """
    Rate limiting middleware for FastAPI.

    Applies tier-based rate limits to incoming requests.
    Uses Redis if available, falls back to in-memory.
    """

    def __init__(self, app, exclude_paths: Optional[list] = None):
        super().__init__(app)
        self.exclude_paths = exclude_paths or [
            "/api/v1/webhooks",  # Meta webhooks need fast response
            "/health",
            "/ready",  # Readiness probe (orchestrator/LB polls — must not be throttled)
            "/docs",
            "/openapi.json",
            "/redoc",
            "/admin/auth/me",  # Current user info - already authenticated
            "/admin/auth/refresh",  # Token refresh - already authenticated
            "/admin/auth/logout",  # Logout - already authenticated
            "/api/v1/",  # Website API has its own auth layer
            # NOTE: /admin/auth/login is NOT excluded - uses 'login' tier for brute force protection
        ]
        self._redis_client = None
        self._redis_checked = False

    async def dispatch(self, request: Request, call_next) -> Response:
        # Skip rate limiting for excluded paths
        path = request.url.path
        if any(path.startswith(exclude) for exclude in self.exclude_paths):
            return await call_next(request)

        # Get rate limit key and tier
        key = get_rate_limit_key(request)
        tier = get_tier_for_endpoint(request.method, path)
        config = RATE_LIMITS.get(tier, RATE_LIMITS["high"])

        # Check rate limit
        try:
            # Try Redis first (only check once)
            if not self._redis_checked:
                self._redis_client = await get_redis_client()
                self._redis_checked = True

            if self._redis_client:
                is_limited, remaining, reset_at = await check_redis_limit(
                    self._redis_client, key, tier
                )
            else:
                is_limited, remaining, reset_at = _memory_limiter.is_rate_limited(
                    key, tier
                )
        except Exception as e:
            logger.error(f"Rate limiting error: {e}")
            # On error, allow the request but log
            is_limited, remaining, reset_at = False, config.requests, int(time.time() + 60)

        # If rate limited, return 429
        if is_limited:
            retry_after = reset_at - int(time.time())
            return JSONResponse(
                status_code=429,
                content={
                    "detail": "Rate limit exceeded. Please slow down.",
                    "retry_after": retry_after,
                },
                headers={
                    "X-RateLimit-Limit": str(config.requests),
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Reset": str(reset_at),
                    "Retry-After": str(retry_after),
                }
            )

        # Process request
        response = await call_next(request)

        # Add rate limit headers to response
        response.headers["X-RateLimit-Limit"] = str(config.requests)
        response.headers["X-RateLimit-Remaining"] = str(remaining)
        response.headers["X-RateLimit-Reset"] = str(reset_at)

        return response
