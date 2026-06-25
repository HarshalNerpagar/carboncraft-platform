"""
CarbonCraft - Rate Limiting Configuration

Defines rate limit tiers and endpoint mappings for the API.
This protects against abuse and ensures fair resource allocation.
"""

from dataclasses import dataclass
from typing import Dict


@dataclass
class RateLimitConfig:
    """Configuration for a rate limit tier."""
    requests: int  # Max requests allowed
    window_seconds: int  # Time window in seconds
    burst: int = 0  # Additional burst allowance


# Rate limit tiers
RATE_LIMITS: Dict[str, RateLimitConfig] = {
    # High frequency - messaging, queries.
    # Keyed PER-AGENT (see get_rate_limit_key), so this is a single agent's budget,
    # NOT a budget shared across everyone behind one office/Cloudflare IP.
    "high": RateLimitConfig(
        requests=300,
        window_seconds=60,
        burst=60
    ),
    # Medium frequency - updates, toggles
    "medium": RateLimitConfig(
        requests=120,
        window_seconds=60,
        burst=20
    ),
    # Low frequency - assignments, transfers
    "low": RateLimitConfig(
        requests=60,
        window_seconds=60,
        burst=10
    ),
    # Admin only - training, agent management (10/min)
    "admin": RateLimitConfig(
        requests=10,
        window_seconds=60,
        burst=2
    ),
    # Login - strict rate limiting to prevent brute force (5/min per IP)
    "login": RateLimitConfig(
        requests=5,
        window_seconds=60,
        burst=0
    ),
}


# Endpoint to tier mapping
# Format: "METHOD /path/pattern" -> tier_name
ENDPOINT_TIERS: Dict[str, str] = {
    # Authentication - strict rate limiting
    "POST /admin/auth/login": "login",

    # High frequency endpoints
    "GET /admin/conversations": "high",
    "GET /admin/conversations/counts": "high",  # dashboard badge poll (frequent)
    "GET /admin/conversations/{id}": "high",
    "GET /admin/conversations/{id}/messages": "high",
    "POST /admin/conversations/filter": "high",
    "GET /admin/customers": "high",
    "GET /admin/orders": "high",
    "GET /admin/dashboard/stats": "high",

    # Medium frequency endpoints
    "POST /admin/conversations/{id}/messages": "medium",
    "PATCH /admin/conversations/{id}": "medium",
    "PUT /admin/conversations/{id}/tags": "medium",
    "POST /admin/conversations/locks/{id}/acquire": "medium",
    "POST /admin/conversations/locks/{id}/extend": "medium",
    "DELETE /admin/conversations/locks/{id}/release": "medium",
    "PATCH /admin/customers/{id}": "medium",
    "POST /admin/orders": "medium",
    "PATCH /admin/orders/{id}": "medium",

    # Low frequency endpoints
    "POST /admin/conversations/{id}/assign": "low",
    "POST /admin/conversations/{id}/transfer": "low",
    "POST /admin/conversations/{id}/unassign": "low",
    "DELETE /admin/conversations/{id}": "low",

    # Admin only endpoints
    "POST /admin/training/": "admin",
    "PUT /admin/training/{id}": "admin",
    "DELETE /admin/training/{id}": "admin",
    "POST /admin/agents": "admin",
    "PUT /admin/agents/{id}": "admin",
    "DELETE /admin/agents/{id}": "admin",
    "POST /admin/products": "admin",
    "PUT /admin/products/{id}": "admin",
    "DELETE /admin/products/{id}": "admin",
}


def get_tier_for_endpoint(method: str, path: str) -> str:
    """
    Determine the rate limit tier for an endpoint.

    Args:
        method: HTTP method (GET, POST, etc.)
        path: Request path

    Returns:
        Tier name (high, medium, low, admin)
    """
    import re

    # Normalize path by replacing UUIDs with {id}
    normalized = re.sub(
        r'[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}',
        '{id}',
        path
    )

    # Also replace numeric IDs
    normalized = re.sub(r'/\d+(?=/|$)', '/{id}', normalized)

    key = f"{method} {normalized}"

    # Return configured tier or default to 'high'
    return ENDPOINT_TIERS.get(key, "high")


def get_limit_string(tier: str) -> str:
    """
    Get the rate limit string for slowapi.

    Args:
        tier: Tier name

    Returns:
        Limit string like "120/minute"
    """
    config = RATE_LIMITS.get(tier)
    if not config:
        config = RATE_LIMITS["high"]

    if config.window_seconds == 60:
        return f"{config.requests}/minute"
    elif config.window_seconds == 3600:
        return f"{config.requests}/hour"
    else:
        return f"{config.requests}/{config.window_seconds}seconds"
