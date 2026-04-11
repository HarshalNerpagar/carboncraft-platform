/**
 * CarbonCraft - Optimistic Update Hooks
 *
 * These hooks provide instant UI feedback by:
 * 1. Optimistically updating the cache before the server responds
 * 2. Rolling back on error
 * 3. Syncing with server response on success
 *
 * This makes the UI feel 300-500ms faster.
 */

import { useMutation, useQueryClient } from '@tanstack/react-query';
import * as api from '../services/api';
import type { Message, Conversation } from '../types';

// Paginated response type
interface PaginatedResponse<T> {
  items: T[];
  total?: number;
  page?: number;
  page_size?: number;
}

// Message status for UI display
export type MessageStatus = 'sending' | 'sent' | 'delivered' | 'read' | 'failed';

// Extended message type with status
export interface OptimisticMessage extends Message {
  _status?: MessageStatus;
  _optimisticId?: string;
}

/**
 * Optimistic Send Message Hook
 *
 * Shows message instantly in the UI while sending to server.
 */
export function useOptimisticSendMessage() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({ conversationId, content }: { conversationId: string; content: string }) => {
      return api.sendMessage(conversationId, content);
    },

    onMutate: async ({ conversationId, content }) => {
      // Cancel any outgoing refetches
      await queryClient.cancelQueries({
        queryKey: ['conversation', conversationId, 'messages'],
      });

      // Snapshot previous value
      const previousMessages = queryClient.getQueryData<PaginatedResponse<Message>>(
        ['conversation', conversationId, 'messages', 1]
      );

      // Create optimistic message
      const optimisticId = `optimistic-${Date.now()}`;
      const optimisticMessage: OptimisticMessage = {
        id: optimisticId,
        conversation_id: conversationId,
        content,
        direction: 'outbound',
        message_type: 'text',
        is_ai_generated: false,
        media_url: null,
        whatsapp_message_id: null,
        created_at: new Date().toISOString(),
        _status: 'sending',
        _optimisticId: optimisticId,
      };

      // Optimistically update messages cache
      queryClient.setQueryData<PaginatedResponse<Message>>(
        ['conversation', conversationId, 'messages', 1],
        (old) => ({
          ...old,
          items: [...(old?.items || []), optimisticMessage],
        })
      );

      // Update conversation list (last message preview)
      queryClient.setQueryData<PaginatedResponse<Conversation>>(
        ['conversations', 1, undefined],
        (old) => {
          if (!old?.items) return old;
          return {
            ...old,
            items: old.items.map((conv) =>
              conv.id === conversationId
                ? {
                    ...conv,
                    last_message: content,
                    last_message_at: new Date().toISOString(),
                  }
                : conv
            ),
          };
        }
      );

      return { previousMessages, optimisticId, conversationId };
    },

    onSuccess: (serverMessage, variables, context) => {
      if (!context) return;

      // Replace optimistic message with server response
      queryClient.setQueryData<PaginatedResponse<OptimisticMessage>>(
        ['conversation', variables.conversationId, 'messages', 1],
        (old) => ({
          ...old,
          items: (old?.items || []).map((msg) =>
            msg._optimisticId === context.optimisticId
              ? { ...serverMessage, _status: 'sent' as MessageStatus }
              : msg
          ),
        })
      );
    },

    onError: (error, variables, context) => {
      // Rollback to previous state
      if (context?.previousMessages) {
        queryClient.setQueryData(
          ['conversation', variables.conversationId, 'messages', 1],
          context.previousMessages
        );
      }

      console.error('Failed to send message:', error);
    },

    onSettled: (_, __, variables) => {
      // Refetch to ensure consistency
      queryClient.invalidateQueries({
        queryKey: ['conversation', variables.conversationId, 'messages'],
      });
      queryClient.invalidateQueries({
        queryKey: ['conversations'],
      });
      queryClient.invalidateQueries({ queryKey: ['infinite-conversations'] });
      queryClient.invalidateQueries({ queryKey: ['conversation-counts'] });
    },
  });
}

/**
 * Optimistic Toggle AI Hook
 *
 * Shows AI toggle state instantly.
 */
