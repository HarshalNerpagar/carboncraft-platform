/**
 * CarbonCraft Conversation Filters Hook
 *
 * Provides comprehensive server-side filtering for conversations.
 * This is the preferred way to filter conversations for complex scenarios.
 */

import { useCallback, useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import api from '../services/api';

// Sort options
export const SortField = {
  LAST_ACTIVITY: 'last_activity',
  CREATED_AT: 'created_at',
  LEAD_SCORE: 'lead_score',
  MESSAGE_COUNT: 'message_count',
  CUSTOMER_NAME: 'customer_name',
  WAITING_TIME: 'waiting_time',
} as const;

export type SortField = typeof SortField[keyof typeof SortField];

export const SortOrder = {
  ASC: 'asc',
  DESC: 'desc',
} as const;

export type SortOrder = typeof SortOrder[keyof typeof SortOrder];

// Filter state interface
export interface ConversationFilters {
  // Status filters (multiple allowed)
  statuses?: string[];

  // Channel filters
  channels?: string[];

  // Assignment filters
  assignedToMe?: boolean;
  assignedToAgentId?: string;
  unassignedOnly?: boolean;

  // AI handling filters
  aiEnabled?: boolean;
  needsAttention?: boolean;
  aiConfidenceLow?: boolean;

  // Tag filters
  tags?: string[];
  tagsMatchAll?: boolean;

  // Lead score range
  leadScoreMin?: number;
  leadScoreMax?: number;

  // Customer search
  customerSearch?: string;

  // Date range filters
  createdAfter?: Date;
  createdBefore?: Date;
  lastActivityAfter?: Date;
  lastActivityBefore?: Date;

  // Message content search
  messageSearch?: string;

  // Sorting
  sortBy?: SortField;
  sortOrder?: SortOrder;
}

// Filter counts response
export interface FilterCounts {
  total_active: number;
  by_status: Record<string, number>;
  unassigned: number;
  my_conversations: number;
  needs_attention: number;
  ai_low_confidence: number;
  by_channel: Record<string, number>;
}

// API response interface
export interface FilteredConversationsResponse {
  items: any[];
  total: number;
  page: number;
  page_size: number;
  total_pages: number;
  filters_applied: Record<string, any>;
  available_filters: {
    statuses: string[];
    channels: string[];
    tags: string[];
    sort_fields: string[];
    sort_orders: string[];
  };
}

// Convert frontend filters to API format
function filtersToApiFormat(filters: ConversationFilters): Record<string, any> {
  const apiFilters: Record<string, any> = {};

  if (filters.statuses?.length) {
    apiFilters.statuses = filters.statuses;
  }
  if (filters.channels?.length) {
    apiFilters.channels = filters.channels;
  }
  if (filters.assignedToMe !== undefined) {
    apiFilters.assigned_to_me = filters.assignedToMe;
  }
  if (filters.assignedToAgentId) {
    apiFilters.assigned_to_agent_id = filters.assignedToAgentId;
  }
  if (filters.unassignedOnly !== undefined) {
    apiFilters.unassigned_only = filters.unassignedOnly;
  }
  if (filters.aiEnabled !== undefined) {
    apiFilters.ai_enabled = filters.aiEnabled;
  }
  if (filters.needsAttention !== undefined) {
    apiFilters.needs_attention = filters.needsAttention;
  }
  if (filters.aiConfidenceLow !== undefined) {
    apiFilters.ai_confidence_low = filters.aiConfidenceLow;
  }
  if (filters.tags?.length) {
    apiFilters.tags = filters.tags;
    apiFilters.tags_match_all = filters.tagsMatchAll ?? false;
  }
  if (filters.leadScoreMin !== undefined) {
    apiFilters.lead_score_min = filters.leadScoreMin;
  }
  if (filters.leadScoreMax !== undefined) {
    apiFilters.lead_score_max = filters.leadScoreMax;
  }
  if (filters.customerSearch) {
    apiFilters.customer_search = filters.customerSearch;
  }
  if (filters.createdAfter) {
    apiFilters.created_after = filters.createdAfter.toISOString();
  }
  if (filters.createdBefore) {
    apiFilters.created_before = filters.createdBefore.toISOString();
  }
  if (filters.lastActivityAfter) {
    apiFilters.last_activity_after = filters.lastActivityAfter.toISOString();
  }
  if (filters.lastActivityBefore) {
    apiFilters.last_activity_before = filters.lastActivityBefore.toISOString();
  }
  if (filters.messageSearch) {
    apiFilters.message_search = filters.messageSearch;
  }
  if (filters.sortBy) {
    apiFilters.sort_by = filters.sortBy;
  }
  if (filters.sortOrder) {
    apiFilters.sort_order = filters.sortOrder;
  }

  return apiFilters;
}

// Preset filter configurations
export const FILTER_PRESETS: Record<string, ConversationFilters> = {
  all: {},
  myConversations: { assignedToMe: true },
  unassigned: { unassignedOnly: true },
  needsAttention: { needsAttention: true },
  aiLowConfidence: { aiConfidenceLow: true },
  aiHandled: { aiEnabled: true },
  humanHandled: { aiEnabled: false },
  whatsapp: { channels: ['whatsapp'] },
  instagram: { channels: ['instagram'] },
  hotLeads: { tags: ['hot_lead'] },
  converted: { tags: ['converted'] },
  lost: { tags: ['lost'] },
};

interface UseConversationFiltersOptions {
  initialFilters?: ConversationFilters;
  initialPage?: number;
  pageSize?: number;
  autoRefetch?: boolean;
  refetchInterval?: number;
}

export function useConversationFilters(options: UseConversationFiltersOptions = {}) {
  const {
    initialFilters = {},
    initialPage = 1,
    pageSize = 20,
    autoRefetch = true,
    refetchInterval = 30000,
  } = options;

  const queryClient = useQueryClient();

  // State for filters and pagination
  const [filters, setFilters] = useState<ConversationFilters>(initialFilters);
  const [page, setPage] = useState(initialPage);

  // Memoized API filters
  const apiFilters = useMemo(() => filtersToApiFormat(filters), [filters]);

  // Query for filtered conversations
  const {
    data: response,
    isLoading,
    isFetching,
    error,
    refetch,
  } = useQuery<FilteredConversationsResponse>({
    queryKey: ['conversations-filtered', apiFilters, page, pageSize],
    queryFn: async () => {
      const result = await api.post('/admin/conversations/filter', apiFilters, {
        params: { page, page_size: pageSize },
      });
      return result.data;
    },
    refetchInterval: autoRefetch ? refetchInterval : false,
    staleTime: 5000,
  });

  // Query for filter counts (badges)
  const {
    data: counts,
    isLoading: isLoadingCounts,
    refetch: refetchCounts,
  } = useQuery<FilterCounts>({
    queryKey: ['conversation-filter-counts'],
    queryFn: async () => {
      const result = await api.get('/admin/conversations/filter/counts');
      return result.data;
    },
    refetchInterval: autoRefetch ? refetchInterval : false,
    staleTime: 10000,
  });

  // Update filters
  const updateFilters = useCallback((newFilters: Partial<ConversationFilters>) => {
    setFilters(prev => ({ ...prev, ...newFilters }));
    setPage(1); // Reset to first page on filter change
  }, []);

  // Clear specific filters
  const clearFilter = useCallback((filterKey: keyof ConversationFilters) => {
    setFilters(prev => {
      const next = { ...prev };
      delete next[filterKey];
      return next;
    });
    setPage(1);
  }, []);

  // Reset all filters
  const resetFilters = useCallback(() => {
    setFilters({});
    setPage(1);
  }, []);

  // Apply a preset
  const applyPreset = useCallback((presetName: keyof typeof FILTER_PRESETS) => {
    setFilters(FILTER_PRESETS[presetName]);
    setPage(1);
  }, []);

  // Sorting helpers
  const setSorting = useCallback((sortBy: SortField, sortOrder: SortOrder = SortOrder.DESC) => {
    setFilters(prev => ({ ...prev, sortBy, sortOrder }));
  }, []);

  // Pagination helpers
  const goToPage = useCallback((newPage: number) => {
    setPage(newPage);
  }, []);

  const nextPage = useCallback(() => {
    if (response && page < response.total_pages) {
      setPage(prev => prev + 1);
    }
  }, [page, response]);

  const prevPage = useCallback(() => {
    if (page > 1) {
      setPage(prev => prev - 1);
    }
  }, [page]);

  // Check if any filters are active
  const hasActiveFilters = useMemo(() => {
    return Object.keys(filters).length > 0;
  }, [filters]);

  // Get active filter count
  const activeFilterCount = useMemo(() => {
    return Object.keys(filters).length;
  }, [filters]);

  return {
    // Data
    conversations: response?.items ?? [],
    total: response?.total ?? 0,
    totalPages: response?.total_pages ?? 1,
    filtersApplied: response?.filters_applied ?? {},
    availableFilters: response?.available_filters,
    counts,

    // State
    filters,
    page,
    pageSize,
    isLoading,
    isFetching,
    isLoadingCounts,
    error,
    hasActiveFilters,
    activeFilterCount,

    // Filter operations
    updateFilters,
    clearFilter,
    resetFilters,
    applyPreset,
    setSorting,

    // Pagination operations
    goToPage,
    nextPage,
    prevPage,

    // Refresh
    refetch,
    refetchCounts,
  };
}

/**
 * Hook for just getting filter counts (badges).
 * Use this when you only need counts, not filtered data.
 */
export function useFilterCounts() {
  return useQuery<FilterCounts>({
    queryKey: ['conversation-filter-counts'],
    queryFn: async () => {
      const result = await api.get('/admin/conversations/filter/counts');
      return result.data;
    },
    refetchInterval: 30000,
    staleTime: 10000,
  });
}

/**
 * Quick filter hook for simple scenarios.
 * Returns conversations with a single-filter preset applied.
 */
export function useQuickFilter(
  preset: keyof typeof FILTER_PRESETS,
  options: { page?: number; pageSize?: number } = {}
) {
  const { page = 1, pageSize = 20 } = options;
  const filters = FILTER_PRESETS[preset];
  const apiFilters = useMemo(() => filtersToApiFormat(filters), [filters]);

  return useQuery<FilteredConversationsResponse>({
    queryKey: ['conversations-quick-filter', preset, page, pageSize],
    queryFn: async () => {
      const result = await api.post('/admin/conversations/filter', apiFilters, {
        params: { page, page_size: pageSize },
      });
      return result.data;
    },
    staleTime: 5000,
  });
}

export default useConversationFilters;
