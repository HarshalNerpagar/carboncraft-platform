/**
 * CarbonCraft WebSocket Hook
 *
 * Provides real-time communication for:
 * - New message notifications
 * - Conversation updates
 * - Typing indicators
 * - Lock status changes
 * - Agent presence
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { config } from '../config';

// Event types (matching backend)
export const EventType = {
  NEW_MESSAGE: 'new_message',
  MESSAGE_STATUS_UPDATE: 'message_status_update',
  CONVERSATION_UPDATE: 'conversation_update',
  CONVERSATION_ASSIGNED: 'conversation_assigned',
  CONVERSATION_UNASSIGNED: 'conversation_unassigned',
  CONVERSATION_CLOSED: 'conversation_closed',
  TYPING_INDICATOR: 'typing_indicator',
  LOCK_STATUS: 'lock_status',
  LOCK_ACQUIRED: 'lock_acquired',
  LOCK_RELEASED: 'lock_released',
  AGENT_PRESENCE: 'agent_presence',
  AGENT_ONLINE: 'agent_online',
  AGENT_OFFLINE: 'agent_offline',
  SYSTEM_NOTIFICATION: 'system_notification',
  ERROR: 'error',
  HEARTBEAT: 'heartbeat',
  CONNECTION_ESTABLISHED: 'connection_established',
} as const;

export type EventType = typeof EventType[keyof typeof EventType];

// WebSocket event interface
export interface WebSocketEvent {
  type: EventType | string;
  timestamp: string;
  data: Record<string, any>;
}

// Connection state
export const ConnectionState = {
  CONNECTING: 'connecting',
  CONNECTED: 'connected',
  DISCONNECTED: 'disconnected',
  RECONNECTING: 'reconnecting',
  ERROR: 'error',
} as const;

export type ConnectionState = typeof ConnectionState[keyof typeof ConnectionState];

// Hook options
interface UseWebSocketOptions {
  /** Auth token for connection */
  token: string | null;
  /** Auto-reconnect on disconnect */
  autoReconnect?: boolean;
  /** Reconnect interval in ms */
  reconnectInterval?: number;
  /** Maximum reconnect attempts */
  maxReconnectAttempts?: number;
  /** Heartbeat interval in ms */
  heartbeatInterval?: number;
  /** Called when a new message event is received */
  onNewMessage?: (event: WebSocketEvent) => void;
  /** Called when a conversation update event is received */
  onConversationUpdate?: (event: WebSocketEvent) => void;
  /** Called when typing indicator event is received */
  onTypingIndicator?: (event: WebSocketEvent) => void;
  /** Called when lock status event is received */
  onLockStatus?: (event: WebSocketEvent) => void;
  /** Called when agent presence event is received */
  onAgentPresence?: (event: WebSocketEvent) => void;
  /** Called when connection state changes */
  onConnectionStateChange?: (state: ConnectionState) => void;
  /** Called on any error */
  onError?: (error: Event | Error) => void;
}