export function useOptimisticToggleAI() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({ id, aiEnabled }: { id: string; aiEnabled: boolean }) => {
      return api.toggleConversationAI(id, aiEnabled);
    },

    onMutate: async ({ id, aiEnabled }) => {
      // Cancel any outgoing refetches
      await queryClient.cancelQueries({
        queryKey: ['conversations'],
      });

      // Snapshot previous values
      const previousConversations = queryClient.getQueryData<PaginatedResponse<Conversation>>(
        ['conversations', 1, undefined]
      );
      const previousMyConversations = queryClient.getQueryData<PaginatedResponse<Conversation>>(
        ['my-conversations', 1, undefined]
      );

      // Optimistically update in all caches
      const updateConversation = (conv: Conversation) =>
        conv.id === id ? { ...conv, ai_enabled: aiEnabled } : conv;

      queryClient.setQueryData<PaginatedResponse<Conversation>>(
        ['conversations', 1, undefined],
        (old) => old ? { ...old, items: old.items.map(updateConversation) } : old
      );

      queryClient.setQueryData<PaginatedResponse<Conversation>>(
        ['my-conversations', 1, undefined],
        (old) => old ? { ...old, items: old.items.map(updateConversation) } : old
      );

      return { previousConversations, previousMyConversations, id };
    },

    onError: (error, variables, context) => {
      // Rollback
      if (context?.previousConversations) {
        queryClient.setQueryData(
          ['conversations', 1, undefined],
          context.previousConversations
        );
      }
      if (context?.previousMyConversations) {
        queryClient.setQueryData(
          ['my-conversations', 1, undefined],
          context.previousMyConversations
        );
      }

      console.error('Failed to toggle AI:', error);
    },

    onSettled: (_, __, variables) => {
      queryClient.invalidateQueries({ queryKey: ['conversations'] });
      queryClient.invalidateQueries({ queryKey: ['my-conversations'] });
      queryClient.invalidateQueries({ queryKey: ['unassigned-conversations'] });
      queryClient.invalidateQueries({ queryKey: ['infinite-conversations'] });
      queryClient.invalidateQueries({ queryKey: ['conversation-counts'] });
    },
  });
}

/**
 * Optimistic Assign Conversation Hook
 *
 * Shows assignment instantly in the UI.
 */
export function useOptimisticAssignConversation(currentAgentId: string | undefined) {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({ conversationId, agentId }: { conversationId: string; agentId: string }) => {
      return api.assignConversation(conversationId, agentId);
    },

    onMutate: async ({ conversationId, agentId }) => {
      await queryClient.cancelQueries({ queryKey: ['conversations'] });

      const previousConversations = queryClient.getQueryData<PaginatedResponse<Conversation>>(
        ['conversations', 1, undefined]
      );
      const previousMyConversations = queryClient.getQueryData<PaginatedResponse<Conversation>>(
        ['my-conversations', 1, undefined]
      );
      const previousUnassigned = queryClient.getQueryData<PaginatedResponse<Conversation>>(
        ['unassigned-conversations', 1]
      );

      // Update assignment in conversations list
      const updateAssignment = (conv: Conversation) =>
        conv.id === conversationId
          ? { ...conv, assigned_to_id: agentId }
          : conv;

      queryClient.setQueryData<PaginatedResponse<Conversation>>(
        ['conversations', 1, undefined],
        (old) => old ? { ...old, items: old.items.map(updateAssignment) } : old
      );

      // If assigning to self, add to my conversations
      if (agentId === currentAgentId) {
        const convToAdd = previousConversations?.items?.find(
          (c) => c.id === conversationId
        );
        if (convToAdd) {
          queryClient.setQueryData<PaginatedResponse<Conversation>>(
            ['my-conversations', 1, undefined],
            (old) => ({
              ...old,
              items: [...(old?.items || []), { ...convToAdd, assigned_to_id: agentId }],
              total: (old?.total || 0) + 1,
            })
          );
        }
      }

      // Remove from unassigned
      queryClient.setQueryData<PaginatedResponse<Conversation>>(
        ['unassigned-conversations', 1],
        (old) => old ? {
          ...old,
          items: old.items.filter((c) => c.id !== conversationId),
          total: Math.max(0, (old?.total || 0) - 1),
        } : old
      );

      return { previousConversations, previousMyConversations, previousUnassigned };
    },

    onError: (error, _, context) => {
      if (context?.previousConversations) {
        queryClient.setQueryData(
          ['conversations', 1, undefined],
          context.previousConversations
        );
      }
      if (context?.previousMyConversations) {
        queryClient.setQueryData(
          ['my-conversations', 1, undefined],
          context.previousMyConversations
        );
      }
      if (context?.previousUnassigned) {
        queryClient.setQueryData(
          ['unassigned-conversations', 1],
          context.previousUnassigned
        );
      }

      console.error('Failed to assign conversation:', error);
    },

    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: ['conversations'] });
      queryClient.invalidateQueries({ queryKey: ['my-conversations'] });
      queryClient.invalidateQueries({ queryKey: ['unassigned-conversations'] });
      queryClient.invalidateQueries({ queryKey: ['infinite-conversations'] });
      queryClient.invalidateQueries({ queryKey: ['conversation-counts'] });
    },
  });
}

