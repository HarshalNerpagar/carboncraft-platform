"""Redis connectivity and health checks."""

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Optional

import redis.asyncio as aioredis
import structlog

logger = structlog.get_logger(__name__)


@dataclass
class RedisHealthResult:
    """Result of a Redis health check."""
    healthy: bool
    connected_clients: int
    used_memory_mb: float
    max_memory_mb: float
    memory_usage_percent: float
    keyspace_hits: int
    keyspace_misses: int
    uptime_seconds: int
    response_time_ms: float
    error_message: Optional[str]
    checked_at: datetime


class RedisHealthChecker:
    """Check Redis health and statistics."""

    def __init__(self, redis_url: str):
        """
        Initialize Redis health checker.

        Args:
            redis_url: Redis connection string
        """
        self.redis_url = redis_url

    async def check_health(self) -> RedisHealthResult:
        """
        Perform comprehensive Redis health check.

        Checks:
        - Connectivity (PING)
        - Memory usage
        - Connected clients
        - Keyspace statistics
        - Uptime

        Returns:
            RedisHealthResult with all metrics
        """
        start_time = datetime.now(timezone.utc)
        try:
            client = aioredis.from_url(self.redis_url, decode_responses=True)
            try:
                # Ping to verify connectivity
                await client.ping()

                # Get INFO stats
                info = await client.info()

                # Get memory config
                max_mem_config = await client.config_get("maxmemory")
                max_memory_bytes = int(max_mem_config.get("maxmemory", 0))
                max_memory_mb = max_memory_bytes / 1024 / 1024 if max_memory_bytes else 0

                used_memory_bytes = info.get("used_memory", 0)
                used_memory_mb = used_memory_bytes / 1024 / 1024

                # Calculate memory percentage
                if max_memory_mb > 0:
                    memory_percent = (used_memory_mb / max_memory_mb) * 100
                else:
                    memory_percent = 0

                response_time = (datetime.now(timezone.utc) - start_time).total_seconds() * 1000

                return RedisHealthResult(
                    healthy=True,
                    connected_clients=info.get("connected_clients", 0),
                    used_memory_mb=round(used_memory_mb, 2),
                    max_memory_mb=round(max_memory_mb, 2),
                    memory_usage_percent=round(memory_percent, 2),
                    keyspace_hits=info.get("keyspace_hits", 0),
                    keyspace_misses=info.get("keyspace_misses", 0),
                    uptime_seconds=info.get("uptime_in_seconds", 0),
                    response_time_ms=round(response_time, 2),
                    error_message=None,
                    checked_at=datetime.now(timezone.utc),
                )

            finally:
                await client.aclose()

        except aioredis.ConnectionError as e:
            logger.error("Redis connection failed", error=str(e))
            return RedisHealthResult(
                healthy=False,
                connected_clients=0,
                used_memory_mb=0,
                max_memory_mb=0,
                memory_usage_percent=0,
                keyspace_hits=0,
                keyspace_misses=0,
                uptime_seconds=0,
                response_time_ms=0,
                error_message=f"Connection failed: {str(e)}",
                checked_at=datetime.now(timezone.utc),
            )

        except Exception as e:
            logger.error("Redis health check failed", error=str(e))
            return RedisHealthResult(
                healthy=False,
                connected_clients=0,
                used_memory_mb=0,
                max_memory_mb=0,
                memory_usage_percent=0,
                keyspace_hits=0,
                keyspace_misses=0,
                uptime_seconds=0,
                response_time_ms=0,
                error_message=str(e),
                checked_at=datetime.now(timezone.utc),
            )

    async def flush_cache_pattern(self, pattern: str = "cache:*") -> int:
        """
        Flush Redis keys matching a pattern.

        This is a Level 1 healing action to free up memory.

        Args:
            pattern: Key pattern to match (default: cache:*)

        Returns:
            Number of keys deleted
        """
        try:
            client = aioredis.from_url(self.redis_url, decode_responses=True)
            try:
                deleted = 0
                async for key in client.scan_iter(match=pattern):
                    await client.delete(key)
                    deleted += 1
                logger.info("Redis cache flushed", pattern=pattern, deleted=deleted)
                return deleted
            finally:
                await client.aclose()

        except Exception as e:
            logger.error("Failed to flush Redis cache", error=str(e))
            return 0
