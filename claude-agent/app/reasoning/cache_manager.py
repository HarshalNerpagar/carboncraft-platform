"""
Reasoning Cache Manager

4-layer caching for cognitive efficiency.
Caches intent classifications, knowledge lookups, customer psychology,
and partial responses to reduce redundant processing.
"""

import json
import hashlib
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Dict, Optional, List
from enum import Enum

import redis.asyncio as redis
import structlog

logger = structlog.get_logger(__name__)


class CacheLayer(Enum):
    """Cache layers with different TTLs and purposes."""
    INTENT = "intent"           # 5 min TTL - intent classification
    KNOWLEDGE = "knowledge"     # 1 hour TTL - product facts
    PSYCHOLOGY = "psychology"   # 30 min TTL - customer profile
    RESPONSE = "response"       # 1 min TTL - partial responses


@dataclass
class CacheEntry:
    """A cached entry with metadata."""
    key: str
    value: Any
    layer: CacheLayer
    created_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    hit_count: int = 0
    last_accessed: Optional[datetime] = None

    def to_dict(self) -> Dict:
        """Convert to dictionary for storage."""
        return {
            "value": self.value,
            "layer": self.layer.value,
            "created_at": self.created_at.isoformat(),
            "hit_count": self.hit_count,
            "last_accessed": self.last_accessed.isoformat() if self.last_accessed else None
        }

    @classmethod
    def from_dict(cls, key: str, data: Dict) -> "CacheEntry":
        """Create from dictionary."""
        return cls(
            key=key,
            value=data["value"],
            layer=CacheLayer(data["layer"]),
            created_at=datetime.fromisoformat(data["created_at"]),
            hit_count=data.get("hit_count", 0),
            last_accessed=datetime.fromisoformat(data["last_accessed"]) if data.get("last_accessed") else None
        )


@dataclass
class CacheStats:
    """Cache statistics."""
    hits: int = 0
    misses: int = 0
    entries_by_layer: Dict[CacheLayer, int] = field(default_factory=dict)

    @property
    def hit_rate(self) -> float:
        """Calculate cache hit rate."""
        total = self.hits + self.misses
        return self.hits / total if total > 0 else 0.0


