/**
 * Orders API Hooks
 */

import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../services/api';
import { invalidateOrderContext } from './useApi';
import type { Order, OrderCreate } from '../types';

// Fetch order linked to a conversation
export function useConversationOrder(conversationId: string) {
  return useQuery({
    queryKey: ['conversation', conversationId, 'order'],
    queryFn: async () => {
      try {
        const response = await api.get(`/orders/conversation/${conversationId}`);
        return response.data;
      } catch (error: any) {
        // Return null if no order found (404)
        if (error.response?.status === 404) {
          return null;
        }
        throw error;
      }
    },
    enabled: !!conversationId,
  });
}

// Create order with conversation link
export function useCreateOrderWithConversation() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      order,
      conversationId,
    }: {
      order: OrderCreate;
      conversationId: string;
    }) => {
      const response = await api.post('/orders', {
        ...order,
        conversation_id: conversationId,
      });
      return response.data;
    },
    onSuccess: (_, variables) => {
      queryClient.invalidateQueries({ queryKey: ['orders'] });
      invalidateOrderContext(queryClient);
      queryClient.invalidateQueries({
        queryKey: ['conversation', variables.conversationId, 'order'],
      });
    },
  });
}

// Link existing order to conversation
export function useLinkOrderToConversation() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      orderId,
      conversationId,
    }: {
      orderId: string;
      conversationId: string;
    }) => {
      const response = await api.patch(`/orders/${orderId}`, {
        conversation_id: conversationId,
      });
      return response.data;
    },
    onSuccess: (_, variables) => {
      queryClient.invalidateQueries({ queryKey: ['orders'] });
      invalidateOrderContext(queryClient);
      queryClient.invalidateQueries({ queryKey: ['order', variables.orderId] });
      queryClient.invalidateQueries({
        queryKey: ['conversation', variables.conversationId, 'order'],
      });
    },
  });
}
