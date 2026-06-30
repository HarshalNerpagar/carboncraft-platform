/**
 * React Query hooks for the Comment Sentinel moderation page.
 */
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';

import * as commentsApi from '../services/comments';
import type { CommentAction, CommentFilters } from '../services/comments';

export function useComments(filters: CommentFilters) {
  return useQuery({
    queryKey: ['comments', filters],
    queryFn: () => commentsApi.getComments(filters),
    staleTime: 10_000,
  });
}

export function useCommentStats() {
  return useQuery({
    queryKey: ['comments', 'stats'],
    queryFn: commentsApi.getCommentStats,
    staleTime: 10_000,
  });
}

export function useDenylist() {
  return useQuery({
    queryKey: ['comments', 'denylist'],
    queryFn: commentsApi.getDenylist,
    staleTime: 60_000,
  });
}

export function useSetDenylist() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (handles: string[]) => commentsApi.setDenylist(handles),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['comments', 'denylist'] }),
  });
}

export function useModerateComment() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ id, action }: { id: string; action: CommentAction }) =>
      commentsApi.moderateComment(id, action),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['comments'] });
    },
  });
}
