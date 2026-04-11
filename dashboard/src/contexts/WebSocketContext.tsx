/**
 * WebSocket Context Provider
 *
 * Provides real-time WebSocket connectivity to the entire application.
 * Handles automatic connection after authentication and graceful reconnection.
 */

import { createContext, useContext, useEffect, useRef, useState, useCallback, useMemo, type ReactNode } from 'react';
import { useQueryClient } from '@tanstack/react-query';
import { useAuth } from './AuthContext';
import { config } from '../config';

// Event types (matching backend)
export const EventType = {
  NEW_MESSAGE: 'new_message',
  MESSAGE_STATUS_UPDATE: 'message_status_update',
  MESSAGE_REACTION: 'message_reaction',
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
  CONVERSATION_LIST_UPDATE: 'conversation_list_update',
  SYSTEM_NOTIFICATION: 'system_notification',
  ERROR: 'error',
  HEARTBEAT: 'heartbeat',
  CONNECTION_ESTABLISHED: 'connection_established',
} as const;

export type EventTypeValue = typeof EventType[keyof typeof EventType];

// Connection states
export const ConnectionState = {
  CONNECTING: 'connecting',
  CONNECTED: 'connected',
  DISCONNECTED: 'disconnected',
  RECONNECTING: 'reconnecting',
  ERROR: 'error',
} as const;

export type ConnectionStateValue = typeof ConnectionState[keyof typeof ConnectionState];

// WebSocket event interface
export interface WebSocketEvent {
  type: string;
  timestamp: string;
  data: Record<string, any>;
}

// Context interface
interface WebSocketContextType {
  connectionState: ConnectionStateValue;
  isConnected: boolean;
  subscribe: (conversationId: string) => void;
  unsubscribe: (conversationId: string) => void;
  sendTypingIndicator: (conversationId: string, isTyping: boolean) => void;
  subscribedConversations: string[];
}

// ---------------------------------------------------------------------------
// Notification helpers (module-level, outside the component)
// ---------------------------------------------------------------------------

/** Lazily-created AudioContext — browsers require a user gesture first. */
let audioContext: AudioContext | null = null;

const getAudioContext = (): AudioContext | null => {
  try {
    if (!audioContext) {
      audioContext = new (window.AudioContext || (window as any).webkitAudioContext)();
    }
    return audioContext;
  } catch {
    return null;
  }
};

/**
 * Play a short notification beep for incoming messages.
 * Uses the Web Audio API so no external sound file is needed.
 */
const playNotificationSound = () => {
  try {
    const ctx = getAudioContext();
    if (!ctx) return;

    // AudioContext may be suspended until a user gesture — resume it.
    if (ctx.state === 'suspended') {
      ctx.resume();
    }

    const oscillator = ctx.createOscillator();
    const gainNode = ctx.createGain();

    oscillator.connect(gainNode);
    gainNode.connect(ctx.destination);

    oscillator.frequency.value = 800; // Hz
    oscillator.type = 'sine';
    gainNode.gain.value = 0.3;

    oscillator.start();
    oscillator.stop(ctx.currentTime + 0.15); // 150 ms beep
  } catch {
    // Audio not supported or blocked by browser policy — ignore.
  }
};

/** Timestamp of the last browser notification, used for throttling. */
let lastNotificationTime = 0;
const NOTIFICATION_THROTTLE_MS = 5000; // max 1 notification per 5 seconds

/**
 * Show a browser Notification when the tab is not focused.
 * Throttled to avoid spamming the user with popups.
 */
const showBrowserNotification = (title: string, body: string) => {
  // Only show when the tab is NOT focused.
  if (document.hasFocus()) return;

  // Respect the throttle window.
  const now = Date.now();
  if (now - lastNotificationTime < NOTIFICATION_THROTTLE_MS) return;

  if (!('Notification' in window) || Notification.permission !== 'granted') return;

  try {
    lastNotificationTime = now;
    new Notification(title, {
      body: body.substring(0, 100),
      icon: '/favicon.ico',
      tag: 'carboncraft-message', // collapses duplicates
    });
  } catch {
    // Notification API unavailable — ignore.
  }
};

