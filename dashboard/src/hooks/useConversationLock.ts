/**
 * CarbonCraft Conversation Lock Hook
 *
 * Provides distributed conversation locking to prevent:
 * - Multiple agents responding simultaneously
 * - Race conditions in message sending
 * - Confused customers receiving duplicate responses
 *
 * This is a ROOT-CAUSE fix for concurrency issues, not a workaround.
 */

import { useCallback, useEffect, useRef, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import api from '../services/api';

// Lock types with their timeout durations
export const LockType = {
  TYPING: 'typing',      // 30s - for typing indicator
  RESPONDING: 'responding', // 120s - for composing response
  EDITING: 'editing',    // 60s - for editing customer info
} as const;

export type LockType = typeof LockType[keyof typeof LockType];

// Heartbeat intervals (ms) - should be less than half the lock timeout
const HEARTBEAT_INTERVALS: Record<LockType, number> = {
  [LockType.TYPING]: 10000,      // 10s heartbeat for 30s lock
  [LockType.RESPONDING]: 45000,  // 45s heartbeat for 120s lock
  [LockType.EDITING]: 25000,     // 25s heartbeat for 60s lock
};

export interface LockInfo {
  conversation_id: string;
  locked_by_id: string;
  locked_by_name: string;
  lock_type: string;
  locked_at: string;
  expires_at: string;
  time_remaining_seconds: number;
  is_expired: boolean;
}

export interface LockStatus {
  is_locked: boolean;
  lock: LockInfo | null;
  can_send: boolean;
  reason: string | null;
}

export interface LockError {
  message: string;
  current_holder_id?: string;
  expires_at?: string;
}

interface UseConversationLockOptions {
  /** Automatically acquire lock when conversation is selected */
  autoAcquire?: boolean;
  /** Lock type to use for auto-acquire */
  autoAcquireLockType?: LockType;
  /** Called when lock is acquired */
  onLockAcquired?: (lock: LockInfo) => void;
  /** Called when lock acquisition fails due to another holder */
  onLockConflict?: (error: LockError) => void;
  /** Called when lock is released */
  onLockReleased?: () => void;
  /** Called when lock expires */
  onLockExpired?: () => void;
}

export function useConversationLock(
  conversationId: string | null,
  options: UseConversationLockOptions = {}
) {
  const {
    autoAcquire = false,
    autoAcquireLockType = LockType.TYPING,
    onLockAcquired,
    onLockConflict,
    onLockReleased,
    onLockExpired,
  } = options;

  const queryClient = useQueryClient();
  const heartbeatRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const [currentLockType, setCurrentLockType] = useState<LockType | null>(null);
  const [isHolding, setIsHolding] = useState(false);

  // Query for lock status
  const {
    data: lockStatus,
    isLoading: isLoadingStatus,
    refetch: refetchStatus,
  } = useQuery<LockStatus>({
    queryKey: ['conversation-lock', conversationId],
    queryFn: async () => {
      if (!conversationId) throw new Error('No conversation ID');
      const response = await api.get(`/admin/conversations/locks/${conversationId}/status`);
      return response.data;
    },
    enabled: !!conversationId,
    refetchInterval: 5000, // Poll every 5 seconds
    staleTime: 2000,
  });

  // Mutation to acquire lock
  const acquireMutation = useMutation<LockInfo, LockError, { lockType: LockType; force?: boolean }>({
    mutationFn: async ({ lockType, force = false }) => {
      if (!conversationId) throw new Error('No conversation ID');
      const response = await api.post(`/admin/conversations/locks/${conversationId}/acquire`, {
        lock_type: lockType,
        force,
      });
      return response.data;
    },
    onSuccess: (lock) => {
      setIsHolding(true);
      setCurrentLockType(lock.lock_type as LockType);
      queryClient.setQueryData(['conversation-lock', conversationId], {
        is_locked: true,
        lock,
        can_send: true,
        reason: null,
      });
      onLockAcquired?.(lock);
      startHeartbeat(lock.lock_type as LockType);
    },
    onError: (error: any) => {
      const lockError: LockError = error.response?.data?.detail || { message: 'Failed to acquire lock' };
      onLockConflict?.(lockError);
    },
  });

  // Mutation to release lock
  const releaseMutation = useMutation<void, Error>({
    mutationFn: async () => {
      if (!conversationId) throw new Error('No conversation ID');
      await api.delete(`/admin/conversations/locks/${conversationId}/release`);
    },
    onSuccess: () => {
      setIsHolding(false);
      setCurrentLockType(null);
      stopHeartbeat();
      queryClient.setQueryData(['conversation-lock', conversationId], {
        is_locked: false,
        lock: null,
        can_send: true,
        reason: null,
      });
      onLockReleased?.();
    },
  });

  // Mutation to extend lock (heartbeat)
  const extendMutation = useMutation<LockInfo, Error, number | undefined>({
    mutationFn: async (additionalSeconds) => {
      if (!conversationId) throw new Error('No conversation ID');
      const response = await api.post(`/admin/conversations/locks/${conversationId}/extend`, {
        additional_seconds: additionalSeconds,
      });
      return response.data;
    },
    onSuccess: (lock) => {
      queryClient.setQueryData(['conversation-lock', conversationId], {
        is_locked: true,
        lock,
        can_send: true,
        reason: null,
      });
    },
    onError: () => {
      // Lock lost - stop heartbeat and notify
      setIsHolding(false);
      setCurrentLockType(null);
      stopHeartbeat();
      onLockExpired?.();
    },
  });

  // Start heartbeat to keep lock alive
  const startHeartbeat = useCallback((lockType: LockType) => {
    stopHeartbeat();
    const interval = HEARTBEAT_INTERVALS[lockType];
    heartbeatRef.current = setInterval(() => {
      extendMutation.mutate(undefined);
    }, interval);
  }, [extendMutation]);

  // Stop heartbeat
  const stopHeartbeat = useCallback(() => {
    if (heartbeatRef.current) {
      clearInterval(heartbeatRef.current);
      heartbeatRef.current = null;
    }
  }, []);

  // Acquire lock
  const acquireLock = useCallback((lockType: LockType = LockType.TYPING, force = false) => {
    return acquireMutation.mutateAsync({ lockType, force });
  }, [acquireMutation]);

  // Release lock
  const releaseLock = useCallback(() => {
    return releaseMutation.mutateAsync();
  }, [releaseMutation]);

  // Upgrade lock type (e.g., from typing to responding)
  const upgradeLock = useCallback((newLockType: LockType) => {
    if (!isHolding) {
      return acquireLock(newLockType);
    }
    return acquireMutation.mutateAsync({ lockType: newLockType });
  }, [isHolding, acquireLock, acquireMutation]);

  // Auto-acquire on conversation change
  useEffect(() => {
    if (autoAcquire && conversationId && !isHolding) {
      acquireLock(autoAcquireLockType).catch(() => {
        // Conflict - someone else has the lock
      });
    }
  }, [conversationId, autoAcquire, autoAcquireLockType, acquireLock, isHolding]);

  // Release lock on unmount or conversation change
  useEffect(() => {
    return () => {
      if (isHolding) {
        releaseLock();
      }
    };
  }, [conversationId, isHolding, releaseLock]);

  // Clean up heartbeat on unmount
  useEffect(() => {
    return () => {
      stopHeartbeat();
    };
  }, [stopHeartbeat]);

  return {
    // Lock status
    lockStatus,
    isLoadingStatus,
    isLocked: lockStatus?.is_locked ?? false,
    canSend: lockStatus?.can_send ?? true,
    lockHolder: lockStatus?.lock?.locked_by_name ?? null,
    blockReason: lockStatus?.reason ?? null,

    // Current agent's lock state
    isHolding,
    currentLockType,

    // Lock operations
    acquireLock,
    releaseLock,
    upgradeLock,
    refetchStatus,

    // Mutation states
    isAcquiring: acquireMutation.isPending,
    isReleasing: releaseMutation.isPending,
    acquireError: acquireMutation.error,
  };
}

/**
 * Hook to get lock status for multiple conversations at once.
 * Useful for showing lock indicators in conversation list.
 */
export function useBulkLockStatus(conversationIds: string[]) {
  return useQuery<Record<string, LockInfo | null>>({
    queryKey: ['conversation-locks-bulk', conversationIds.join(',')],
    queryFn: async () => {
      if (conversationIds.length === 0) return {};
      const response = await api.get('/admin/conversations/locks/bulk-status', {
        params: { conversation_ids: conversationIds.join(',') },
      });
      return response.data.locks;
    },
    enabled: conversationIds.length > 0,
    refetchInterval: 10000, // Poll every 10 seconds
    staleTime: 5000,
  });
}

/**
 * Hook to get all locks held by the current agent.
 */
export function useMyLocks() {
  const queryClient = useQueryClient();

  const { data: locks, isLoading, refetch } = useQuery<LockInfo[]>({
    queryKey: ['my-conversation-locks'],
    queryFn: async () => {
      const response = await api.get('/admin/conversations/locks/my-locks');
      return response.data;
    },
    refetchInterval: 30000, // Poll every 30 seconds
  });

  const releaseAllMutation = useMutation({
    mutationFn: async () => {
      await api.delete('/admin/conversations/locks/my-locks/release-all');
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['my-conversation-locks'] });
      queryClient.invalidateQueries({ queryKey: ['conversation-lock'] });
    },
  });

  return {
    locks: locks ?? [],
    isLoading,
    refetch,
    releaseAll: releaseAllMutation.mutate,
    isReleasingAll: releaseAllMutation.isPending,
  };
}

export default useConversationLock;
