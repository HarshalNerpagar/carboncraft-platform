"""
CarbonCraft AI System - Circuit breaker for automated Instagram sends.

When Meta restricts an account's messaging (error code 368 — "temporarily
blocked because of previous use of this feature", seen during the 2026-07-31
fraud-policy restriction on @metalexpress.india), every further automated send
attempt is a fresh violation signal that escalates enforcement. This guard
trips a per-channel Redis flag on that error so the automated send paths
(first-touch welcome, IG->WhatsApp redirect) skip quietly until the flag
expires. Manual agent replies are deliberately NOT gated — a human retrying is
legitimate, and their failures surface in the dashboard.

Fail-open by design: if Redis is unavailable the guard reports "not blocked"
so an infra hiccup can never silently disable greetings.
"""

from typing import Optional
from uuid import UUID

import redis.asyncio as aioredis
import structlog

from app.core.config import settings
from app.integrations.instagram_client import InstagramAPIError

logger = structlog.get_logger(__name__)

# Meta Graph API error: the account is temporarily blocked from this feature
# (account-level messaging restriction).
ACCOUNT_BLOCKED_ERROR_CODE = 368

# How long automated sends stay paused after a block error. Meta doesn't expose
# when a restriction lifts; each new 368 re-arms the pause, so the TTL only
# bounds how often we probe (at most ~1 automated send per hour while blocked).
BLOCK_TTL_SECONDS = 3600

_KEY_PREFIX = "cc:ig_auto_send_blocked:"

_redis_client: Optional[aioredis.Redis] = None


def _key(channel_id: UUID) -> str:
    return f"{_KEY_PREFIX}{channel_id}"


async def _get_redis() -> Optional[aioredis.Redis]:
    global _redis_client
    if _redis_client is None:
        try:
            _redis_client = aioredis.from_url(settings.redis_url, decode_responses=True)
        except Exception as e:
            logger.warning("IG send guard: Redis init failed", error=str(e))
            return None
    return _redis_client


async def is_blocked(channel_id: UUID) -> bool:
    """Whether automated IG sends on this channel are currently paused."""
    client = await _get_redis()
    if client is None:
        return False
    try:
        return await client.exists(_key(channel_id)) > 0
    except Exception as e:
        logger.warning("IG send guard: block check failed", error=str(e))
        return False


async def note_send_error(channel_id: UUID, exc: Exception) -> None:
    """
    Record a failed IG send. Trips the breaker iff Meta reported the account
    as blocked (code 368); every other failure is left to the caller's logging.
    """
    if not isinstance(exc, InstagramAPIError) or exc.error_code != ACCOUNT_BLOCKED_ERROR_CODE:
        return
    client = await _get_redis()
    if client is None:
        return
    try:
        await client.set(_key(channel_id), "1", ex=BLOCK_TTL_SECONDS)
        logger.warning(
            "IG send guard: Meta reports account blocked (368) — pausing automated sends",
            channel_id=str(channel_id),
            pause_seconds=BLOCK_TTL_SECONDS,
        )
    except Exception as e:
        logger.warning("IG send guard: failed to record block", error=str(e))
