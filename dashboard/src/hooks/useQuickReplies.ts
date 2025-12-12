import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import * as api from '../services/api';
import type { QuickReplyCreateRequest, QuickReplyUpdateRequest } from '../services/api';

/**
 * Hook to fetch all quick replies (for admin management).
 * Includes option to fetch inactive quick replies.
 */
export function useQuickReplies(category?: string, includeInactive = false) {
  return useQuery({
    queryKey: ['quick-replies', { category, includeInactive }],
    queryFn: () => api.getQuickReplies(category, includeInactive),
    staleTime: 30000,
  });
}

/**
 * Hook to fetch quick replies grouped by category.
 * Used for the Quick Replies modal in inbox.
 */
export function useQuickRepliesByCategory() {
  return useQuery({
    queryKey: ['quick-replies', 'by-category'],
    queryFn: api.getQuickRepliesByCategory,
    staleTime: 60000, // Cache for 1 minute
  });
}

/**
 * Hook to fetch valid categories.
 */
export function useQuickReplyCategories() {
  return useQuery({
    queryKey: ['quick-replies', 'categories'],
    queryFn: api.getQuickReplyCategories,
    staleTime: 300000, // Cache for 5 minutes
  });
}

/**
 * Hook to create a new quick reply.
 */
export function useCreateQuickReply() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (quickReply: QuickReplyCreateRequest) => api.createQuickReply(quickReply),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['quick-replies'] });
    },
  });
}

/**
 * Hook to update a quick reply.
 */
export function useUpdateQuickReply() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ id, update }: { id: string; update: QuickReplyUpdateRequest }) =>
      api.updateQuickReply(id, update),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['quick-replies'] });
    },
  });
}

/**
 * Hook to delete (soft-delete) a quick reply.
 */
export function useDeleteQuickReply() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (quickReplyId: string) => api.deleteQuickReply(quickReplyId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['quick-replies'] });
    },
  });
}

/**
 * Hook to restore a deleted quick reply.
 */
export function useRestoreQuickReply() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (quickReplyId: string) => api.restoreQuickReply(quickReplyId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['quick-replies'] });
    },
  });
}
