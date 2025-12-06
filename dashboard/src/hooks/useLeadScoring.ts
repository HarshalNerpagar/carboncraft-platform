/**
 * Lead Scoring API Hooks
 * Custom hooks for interacting with lead scoring API endpoints.
 */

import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import api from '../services/api';

// Types
interface ScoreBreakdown {
  engagement: number;
  intent: number;
  profile: number;
  deductions: number;
}

interface ScoreEvent {
  event_type: string;
  points: number;
  reason: string | null;
  created_at: string;
}

interface CustomerScore {
  customer_id: string;
  name: string | null;
  phone: string;
  total_score: number;
  status: string;
  breakdown: ScoreBreakdown;
  last_updated: string | null;
  recent_events: ScoreEvent[];
}

interface ScoreStats {
  total_leads: number;
  hot_leads: number;
  warm_leads: number;
  interested: number;
  cold_leads: number;
  inactive: number;
  avg_score: number;
  conversions_today: number;
}

interface LeadAlert {
  id: string;
  customer_id: string;
  customer_name: string | null;
  customer_phone: string;
  alert_type: string;
  message: string;
  priority: string;
  current_score: number;
  is_read: boolean;
  created_at: string;
}

interface ScoringPattern {
  id: string;
  name: string;
  event_type: string;
  category: string;
  base_points: number;
  keywords: string[] | null;
  is_active: boolean;
}

interface LeaderboardEntry {
  id: string;
  name: string | null;
  phone: string;
  score: number;
  status: string;
  engagement: number;
  intent: number;
  profile: number;
  last_updated: string | null;
}

// Get customer score details
export function useCustomerScore(customerId: string | undefined) {
  return useQuery<CustomerScore>({
    queryKey: ['customerScore', customerId],
    queryFn: async () => {
      const response = await api.get(`/admin/scoring/customer/${customerId}`);
      return response.data;
    },
    enabled: !!customerId,
    staleTime: 30000, // 30 seconds
  });
}

// Get score history for a customer
export function useScoreHistory(customerId: string | undefined) {
  return useQuery<ScoreEvent[]>({
    queryKey: ['scoreHistory', customerId],
    queryFn: async () => {
      const response = await api.get(`/admin/scoring/history/${customerId}`);
      return response.data.events;
    },
    enabled: !!customerId,
    staleTime: 30000,
  });
}

// Get scoring stats
export function useScoreStats() {
  return useQuery<ScoreStats>({
    queryKey: ['scoreStats'],
    queryFn: async () => {
      const response = await api.get('/admin/scoring/stats');
      return response.data;
    },
    staleTime: 60000, // 1 minute
  });
}

// Get lead leaderboard
export function useLeadLeaderboard(status?: string, limit: number = 20) {
  return useQuery<LeaderboardEntry[]>({
    queryKey: ['leadLeaderboard', status, limit],
    queryFn: async () => {
      const params = new URLSearchParams();
      if (status) params.append('status', status);
      params.append('limit', limit.toString());

      const response = await api.get(`/admin/scoring/leaderboard?${params}`);
      return response.data.leads;
    },
    staleTime: 60000,
  });
}

// Get alerts
export function useLeadAlerts(unreadOnly: boolean = true) {
  return useQuery<LeadAlert[]>({
    queryKey: ['leadAlerts', unreadOnly],
    queryFn: async () => {
      const response = await api.get(
        `/admin/scoring/alerts?unread_only=${unreadOnly}`
      );
      return response.data;
    },
    refetchInterval: 30000, // Refetch every 30 seconds
  });
}

// Get scoring patterns
export function useScoringPatterns(category?: string) {
  return useQuery<ScoringPattern[]>({
    queryKey: ['scoringPatterns', category],
    queryFn: async () => {
      const params = category ? `?category=${category}` : '';
      const response = await api.get(`/admin/scoring/patterns${params}`);
      return response.data;
    },
    staleTime: 300000, // 5 minutes
  });
}

// Manual score adjustment
export function useAdjustScore() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      customerId,
      points,
      reason,
    }: {
      customerId: string;
      points: number;
      reason: string;
    }) => {
      const response = await api.post(
        `/admin/scoring/customer/${customerId}/adjust`,
        { points, reason }
      );
      return response.data;
    },
    onSuccess: (_, variables) => {
      queryClient.invalidateQueries({
        queryKey: ['customerScore', variables.customerId],
      });
      queryClient.invalidateQueries({
        queryKey: ['scoreHistory', variables.customerId],
      });
      queryClient.invalidateQueries({ queryKey: ['scoreStats'] });
      queryClient.invalidateQueries({ queryKey: ['leadLeaderboard'] });
    },
  });
}

// Mark alert as read
export function useMarkAlertRead() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (alertId: string) => {
      const response = await api.patch(`/admin/scoring/alerts/${alertId}/read`);
      return response.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['leadAlerts'] });
    },
  });
}

// Mark all alerts as read
export function useMarkAllAlertsRead() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async () => {
      const response = await api.patch('/admin/scoring/alerts/read-all');
      return response.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['leadAlerts'] });
    },
  });
}

// Update scoring pattern
export function useUpdatePattern() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async ({
      patternId,
      data,
    }: {
      patternId: string;
      data: {
        base_points?: number;
        keywords?: string[];
        is_active?: boolean;
      };
    }) => {
      const response = await api.patch(
        `/admin/scoring/patterns/${patternId}`,
        data
      );
      return response.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['scoringPatterns'] });
    },
  });
}

// Seed default patterns
export function useSeedPatterns() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async () => {
      const response = await api.post('/admin/scoring/patterns/seed');
      return response.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['scoringPatterns'] });
    },
  });
}

// Run decay job
export function useRunDecayJob() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: async (hoursInactive: number = 48) => {
      const response = await api.post(
        `/admin/scoring/decay/run?hours_inactive=${hoursInactive}`
      );
      return response.data;
    },
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['scoreStats'] });
      queryClient.invalidateQueries({ queryKey: ['leadLeaderboard'] });
    },
  });
}

export default {
  useCustomerScore,
  useScoreHistory,
  useScoreStats,
  useLeadLeaderboard,
  useLeadAlerts,
  useScoringPatterns,
  useAdjustScore,
  useMarkAlertRead,
  useMarkAllAlertsRead,
  useUpdatePattern,
  useSeedPatterns,
  useRunDecayJob,
};
