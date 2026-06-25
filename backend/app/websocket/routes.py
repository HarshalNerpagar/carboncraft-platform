"""
CarbonCraft WebSocket Routes

WebSocket endpoint for real-time communication.
"""

import asyncio
import json
import structlog
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Depends, Query
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.services.auth_service import auth_service
from app.models.agent import Agent
from app.websocket.manager import connection_manager
from app.websocket.events import EventType, WebSocketEvent


logger = structlog.get_logger(__name__)

router = APIRouter(tags=["WebSocket"])


class WebSocketAuthTransient(Exception):
    """
    Raised when WS authentication cannot complete due to a TRANSIENT failure
    (e.g. a database hiccup while loading the agent) — distinct from a genuine
    auth failure. The caller closes with 1013 (Try Again Later) instead of 4001
    (Unauthorized), so a VALID agent is not spuriously logged out on a blip.
    """


async def authenticate_websocket(
    websocket: WebSocket,
    token: Optional[str] = Query(default=None),
    db: AsyncSession = None,
) -> Optional[Agent]:
    """
    Authenticate WebSocket connection using JWT token.

    Token can be passed as (in priority order):
    1. HTTP-only cookie (carboncraft_token) - RECOMMENDED, most secure
    2. Query parameter: ?token=xxx - for backwards compatibility
    3. Sec-WebSocket-Protocol header - fallback

    Returns Agent if authenticated, None otherwise.
    """
    auth_token = None

    # Priority 1: Try HTTP-only cookie (most secure)
    # Note: WebSocket upgrade request includes cookies from the same origin
    cookie_token = websocket.cookies.get("carboncraft_token")
    if cookie_token:
        auth_token = cookie_token
        logger.debug("WebSocket auth: using cookie token")

    # Priority 2: Query parameter (backwards compatibility)
    if not auth_token and token:
        auth_token = token
        logger.debug("WebSocket auth: using query parameter token")

    # Priority 3: Sec-WebSocket-Protocol header (fallback)
    if not auth_token:
        protocol_header = websocket.headers.get("sec-websocket-protocol", "")
        if protocol_header.startswith("bearer."):
            auth_token = protocol_header[7:]  # Remove "bearer." prefix
            logger.debug("WebSocket auth: using protocol header token")

    if not auth_token:
        logger.warning("WebSocket auth: no token found")
        return None

    # Verify JWT (verify_token returns None on any JWTError — a genuine auth failure).
    payload = auth_service.verify_token(auth_token)
    if not payload:
        return None

    agent_id = payload.get("sub")
    if not agent_id:
        return None

    try:
        agent_uuid = UUID(agent_id)
    except (ValueError, TypeError):
        logger.warning("WebSocket auth: malformed agent id in token")
        return None

    # Load the agent. A TRANSIENT DB failure here must NOT masquerade as an auth
    # failure (that would spuriously log the agent out). Signal the caller to close
    # 1013 (Try Again Later) so the client reconnects instead of logging out.
    try:
        agent = await db.get(Agent, agent_uuid)
    except (SQLAlchemyError, OSError, asyncio.TimeoutError) as e:
        logger.error("WebSocket auth: transient DB error loading agent", error=str(e))
        raise WebSocketAuthTransient() from e

    # Genuine auth failures (invalid/inactive/missing agent) → caller closes 4001.
    if not agent or not agent.is_active:
        return None

    return agent


async def check_subscribe_permission(
    agent_id: UUID,
    agent_role: str,
    conversation_id: UUID,
) -> tuple[bool, str]:
    """Check if agent can subscribe to this conversation."""
    from app.models.agent import AgentRole
    # Admins and viewers can subscribe to anything
    if agent_role in (AgentRole.ADMIN.value, AgentRole.ADMIN, AgentRole.VIEWER.value, AgentRole.VIEWER, "admin", "viewer"):
        return (True, "")

    # Check conversation assignment
    try:
        from app.core.database import async_session_maker
        from app.models.conversation import Conversation
        from sqlalchemy import select

        async with async_session_maker() as db:
            result = await db.execute(
                select(Conversation.assigned_to_id).where(Conversation.id == conversation_id)
            )
            row = result.one_or_none()

        # Row not found — conversation doesn't exist
        if row is None:
            return (False, "Conversation not found")

        assigned_to_id = row[0]

        # Unassigned conversation — anyone can subscribe
        if assigned_to_id is None:
            return (True, "")

        # Assigned to this agent — allowed
        if assigned_to_id == agent_id:
            return (True, "")

        # Assigned to another agent — denied for regular agents
        return (False, "Conversation assigned to another agent")
    except Exception as e:
        # Fail closed: if the permission check errors, DENY the subscription.
        # Allowing on error could leak another agent's conversation; a denied
        # subscribe is recoverable (client retries), a data leak is not.
        logger.error(f"Permission check DB error, denying subscription: {e}")
        return (False, "Permission check failed, please retry")


