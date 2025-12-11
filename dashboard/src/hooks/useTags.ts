import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import * as api from '../services/api';
import type { Tag, TagCreateRequest, TagUpdateRequest } from '../services/api';

/**
 * Hook to fetch all tags (for admin management).
 * Includes option to fetch inactive tags.
 */
export function useTags(includeInactive = false) {
  return useQuery({
    queryKey: ['tags', { includeInactive }],
    queryFn: () => api.getTags(includeInactive),
    staleTime: 30000,
  });
}

/**
 * Hook to fetch tag options (for use in conversations).
 * Returns only active tags.
 */
export function useTagOptions() {
  return useQuery({
    queryKey: ['tags', 'options'],
    queryFn: api.getTagOptions,
    staleTime: 60000, // Tags don't change often
  });
}

/**
 * Hook to create a new tag.
 */
export function useCreateTag() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (tag: TagCreateRequest) => api.createTag(tag),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['tags'] });
    },
  });
}

/**
 * Hook to update a tag.
 */
export function useUpdateTag() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ tagId, update }: { tagId: string; update: TagUpdateRequest }) =>
      api.updateTag(tagId, update),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['tags'] });
    },
  });
}

/**
 * Hook to delete (soft-delete) a tag.
 */
export function useDeleteTag() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (tagId: string) => api.deleteTag(tagId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['tags'] });
    },
  });
}

/**
 * Hook to restore a deleted tag.
 */
export function useRestoreTag() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (tagId: string) => api.restoreTag(tagId),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['tags'] });
    },
  });
}

/**
 * Hook to update conversation tags.
 */
export function useUpdateConversationTags() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ conversationId, tags }: { conversationId: string; tags: string[] }) =>
      api.updateConversationTags(conversationId, tags),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['conversations'] });
    },
  });
}