/**
 * Optimistic Update Tags Hook
 *
 * Shows tag changes instantly.
 */
export function useOptimisticUpdateTags() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({ conversationId, tags }: { conversationId: string; tags: string[] }) => {
      return api.updateConversationTags(conversationId, tags);
    },

    onMutate: async ({ conversationId, tags }) => {
      await queryClient.cancelQueries({
        queryKey: ['conversations'],
      });

      const previousConversations = queryClient.getQueryData<PaginatedResponse<Conversation>>(
        ['conversations', 1, undefined]
      );

      // Update tags in conversation
      queryClient.setQueryData<PaginatedResponse<Conversation>>(
        ['conversations', 1, undefined],
        (old) => old ? {
          ...old,
          items: old.items.map((conv) =>
            conv.id === conversationId ? { ...conv, tags } : conv
          ),
        } : old
      );

      return { previousConversations, conversationId };
    },

    onError: (error, _, context) => {
      if (context?.previousConversations) {
        queryClient.setQueryData(
          ['conversations', 1, undefined],
          context.previousConversations
        );
      }

      console.error('Failed to update tags:', error);
    },

    onSettled: (_, __, variables) => {
      queryClient.invalidateQueries({ queryKey: ['conversations'] });
      queryClient.invalidateQueries({ queryKey: ['my-conversations'] });
      queryClient.invalidateQueries({ queryKey: ['infinite-conversations'] });
      queryClient.invalidateQueries({ queryKey: ['conversation-counts'] });
    },
  });
}

/**
 * Optimistic Mark Resolved Hook
 *
 * Shows resolved status instantly.
 */
export function useOptimisticMarkResolved() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({ id }: { id: string }) => {
      return api.updateConversationStatus(id, 'resolved');
    },

    onMutate: async ({ id }) => {
      await queryClient.cancelQueries({ queryKey: ['conversations'] });

      const previousConversations = queryClient.getQueryData<PaginatedResponse<Conversation>>(
        ['conversations', 1, undefined]
      );

      // Update status
      queryClient.setQueryData<PaginatedResponse<Conversation>>(
        ['conversations', 1, undefined],
        (old) => old ? {
          ...old,
          items: old.items.map((conv) =>
            conv.id === id ? { ...conv, status: 'resolved' as const } : conv
          ),
        } : old
      );

      return { previousConversations };
    },

    onError: (error, _, context) => {
      if (context?.previousConversations) {
        queryClient.setQueryData(
          ['conversations', 1, undefined],
          context.previousConversations
        );
      }

      console.error('Failed to mark as resolved:', error);
    },

    onSettled: () => {
      queryClient.invalidateQueries({ queryKey: ['conversations'] });
      queryClient.invalidateQueries({ queryKey: ['my-conversations'] });
      queryClient.invalidateQueries({ queryKey: ['infinite-conversations'] });
      queryClient.invalidateQueries({ queryKey: ['conversation-counts'] });
    },
  });
}

export default {
  useOptimisticSendMessage,
  useOptimisticToggleAI,
  useOptimisticAssignConversation,
  useOptimisticUpdateTags,
  useOptimisticMarkResolved,
};
