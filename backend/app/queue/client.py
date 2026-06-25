"""
arq queue client (producer side, used by the FastAPI web app to enqueue jobs).

A single ArqRedis pool is created lazily and reused. Enqueue is fail-aware: callers
should fall back to in-process processing if it raises, so a Redis blip never drops
an inbound webhook.
"""

from typing import Optional

import structlog
from arq import create_pool
from arq.connections import ArqRedis, RedisSettings

from app.core.config import settings

logger = structlog.get_logger(__name__)

_pool: Optional[ArqRedis] = None


def redis_settings() -> RedisSettings:
    return RedisSettings.from_dsn(settings.redis_url)


async def get_arq_pool() -> ArqRedis:
    global _pool
    if _pool is None:
        _pool = await create_pool(redis_settings())
    return _pool


async def enqueue(task_name: str, *args, **kwargs):
    """Enqueue a job. Raises on failure — callers must fall back to in-process."""
    pool = await get_arq_pool()
    return await pool.enqueue_job(task_name, *args, **kwargs)


async def close_arq_pool() -> None:
    global _pool
    if _pool is not None:
        try:
            await _pool.aclose()
        except Exception:
            try:
                await _pool.close()
            except Exception:
                pass
        _pool = None
