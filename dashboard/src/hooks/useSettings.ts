import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import * as api from '../services/api';
import type { SystemSettings } from '../services/api';

/**
 * Hook to fetch all system settings.
 */
export function useSettings() {
  return useQuery({
    queryKey: ['settings'],
    queryFn: api.getSettings,
    staleTime: 30000, // Consider fresh for 30 seconds
  });
}

/**
 * Hook to fetch AI status (enabled + business hours check).
 */
export function useAIStatus() {
  return useQuery({
    queryKey: ['settings', 'ai', 'status'],
    queryFn: api.getAIStatus,
    refetchInterval: 60000, // Check every minute
  });
}

/**
 * Hook to update AI settings.
 */
export function useUpdateAISettings() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: api.updateAISettings,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['settings'] });
      queryClient.invalidateQueries({ queryKey: ['settings', 'ai', 'status'] });
    },
  });
}

/**
 * Hook to toggle AI on/off.
 */
export function useToggleAI() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: api.toggleAI,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['settings'] });
      queryClient.invalidateQueries({ queryKey: ['settings', 'ai', 'status'] });
    },
  });
}

/**
 * Hook to update business hours settings.
 */
export function useUpdateBusinessHours() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: api.updateBusinessHours,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['settings'] });
    },
  });
}

/**
 * Hook to update greeting settings.
 */
export function useUpdateGreetings() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: api.updateGreetings,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['settings'] });
    },
  });
}

/**
 * Hook to update lead scoring settings.
 */
export function useUpdateLeadScoring() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: api.updateLeadScoring,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['settings'] });
    },
  });
}

/**
 * Hook to update all settings at once.
 */
export function useUpdateSettings() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: api.updateSettings,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['settings'] });
      queryClient.invalidateQueries({ queryKey: ['settings', 'ai', 'status'] });
    },
  });
}
