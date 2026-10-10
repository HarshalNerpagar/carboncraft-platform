"""
CarbonCraft WebSocket Events

Defines structured event types for WebSocket communication.
"""

from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, Field


class EventType(str, Enum):
    """Types of WebSocket events."""
    # Message events
    NEW_MESSAGE = "new_message"
    MESSAGE_STATUS = "message_status"
    MESSAGE_STATUS_UPDATE = "message_status_update"
    MESSAGE_LINK_CLICK = "message_link_click"
    MESSAGE_REACTION = "message_reaction"

    # Conversation events
    CONVERSATION_UPDATE = "conversation_update"
    CONVERSATION_ASSIGNED = "conversation_assigned"
    CONVERSATION_UNASSIGNED = "conversation_unassigned"
    CONVERSATION_CLOSED = "conversation_closed"
    ORDER_UPDATED = "order_updated"

    # Real-time interaction events
    TYPING_INDICATOR = "typing_indicator"
    LOCK_STATUS = "lock_status"
    LOCK_ACQUIRED = "lock_acquired"
    LOCK_RELEASED = "lock_released"

    # Agent events
    AGENT_PRESENCE = "agent_presence"
    AGENT_ONLINE = "agent_online"
    AGENT_OFFLINE = "agent_offline"

    # List events
    CONVERSATION_LIST_UPDATE = "conversation_list_update"

    # System events
    SYSTEM_NOTIFICATION = "system_notification"
    ERROR = "error"
    HEARTBEAT = "heartbeat"
    CONNECTION_ESTABLISHED = "connection_established"


class WebSocketEvent(BaseModel):
    """Base WebSocket event structure."""
    type: EventType
    timestamp: datetime = Field(default_factory=datetime.utcnow)
    data: Dict[str, Any] = Field(default_factory=dict)

    def to_json(self) -> dict:
        """Convert to JSON-serializable dict."""
        return {
            "type": self.type.value,
            "timestamp": self.timestamp.isoformat(),
            "data": self.data,
        }


class NewMessageEvent(WebSocketEvent):
    """Event for new incoming messages."""
    type: EventType = EventType.NEW_MESSAGE

    @classmethod
    def create(
        cls,
        message_id: str,
        conversation_id: str,
        customer_id: str,
        content: str,
        message_type: str,
        direction: str,
        sender_name: Optional[str] = None,
        media_url: Optional[str] = None,
        created_at: Optional[str] = None,
        is_ai_generated: bool = False,
        delivery_status: Optional[str] = None,
        reply_to_message_id: Optional[str] = None,
        reply_to_message: Optional[dict] = None,
    ) -> "NewMessageEvent":
        return cls(
            data={
                "message_id": message_id,
                "conversation_id": conversation_id,
                "customer_id": customer_id,
                "content": content,
                "message_type": message_type,
                "direction": direction,
                "sender_name": sender_name,
                "media_url": media_url,
                "created_at": created_at or datetime.utcnow().isoformat(),
                "is_ai_generated": is_ai_generated,
                # WhatsApp tick for outbound messages ("sent" right after send);
                # None for customer messages and Instagram conversations.
                "delivery_status": delivery_status,
                "reply_to_message_id": reply_to_message_id,
                "reply_to_message": reply_to_message,
            }
        )


class ConversationUpdateEvent(WebSocketEvent):
    """Event for conversation state changes."""
    type: EventType = EventType.CONVERSATION_UPDATE

    @classmethod
    def create(
        cls,
        conversation_id: str,
        status: Optional[str] = None,
        assigned_to_id: Optional[str] = None,
        assigned_to_name: Optional[str] = None,
        ai_enabled: Optional[bool] = None,
        needs_attention: Optional[bool] = None,
        tags: Optional[List[str]] = None,
        update_type: str = "update",
    ) -> "ConversationUpdateEvent":
        data = {
            "conversation_id": conversation_id,
            "update_type": update_type,
        }
        if status is not None:
            data["status"] = status
        if assigned_to_id is not None:
            data["assigned_to_id"] = assigned_to_id
        if assigned_to_name is not None:
            data["assigned_to_name"] = assigned_to_name
        if ai_enabled is not None:
            data["ai_enabled"] = ai_enabled
        if needs_attention is not None:
            data["needs_attention"] = needs_attention
        if tags is not None:
            data["tags"] = tags

        return cls(data=data)


class TypingIndicatorEvent(WebSocketEvent):
    """Event for typing indicators."""
    type: EventType = EventType.TYPING_INDICATOR

    @classmethod
    def create(
        cls,
        conversation_id: str,
        agent_id: str,
        agent_name: str,
        is_typing: bool,
    ) -> "TypingIndicatorEvent":
        return cls(
            data={
                "conversation_id": conversation_id,
                "agent_id": agent_id,
                "agent_name": agent_name,
                "is_typing": is_typing,
            }
        )