export function useWebSocket(options: UseWebSocketOptions) {
  const {
    token,
    autoReconnect = true,
    reconnectInterval = 3000,
    maxReconnectAttempts = 10,
    heartbeatInterval = 25000,
    onNewMessage,
    onConversationUpdate,
    onTypingIndicator,
    onLockStatus,
    onAgentPresence,
    onConnectionStateChange,
    onError,
  } = options;

  const queryClient = useQueryClient();
  const wsRef = useRef<WebSocket | null>(null);
  const heartbeatRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const reconnectAttempts = useRef(0);
  const reconnectTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const [connectionState, setConnectionState] = useState<ConnectionState>(
    ConnectionState.DISCONNECTED
  );
  const [lastEvent, setLastEvent] = useState<WebSocketEvent | null>(null);
  const [subscribedConversations, setSubscribedConversations] = useState<Set<string>>(new Set());

  // Update connection state and notify
  const updateConnectionState = useCallback((state: ConnectionState) => {
    setConnectionState(state);
    onConnectionStateChange?.(state);
  }, [onConnectionStateChange]);

  // Get WebSocket URL
  const getWebSocketUrl = useCallback(() => {
    const baseUrl = config.apiUrl.replace(/^http/, 'ws');
    return `${baseUrl}/ws?token=${token}`;
  }, [token]);

  // Start heartbeat
  const startHeartbeat = useCallback(() => {
    if (heartbeatRef.current) {
      clearInterval(heartbeatRef.current);
    }

    heartbeatRef.current = setInterval(() => {
      if (wsRef.current?.readyState === WebSocket.OPEN) {
        wsRef.current.send(JSON.stringify({ type: 'heartbeat' }));
      }
    }, heartbeatInterval);
  }, [heartbeatInterval]);

  // Stop heartbeat
  const stopHeartbeat = useCallback(() => {
    if (heartbeatRef.current) {
      clearInterval(heartbeatRef.current);
      heartbeatRef.current = null;
    }
  }, []);

  // Handle incoming messages
  const handleMessage = useCallback((event: MessageEvent) => {
    try {
      const data: WebSocketEvent = JSON.parse(event.data);
      setLastEvent(data);

      switch (data.type) {
        case EventType.NEW_MESSAGE:
          onNewMessage?.(data);
          // Invalidate conversation queries to refresh data
          queryClient.invalidateQueries({ queryKey: ['conversations'] });
          if (data.data.conversation_id) {
            queryClient.invalidateQueries({
              queryKey: ['conversation', data.data.conversation_id, 'messages'],
            });
          }
          break;

        case EventType.CONVERSATION_UPDATE:
        case EventType.CONVERSATION_ASSIGNED:
        case EventType.CONVERSATION_UNASSIGNED:
        case EventType.CONVERSATION_CLOSED:
          onConversationUpdate?.(data);
          queryClient.invalidateQueries({ queryKey: ['conversations'] });
          if (data.data.conversation_id) {
            queryClient.invalidateQueries({
              queryKey: ['conversation', data.data.conversation_id],
            });
          }
          break;

        case EventType.TYPING_INDICATOR:
          onTypingIndicator?.(data);
          break;

        case EventType.LOCK_STATUS:
        case EventType.LOCK_ACQUIRED:
        case EventType.LOCK_RELEASED:
          onLockStatus?.(data);
          if (data.data.conversation_id) {
            queryClient.invalidateQueries({
              queryKey: ['conversation-lock', data.data.conversation_id],
            });
          }
          break;

        case EventType.AGENT_PRESENCE:
        case EventType.AGENT_ONLINE:
        case EventType.AGENT_OFFLINE:
          onAgentPresence?.(data);
          break;

        case EventType.CONNECTION_ESTABLISHED:
          console.log('WebSocket connection established:', data.data);
          break;

        case EventType.HEARTBEAT:
          // Heartbeat response - connection is alive
          break;

        case EventType.ERROR:
          console.error('WebSocket error event:', data.data);
          onError?.(new Error(data.data.message || 'Unknown error'));
          break;

        default:
          console.log('Unknown WebSocket event:', data.type, data);
      }
    } catch (e) {
      console.error('Failed to parse WebSocket message:', e);
    }
  }, [
    queryClient,
    onNewMessage,
    onConversationUpdate,
    onTypingIndicator,
    onLockStatus,
    onAgentPresence,
    onError,
  ]);

  // Connect to WebSocket
  const connect = useCallback(() => {
    if (!token) {
      console.log('No token available, skipping WebSocket connection');
      return;
    }

    if (wsRef.current?.readyState === WebSocket.OPEN) {
      console.log('WebSocket already connected');
      return;
    }

    updateConnectionState(ConnectionState.CONNECTING);

    try {
      const ws = new WebSocket(getWebSocketUrl());

      ws.onopen = () => {
        console.log('WebSocket connected');
        reconnectAttempts.current = 0;
        updateConnectionState(ConnectionState.CONNECTED);
        startHeartbeat();

        // Re-subscribe to any previously subscribed conversations
        subscribedConversations.forEach(convId => {
          ws.send(JSON.stringify({ type: 'subscribe', conversation_id: convId }));
        });
      };

      ws.onmessage = handleMessage;

      ws.onclose = (event) => {
        console.log('WebSocket closed:', event.code, event.reason);
        stopHeartbeat();
        updateConnectionState(ConnectionState.DISCONNECTED);

        // Attempt to reconnect if enabled
        if (autoReconnect && reconnectAttempts.current < maxReconnectAttempts) {
          updateConnectionState(ConnectionState.RECONNECTING);
          reconnectTimeoutRef.current = setTimeout(() => {
            reconnectAttempts.current++;
            console.log(`Reconnecting... attempt ${reconnectAttempts.current}`);
            connect();
          }, reconnectInterval);
        }
      };

      ws.onerror = (event) => {
        console.error('WebSocket error:', event);
        updateConnectionState(ConnectionState.ERROR);
        onError?.(event);
      };

      wsRef.current = ws;
    } catch (e) {
      console.error('Failed to create WebSocket:', e);
      updateConnectionState(ConnectionState.ERROR);
      onError?.(e as Error);
    }
  }, [
    token,
    getWebSocketUrl,
    handleMessage,
    autoReconnect,
    reconnectInterval,
    maxReconnectAttempts,
    startHeartbeat,
    stopHeartbeat,
    updateConnectionState,
    subscribedConversations,
    onError,
  ]);

  // Disconnect from WebSocket
  const disconnect = useCallback(() => {
    if (reconnectTimeoutRef.current) {
      clearTimeout(reconnectTimeoutRef.current);
      reconnectTimeoutRef.current = null;
    }
    stopHeartbeat();
    reconnectAttempts.current = maxReconnectAttempts; // Prevent reconnect

    if (wsRef.current) {
      wsRef.current.close();
      wsRef.current = null;
    }
    updateConnectionState(ConnectionState.DISCONNECTED);
  }, [stopHeartbeat, maxReconnectAttempts, updateConnectionState]);

  // Subscribe to a conversation
  const subscribe = useCallback((conversationId: string) => {
    setSubscribedConversations(prev => new Set(prev).add(conversationId));

    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({
        type: 'subscribe',
        conversation_id: conversationId,
      }));
    }
  }, []);

  // Unsubscribe from a conversation
  const unsubscribe = useCallback((conversationId: string) => {
    setSubscribedConversations(prev => {
      const next = new Set(prev);
      next.delete(conversationId);
      return next;
    });

    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({
        type: 'unsubscribe',
        conversation_id: conversationId,
      }));
    }
  }, []);

  // Send typing indicator
  const sendTypingIndicator = useCallback((conversationId: string, isTyping: boolean) => {
    if (wsRef.current?.readyState === WebSocket.OPEN) {
      wsRef.current.send(JSON.stringify({
        type: 'typing',
        conversation_id: conversationId,
        is_typing: isTyping,
      }));
    }
  }, []);

  // Connect on mount, disconnect on unmount
  useEffect(() => {
    if (token) {
      connect();
    }

    return () => {
      disconnect();
    };
  }, [token]); // Only reconnect when token changes

  // Reconnect when token changes
  useEffect(() => {
    if (token && connectionState === ConnectionState.DISCONNECTED) {
      reconnectAttempts.current = 0;
      connect();
    }
  }, [token, connectionState, connect]);

  return {
    // Connection state
    connectionState,
    isConnected: connectionState === ConnectionState.CONNECTED,
    isConnecting: connectionState === ConnectionState.CONNECTING,
    isReconnecting: connectionState === ConnectionState.RECONNECTING,

    // Last received event
    lastEvent,

    // Subscription state
    subscribedConversations: Array.from(subscribedConversations),

    // Actions
    connect,
    disconnect,
    subscribe,
    unsubscribe,
    sendTypingIndicator,
  };
}

export default useWebSocket;
