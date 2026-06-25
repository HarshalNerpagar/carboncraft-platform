"""
Redis pub/sub backplane for cross-worker WebSocket fan-out.

With multiple uvicorn workers, each worker holds only its OWN WebSocket
connections in memory. To deliver an event to a socket on ANY worker, every
outbound send is PUBLISHED to a single Redis channel; each worker's subscriber
loop receives the envelope and delivers to its own matching local connections.
Single delivery path (publish -> fan back to every worker incl. the origin ->
deliver), so there is no double-send and callers don't change.

Cross-worker agent PRESENCE (which agents have a live socket on ANY worker) is
tracked via per-agent Redis SETs with a TTL refreshed by heartbeats/cleanup.

Fail-open: if Redis is unreachable, publish() returns False and the manager
falls back to local-only delivery, so a Redis blip never black-holes clients.
"""

import asyncio
import json
from typing import Awaitable, Callable, Dict, List, Optional
from uuid import uuid4

import redis.asyncio as aioredis
import structlog

from app.core.config import settings

logger = structlog.get_logger(__name__)

FANOUT_CHANNEL = "cc:ws:fanout"
PRESENCE_PREFIX = "cc:ws:agent:"
PRESENCE_TTL = 90  # seconds; > heartbeat (30s), < stale-cleanup threshold (180s)


class WebSocketBackplane:
    """Publishes outbound WS events to Redis and runs a per-worker subscriber."""

    def __init__(self) -> None:
        self.worker_id = uuid4().hex
        self.healthy = False
        self._pub: Optional[aioredis.Redis] = None
        self._sub_conn: Optional[aioredis.Redis] = None
        self._pubsub = None
        self._task: Optional[asyncio.Task] = None
        self._handler: Optional[Callable[[dict], Awaitable[None]]] = None
        self._running = False

    async def start(self, handler: Callable[[dict], Awaitable[None]]) -> None:
        """Connect, verify Redis, and spawn the subscriber loop."""
        self._handler = handler
        self._running = True
        self._pub = aioredis.from_url(settings.redis_url, encoding="utf-8", decode_responses=True)
        await self._pub.ping()
        self._task = asyncio.create_task(self._run())
        self.healthy = True
        logger.info("WS backplane started", worker_id=self.worker_id, channel=FANOUT_CHANNEL)

    async def stop(self) -> None:
        self._running = False
        self.healthy = False
        if self._task:
            self._task.cancel()
            try:
                await self._task
            except asyncio.CancelledError:
                pass
            self._task = None
        for c in (self._pubsub, self._sub_conn, self._pub):
            try:
                if c is not None:
                    await c.aclose()
            except Exception:
                pass
        self._pub = self._sub_conn = self._pubsub = None

    async def publish(self, envelope: dict) -> bool:
        """Publish an envelope; returns False (and flips unhealthy) on failure."""
        if not self._pub:
            self.healthy = False
            return False
        try:
            await self._pub.publish(FANOUT_CHANNEL, json.dumps(envelope))
            return True
        except Exception as e:
            logger.warning("WS backplane publish failed; falling back to local", error=str(e))
            self.healthy = False
            return False

    async def _run(self) -> None:
        """Subscriber loop: reconnect-with-backoff; dispatch envelopes to handler."""
        backoff = 1
        while self._running:
            try:
                self._sub_conn = aioredis.from_url(settings.redis_url, encoding="utf-8", decode_responses=True)
                self._pubsub = self._sub_conn.pubsub()
                await self._pubsub.subscribe(FANOUT_CHANNEL)
                self.healthy = True
                backoff = 1
                logger.info("WS backplane subscribed", worker_id=self.worker_id)
                async for message in self._pubsub.listen():
                    if not self._running:
                        break
                    if not message or message.get("type") != "message":
                        continue
                    try:
                        env = json.loads(message["data"])
                    except Exception:
                        continue
                    try:
                        if self._handler:
                            await self._handler(env)
                    except Exception as e:
                        logger.error("WS backplane handler error", error=str(e))
            except asyncio.CancelledError:
                break
            except Exception as e:
                self.healthy = False
                logger.warning(
                    "WS backplane subscriber loop error; reconnecting",
                    error=str(e), backoff=backoff,
                )
                try:
                    if self._pubsub is not None:
                        await self._pubsub.aclose()
                    if self._sub_conn is not None:
                        await self._sub_conn.aclose()
                except Exception:
                    pass
                if not self._running:
                    break
                await asyncio.sleep(backoff)
                backoff = min(backoff * 2, 30)
        self.healthy = False

    # ----------------------------------------------------------------- presence
    def _member(self, connection_id: str) -> str:
        return f"{self.worker_id}:{connection_id}"

    async def presence_add(self, agent_id: str, connection_id: str) -> None:
        if not self._pub:
            return
        try:
            key = f"{PRESENCE_PREFIX}{agent_id}"
            await self._pub.sadd(key, self._member(connection_id))
            await self._pub.expire(key, PRESENCE_TTL)
        except Exception as e:
            logger.debug("presence_add failed", error=str(e))

    async def presence_refresh(self, agent_to_conn_ids: Dict[str, List[str]]) -> None:
        """Re-assert + extend TTL for all agents this worker currently serves."""
        if not self._pub:
            return
        try:
            for agent_id, conn_ids in agent_to_conn_ids.items():
                members = [self._member(c) for c in conn_ids]
                if not members:
                    continue
                key = f"{PRESENCE_PREFIX}{agent_id}"
                await self._pub.sadd(key, *members)
                await self._pub.expire(key, PRESENCE_TTL)
        except Exception as e:
            logger.debug("presence_refresh failed", error=str(e))

    async def presence_remove(self, agent_id: str, connection_id: str) -> bool:
        """Remove this connection; return True iff the agent is now offline EVERYWHERE."""
        if not self._pub:
            return True
        try:
            key = f"{PRESENCE_PREFIX}{agent_id}"
            await self._pub.srem(key, self._member(connection_id))
            return (await self._pub.scard(key)) == 0
        except Exception as e:
            logger.debug("presence_remove failed", error=str(e))
            return True

    async def is_agent_online(self, agent_id: str) -> bool:
        if not self._pub:
            return False
        try:
            return (await self._pub.scard(f"{PRESENCE_PREFIX}{agent_id}")) > 0
        except Exception:
            return False
