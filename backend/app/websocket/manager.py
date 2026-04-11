"""
CarbonCraft WebSocket Connection Manager

Manages WebSocket connections for real-time updates.
Supports:
- Per-agent connections (multiple tabs/devices)
- Conversation subscriptions
- Broadcasting to specific agents or all agents
- Heartbeat/keepalive
"""

import asyncio
import json
import structlog
from datetime import datetime, timezone
from typing import Dict, List, Optional, Set
from uuid import UUID, uuid4

from fastapi import WebSocket, WebSocketDisconnect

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

    async def connect(
        self,
        websocket: WebSocket,
        agent_id: UUID,
        agent_name: str,
    ) -> ConnectionInfo:
        """
        Accept a new WebSocket connection.

        Args:
            websocket: The WebSocket connection
            agent_id: ID of the connecting agent
            agent_name: Name of the connecting agent

        Returns:
            ConnectionInfo for the new connection
        """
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

        # Send connection established event
        await self.send_to_connection(
            connection_id,
            ConnectionEstablishedEvent.create(
                agent_id=str(agent_id),
                agent_name=agent_name,
                connection_id=connection_id,
            ),
        )

        # Broadcast agent online to others
        await self.broadcast_agent_presence(agent_id, agent_name, is_online=True)

        return connection

    async def disconnect(self, connection_id: str) -> None:
        """
        Handle WebSocket disconnection.

        Args:
            connection_id: ID of the disconnecting connection
        """
        async with self._lock:
            if connection_id not in self._connections:
                return

            connection = self._connections.pop(connection_id)
            agent_id = connection.agent_id
            agent_name = connection.agent_name

            # Remove from agent connections
            if agent_id in self._agent_connections:
                self._agent_connections[agent_id].discard(connection_id)
                if not self._agent_connections[agent_id]:
                    del self._agent_connections[agent_id]
                    # Agent has no more connections - they're offline
                    await self._broadcast_agent_offline(agent_id, agent_name)
                    # NOTE: Grace-period unassignment REMOVED. It was causing
                    # destructive false unassignments because WebSocket connections
                    # drop and reconnect every 60-90 seconds. Multiple independent
                    # grace timers stacked up, and whichever fired while the agent
                    # was momentarily offline would wipe ALL their assignments.
                    # Explicit logout (auth_service.logout) still unassigns properly.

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

    async def subscribe_to_conversation(
        self,
        connection_id: str,
        conversation_id: UUID,
    ) -> bool:
        """
        Subscribe a connection to conversation updates.

        Args:
            connection_id: Connection to subscribe
            conversation_id: Conversation to subscribe to

        Returns:
            True if subscription successful
        """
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
        """
        Unsubscribe a connection from conversation updates.
        """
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

    async def send_to_connection(
        self,
        connection_id: str,
        event: WebSocketEvent,
    ) -> bool:
        """
        Send an event to a specific connection.

        Args:
            connection_id: Target connection
            event: Event to send

        Returns:
            True if sent successfully
        """
        if connection_id not in self._connections:
            return False

        connection = self._connections[connection_id]
        try:
            await connection.websocket.send_json(event.to_json())
            return True
        except Exception as e:
            logger.error(
                "Failed to send WebSocket message - removing broken connection",
                connection_id=connection_id,
                error=str(e),
            )
            # CRITICAL FIX: Remove broken connection to prevent cascade failures
            # Schedule disconnect to run after current operation to avoid modifying
            # _connections dict while iterating (e.g., during broadcast_to_all)
            asyncio.create_task(self.disconnect(connection_id))
            return False

    async def send_to_agent(
        self,
        agent_id: UUID,
        event: WebSocketEvent,
    ) -> int:
        """
        Send an event to all connections of an agent.

        Args:
            agent_id: Target agent
            event: Event to send

        Returns:
            Number of connections that received the event
        """
        if agent_id not in self._agent_connections:
            return 0

        sent_count = 0
        for connection_id in list(self._agent_connections[agent_id]):
            if await self.send_to_connection(connection_id, event):
                sent_count += 1

        return sent_count

    async def send_to_conversation_subscribers(
        self,
        conversation_id: UUID,
        event: WebSocketEvent,
        exclude_agent_id: Optional[UUID] = None,
    ) -> int:
        """
        Send an event to all agents subscribed to a conversation.

        Args:
            conversation_id: Conversation whose subscribers should receive the event
            event: Event to send
            exclude_agent_id: Agent to exclude (e.g., the one who triggered the event)

        Returns:
            Number of connections that received the event
        """
        if conversation_id not in self._conversation_subscriptions:
            return 0

        sent_count = 0
        for connection_id in list(self._conversation_subscriptions[conversation_id]):
            if connection_id not in self._connections:
                continue

            connection = self._connections[connection_id]
            if exclude_agent_id and connection.agent_id == exclude_agent_id:
                continue

            if await self.send_to_connection(connection_id, event):
                sent_count += 1

        return sent_count

    async def broadcast_new_message(
        self,
        conversation_id: UUID,
        full_event: WebSocketEvent,
        list_event: WebSocketEvent,
        assigned_agent_id: Optional[UUID] = None,
    ) -> dict:
        """
        Broadcast new messages with subscription-aware delivery:
        1. Full event -> conversation subscribers
        2. Full event -> assigned agent (if not already subscribed)
        3. If nobody received the full event, broadcast it to ALL agents
           (prevents silent message loss from race conditions)
        4. Lightweight list event -> ALL agents (for sidebar updates)
        """
        # 1. Send full message to conversation subscribers
        sub_count = await self.send_to_conversation_subscribers(
            conversation_id, full_event
        )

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
                await self.send_to_agent(assigned_agent_id, full_event)
                sent_to_assigned = True

        # 3. If no one received the full message, broadcast to ALL as fallback
        # This prevents silent message loss from subscription race conditions
        if sub_count == 0 and not sent_to_assigned:
            await self.broadcast_to_all(full_event)
        else:
            # 4. Send lightweight list update to non-subscribers for sidebar refresh
            await self.broadcast_to_all(list_event)

        return {"subscribers": sub_count}

    async def broadcast_to_all(
        self,
        event: WebSocketEvent,
        exclude_agent_ids: Optional[Set[UUID]] = None,
    ) -> int:
        """
        Broadcast an event to all connected agents.

        Args:
            event: Event to broadcast
            exclude_agent_ids: Agents to exclude

        Returns:
            Number of connections that received the event
        """
        exclude_agent_ids = exclude_agent_ids or set()
        sent_count = 0

        for connection_id, connection in list(self._connections.items()):
            if connection.agent_id in exclude_agent_ids:
                continue
            if await self.send_to_connection(connection_id, event):
                sent_count += 1

        return sent_count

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
        hasn't reconnected.

        This handles the case where an agent's browser crashes or they
        lose network connectivity. A 5-minute grace period allows for
        brief disconnects (e.g., page refresh) without disrupting
        conversation assignments.

        Fire-and-forget via asyncio.create_task — failures are logged
        but never crash the WebSocket manager.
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
        """
        Update heartbeat timestamp for a connection.

        Args:
            connection_id: Connection sending heartbeat

        Returns:
            True if connection exists and was updated
        """
        if connection_id not in self._connections:
            return False

        self._connections[connection_id].last_heartbeat = datetime.now(timezone.utc)

        # Send heartbeat response
        await self.send_to_connection(connection_id, HeartbeatEvent.create())
        return True

    def get_online_agents(self) -> List[dict]:
        """Get list of currently online agents."""
        agents = {}
        for agent_id, connection_ids in self._agent_connections.items():
            if connection_ids:  # Has at least one connection
                # Get agent name from first connection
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
        """Get total number of active connections."""
        return len(self._connections)

    def get_agent_connection_count(self, agent_id: UUID) -> int:
        """Get number of connections for a specific agent."""
        return len(self._agent_connections.get(agent_id, set()))

    def is_agent_online(self, agent_id: UUID) -> bool:
        """Check if an agent has any active connections."""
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
        """Background loop that periodically removes stale connections."""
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
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Error in WebSocket cleanup loop: {e}")
                # Don't break — keep the loop running despite errors

    async def cleanup_stale_connections(self, max_age_seconds: int = 120) -> int:
        """
        Remove connections that haven't sent a heartbeat recently.

        Args:
            max_age_seconds: Maximum time since last heartbeat

        Returns:
            Number of connections removed
        """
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