/**
 * Request notification permission (safe to call repeatedly —
 * browsers only show the prompt when permission is 'default').
 */
const requestNotificationPermission = () => {
  if ('Notification' in window && Notification.permission === 'default') {
    Notification.requestPermission();
  }
};

// ---------------------------------------------------------------------------

const WebSocketContext = createContext<WebSocketContextType | undefined>(undefined);

interface WebSocketProviderProps {
  children: ReactNode;
}

export function WebSocketProvider({ children }: WebSocketProviderProps) {
  const { isAuthenticated, agent } = useAuth();
  const queryClient = useQueryClient();

  const wsRef = useRef<WebSocket | null>(null);
  const heartbeatRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const reconnectTimeoutRef = useRef<ReturnType<typeof setTimeout> | null>(null);
  const reconnectAttempts = useRef(0);

  const [connectionState, setConnectionState] = useState<ConnectionStateValue>(ConnectionState.DISCONNECTED);
  const [subscribedConversations, setSubscribedConversations] = useState<Set<string>>(new Set());
  // Use a ref to track subscriptions for the connect function to avoid
  // recreating the WebSocket connection every time subscriptions change
  const subscribedConversationsRef = useRef<Set<string>>(new Set());

  const maxReconnectAttempts = 10;
  const reconnectInterval = 3000;
  const heartbeatInterval = 25000;

  // Get WebSocket URL - using cookie auth, no token in URL
  const getWebSocketUrl = useCallback(() => {
    // config.apiUrl is like https://api-test.carboncraft.in/admin
    // WebSocket endpoint is at /ws (root level, not under /admin)
    // We need to construct wss://api-test.carboncraft.in/ws
    let baseUrl = config.apiUrl.replace(/^http/, 'ws');
    // Remove /admin path to get base domain, then add /ws
    baseUrl = baseUrl.replace(/\/admin$/, '');
    // Use cookie-based auth (more secure) - cookie is sent automatically
    return `${baseUrl}/ws`;
  }, []);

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
  }, []);

  // Stop heartbeat
  const stopHeartbeat = useCallback(() => {
    if (heartbeatRef.current) {
      clearInterval(heartbeatRef.current);
      heartbeatRef.current = null;
    }
  }, []);

  // Handle incoming WebSocket message
  const handleMessage = useCallback((event: MessageEvent) => {
    try {
      const data: WebSocketEvent = JSON.parse(event.data);

      switch (data.type) {
        case EventType.NEW_MESSAGE:
          console.log('[WebSocket] New message received:', data.data.conversation_id);

          // --- Notifications for inbound customer messages ---
          if (data.data.direction === 'inbound') {
            playNotificationSound();
            showBrowserNotification(
              data.data.sender_name || 'New message',
              data.data.content || 'Sent a media message',
            );
          }

          if (data.data.conversation_id && data.data.message_id) {
            const newMessage = {
              id: data.data.message_id,
              conversation_id: data.data.conversation_id,
              content: data.data.content,
              direction: data.data.direction,
              message_type: data.data.message_type,
              media_url: data.data.media_url || null,
              is_ai_generated: data.data.is_ai_generated || false,
              created_at: data.data.created_at || new Date().toISOString(),
            };

            // 1. Add message to the conversation's message cache (instant update)
            queryClient.setQueriesData(
              { queryKey: ['conversation', data.data.conversation_id, 'messages'] },
              (oldData: any) => {
                if (!oldData?.pages?.length) return oldData;
                const firstPage = oldData.pages[0];
                const exists = firstPage.items?.some((m: any) => m.id === newMessage.id);
                if (exists) return oldData;
                return {
                  ...oldData,
                  pages: [
                    {
                      ...firstPage,
                      items: [newMessage, ...firstPage.items],
                      total: (firstPage.total || 0) + 1,
                    },
                    ...oldData.pages.slice(1),
                  ],
                };
              }
            );

            // 2. Update conversation list cache with new last_message preview
            queryClient.setQueriesData(
              { queryKey: ['infinite-conversations'] },
              (oldData: any) => {
                if (!oldData?.pages) return oldData;
                return {
                  ...oldData,
                  pages: oldData.pages.map((page: any) => ({
                    ...page,
                    items: (page.items || []).map((conv: any) =>
                      conv.id === data.data.conversation_id
                        ? {
                            ...conv,
                            last_message: newMessage.content,
                            last_message_at: newMessage.created_at,
                            needs_attention: newMessage.direction === 'inbound',
                          }
                        : conv
                    ),
                  })),
                };
              }
            );

            // 3. Also invalidate list queries to ensure full refresh from server
            queryClient.invalidateQueries({ queryKey: ['infinite-conversations'] });
            queryClient.invalidateQueries({ queryKey: ['conversation-counts'] });
          }
          break;

        case EventType.CONVERSATION_LIST_UPDATE:
          // Lightweight list update — refresh sidebar without full message data
          queryClient.invalidateQueries({ queryKey: ['conversations'] });
          queryClient.invalidateQueries({ queryKey: ['infinite-conversations'] });
          queryClient.invalidateQueries({ queryKey: ['my-conversations'] });
          queryClient.invalidateQueries({ queryKey: ['unassigned-conversations'] });
          queryClient.invalidateQueries({ queryKey: ['conversation-counts'] });
          break;

        case EventType.MESSAGE_REACTION:
          // Customer reacted to a message - update the message in cache
          console.log('[WebSocket] Message reaction:', data.data.message_id, data.data.emoji);
          if (data.data.conversation_id && data.data.message_id) {
            // Update the specific message in the cache (iterates through infinite query pages)
            queryClient.setQueriesData(
              { queryKey: ['conversation', data.data.conversation_id, 'messages'] },
              (oldData: any) => {
                if (!oldData?.pages) return oldData;
                return {
                  ...oldData,
                  pages: oldData.pages.map((page: any) => ({
                    ...page,
                    items: page.items.map((msg: any) =>
                      msg.id === data.data.message_id
                        ? {
                            ...msg,
                            customer_reaction_emoji: data.data.removed ? null : data.data.emoji,
                            customer_reaction_at: data.data.removed ? null : new Date().toISOString(),
                          }
                        : msg
                    ),
                  })),
                };
              }
            );
          }
          break;

        case EventType.CONVERSATION_UPDATE:
        case EventType.CONVERSATION_ASSIGNED:
        case EventType.CONVERSATION_UNASSIGNED:
        case EventType.CONVERSATION_CLOSED:
          console.log('[WebSocket] Conversation update:', data.type, data.data.conversation_id);
          queryClient.invalidateQueries({ queryKey: ['conversations'] });
          queryClient.invalidateQueries({ queryKey: ['infinite-conversations'] });
          queryClient.invalidateQueries({ queryKey: ['my-conversations'] });
          queryClient.invalidateQueries({ queryKey: ['unassigned-conversations'] });
          queryClient.invalidateQueries({ queryKey: ['conversation-counts'] });
          if (data.data.conversation_id) {
            queryClient.invalidateQueries({
              queryKey: ['conversation', data.data.conversation_id],
            });
          }
          break;

        case EventType.TYPING_INDICATOR:
          // Could add typing indicator state if needed
          break;

        case EventType.LOCK_STATUS:
        case EventType.LOCK_ACQUIRED:
        case EventType.LOCK_RELEASED:
          if (data.data.conversation_id) {
            queryClient.invalidateQueries({
              queryKey: ['conversation-lock', data.data.conversation_id],
            });
          }
          break;

        case EventType.AGENT_PRESENCE:
        case EventType.AGENT_ONLINE:
        case EventType.AGENT_OFFLINE:
          // Could update online agents list if needed
          break;

        case EventType.CONNECTION_ESTABLISHED:
          console.log('[WebSocket] Connection established:', data.data);
          break;

        case EventType.HEARTBEAT:
          // Heartbeat response - connection is alive
          break;

        case EventType.ERROR:
          console.error('[WebSocket] Error event:', data.data);
          break;

        default:
          console.log('[WebSocket] Unknown event:', data.type);
      }
    } catch (e) {
      console.error('[WebSocket] Failed to parse message:', e);
    }
  }, [queryClient]);

  // Connect to WebSocket
  const connect = useCallback(() => {
    if (!isAuthenticated) {
      console.log('[WebSocket] Not authenticated, skipping connection');
      return;
    }

    if (wsRef.current?.readyState === WebSocket.OPEN) {
      console.log('[WebSocket] Already connected');
      return;
    }

    setConnectionState(ConnectionState.CONNECTING);

    try {
      const ws = new WebSocket(getWebSocketUrl());

      ws.onopen = () => {
        console.log('[WebSocket] Connected');
        reconnectAttempts.current = 0;
        setConnectionState(ConnectionState.CONNECTED);
        startHeartbeat();

        // Ask for browser notification permission (prompt only appears once).
        requestNotificationPermission();

        // Re-subscribe to previously subscribed conversations (use ref to avoid stale closure)
        subscribedConversationsRef.current.forEach(convId => {
          ws.send(JSON.stringify({ type: 'subscribe', conversation_id: convId }));
          // Force-refetch messages to catch any missed during reconnection gap
          queryClient.invalidateQueries({
            queryKey: ['conversation', convId, 'messages'],
          });
        });
      };

      ws.onmessage = handleMessage;

      ws.onclose = (event) => {
        console.log('[WebSocket] Closed:', event.code, event.reason);
        stopHeartbeat();
        setConnectionState(ConnectionState.DISCONNECTED);

        // Code 4001 = auth expired on the server side
        // Don't retry — trigger logout so the agent sees the login screen
        if (event.code === 4001) {
          console.warn('[WebSocket] Auth expired (4001), stopping reconnection');
          localStorage.removeItem('carboncraft_agent');
          window.dispatchEvent(new Event('auth:expired'));
          return;
        }

        // Attempt to reconnect if enabled and within limits
        if (isAuthenticated && reconnectAttempts.current < maxReconnectAttempts) {
          setConnectionState(ConnectionState.RECONNECTING);
          reconnectTimeoutRef.current = setTimeout(() => {
            reconnectAttempts.current++;
            console.log(`[WebSocket] Reconnecting... attempt ${reconnectAttempts.current}`);
            connect();
          }, reconnectInterval);
        }
      };

      ws.onerror = (error) => {
        console.error('[WebSocket] Error:', error);
        setConnectionState(ConnectionState.ERROR);
      };

      wsRef.current = ws;
    } catch (e) {
      console.error('[WebSocket] Failed to create connection:', e);
      setConnectionState(ConnectionState.ERROR);
    }
  }, [isAuthenticated, getWebSocketUrl, handleMessage, startHeartbeat, stopHeartbeat]);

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
    setConnectionState(ConnectionState.DISCONNECTED);
  }, [stopHeartbeat]);

  // Subscribe to a conversation
  const subscribe = useCallback((conversationId: string) => {
    subscribedConversationsRef.current.add(conversationId);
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
    subscribedConversationsRef.current.delete(conversationId);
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

  // Connect when authenticated, disconnect when not
  useEffect(() => {
    if (isAuthenticated) {
      connect();
    } else {
      disconnect();
    }

    return () => {
      disconnect();
    };
  }, [isAuthenticated]); // Only depend on isAuthenticated to avoid infinite loops

  const value: WebSocketContextType = {
    connectionState,
    isConnected: connectionState === ConnectionState.CONNECTED,
    subscribe,
    unsubscribe,
    sendTypingIndicator,
    subscribedConversations: Array.from(subscribedConversations),
  };

  return (
    <WebSocketContext.Provider value={value}>
      {children}
    </WebSocketContext.Provider>
  );
}

export function useWebSocketContext() {
  const context = useContext(WebSocketContext);
  if (context === undefined) {
    throw new Error('useWebSocketContext must be used within a WebSocketProvider');
  }
  return context;
}