@router.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    token: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    """
    Main WebSocket endpoint for real-time updates.

    Authentication (in priority order):
        1. HTTP-only cookie (carboncraft_token) - RECOMMENDED, most secure
           Browser automatically includes cookies on WebSocket upgrade
        2. Query parameter: /ws?token=xxx (backwards compatibility)
        3. Sec-WebSocket-Protocol header: bearer.xxx (fallback)

    Client Messages:
        {
            "type": "subscribe",
            "conversation_id": "uuid"
        }
        {
            "type": "unsubscribe",
            "conversation_id": "uuid"
        }
        {
            "type": "heartbeat"
        }
        {
            "type": "typing",
            "conversation_id": "uuid",
            "is_typing": true/false
        }

    Server Events:
        See app.websocket.events for all event types.
    """
    # Authenticate. Genuine auth failure → 4001 (client clears session); a transient
    # infra failure → 1013 (client reconnects, stays logged in).
    try:
        agent = await authenticate_websocket(websocket, token, db)
    except WebSocketAuthTransient:
        await websocket.close(code=1013, reason="Service temporarily unavailable")
        return
    if not agent:
        await websocket.close(code=4001, reason="Unauthorized")
        return

    # Connect
    connection = await connection_manager.connect(
        websocket=websocket,
        agent_id=agent.id,
        agent_name=agent.name,
    )

    try:
        while True:
            # Wait for messages from client
            data = await websocket.receive_text()

            try:
                message = json.loads(data)
                message_type = message.get("type")

                if message_type == "heartbeat":
                    await connection_manager.handle_heartbeat(connection.connection_id)

                elif message_type == "subscribe":
                    conversation_id = message.get("conversation_id")
                    if conversation_id:
                        try:
                            conv_uuid = UUID(conversation_id)
                            allowed, deny_reason = await check_subscribe_permission(
                                agent_id=agent.id,
                                agent_role=agent.role,
                                conversation_id=conv_uuid,
                            )
                            if not allowed:
                                logger.warning(
                                    "Subscribe denied",
                                    agent_id=str(agent.id),
                                    conversation_id=conversation_id,
                                    reason=deny_reason,
                                )
                                await websocket.send_json({
                                    "type": "subscribe_denied",
                                    "conversation_id": conversation_id,
                                    "reason": deny_reason,
                                })
                            else:
                                await connection_manager.subscribe_to_conversation(
                                    connection.connection_id, conv_uuid
                                )
                                await websocket.send_json({
                                    "type": "subscribed",
                                    "conversation_id": conversation_id,
                                })
                        except ValueError:
                            await websocket.send_json({
                                "type": "error",
                                "message": "Invalid conversation_id",
                            })

                elif message_type == "unsubscribe":
                    conversation_id = message.get("conversation_id")
                    if conversation_id:
                        try:
                            conv_uuid = UUID(conversation_id)
                            await connection_manager.unsubscribe_from_conversation(
                                connection.connection_id, conv_uuid
                            )
                            await websocket.send_json({
                                "type": "unsubscribed",
                                "conversation_id": conversation_id,
                            })
                        except ValueError:
                            pass

                elif message_type == "typing":
                    conversation_id = message.get("conversation_id")
                    is_typing = message.get("is_typing", False)
                    if conversation_id:
                        try:
                            conv_uuid = UUID(conversation_id)
                            # Broadcast typing indicator to other subscribers
                            from app.websocket.events import TypingIndicatorEvent
                            event = TypingIndicatorEvent.create(
                                conversation_id=conversation_id,
                                agent_id=str(agent.id),
                                agent_name=agent.name,
                                is_typing=is_typing,
                            )
                            await connection_manager.send_to_conversation_subscribers(
                                conv_uuid, event, exclude_agent_id=agent.id
                            )
                        except ValueError:
                            pass

                elif message_type == "ping":
                    await websocket.send_json({
                        "type": "pong",
                        "timestamp": datetime.now(timezone.utc).isoformat(),
                    })

                else:
                    logger.debug(
                        "Unknown WebSocket message type",
                        message_type=message_type,
                        agent_id=str(agent.id),
                    )

            except json.JSONDecodeError:
                await websocket.send_json({
                    "type": "error",
                    "message": "Invalid JSON",
                })

    except WebSocketDisconnect:
        await connection_manager.disconnect(connection.connection_id)
        # Release all conversation locks held by disconnected agent
        try:
            from app.core.database import async_session_maker
            from app.services.conversation_lock_service import conversation_lock_service
            async with async_session_maker() as lock_db:
                released = await conversation_lock_service.release_all_agent_locks(lock_db, agent.id)
                if released:
                    logger.info(f"Released {released} locks for disconnected agent {agent.id}")
        except Exception as e:
            logger.warning(f"Failed to release locks on disconnect: {e}")
    except Exception as e:
        logger.error(
            "WebSocket error",
            error=str(e),
            agent_id=str(agent.id),
            connection_id=connection.connection_id,
        )
        await connection_manager.disconnect(connection.connection_id)


@router.get("/ws/status")
async def websocket_status():
    """Get WebSocket connection status (for debugging/monitoring)."""
    return {
        "total_connections": connection_manager.get_connection_count(),
        "online_agents": connection_manager.get_online_agents(),
    }
