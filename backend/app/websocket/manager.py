"""
CarbonCraft WebSocket Connection Manager

Manages WebSocket connections for real-time updates.
Supports:
- Per-agent connections (multiple tabs/devices)
- Conversation subscriptions
- Broadcasting to specific agents or all agents
- Heartbeat/keepalive
- OPTIONAL multi-worker fan-out via a Redis pub/sub backplane (behind the
  WS_BACKPLANE_ENABLED flag). When the backplane is active, every outbound send
  is published to Redis and delivered by each worker to ITS OWN local sockets, so
  the app can run multiple uvicorn workers without losing real-time delivery.
  When the flag is off, behaviour is byte-for-byte the original single-worker path.
"""

import asyncio
import json
import structlog
from collections import deque
from datetime import datetime, timezone
from typing import Dict, List, Optional, Set
from uuid import UUID, uuid4

from fastapi import WebSocket, WebSocketDisconnect

from app.core.config import settings
from app.websocket.events import (
    WebSocketEvent,
    HeartbeatEvent,
    ConnectionEstablishedEvent,
    AgentPresenceEvent,
    EventType,
)


logger = structlog.get_logger(__name__)


class ConnectionInfo:
    """Information about a WebSocket connection."""

    def __init__(
        self,
        websocket: WebSocket,
        agent_id: UUID,
        agent_name: str,
        connection_id: str,
    ):
        self.websocket = websocket
        self.agent_id = agent_id
        self.agent_name = agent_name
        self.connection_id = connection_id
        self.connected_at = datetime.now(timezone.utc)
        self.last_heartbeat = datetime.now(timezone.utc)
        self.subscribed_conversations: Set[UUID] = set()
        # Recently-delivered event ids, to de-dupe a message that could reach this
        # connection via two fan-out layers (conversation subscriber + assigned agent).
        self._recent_ids: deque = deque()
        self._recent_set: Set[str] = set()

    def seen_delivery(self, delivery_id: str) -> bool:
        """Return True if this delivery_id was already delivered to this connection."""
        if delivery_id in self._recent_set:
            return True
        self._recent_ids.append(delivery_id)
        self._recent_set.add(delivery_id)
        while len(self._recent_ids) > 512:
            old = self._recent_ids.popleft()
            self._recent_set.discard(old)
        return False

    def to_dict(self) -> dict:
        return {
            "agent_id": str(self.agent_id),
            "agent_name": self.agent_name,
            "connection_id": self.connection_id,
            "connected_at": self.connected_at.isoformat(),
            "last_heartbeat": self.last_heartbeat.isoformat(),
            "subscribed_conversations": [str(c) for c in self.subscribed_conversations],
        }


