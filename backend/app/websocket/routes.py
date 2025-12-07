"""
CarbonCraft WebSocket Routes

WebSocket endpoint for real-time communication.
"""

import json
import structlog
from datetime import datetime, timezone
from typing import Optional
from uuid import UUID

from fastapi import APIRouter, WebSocket, WebSocketDisconnect, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.database import get_db
from app.services.auth_service import auth_service
from app.models.agent import Agent
from app.websocket.manager import connection_manager
from app.websocket.events import EventType, WebSocketEvent


logger = structlog.get_logger(__name__)

router = APIRouter(tags=["WebSocket"])


async def authenticate_websocket(
    websocket: WebSocket,
    token: Optional[str] = Query(default=None),
    db: AsyncSession = None,
) -> Optional[Agent]:
    """
    Authenticate WebSocket connection using JWT token.

    Token can be passed as:
    - Query parameter: ?token=xxx
    - Sec-WebSocket-Protocol header

    Returns Agent if authenticated, None otherwise.
    """
    # Try query parameter first
    auth_token = token

    # Also check Sec-WebSocket-Protocol header
    if not auth_token:
        protocol_header = websocket.headers.get("sec-websocket-protocol", "")
        if protocol_header.startswith("bearer."):
            auth_token = protocol_header[7:]  # Remove "bearer." prefix

    if not auth_token:
        return None

    try:
        # Verify JWT token
        payload = auth_service.verify_token(auth_token)
        if not payload:
            return None

        agent_id = payload.get("sub")
        if not agent_id:
            return None

        # Get agent from database
        agent = await db.get(Agent, UUID(agent_id))
        if not agent or not agent.is_active:
            return None

        return agent

    except Exception as e:
        logger.error("WebSocket authentication failed", error=str(e))
        return None


@router.websocket("/ws")
async def websocket_endpoint(
    websocket: WebSocket,
    token: Optional[str] = Query(default=None),
    db: AsyncSession = Depends(get_db),
):
    """
    Main WebSocket endpoint for real-time updates.

    Authentication:
        Pass JWT token as query parameter: /ws?token=xxx
        Or via Sec-WebSocket-Protocol header: bearer.xxx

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
    # Authenticate
    agent = await authenticate_websocket(websocket, token, db)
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