class LockStatusEvent(WebSocketEvent):
    """Event for conversation lock status changes."""
    type: EventType = EventType.LOCK_STATUS

    @classmethod
    def create(
        cls,
        conversation_id: str,
        is_locked: bool,
        locked_by_id: Optional[str] = None,
        locked_by_name: Optional[str] = None,
        lock_type: Optional[str] = None,
        expires_at: Optional[str] = None,
    ) -> "LockStatusEvent":
        return cls(
            data={
                "conversation_id": conversation_id,
                "is_locked": is_locked,
                "locked_by_id": locked_by_id,
                "locked_by_name": locked_by_name,
                "lock_type": lock_type,
                "expires_at": expires_at,
            }
        )


class AgentPresenceEvent(WebSocketEvent):
    """Event for agent online/offline status."""
    type: EventType = EventType.AGENT_PRESENCE

    @classmethod
    def create(
        cls,
        agent_id: str,
        agent_name: str,
        is_online: bool,
        last_seen: Optional[str] = None,
        active_conversations: int = 0,
    ) -> "AgentPresenceEvent":
        return cls(
            data={
                "agent_id": agent_id,
                "agent_name": agent_name,
                "is_online": is_online,
                "last_seen": last_seen,
                "active_conversations": active_conversations,
            }
        )


class SystemNotificationEvent(WebSocketEvent):
    """Event for system notifications."""
    type: EventType = EventType.SYSTEM_NOTIFICATION

    @classmethod
    def create(
        cls,
        title: str,
        message: str,
        severity: str = "info",  # info, warning, error
        action_url: Optional[str] = None,
    ) -> "SystemNotificationEvent":
        return cls(
            data={
                "title": title,
                "message": message,
                "severity": severity,
                "action_url": action_url,
            }
        )


class HeartbeatEvent(WebSocketEvent):
    """Heartbeat event to keep connection alive."""
    type: EventType = EventType.HEARTBEAT

    @classmethod
    def create(cls) -> "HeartbeatEvent":
        return cls(data={"status": "alive"})


class ConnectionEstablishedEvent(WebSocketEvent):
    """Event sent when WebSocket connection is established."""
    type: EventType = EventType.CONNECTION_ESTABLISHED

    @classmethod
    def create(
        cls,
        agent_id: str,
        agent_name: str,
        connection_id: str,
    ) -> "ConnectionEstablishedEvent":
        return cls(
            data={
                "agent_id": agent_id,
                "agent_name": agent_name,
                "connection_id": connection_id,
                "message": "WebSocket connection established",
            }
        )


class MessageStatusEvent(WebSocketEvent):
    """Event for WhatsApp delivery-receipt updates (ticks) on outbound messages."""
    type: EventType = EventType.MESSAGE_STATUS

    @classmethod
    def create(
        cls,
        conversation_id: str,
        message_id: str,
        whatsapp_message_id: str,
        delivery_status: str,
        failure_reason: Optional[str] = None,
        timestamp: Optional[str] = None,
    ) -> "MessageStatusEvent":
        return cls(
            data={
                "conversation_id": conversation_id,
                "message_id": message_id,
                "whatsapp_message_id": whatsapp_message_id,
                "delivery_status": delivery_status,
                "failure_reason": failure_reason,
                "timestamp": timestamp or datetime.utcnow().isoformat(),
            }
        )


class MessageReactionEvent(WebSocketEvent):
    """Event for customer reactions on messages."""
    type: EventType = EventType.MESSAGE_REACTION

    @classmethod
    def create(
        cls,
        message_id: str,
        conversation_id: str,
        emoji: Optional[str],
        removed: bool = False,
    ) -> "MessageReactionEvent":
        return cls(
            data={
                "message_id": message_id,
                "conversation_id": conversation_id,
                "emoji": emoji,
                "removed": removed,
            }
        )


class ConversationListUpdateEvent(WebSocketEvent):
    """Lightweight event for sidebar/list updates. Sent to ALL agents.
    Contains NO full message content - only metadata for list rendering."""
    type: EventType = EventType.CONVERSATION_LIST_UPDATE

    @classmethod
    def create(
        cls,
        conversation_id: str,
        last_message_preview: str,
        last_message_at: str,
        direction: str,
        sender_name: Optional[str] = None,
        is_ai_generated: bool = False,
    ) -> "ConversationListUpdateEvent":
        return cls(
            data={
                "conversation_id": conversation_id,
                "last_message_preview": last_message_preview[:80] if last_message_preview else "",
                "last_message_at": last_message_at,
                "direction": direction,
                "sender_name": sender_name,
                "is_ai_generated": is_ai_generated,
            }
        )
