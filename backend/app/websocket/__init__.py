"""
CarbonCraft WebSocket Module

Provides real-time communication for:
- New message notifications
- Conversation updates
- Typing indicators
- Lock status changes
- Agent presence
"""

from app.websocket.manager import connection_manager, WebSocketManager
from app.websocket.events import (
    WebSocketEvent,
    NewMessageEvent,
    ConversationUpdateEvent,
    TypingIndicatorEvent,
    LockStatusEvent,
    AgentPresenceEvent,
)

__all__ = [
    "connection_manager",
    "WebSocketManager",
    "WebSocketEvent",
    "NewMessageEvent",
    "ConversationUpdateEvent",
    "TypingIndicatorEvent",
    "LockStatusEvent",
    "AgentPresenceEvent",
]