class ReasoningCache:
    """
    4-layer caching for cognitive efficiency.

    Layers:
    - INTENT: Intent classifications (5 min TTL)
    - KNOWLEDGE: Product facts and responses (1 hour TTL)
    - PSYCHOLOGY: Customer psychology profiles (30 min TTL)
    - RESPONSE: Partial response fragments (1 min TTL)
    """

    # TTL in seconds for each layer
    LAYER_TTL: Dict[CacheLayer, int] = {
        CacheLayer.INTENT: 300,        # 5 minutes
        CacheLayer.KNOWLEDGE: 3600,    # 1 hour
        CacheLayer.PSYCHOLOGY: 1800,   # 30 minutes
        CacheLayer.RESPONSE: 60,       # 1 minute
    }

    # Redis key prefixes
    KEY_PREFIX = "reasoning:cache"

    def __init__(self, redis_client: redis.Redis):
        """
        Initialize the reasoning cache.

        Args:
            redis_client: Async Redis client
        """
        self.redis = redis_client
        self._stats = CacheStats()
        self._local_cache: Dict[str, CacheEntry] = {}  # In-memory L1 cache

    def _make_key(self, layer: CacheLayer, identifier: str) -> str:
        """Create Redis key for cache entry."""
        return f"{self.KEY_PREFIX}:{layer.value}:{identifier}"

    def _hash_content(self, content: str) -> str:
        """Create a hash of content for cache key."""
        return hashlib.md5(content.encode()).hexdigest()[:16]

    async def get(
        self,
        layer: CacheLayer,
        identifier: str,
        default: Any = None
    ) -> Optional[Any]:
        """
        Get a cached value.

        Args:
            layer: Cache layer
            identifier: Unique identifier for the entry
            default: Default value if not found

        Returns:
            Cached value or default
        """
        key = self._make_key(layer, identifier)

        # Check L1 (local memory) first
        if key in self._local_cache:
            entry = self._local_cache[key]
            entry.hit_count += 1
            entry.last_accessed = datetime.now(timezone.utc)
            self._stats.hits += 1
            return entry.value

        # Check L2 (Redis)
        try:
            data = await self.redis.get(key)
            if data:
                entry_data = json.loads(data)
                entry = CacheEntry.from_dict(key, entry_data)
                entry.hit_count += 1
                entry.last_accessed = datetime.now(timezone.utc)

                # Promote to L1
                self._local_cache[key] = entry

                self._stats.hits += 1
                logger.debug("Cache hit", layer=layer.value, key=identifier[:20])
                return entry.value

        except Exception as e:
            logger.warning("Cache get error", layer=layer.value, error=str(e))

        self._stats.misses += 1
        return default

    async def set(
        self,
        layer: CacheLayer,
        identifier: str,
        value: Any,
        ttl_override: Optional[int] = None
    ) -> bool:
        """
        Set a cached value.

        Args:
            layer: Cache layer
            identifier: Unique identifier for the entry
            value: Value to cache
            ttl_override: Optional custom TTL in seconds

        Returns:
            True if cached successfully
        """
        key = self._make_key(layer, identifier)
        ttl = ttl_override or self.LAYER_TTL[layer]

        entry = CacheEntry(
            key=key,
            value=value,
            layer=layer
        )

        # Store in L1
        self._local_cache[key] = entry

        # Store in L2 (Redis)
        try:
            await self.redis.setex(
                key,
                ttl,
                json.dumps(entry.to_dict())
            )
            logger.debug("Cache set", layer=layer.value, key=identifier[:20], ttl=ttl)
            return True
        except Exception as e:
            logger.warning("Cache set error", layer=layer.value, error=str(e))
            return False

    async def delete(self, layer: CacheLayer, identifier: str) -> bool:
        """Delete a cached entry."""
        key = self._make_key(layer, identifier)

        # Remove from L1
        self._local_cache.pop(key, None)

        # Remove from L2
        try:
            await self.redis.delete(key)
            return True
        except Exception as e:
            logger.warning("Cache delete error", error=str(e))
            return False

    # ===========================================
    # Convenience Methods for Each Layer
    # ===========================================

    async def cache_intent(
        self,
        message_hash: str,
        intent_data: Dict
    ) -> bool:
        """Cache intent classification result."""
        return await self.set(CacheLayer.INTENT, message_hash, intent_data)

    async def get_cached_intent(
        self,
        message: str
    ) -> Optional[Dict]:
        """Get cached intent for a message."""
        message_hash = self._hash_content(message)
        return await self.get(CacheLayer.INTENT, message_hash)

    async def cache_knowledge(
        self,
        query_hash: str,
        knowledge_data: Dict
    ) -> bool:
        """Cache knowledge/product lookup result."""
        return await self.set(CacheLayer.KNOWLEDGE, query_hash, knowledge_data)

    async def get_cached_knowledge(
        self,
        query: str
    ) -> Optional[Dict]:
        """Get cached knowledge for a query."""
        query_hash = self._hash_content(query)
        return await self.get(CacheLayer.KNOWLEDGE, query_hash)

    async def cache_psychology(
        self,
        customer_id: str,
        psychology_data: Dict
    ) -> bool:
        """Cache customer psychology profile."""
        return await self.set(CacheLayer.PSYCHOLOGY, customer_id, psychology_data)

    async def get_cached_psychology(
        self,
        customer_id: str
    ) -> Optional[Dict]:
        """Get cached psychology profile."""
        return await self.get(CacheLayer.PSYCHOLOGY, customer_id)

    async def cache_partial_response(
        self,
        context_hash: str,
        response_fragment: str
    ) -> bool:
        """Cache a partial response fragment."""
        return await self.set(CacheLayer.RESPONSE, context_hash, response_fragment)

    async def get_cached_response(
        self,
        context: str
    ) -> Optional[str]:
        """Get cached response fragment."""
        context_hash = self._hash_content(context)
        return await self.get(CacheLayer.RESPONSE, context_hash)

    # ===========================================
    # Cache Management
    # ===========================================

    async def clear_layer(self, layer: CacheLayer) -> int:
        """Clear all entries in a layer."""
        pattern = f"{self.KEY_PREFIX}:{layer.value}:*"
        count = 0

        try:
            cursor = 0
            while True:
                cursor, keys = await self.redis.scan(cursor, match=pattern, count=100)
                if keys:
                    await self.redis.delete(*keys)
                    count += len(keys)
                if cursor == 0:
                    break

            # Clear from L1
            to_remove = [k for k in self._local_cache if f":{layer.value}:" in k]
            for k in to_remove:
                del self._local_cache[k]

            logger.info("Cache layer cleared", layer=layer.value, count=count)
            return count

        except Exception as e:
            logger.error("Failed to clear cache layer", layer=layer.value, error=str(e))
            return 0

    async def clear_all(self) -> int:
        """Clear all cache entries."""
        total = 0
        for layer in CacheLayer:
            total += await self.clear_layer(layer)
        self._local_cache.clear()
        return total

    def get_stats(self) -> CacheStats:
        """Get cache statistics."""
        # Count entries by layer in L1
        for layer in CacheLayer:
            count = sum(1 for k in self._local_cache if f":{layer.value}:" in k)
            self._stats.entries_by_layer[layer] = count
        return self._stats

    def clear_local_cache(self):
        """Clear only the in-memory L1 cache."""
        self._local_cache.clear()

    async def get_layer_size(self, layer: CacheLayer) -> int:
        """Get number of entries in a layer."""
        pattern = f"{self.KEY_PREFIX}:{layer.value}:*"
        count = 0

        try:
            cursor = 0
            while True:
                cursor, keys = await self.redis.scan(cursor, match=pattern, count=100)
                count += len(keys)
                if cursor == 0:
                    break
            return count
        except Exception:
            return 0


# Singleton instance
_cache: Optional[ReasoningCache] = None


async def init_reasoning_cache(redis_client: redis.Redis) -> ReasoningCache:
    """Initialize the global reasoning cache."""
    global _cache
    _cache = ReasoningCache(redis_client)
    return _cache


def get_reasoning_cache() -> Optional[ReasoningCache]:
    """Get the global reasoning cache."""
    return _cache