class WebSocketManager:
    """
    Manages all WebSocket connections.

    Thread-safe for async operations.
    """

    def __init__(self):
        # connection_id -> ConnectionInfo
        self._connections: Dict[str, ConnectionInfo] = {}

        # agent_id -> set of connection_ids (agent can have multiple tabs)
        self._agent_connections: Dict[UUID, Set[str]] = {}

        # conversation_id -> set of connection_ids (subscriptions)
        self._conversation_subscriptions: Dict[UUID, Set[str]] = {}

        # Lock for thread-safe operations
        self._lock = asyncio.Lock()

        # Heartbeat interval in seconds
        self.heartbeat_interval = 30

        # Background cleanup task state
        self._cleanup_task: Optional[asyncio.Task] = None
        self._cleanup_running = False

        # Optional Redis pub/sub backplane (set by start_backplane when enabled)
        self._backplane = None

        # Throttle DB presence writes per agent (last_seen/session upsert).
        self._presence_last_touch: Dict[UUID, datetime] = {}
        self._presence_touch_interval = 60  # seconds

    # ===========================================================================
    # Backplane lifecycle / routing
    # ===========================================================================
    def _bp_active(self) -> bool:
        return self._backplane is not None and self._backplane.healthy

    async def start_backplane(self) -> None:
        """Start the Redis fan-out backplane if WS_BACKPLANE_ENABLED is set."""
        if not settings.ws_backplane_enabled:
            logger.info("WS backplane disabled (WS_BACKPLANE_ENABLED=false) — local delivery only")
            return
        from app.websocket.backplane import WebSocketBackplane
        self._backplane = WebSocketBackplane()
        try:
            await self._backplane.start(self._dispatch_envelope)
            logger.info("WS backplane ENABLED — cross-worker fan-out active")
        except Exception as e:
            logger.error("WS backplane failed to start — falling back to local delivery", error=str(e))
            self._backplane = None

    async def stop_backplane(self) -> None:
        if self._backplane is not None:
            try:
                await self._backplane.stop()
            finally:
                self._backplane = None

    async def _dispatch_envelope(self, env: dict) -> None:
        """Subscriber callback: deliver a published envelope to LOCAL connections."""
        target = env.get("target")
        payload = env.get("payload")
        delivery_id = env.get("delivery_id")
        if payload is None or not target:
            return
        if target == "all":
            excl = {UUID(a) for a in (env.get("exclude_agent_ids") or [])}
            await self._local_broadcast_all(payload, excl, delivery_id)
        elif target == "agent":
            tid = env.get("id")
            if tid:
                await self._local_send_to_agent(UUID(tid), payload, delivery_id)
        elif target == "conversation":
            tid = env.get("id")
            ex = env.get("exclude_agent_id")
            if tid:
                await self._local_send_to_conversation(
                    UUID(tid), payload, UUID(ex) if ex else None, delivery_id
                )
        elif target == "connection":
            tid = env.get("id")
            if tid:
                await self._local_send_to_connection(tid, payload, delivery_id)

    async def _route(
        self,
        target: str,
        target_id=None,
        payload: Optional[dict] = None,
        exclude_agent_ids: Optional[Set[UUID]] = None,
        exclude_agent_id: Optional[UUID] = None,
        delivery_id: Optional[str] = None,
    ) -> None:
        """Publish to the backplane when active; otherwise deliver locally."""
        if self._bp_active():
            env = {
                "v": 1,
                "origin": self._backplane.worker_id,
                "target": target,
                "id": str(target_id) if target_id is not None else None,
                "exclude_agent_ids": [str(a) for a in exclude_agent_ids] if exclude_agent_ids else None,
                "exclude_agent_id": str(exclude_agent_id) if exclude_agent_id else None,
                "delivery_id": delivery_id,
                "payload": payload,
            }
            if await self._backplane.publish(env):
                return  # delivered by every worker's subscriber (incl. this one)
            # publish failed -> fall through to local-only delivery (degraded but safe)

        if target == "all":
            await self._local_broadcast_all(payload, exclude_agent_ids or set(), delivery_id)
        elif target == "agent":
            await self._local_send_to_agent(target_id, payload, delivery_id)
        elif target == "conversation":
            await self._local_send_to_conversation(target_id, payload, exclude_agent_id, delivery_id)
        elif target == "connection":
            await self._local_send_to_connection(target_id, payload, delivery_id)

    # ===========================================================================
    # Connection lifecycle
    # ===========================================================================
    async def connect(
        self,
        websocket: WebSocket,
        agent_id: UUID,
        agent_name: str,
    ) -> ConnectionInfo:
        """Accept a new WebSocket connection."""
        await websocket.accept()

        connection_id = str(uuid4())

        async with self._lock:
            connection = ConnectionInfo(
                websocket=websocket,
                agent_id=agent_id,
                agent_name=agent_name,
                connection_id=connection_id,
            )

            # Store connection
            self._connections[connection_id] = connection

            # Track agent's connections
            if agent_id not in self._agent_connections:
                self._agent_connections[agent_id] = set()
            self._agent_connections[agent_id].add(connection_id)

        logger.info(
            "WebSocket connected",
            agent_id=str(agent_id),
            agent_name=agent_name,
            connection_id=connection_id,
            total_connections=len(self._connections),
        )

        # Register cross-worker presence (best-effort).
        if self._bp_active():
            await self._backplane.presence_add(str(agent_id), connection_id)

        # Persist durable presence (last_seen_at + open/extend a presence session).
        from app.services.presence_service import presence_service
        await presence_service.touch(agent_id)
        self._presence_last_touch[agent_id] = datetime.now(timezone.utc)

        # Send connection established event — LOCAL (this socket lives on this worker).
        await self._local_send_to_connection(
            connection_id,
            ConnectionEstablishedEvent.create(
                agent_id=str(agent_id),
                agent_name=agent_name,
                connection_id=connection_id,
            ).to_json(),
        )

        # Broadcast agent online to others (fans out across workers when active).
        await self.broadcast_agent_presence(agent_id, agent_name, is_online=True)

        return connection

    async def disconnect(self, connection_id: str) -> None:
        """Handle WebSocket disconnection."""
        async with self._lock:
            if connection_id not in self._connections:
                return

            connection = self._connections.pop(connection_id)
            agent_id = connection.agent_id
            agent_name = connection.agent_name

            local_agent_now_empty = False
            # Remove from agent connections
            if agent_id in self._agent_connections:
                self._agent_connections[agent_id].discard(connection_id)
                if not self._agent_connections[agent_id]:
                    del self._agent_connections[agent_id]
                    local_agent_now_empty = True
                    # NOTE: Grace-period unassignment REMOVED. It was causing
                    # destructive false unassignments because WebSocket connections
                    # drop and reconnect every 60-90 seconds. Explicit logout
                    # (auth_service.logout) still unassigns properly.

            # Remove from all conversation subscriptions
            for conv_id in list(connection.subscribed_conversations):
                if conv_id in self._conversation_subscriptions:
                    self._conversation_subscriptions[conv_id].discard(connection_id)
                    if not self._conversation_subscriptions[conv_id]:
                        del self._conversation_subscriptions[conv_id]

        logger.info(
            "WebSocket disconnected",
            agent_id=str(agent_id),
            connection_id=connection_id,
            total_connections=len(self._connections),
        )

        # Decide whether the agent is now offline EVERYWHERE before announcing it.
        if self._bp_active():
            offline_everywhere = await self._backplane.presence_remove(str(agent_id), connection_id)
        else:
            offline_everywhere = local_agent_now_empty

        if offline_everywhere and (local_agent_now_empty or self._bp_active()):
            await self._broadcast_agent_offline(agent_id, agent_name)

    async def subscribe_to_conversation(
        self,
        connection_id: str,
        conversation_id: UUID,
    ) -> bool:
        """Subscribe a connection to conversation updates."""
        async with self._lock:
            if connection_id not in self._connections:
                return False

            connection = self._connections[connection_id]
            connection.subscribed_conversations.add(conversation_id)

            if conversation_id not in self._conversation_subscriptions:
                self._conversation_subscriptions[conversation_id] = set()
            self._conversation_subscriptions[conversation_id].add(connection_id)

        logger.debug(
            "Subscribed to conversation",
            connection_id=connection_id,
            conversation_id=str(conversation_id),
        )
        return True

    async def unsubscribe_from_conversation(
        self,
        connection_id: str,
        conversation_id: UUID,
    ) -> bool:
        """Unsubscribe a connection from conversation updates."""
        async with self._lock:
            if connection_id not in self._connections:
                return False

            connection = self._connections[connection_id]
            connection.subscribed_conversations.discard(conversation_id)

            if conversation_id in self._conversation_subscriptions:
                self._conversation_subscriptions[conversation_id].discard(connection_id)
                if not self._conversation_subscriptions[conversation_id]:
                    del self._conversation_subscriptions[conversation_id]

        return True

    # ===========================================================================
    # LOCAL delivery primitives (operate ONLY on this worker's connections)
    # ===========================================================================
    async def _local_send_to_connection(
        self,
        connection_id: str,
        payload: dict,
        delivery_id: Optional[str] = None,
    ) -> bool:
        """Send a pre-serialized payload to a local connection (with optional de-dupe)."""
        connection = self._connections.get(connection_id)
        if connection is None:
            return False
        if delivery_id is not None and connection.seen_delivery(delivery_id):
            return False  # already delivered via another fan-out layer
        try:
            await connection.websocket.send_json(payload)
            return True
        except Exception as e:
            logger.error(
                "Failed to send WebSocket message - removing broken connection",
                connection_id=connection_id,
                error=str(e),
            )
            # Remove broken connection to prevent cascade failures. Schedule the
            # disconnect to avoid mutating _connections while iterating.
            asyncio.create_task(self.disconnect(connection_id))
            return False

    async def _local_send_to_agent(
        self,
        agent_id: UUID,
        payload: dict,
        delivery_id: Optional[str] = None,
    ) -> int:
        conn_ids = self._agent_connections.get(agent_id)
        if not conn_ids:
            return 0
        sent = 0
        for connection_id in list(conn_ids):
            if await self._local_send_to_connection(connection_id, payload, delivery_id):
                sent += 1
        return sent

    async def _local_send_to_conversation(
        self,
        conversation_id: UUID,
        payload: dict,
        exclude_agent_id: Optional[UUID] = None,
        delivery_id: Optional[str] = None,
    ) -> int:
        conn_ids = self._conversation_subscriptions.get(conversation_id)
        if not conn_ids:
            return 0
        sent = 0
        for connection_id in list(conn_ids):
            connection = self._connections.get(connection_id)
            if connection is None:
                continue
            if exclude_agent_id and connection.agent_id == exclude_agent_id:
                continue
            if await self._local_send_to_connection(connection_id, payload, delivery_id):
                sent += 1
        return sent

    async def _local_broadcast_all(
        self,
        payload: dict,
        exclude_agent_ids: Optional[Set[UUID]] = None,
        delivery_id: Optional[str] = None,
    ) -> int:
        exclude_agent_ids = exclude_agent_ids or set()
        sent = 0
        for connection_id, connection in list(self._connections.items()):
            if connection.agent_id in exclude_agent_ids:
                continue
            if await self._local_send_to_connection(connection_id, payload, delivery_id):
                sent += 1
        return sent

    # ===========================================================================
    # PUBLIC send API (unchanged signatures; route via backplane when active)
    # ===========================================================================
    async def send_to_connection(self, connection_id: str, event: WebSocketEvent) -> bool:
        """Send an event to a specific connection (any worker)."""
        await self._route("connection", connection_id, event.to_json())
        return True

    async def send_to_agent(self, agent_id: UUID, event: WebSocketEvent) -> int:
        """Send an event to all of an agent's connections (any worker)."""
        await self._route("agent", agent_id, event.to_json())
        return 0

    async def send_to_conversation_subscribers(
        self,
        conversation_id: UUID,
        event: WebSocketEvent,
        exclude_agent_id: Optional[UUID] = None,
    ) -> int:
        """Send an event to all subscribers of a conversation (any worker)."""
        await self._route(
            "conversation", conversation_id, event.to_json(), exclude_agent_id=exclude_agent_id
        )
        return 0

    async def broadcast_to_all(
        self,
        event: WebSocketEvent,
        exclude_agent_ids: Optional[Set[UUID]] = None,
    ) -> int:
        """Broadcast an event to all connected agents (any worker)."""
        await self._route("all", payload=event.to_json(), exclude_agent_ids=exclude_agent_ids)
        return 0

    async def broadcast_new_message(
        self,
        conversation_id: UUID,
        full_event: WebSocketEvent,
        list_event: WebSocketEvent,
        assigned_agent_id: Optional[UUID] = None,
    ) -> dict:
        """
        Subscription-aware delivery of a new message.

        Backplane OFF -> original single-worker logic (unchanged).
        Backplane ON  -> fan-out: full event to conversation subscribers (L1) and to
        the assigned agent (L2, de-duped by a shared delivery_id so a subscriber who
        is also the assignee isn't served twice), plus a lightweight list event to
        everyone for the sidebar (replaces the old "broadcast full to all" fallback,
        which is unnecessary since only viewers/assignee need the full event).
        """
        if not self._bp_active():
            return await self._legacy_broadcast_new_message(
                conversation_id, full_event, list_event, assigned_agent_id
            )

        delivery_id = uuid4().hex
        full_payload = full_event.to_json()
        # L1: full event -> conversation subscribers (cross-worker)
        await self._route("conversation", conversation_id, full_payload, delivery_id=delivery_id)
        # L2: full event -> assigned agent (same delivery_id => de-duped if also a subscriber)
        if assigned_agent_id:
            await self._route("agent", assigned_agent_id, full_payload, delivery_id=delivery_id)
        # Sidebar: lightweight list event to everyone
        await self._route("all", payload=list_event.to_json())
        return {"ok": True}

    async def _legacy_broadcast_new_message(
        self,
        conversation_id: UUID,
        full_event: WebSocketEvent,
        list_event: WebSocketEvent,
        assigned_agent_id: Optional[UUID] = None,
    ) -> dict:
        """Original single-worker delivery (used when the backplane is inactive)."""
        full_payload = full_event.to_json()

        # 1. Send full message to conversation subscribers
        sub_count = await self._local_send_to_conversation(conversation_id, full_payload)

        # 2. Send to assigned agent if not already subscribed
        sent_to_assigned = False
        if assigned_agent_id:
            already_received = False
            async with self._lock:
                if conversation_id in self._conversation_subscriptions:
                    for conn_id in self._conversation_subscriptions[conversation_id]:
                        if conn_id in self._connections and self._connections[conn_id].agent_id == assigned_agent_id:
                            already_received = True
                            break
            if not already_received:
                await self._local_send_to_agent(assigned_agent_id, full_payload)
                sent_to_assigned = True

        # 3. If no one received the full message, broadcast to ALL as fallback
        if sub_count == 0 and not sent_to_assigned:
            await self._local_broadcast_all(full_payload)
        else:
            # 4. Send lightweight list update to non-subscribers for sidebar refresh
            await self._local_broadcast_all(list_event.to_json())

        return {"subscribers": sub_count}

    async def broadcast_agent_presence(
        self,
        agent_id: UUID,
        agent_name: str,
        is_online: bool,
    ) -> None:
        """Broadcast agent presence change to all connected agents."""
        event = AgentPresenceEvent.create(
            agent_id=str(agent_id),
            agent_name=agent_name,
            is_online=is_online,
            last_seen=datetime.now(timezone.utc).isoformat(),
            active_conversations=len(self._agent_connections.get(agent_id, [])),
        )
        await self.broadcast_to_all(event, exclude_agent_ids={agent_id})

    async def _broadcast_agent_offline(
        self,
        agent_id: UUID,
        agent_name: str,
    ) -> None:
        """Internal method to broadcast agent offline status."""
        event = AgentPresenceEvent.create(
            agent_id=str(agent_id),
            agent_name=agent_name,
            is_online=False,
            last_seen=datetime.now(timezone.utc).isoformat(),
            active_conversations=0,
        )
        # Don't exclude the agent since they're already disconnected
        await self.broadcast_to_all(event)

    async def _schedule_offline_unassignment(
        self,
        agent_id: UUID,
        agent_name: str,
    ) -> None:
        """
        After a grace period, unassign conversations if the agent
        hasn't reconnected. (Currently unused — kept for reference.)
        """
        grace_seconds = 300  # 5 minutes
        await asyncio.sleep(grace_seconds)

        # Check if agent reconnected during grace period
        if self.is_agent_online(agent_id):
            logger.info(
                "Agent reconnected within grace period, keeping assignments",
                agent_id=str(agent_id),
                agent_name=agent_name,
            )
            return

        # Agent still offline — unassign their conversations
        try:
            from app.core.database import async_session_maker
            from app.models.conversation import Conversation, ConversationStatus
            from app.services.settings_service import settings_service
            from sqlalchemy import update

            async with async_session_maker() as db:
                ai_enabled = await settings_service.is_ai_enabled(db)
                result = await db.execute(
                    update(Conversation)
                    .where(
                        Conversation.assigned_to_id == agent_id,
                        Conversation.status != ConversationStatus.CLOSED,
                    )
                    .values(
                        assigned_to_id=None,
                        assigned_at=None,
                        ai_handled=ai_enabled,
                        needs_attention=not ai_enabled,
                    )
                )
                await db.commit()
                count = result.rowcount
                if count > 0:
                    logger.info(
                        f"Unassigned {count} conversations after agent offline grace period",
                        agent_id=str(agent_id),
                        agent_name=agent_name,
                        grace_seconds=grace_seconds,
                        ai_enabled=ai_enabled,
                    )

                    # Broadcast update so other agents' UIs refresh
                    from app.websocket.events import ConversationUpdateEvent
                    update_event = ConversationUpdateEvent.create(
                        conversation_id="*",  # signals bulk update
                        update_type="agent_offline_unassign",
                        assigned_to_id=None,
                    )
                    await self.broadcast_to_all(update_event)
        except Exception as e:
            logger.error(
                f"Failed to unassign conversations after grace period: {e}",
                agent_id=str(agent_id),
                agent_name=agent_name,
            )

    async def handle_heartbeat(self, connection_id: str) -> bool:
        """Update heartbeat timestamp for a connection and refresh presence TTL."""
        connection = self._connections.get(connection_id)
        if connection is None:
            return False

        now = datetime.now(timezone.utc)
        connection.last_heartbeat = now

        # Keep cross-worker presence alive (TTL refresh).
        if self._bp_active():
            await self._backplane.presence_add(str(connection.agent_id), connection_id)

        # Persist durable presence, throttled (best-effort).
        agent_id = connection.agent_id
        last = self._presence_last_touch.get(agent_id)
        if last is None or (now - last).total_seconds() >= self._presence_touch_interval:
            self._presence_last_touch[agent_id] = now
            from app.services.presence_service import presence_service
            await presence_service.touch(agent_id)

        # Send heartbeat response — LOCAL.
        await self._local_send_to_connection(connection_id, HeartbeatEvent.create().to_json())
        return True

    def get_online_agents(self) -> List[dict]:
        """
        Get list of agents online ON THIS WORKER (debug/status).

        Cross-worker presence for the UI is driven by AGENT_PRESENCE events (which
        fan out), not by this method.
        """
        agents = {}
        for agent_id, connection_ids in self._agent_connections.items():
            if connection_ids:  # Has at least one connection
                first_conn_id = next(iter(connection_ids))
                if first_conn_id in self._connections:
                    connection = self._connections[first_conn_id]
                    agents[str(agent_id)] = {
                        "agent_id": str(agent_id),
                        "agent_name": connection.agent_name,
                        "connection_count": len(connection_ids),
                        "is_online": True,
                    }
        return list(agents.values())

    def get_connection_count(self) -> int:
        """Get total number of active connections (this worker)."""
        return len(self._connections)

    def get_agent_connection_count(self, agent_id: UUID) -> int:
        """Get number of connections for a specific agent (this worker)."""
        return len(self._agent_connections.get(agent_id, set()))

    def is_agent_online(self, agent_id: UUID) -> bool:
        """Check if an agent has any active connections on this worker."""
        return agent_id in self._agent_connections and len(self._agent_connections[agent_id]) > 0

    async def start_cleanup_task(self):
        """Start the background stale connection cleanup loop."""
        self._cleanup_running = True
        self._cleanup_task = asyncio.create_task(self._cleanup_loop())
        logger.info("WebSocket stale connection cleanup task started")

    async def stop_cleanup_task(self):
        """Stop the background stale connection cleanup loop."""
        self._cleanup_running = False
        if self._cleanup_task:
            self._cleanup_task.cancel()
            try:
                await self._cleanup_task
            except asyncio.CancelledError:
                pass
            self._cleanup_task = None
        logger.info("WebSocket stale connection cleanup task stopped")

    async def _cleanup_loop(self):
        """Background loop: remove stale connections + refresh cross-worker presence."""
        cleanup_interval = 120  # Run every 2 minutes
        max_heartbeat_age = 180  # Stale if no heartbeat for 3 minutes
        while self._cleanup_running:
            try:
                await asyncio.sleep(cleanup_interval)
                if not self._cleanup_running:
                    break
                removed = await self.cleanup_stale_connections(max_age_seconds=max_heartbeat_age)
                if removed > 0:
                    logger.info(f"Cleaned up {removed} stale WebSocket connections")
                # Re-assert presence for agents still served by this worker so a
                # live worker keeps its members fresh (crashed-worker members expire).
                if self._bp_active():
                    snapshot = {
                        str(aid): list(cids) for aid, cids in self._agent_connections.items()
                    }
                    if snapshot:
                        await self._backplane.presence_refresh(snapshot)
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in WebSocket cleanup loop: {e}")
                # Don't break — keep the loop running despite errors

    async def cleanup_stale_connections(self, max_age_seconds: int = 120) -> int:
        """Remove connections that haven't sent a heartbeat recently."""
        now = datetime.now(timezone.utc)
        stale_connections = []

        async with self._lock:
            for connection_id, connection in self._connections.items():
                age = (now - connection.last_heartbeat).total_seconds()
                if age > max_age_seconds:
                    stale_connections.append(connection_id)

        for connection_id in stale_connections:
            await self.disconnect(connection_id)

        if stale_connections:
            logger.info(
                "Cleaned up stale WebSocket connections",
                count=len(stale_connections),
            )

        return len(stale_connections)


# Global singleton instance
connection_manager = WebSocketManager()
