import { useQuery, useMutation, useQueryClient, useInfiniteQuery } from '@tanstack/react-query';
import * as api from '../services/api';
import type { Customer, Order } from '../types';

// Dashboard hooks
export function useDashboardStats() {
  return useQuery({
    queryKey: ['dashboard', 'stats'],
    queryFn: api.getDashboardStats,
    refetchInterval: 30000, // Refetch every 30 seconds
  });
}

export function useLeadDistribution() {
  return useQuery({
    queryKey: ['dashboard', 'leads', 'distribution'],
    queryFn: api.getLeadDistribution,
    refetchInterval: 60000, // Refetch every minute
  });
}

export function useCardTypePerformance() {
  return useQuery({
    queryKey: ['dashboard', 'card-types', 'performance'],
    queryFn: api.getCardTypePerformance,
    refetchInterval: 60000, // Refetch every minute
  });
}

export function useConversationMetrics(days = 7) {
  return useQuery({
    queryKey: ['dashboard', 'conversations', 'metrics', days],
    queryFn: () => api.getConversationMetrics(days),
    refetchInterval: 60000,
  });
}

export function useRevenueTrend(months = 6) {
  return useQuery({
    queryKey: ['dashboard', 'revenue', 'trend', months],
    queryFn: () => api.getRevenueTrend(months),
    refetchInterval: 60000,
  });
}

export function useLifecycleCounts() {
  return useQuery({
    queryKey: ['dashboard', 'lifecycle', 'counts'],
    queryFn: api.getLifecycleCounts,
    refetchInterval: 30000, // Refresh every 30 seconds
  });
}

export function useOrderStats() {
  return useQuery({
    queryKey: ['dashboard', 'orders', 'stats'],
    queryFn: api.getOrderStats,
    refetchInterval: 30000, // Refresh every 30 seconds
  });
}

// Conversations hooks
// Note: Real-time updates are handled by WebSocket, no polling needed

/**
 * Get conversation counts for sidebar badges.
 * PERFORMANCE: Single database query instead of fetching all conversations.
 */
export function useConversationCounts(
  brandId?: string,
  channel?: string,
  source?: string,
  adSlug?: string
) {
  return useQuery({
    // source/adSlug belong in the key: they change the response, so omitting them
    // would serve counts for the previous acquisition scope from cache.
    queryKey: ['conversation-counts', brandId, channel, source, adSlug],
    queryFn: () => api.getConversationCounts(brandId, channel, source, adSlug),
    // A filter change starts a new cache entry; show the last counts until it
    // resolves so the sidebar badges never blink to zero.
    placeholderData: (previous) => previous,
    staleTime: 60000, // Cache for 1 minute
    refetchInterval: 60000, // Light refresh every minute (not 30s)
  });
}

/**
 * Resolved (closed) conversation count for the sidebar "Resolved" folder badge.
 * The counts endpoint has no closed count, so derive it cheaply from the list total
 * (page_size=1 keeps it light). Invalidated by useUpdateConversation (resolve/reopen).
 */
export function useResolvedCount(
  brandId?: string,
  channel?: string,
  source?: string,
  adSlug?: string
) {
  return useQuery({
    queryKey: ['resolved-count', brandId, channel, source, adSlug],
    queryFn: async () => {
      const res = await api.getConversations(
        1, 'closed', 1, undefined, undefined, brandId, channel, source, adSlug
      );
      return res.total;
    },
    placeholderData: (previous) => previous,
    staleTime: 60000,
    refetchInterval: 60000,
  });
}

export function useConversations(page = 1, status?: string, pageSize = 50) {
  return useQuery({
    queryKey: ['conversations', page, status, pageSize],
    queryFn: () => api.getConversations(page, status, pageSize),
    staleTime: 30000, // Cache for 30 seconds
    // NO refetchInterval - WebSocket handles real-time updates
  });
}

export function useConversation(id: string) {
  return useQuery({
    queryKey: ['conversation', id],
    queryFn: () => api.getConversation(id),
    enabled: !!id,
  });
}

export function useConversationMessages(conversationId: string, page = 1) {
  return useQuery({
    queryKey: ['conversation', conversationId, 'messages', page],
    queryFn: () => api.getConversationMessages(conversationId, page),
    enabled: !!conversationId,
    staleTime: 30000, // Cache for 30 seconds
    // NO refetchInterval - WebSocket handles real-time updates
  });
}

/**
 * Infinite scroll hook for conversation messages.
 * Fetches pages in desc order (newest first) for reverse infinite scroll.
 * Scroll up to load older messages.
 */
export function useInfiniteConversationMessages(conversationId: string) {
  return useInfiniteQuery({
    queryKey: ['conversation', conversationId, 'messages'],
    queryFn: async ({ pageParam = 1 }) => {
      // Offset = (page - 1) * page_size. Changing page size after page 1
      // repeats 100 messages and gives React duplicate message identities.
      return api.getConversationMessages(conversationId, pageParam, 200, 'desc');
    },
    getNextPageParam: (lastPage: any) => {
      if (lastPage.page < lastPage.total_pages) {
        return lastPage.page + 1;
      }
      return undefined;
    },
    initialPageParam: 1,
    enabled: !!conversationId,
    staleTime: 30000,
  });
}

/**
 * Hook for fetching secure media URLs for a conversation.
 * URLs are time-limited and agent-specific.
 */
export function useConversationMediaUrls(conversationId: string, expiresIn = 3600) {
  return useQuery({
    queryKey: ['conversation', conversationId, 'media-urls'],
    queryFn: () => api.getConversationMediaUrls(conversationId, expiresIn),
    enabled: !!conversationId,
    // Refresh before expiry (refresh at 80% of expiry time)
    staleTime: Math.floor(expiresIn * 0.8 * 1000),
    // Refetch when URLs are about to expire
    refetchInterval: Math.floor(expiresIn * 0.8 * 1000),
  });
}

export function useSendMessage() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ conversationId, content, replyToMessageId }: { conversationId: string; content: string; replyToMessageId?: string }) =>
      api.sendMessage(conversationId, content, replyToMessageId),
    onSuccess: (_, variables) => {
      queryClient.invalidateQueries({ queryKey: ['conversation', variables.conversationId, 'messages'] });
      queryClient.invalidateQueries({ queryKey: ['conversations'] });
      queryClient.invalidateQueries({ queryKey: ['infinite-conversations'] });
      queryClient.invalidateQueries({ queryKey: ['conversation-counts'] });
    },
  });
}

export function useSendCatalogue() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ conversationId }: { conversationId: string }) =>
      api.sendCatalogue(conversationId),
    onSuccess: (_, variables) => {
      queryClient.invalidateQueries({ queryKey: ['conversation', variables.conversationId, 'messages'] });
      queryClient.invalidateQueries({ queryKey: ['conversations'] });
      queryClient.invalidateQueries({ queryKey: ['infinite-conversations'] });
      queryClient.invalidateQueries({ queryKey: ['conversation-counts'] });
    },
  });
}

export function useUploadFile() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ conversationId, file, caption }: { conversationId: string; file: File; caption?: string }) =>
      api.uploadFile(conversationId, file, caption),
    onSuccess: (_, variables) => {
      queryClient.invalidateQueries({ queryKey: ['conversation', variables.conversationId, 'messages'] });
      queryClient.invalidateQueries({ queryKey: ['conversations'] });
      queryClient.invalidateQueries({ queryKey: ['infinite-conversations'] });
      queryClient.invalidateQueries({ queryKey: ['conversation-counts'] });
    },
  });
}

export function useUpdateConversation() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ id, status }: { id: string; status: string }) =>
      api.updateConversationStatus(id, status),
    onSuccess: (_, variables) => {
      queryClient.invalidateQueries({
        queryKey: ['conversation', variables.id],
      });
      queryClient.invalidateQueries({
        queryKey: ['conversations'],
      });
      queryClient.invalidateQueries({
        queryKey: ['infinite-conversations'],
      });
      queryClient.invalidateQueries({
        queryKey: ['conversation-counts'],
      });
      queryClient.invalidateQueries({
        queryKey: ['resolved-count'],
      });
    },
  });
}

export function useMarkNeedsAttention() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ id, needsAttention }: { id: string; needsAttention: boolean }) =>
      api.updateConversationStatus(id, undefined, undefined, needsAttention),
    onSuccess: (_: any, variables: { id: string; needsAttention: boolean }) => {
      queryClient.invalidateQueries({ queryKey: ['conversation', variables.id] });
      queryClient.invalidateQueries({ queryKey: ['conversations'] });
      queryClient.invalidateQueries({ queryKey: ['infinite-conversations'] });
      queryClient.invalidateQueries({ queryKey: ['conversation-counts'] });
    },
  });
}

// My conversations (assigned to current agent)
export function useMyConversations(page = 1, status?: string, pageSize = 50) {
  return useQuery({
    queryKey: ['my-conversations', page, status, pageSize],
    queryFn: () => api.getMyConversations(page, status, pageSize),
    staleTime: 30000, // Cache for 30 seconds
    // NO refetchInterval - WebSocket handles real-time updates
  });
}

// Unassigned conversations
export function useUnassignedConversations(page = 1, pageSize = 50) {
  return useQuery({
    queryKey: ['unassigned-conversations', page, pageSize],
    queryFn: () => api.getUnassignedConversations(page, pageSize),
    staleTime: 30000, // Cache for 30 seconds
    // NO refetchInterval - WebSocket handles real-time updates
  });
}

/**
 * Infinite scroll hook for conversations with server-side search.
 * Fetches pages on demand as user scrolls.
 */
export function useInfiniteConversations(
  search?: string,
  assignedTo?: 'me' | 'unassigned' | string,
  status?: string,
  pageSize = 50,
  brandId?: string,
  channel?: string,
  /** Acquisition scope: 'ads' | 'organic'. Applied server-side. */
  source?: string,
  /** One ad creative slug. Applied server-side. */
  adSlug?: string
) {
  return useInfiniteQuery({
    // Every param that reaches the request is in the key, so a filter change
    // starts a fresh paginated query instead of appending to the old one.
    queryKey: [
      'infinite-conversations', search, assignedTo, status, pageSize, brandId, channel, source, adSlug,
    ],
    queryFn: async ({ pageParam = 1 }) => {
      return api.getConversations(
        pageParam, status, pageSize, search, assignedTo, brandId, channel, source, adSlug
      );
    },
    getNextPageParam: (lastPage) => {
      if (lastPage.page < lastPage.total_pages) {
        return lastPage.page + 1;
      }
      return undefined;
    },
    initialPageParam: 1,
    staleTime: 30000,
    refetchInterval: 30000, // Polling fallback if WebSocket is down
  });
}

/**
 * Fetches conversations with server-side search and filtering.
 * Use useConversationCounts() for sidebar badge counts.
 */
export function useAllConversations(status?: string, search?: string, assignedTo?: string) {
  return useQuery({
    queryKey: ['all-conversations', status, search, assignedTo],
    queryFn: async () => {
      const pageSize = 50;
      const firstPage = await api.getConversations(1, status, pageSize, search, assignedTo);
      return {
        items: firstPage.items,
        total: firstPage.total,
        page: 1,
        page_size: pageSize,
        total_pages: firstPage.total_pages,
      };
    },
    staleTime: 30000,
  });
}

/**
 * Fetches my conversations with server-side search.
 */
export function useAllMyConversations(status?: string, search?: string) {
  return useQuery({
    queryKey: ['all-my-conversations', status, search],
    queryFn: async () => {
      const pageSize = 50;
      const firstPage = await api.getConversations(1, status, pageSize, search, 'me');
      return {
        items: firstPage.items,
        total: firstPage.total,
        page: 1,
        page_size: pageSize,
        total_pages: firstPage.total_pages,
      };
    },
    staleTime: 30000,
  });
}

/**
 * Fetches unassigned conversations with server-side search.
 */
export function useAllUnassignedConversations(search?: string) {
  return useQuery({
    queryKey: ['all-unassigned-conversations', search],
    queryFn: async () => {
      const pageSize = 50;
      const firstPage = await api.getConversations(1, undefined, pageSize, search, 'unassigned');
      return {
        items: firstPage.items,
        total: firstPage.total,
        page: 1,
        page_size: pageSize,
        total_pages: firstPage.total_pages,
      };
    },
    staleTime: 30000,
  });
}

// Assign conversation
export function useAssignConversation() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ conversationId, agentId }: { conversationId: string; agentId: string }) =>
      api.assignConversation(conversationId, agentId),
    onSuccess: (_: any, variables: { conversationId: string; agentId: string }) => {
      queryClient.invalidateQueries({ queryKey: ['conversations'] });
      queryClient.invalidateQueries({ queryKey: ['infinite-conversations'] });
      queryClient.invalidateQueries({ queryKey: ['my-conversations'] });
      queryClient.invalidateQueries({ queryKey: ['unassigned-conversations'] });
      queryClient.invalidateQueries({ queryKey: ['conversation-counts'] });
      queryClient.invalidateQueries({ queryKey: ['conversation', variables.conversationId] });
    },
  });
}

// Unassign conversation
export function useUnassignConversation() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (conversationId: string) => api.unassignConversation(conversationId),
    onSuccess: (_: any, conversationId: string) => {
      queryClient.invalidateQueries({ queryKey: ['conversations'] });
      queryClient.invalidateQueries({ queryKey: ['infinite-conversations'] });
      queryClient.invalidateQueries({ queryKey: ['my-conversations'] });
      queryClient.invalidateQueries({ queryKey: ['unassigned-conversations'] });
      queryClient.invalidateQueries({ queryKey: ['conversation-counts'] });
      queryClient.invalidateQueries({ queryKey: ['conversation', conversationId] });
    },
  });
}

// Transfer conversation
export function useTransferConversation() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ conversationId, toAgentId, note }: { conversationId: string; toAgentId: string; note?: string }) =>
      api.transferConversation(conversationId, toAgentId, note),
    onSuccess: (_: any, variables: { conversationId: string; toAgentId: string; note?: string }) => {
      queryClient.invalidateQueries({ queryKey: ['conversations'] });
      queryClient.invalidateQueries({ queryKey: ['infinite-conversations'] });
      queryClient.invalidateQueries({ queryKey: ['my-conversations'] });
      queryClient.invalidateQueries({ queryKey: ['unassigned-conversations'] });
      queryClient.invalidateQueries({ queryKey: ['conversation-counts'] });
      queryClient.invalidateQueries({ queryKey: ['conversation', variables.conversationId] });
    },
  });
}

// Get all agents
export function useAgents() {
  return useQuery({
    queryKey: ['agents'],
    queryFn: api.getAgents,
    staleTime: 60000, // Cache for 1 minute
  });
}

// Customers hooks
export function useCustomers(page = 1, status?: string, search?: string) {
  return useQuery({
    queryKey: ['customers', page, status, search],
    queryFn: () => api.getCustomers(page, status, search),
  });
}

export function useCustomer(id: string) {
  return useQuery({
    queryKey: ['customer', id],
    queryFn: () => api.getCustomer(id),
    enabled: !!id,
  });
}

export function useUpdateCustomer() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ id, updates }: { id: string; updates: Partial<Customer> }) =>
      api.updateCustomer(id, updates),
    onSuccess: (_, variables) => {
      queryClient.invalidateQueries({
        queryKey: ['customer', variables.id],
      });
      queryClient.invalidateQueries({
        queryKey: ['customers'],
      });
    },
  });
}

// Orders hooks
export function useOrders(
  page = 1,
  status?: string,
  needsVerification?: boolean,
  search?: string
) {
  return useQuery({
    queryKey: [
      'orders',
      page,
      status,
      needsVerification ? 'needs_verification' : undefined,
      search?.trim() || undefined,
    ],
    queryFn: () => api.getOrders(page, status, needsVerification, search),
  });
}

export function useOrder(id: string) {
  return useQuery({
    queryKey: ['order', id],
    queryFn: () => api.getOrder(id),
    enabled: !!id,
  });
}

export function useCustomerOrders(customerId: string, brandId?: string) {
  return useQuery({
    queryKey: ['customer', customerId, 'orders', brandId],
    queryFn: () => api.getCustomerOrders(customerId, brandId),
    enabled: !!customerId && !!brandId,
    refetchInterval: 60000,
    staleTime: 60000, // Cache for 1 minute
  });
}

export function useUpdateOrder() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ id, updates }: { id: string; updates: Partial<Order> }) =>
      api.updateOrder(id, updates),
    onSuccess: (_, variables) => {
      queryClient.invalidateQueries({
        queryKey: ['order', variables.id],
      });
      queryClient.invalidateQueries({
        queryKey: ['orders'],
      });
      invalidateOrderContext(queryClient);
    },
  });
}

// ================================
// Shipments / Logistics hooks
// ================================

// Statuses still in motion → poll for live tracking; terminal ones don't.
const TERMINAL_SHIPMENT_STATUSES = ['delivered', 'cancelled'];

export function useShipment(id: string) {
  return useQuery({
    queryKey: ['shipment', id],
    queryFn: () => api.getShipment(id),
    enabled: !!id,
  });
}

export function useShipments(opts?: { brand_id?: string; shipment_status?: string; limit?: number }) {
  return useQuery({
    queryKey: ['shipments', opts?.brand_id, opts?.shipment_status, opts?.limit],
    queryFn: () => api.listShipments(opts),
    refetchInterval: 60000, // tracking board: refresh every minute
  });
}

export function useReadyToShip(brandId?: string, createdHere = true) {
  return useQuery({
    queryKey: ['ready-to-ship', brandId, createdHere],
    queryFn: () => api.getReadyToShip(brandId, createdHere),
  });
}

export function useShipmentWallet() {
  return useQuery({
    queryKey: ['shipment-wallet'],
    queryFn: () => api.getShipmentWallet(),
    staleTime: 60000,
  });
}

export function useShipmentStats(brandId?: string) {
  return useQuery({
    queryKey: ['shipment-stats', brandId],
    queryFn: () => api.getShipmentStats(brandId),
    refetchInterval: 60000,
  });
}

// Invalidate everything a shipment mutation can touch (orders flip to SHIPPED, etc.)
function invalidateShipmentQueries(queryClient: ReturnType<typeof useQueryClient>) {
  queryClient.invalidateQueries({ queryKey: ['orders'] });
  invalidateOrderContext(queryClient);
  queryClient.invalidateQueries({ queryKey: ['order'] });
  queryClient.invalidateQueries({ queryKey: ['shipments'] });
  queryClient.invalidateQueries({ queryKey: ['shipment-stats'] });
  queryClient.invalidateQueries({ queryKey: ['ready-to-ship'] });
  queryClient.invalidateQueries({ queryKey: ['dashboard', 'orders', 'stats'] });
}

export function useCreateShipment() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (payload: Parameters<typeof api.createShipment>[0]) => api.createShipment(payload),
    onSuccess: () => invalidateShipmentQueries(queryClient),
  });
}

export function useShipmentAction(
  action: (id: string) => Promise<unknown>
) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => action(id),
    onSuccess: (_data, id) => {
      queryClient.invalidateQueries({ queryKey: ['shipment', id] });
      invalidateShipmentQueries(queryClient);
    },
  });
}

export function useScheduleShipmentPickup() {
  return useShipmentAction(api.scheduleShipmentPickup);
}
export function useCancelShipment() {
  return useShipmentAction(api.cancelShipment);
}
export function useRetryShipment() {
  return useShipmentAction(api.retryShipment);
}
export function useRefreshShipmentTracking() {
  return useShipmentAction(api.refreshShipmentTracking);
}

export function useGenerateShipmentDocuments() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: ({ id, opts }: { id: string; opts: { manifest?: boolean; invoice?: boolean; label?: boolean } }) =>
      api.generateShipmentDocuments(id, opts),
    onSuccess: (_data, variables) => {
      queryClient.invalidateQueries({ queryKey: ['shipment', variables.id] });
      invalidateShipmentQueries(queryClient);
    },
  });
}

// ---- Office label printing ----
export function usePrintLabel() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (id: string) => api.printShipmentLabel(id),
    onSuccess: (_data, id) => queryClient.invalidateQueries({ queryKey: ['print-jobs', id] }),
  });
}

export function usePrintLabelsBatch() {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (ids: string[]) => api.printShipmentLabelsBatch(ids),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: ['print-jobs'] }),
  });
}

export function usePrintJobs(shipmentId: string, enabled = true) {
  return useQuery({
    queryKey: ['print-jobs', shipmentId],
    queryFn: () => api.getShipmentPrintJobs(shipmentId),
    enabled: enabled && !!shipmentId,
    // Fetch once on mount; keep polling at 4s ONLY while a job is in flight,
    // so a long shipments list doesn't fire N continuous polls.
    refetchInterval: (query) => {
      const latest = query.state.data?.jobs?.[0];
      return latest && ['queued', 'claimed', 'printing'].includes(latest.status) ? 4000 : false;
    },
  });
}

export function usePrinterStatus() {
  return useQuery({
    queryKey: ['printer-status'],
    queryFn: () => api.getPrinterStatus(),
    refetchInterval: 30000,
    staleTime: 15000,
  });
}

export { TERMINAL_SHIPMENT_STATUSES };

// ================================
// Agent Conversions/Orders hooks
// ================================

export function useMyConversions(days = 30) {
  return useQuery({
    queryKey: ['my-conversions', days],
    queryFn: () => api.getMyConversions(days),
    refetchInterval: 30000, // Refresh every 30 seconds
  });
}

export function useMyOrderPerformance(days = 30) {
  return useQuery({
    queryKey: ['my-order-performance', days],
    queryFn: () => api.getMyOrderPerformance(days),
    refetchInterval: 30000,
  });
}

export function useAgentOrderPerformance(agentId: string, days = 30) {
  return useQuery({
    queryKey: ['agent-order-performance', agentId, days],
    queryFn: () => api.getAgentOrderPerformance(agentId, days),
    enabled: !!agentId,
    refetchInterval: 30000,
  });
}

// Tags hooks
export function useTagOptions() {
  return useQuery({
    queryKey: ['tags', 'options'],
    queryFn: api.getTagOptions,
    staleTime: 300000, // Cache for 5 minutes
  });
}

/**
 * Brands for the inbox filter / chips. Rarely changes — cache aggressively.
 */
export function useBrands() {
  return useQuery({
    queryKey: ['brands'],
    queryFn: api.getBrands,
    staleTime: 300000, // Cache for 5 minutes
  });
}

export function useUpdateConversationTags() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ conversationId, tags }: { conversationId: string; tags: string[] }) =>
      api.updateConversationTags(conversationId, tags),
    onSuccess: (_, variables) => {
      queryClient.invalidateQueries({ queryKey: ['conversation', variables.conversationId] });
      queryClient.invalidateQueries({ queryKey: ['conversations'] });
      queryClient.invalidateQueries({ queryKey: ['infinite-conversations'] });
      queryClient.invalidateQueries({ queryKey: ['my-conversations'] });
      queryClient.invalidateQueries({ queryKey: ['unassigned-conversations'] });
      queryClient.invalidateQueries({ queryKey: ['conversation-counts'] });
    },
  });
}

// Performance Tracking Hooks (rebuilt: brand/channel-aware, conversion-led)

const PERF_REFETCH = 60000;

// Admin hooks
export function useTeamOverview(f: api.PerfFilters = {}) {
  return useQuery({
    queryKey: ['performance', 'team-overview', f],
    queryFn: () => api.getTeamOverview(f),
    refetchInterval: PERF_REFETCH,
  });
}

export function useAllAgentsPerformance(
  f: api.PerfFilters = {},
  sortBy = 'advance_collected',
  order = 'desc'
) {
  return useQuery({
    queryKey: ['performance', 'all-agents', f, sortBy, order],
    queryFn: () => api.getAllAgentsPerformance(f, sortBy, order),
    refetchInterval: PERF_REFETCH,
  });
}

export function useAgentPerformance(agentId: string, f: api.PerfFilters = {}) {
  return useQuery({
    queryKey: ['performance', 'agent', agentId, f],
    queryFn: () => api.getAgentPerformanceById(agentId, f),
    enabled: !!agentId,
    refetchInterval: PERF_REFETCH,
  });
}

export function useAgentTrend(agentId: string, days = 30, f: api.PerfFilters = {}) {
  return useQuery({
    queryKey: ['performance', 'agent-trend', agentId, days, f],
    queryFn: () => api.getAgentTrendById(agentId, days, f),
    enabled: !!agentId,
    refetchInterval: PERF_REFETCH,
  });
}

export function usePerformanceLeaderboard(
  metric = 'advance_collected',
  f: api.PerfFilters = {},
  limit = 5
) {
  return useQuery({
    queryKey: ['performance', 'leaderboard', metric, f, limit],
    queryFn: () => api.getPerformanceLeaderboard(metric, f, limit),
    refetchInterval: PERF_REFETCH,
  });
}

export function useWaitingBacklog(f: api.PerfFilters = {}) {
  return useQuery({
    queryKey: ['performance', 'backlog', f.brandId, f.channel],
    queryFn: () => api.getWaitingBacklog(f),
    refetchInterval: PERF_REFETCH,
  });
}

export function usePerformanceTargets(agentId?: string) {
  return useQuery({
    queryKey: ['performance', 'targets', agentId],
    queryFn: () => api.getPerformanceTargets(agentId),
    staleTime: 300000, // Cache for 5 minutes
  });
}

export function useSetPerformanceTargets() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: api.setPerformanceTargets,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['performance', 'targets'] });
    },
  });
}

// Agent self-service hooks
export function useMyPerformance(f: api.PerfFilters = {}) {
  return useQuery({
    queryKey: ['performance', 'my-performance', f],
    queryFn: () => api.getMyPerformance(f),
    refetchInterval: PERF_REFETCH,
  });
}

export function useMyTrend(days = 30, f: api.PerfFilters = {}) {
  return useQuery({
    queryKey: ['performance', 'my-trend', days, f],
    queryFn: () => api.getMyTrend(days, f),
    refetchInterval: PERF_REFETCH,
  });
}

export function useMyTargets() {
  return useQuery({
    queryKey: ['performance', 'my-targets'],
    queryFn: api.getMyTargets,
    staleTime: 300000,
  });
}

export function useMyRanking(metric = 'advance_collected', f: api.PerfFilters = {}) {
  return useQuery({
    queryKey: ['performance', 'my-ranking', metric, f],
    queryFn: () => api.getMyRanking(metric, f),
    refetchInterval: PERF_REFETCH,
  });
}

// ================================
// Analytics (founder cockpit) hooks
// ================================
export function useAnalyticsOverview(f: api.PerfFilters = {}) {
  return useQuery({
    queryKey: ['analytics', 'overview', f],
    queryFn: () => api.getAnalyticsOverview(f),
    refetchInterval: 60000,
  });
}

export function useAnalyticsConversations(f: api.PerfFilters = {}) {
  return useQuery({
    queryKey: ['analytics', 'conversations', f],
    queryFn: () => api.getAnalyticsConversations(f),
    refetchInterval: 60000,
  });
}

export function useAnalyticsSales(f: api.PerfFilters = {}, trendMonths = 6) {
  return useQuery({
    queryKey: ['analytics', 'sales', f, trendMonths],
    queryFn: () => api.getAnalyticsSales(f, trendMonths),
    refetchInterval: 60000,
  });
}

// ================================
// Website Analytics hooks (admin-only, first-party storefront events)
// ================================
export function useWebsiteAnalyticsOverview(f: api.PerfFilters = {}) {
  return useQuery({
    queryKey: ['website-analytics', 'overview', f],
    queryFn: () => api.getWebsiteAnalyticsOverview(f),
    refetchInterval: 60000,
  });
}

export function useWebsiteAnalyticsTimeseries(f: api.PerfFilters = {}) {
  return useQuery({
    queryKey: ['website-analytics', 'timeseries', f],
    queryFn: () => api.getWebsiteAnalyticsTimeseries(f),
    refetchInterval: 60000,
  });
}

export function useWebsiteAnalyticsFunnel(f: api.PerfFilters = {}) {
  return useQuery({
    queryKey: ['website-analytics', 'funnel', f],
    queryFn: () => api.getWebsiteAnalyticsFunnel(f),
    refetchInterval: 60000,
  });
}

export function useWebsiteAnalyticsBreakdowns(f: api.PerfFilters = {}) {
  return useQuery({
    queryKey: ['website-analytics', 'breakdowns', f],
    queryFn: () => api.getWebsiteAnalyticsBreakdowns(f),
    refetchInterval: 60000,
  });
}

export function useWebsiteAnalyticsLive() {
  return useQuery({
    queryKey: ['website-analytics', 'live'],
    queryFn: () => api.getWebsiteAnalyticsLive(),
    refetchInterval: 15000, // "right now" tile — poll faster than the aggregates
  });
}

// ================================
// Products hooks
// ================================

export function useProducts(page = 1, activeOnly = true) {
  return useQuery({
    queryKey: ['products', page, activeOnly],
    queryFn: () => api.getProducts(page, activeOnly),
    staleTime: 60000, // Cache for 1 minute
  });
}

export function useProduct(id: string) {
  return useQuery({
    queryKey: ['product', id],
    queryFn: () => api.getProduct(id),
    enabled: !!id,
  });
}

export function useCreateProduct() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: api.createProduct,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['products'] });
    },
  });
}

export function useUpdateProduct() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ id, updates }: { id: string; updates: Partial<any> }) =>
      api.updateProduct(id, updates),
    onSuccess: (_, variables) => {
      queryClient.invalidateQueries({ queryKey: ['product', variables.id] });
      queryClient.invalidateQueries({ queryKey: ['products'] });
    },
  });
}

// ================================
// Enhanced Orders hooks
// ================================

export function useCreateOrder() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: api.createOrder,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['orders'] });
      invalidateOrderContext(queryClient);
      queryClient.invalidateQueries({ queryKey: ['dashboard', 'orders', 'stats'] });
    },
  });
}

export function useUpdateOrderStatus() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ id, status, trackingNumber }: { id: string; status: string; trackingNumber?: string }) =>
      api.updateOrderStatus(id, status, trackingNumber),
    onSuccess: (_, variables) => {
      queryClient.invalidateQueries({ queryKey: ['order', variables.id] });
      queryClient.invalidateQueries({ queryKey: ['orders'] });
      invalidateOrderContext(queryClient);
      queryClient.invalidateQueries({ queryKey: ['dashboard', 'orders', 'stats'] });
    },
  });
}

export function useRecordQrOrder() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: api.recordQrOrder,
    onSuccess: (data) => {
      queryClient.invalidateQueries({ queryKey: ['orders'] });
      invalidateOrderContext(queryClient);
      queryClient.invalidateQueries({ queryKey: ['dashboard', 'orders', 'stats'] });
      const customerId = data?.order?.customer_id;
      if (customerId) {
        queryClient.invalidateQueries({ queryKey: ['customer', customerId, 'orders'] });
      }
    },
  });
}

export function useVerifyOrderPayment() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (input: string | { id: string; proofId?: string }) => api.verifyOrderPayment(typeof input === 'string' ? input : input.id, typeof input === 'string' ? undefined : input.proofId),
    onSuccess: (_, input) => {
      const id = typeof input === 'string' ? input : input.id;
      queryClient.invalidateQueries({ queryKey: ['order', id] });
      queryClient.invalidateQueries({ queryKey: ['orders'] });
      invalidateOrderContext(queryClient);
      queryClient.invalidateQueries({ queryKey: ['dashboard', 'orders', 'stats'] });
    },
  });
}

export function useOrderTimeline(orderId: string) {
  return useQuery({
    queryKey: ['order', orderId, 'timeline'],
    queryFn: () => api.getOrderTimeline(orderId),
    enabled: !!orderId,
  });
}

export function useOrderAttachments(orderId: string) {
  return useQuery({
    queryKey: ['order', orderId, 'attachments'],
    queryFn: () => api.getOrderAttachments(orderId),
    enabled: !!orderId,
  });
}

// ================================
// Payments hooks
// ================================

export function useOrderPayments(orderId: string) {
  return useQuery({
    queryKey: ['order', orderId, 'payments'],
    queryFn: () => api.getOrderPayments(orderId),
    enabled: !!orderId,
  });
}

export function useCreateRazorpayOrder() {
  return useMutation({
    mutationFn: ({ orderId, amount }: { orderId: string; amount: number }) =>
      api.createRazorpayOrder(orderId, amount),
  });
}

export function useVerifyPayment() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ razorpayOrderId, razorpayPaymentId, razorpaySignature }: {
      razorpayOrderId: string;
      razorpayPaymentId: string;
      razorpaySignature: string;
    }) => api.verifyPayment(razorpayOrderId, razorpayPaymentId, razorpaySignature),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['orders'] });
      invalidateOrderContext(queryClient);
    },
  });
}

export function useRecordManualPayment() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ orderId, amount, method, reference, notes }: {
      orderId: string;
      amount: number;
      method: 'cod' | 'bank_transfer';
      reference?: string;
      notes?: string;
    }) => api.recordManualPayment(orderId, amount, method, reference, notes),
    onSuccess: (_, variables) => {
      queryClient.invalidateQueries({ queryKey: ['order', variables.orderId] });
      queryClient.invalidateQueries({ queryKey: ['order', variables.orderId, 'payments'] });
      queryClient.invalidateQueries({ queryKey: ['orders'] });
      invalidateOrderContext(queryClient);
    },
  });
}

// ================================
// Files hooks
// ================================

export function useUploadOrderFile() {
  return useMutation({
    mutationFn: ({ file, orderId }: { file: File; orderId?: string }) =>
      api.uploadOrderFile(file, orderId),
  });
}

export function useLinkFilesToOrder() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ orderId, attachmentIds }: { orderId: string; attachmentIds: string[] }) =>
      api.linkFilesToOrder(orderId, attachmentIds),
    onSuccess: (_, variables) => {
      queryClient.invalidateQueries({ queryKey: ['order', variables.orderId, 'attachments'] });
    },
  });
}

// ================================
// WhatsApp Payment hooks
// ================================

export function useWhatsAppPaymentCatalog() {
  return useQuery({
    queryKey: ['whatsapp-payments', 'catalog'],
    queryFn: api.getWhatsAppPaymentCatalog,
    staleTime: 300000, // Cache for 5 minutes
  });
}

export function useWhatsAppPaymentOrders(page = 1, status?: string) {
  return useQuery({
    queryKey: ['whatsapp-payments', 'orders', page, status],
    queryFn: () => api.getWhatsAppPaymentOrders(page, status),
    refetchInterval: 10000, // Poll every 10 seconds for status updates
  });
}

export function useCreateWhatsAppPaymentOrder() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: api.createWhatsAppPaymentOrder,
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['whatsapp-payments', 'orders'] });
      queryClient.invalidateQueries({ queryKey: ['orders'] });
      invalidateOrderContext(queryClient);
      queryClient.invalidateQueries({ queryKey: ['dashboard', 'orders', 'stats'] });
    },
  });
}

export function useResendWhatsAppPayment() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ orderId, expiryMinutes }: { orderId: string; expiryMinutes?: number }) =>
      api.resendWhatsAppPayment(orderId, expiryMinutes),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['whatsapp-payments', 'orders'] });
    },
  });
}

export function useCancelWhatsAppPaymentOrder() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ orderId, reason }: { orderId: string; reason?: string }) =>
      api.cancelWhatsAppPaymentOrder(orderId, reason),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['whatsapp-payments', 'orders'] });
      queryClient.invalidateQueries({ queryKey: ['orders'] });
      invalidateOrderContext(queryClient);
    },
  });
}

// ================================
// Real-Time Analytics Hooks
// ================================

export function useInboxMetrics(timeRangeHours = 24) {
  return useQuery({
    queryKey: ['analytics', 'inbox-metrics', timeRangeHours],
    queryFn: () => api.getInboxMetrics(timeRangeHours),
    refetchInterval: 30000, // Refresh every 30 seconds
    staleTime: 10000, // Consider stale after 10 seconds
  });
}

export function useHourlyVolume(hours = 24) {
  return useQuery({
    queryKey: ['analytics', 'hourly-volume', hours],
    queryFn: () => api.getHourlyVolume(hours),
    refetchInterval: 60000, // Refresh every minute
    staleTime: 30000,
  });
}

export function useInboxAgentsAnalytics(timeRangeHours = 24) {
  return useQuery({
    queryKey: ['analytics', 'inbox-agents', timeRangeHours],
    queryFn: () => api.getInboxAgentsAnalytics(timeRangeHours),
    refetchInterval: 60000, // Refresh every minute
    staleTime: 30000,
  });
}

// ================================
// Learning System Hooks
// ================================

export function useLearningOverview() {
  return useQuery({
    queryKey: ['learning', 'overview'],
    queryFn: api.getLearningOverview,
    refetchInterval: 60000, // Refresh every minute
    staleTime: 30000,
  });
}

export function usePromptVariants(params?: {
  limit?: number;
  offset?: number;
  activeOnly?: boolean;
}) {
  return useQuery({
    queryKey: ['learning', 'variants', params],
    queryFn: () => api.getPromptVariants(params),
    staleTime: 60000, // Cache for 1 minute
  });
}

export function usePatternPerformance(params?: {
  limit?: number;
  offset?: number;
  patternType?: string;
  minSuccessRate?: number;
  sortBy?: 'success_rate' | 'times_observed' | 'partial_reward_score';
  activeOnly?: boolean;
}) {
  return useQuery({
    queryKey: ['learning', 'patterns', params],
    queryFn: () => api.getPatternPerformance(params),
    staleTime: 60000,
  });
}

export function useLearningCycles(params?: {
  limit?: number;
  offset?: number;
  cycleType?: string;
  status?: string;
}) {
  return useQuery({
    queryKey: ['learning', 'cycles', params],
    queryFn: () => api.getLearningCycles(params),
    staleTime: 60000,
  });
}

export function usePatternTypeSummary() {
  return useQuery({
    queryKey: ['learning', 'pattern-types'],
    queryFn: api.getPatternTypeSummary,
    staleTime: 300000, // Cache for 5 minutes
  });
}

export function useConversionTrend(params?: { days?: number }) {
  return useQuery({
    queryKey: ['learning', 'conversion-trend', params],
    queryFn: () => api.getConversionTrend(params),
    refetchInterval: 60000, // Refresh every minute
    staleTime: 30000,
  });
}

export function useLearningHealth() {
  return useQuery({
    queryKey: ['learning', 'health'],
    queryFn: api.getLearningHealth,
    refetchInterval: 60000, // Refresh every minute
    staleTime: 30000,
  });
}

export function useTriggerLearningCycle() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (cycleType: 'manual' | 'triggered' = 'manual') =>
      api.triggerLearningCycle(cycleType),
    onSuccess: () => {
      // Invalidate all learning-related queries to refetch fresh data
      queryClient.invalidateQueries({ queryKey: ['learning'] });
    },
  });
}

// ============================================================================
// ULTRATHINK+ Hooks
// ============================================================================

/**
 * Get hard negatives for contrastive learning (Step 7)
 */
export function useHardNegatives(params?: {
  limit?: number;
  patternType?: string;
  failureType?: string;
  minPlausibility?: number;
}) {
  return useQuery({
    queryKey: ['learning', 'hard-negatives', params],
    queryFn: () => api.getHardNegatives(params),
    staleTime: 60000,
  });
}

/**
 * Get contrastive training pairs
 */
export function useContrastivePairs(params?: {
  limit?: number;
  patternType?: string;
  failureType?: string;
}) {
  return useQuery({
    queryKey: ['learning', 'contrastive-pairs', params],
    queryFn: () => api.getContrastivePairs(params),
    staleTime: 60000,
  });
}

/**
 * Get reasoning traces (Step 8)
 */
export function useReasoningTraces(params?: {
  limit?: number;
  patternId?: string;
  principle?: string;
  validatedOnly?: boolean;
}) {
  return useQuery({
    queryKey: ['learning', 'reasoning-traces', params],
    queryFn: () => api.getReasoningTraces(params),
    staleTime: 60000,
  });
}

/**
 * Validate a reasoning trace
 */
export function useValidateReasoningTrace() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: ({ traceId, validated }: { traceId: string; validated: boolean }) =>
      api.validateReasoningTrace(traceId, validated),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['learning', 'reasoning-traces'] });
    },
  });
}

/**
 * Get regional performance metrics
 */
export function useRegionalPerformance(days = 30) {
  return useQuery({
    queryKey: ['learning', 'regional', 'performance', days],
    queryFn: () => api.getRegionalPerformance(days),
    staleTime: 60000,
  });
}

/**
 * Get regional variants
 */
export function useRegionalVariants(region?: string) {
  return useQuery({
    queryKey: ['learning', 'regional', 'variants', region],
    queryFn: () => api.getRegionalVariants(region),
    staleTime: 60000,
  });
}

/**
 * Get all available regions
 */
export function useAllRegions() {
  return useQuery({
    queryKey: ['learning', 'regional', 'regions'],
    queryFn: api.getAllRegions,
    staleTime: 120000,
  });
}

/**
 * Create a regional variant
 */
export function useCreateRegionalVariant() {
  const queryClient = useQueryClient();

  return useMutation({
    mutationFn: (data: {
      prompt_version_id: string;
      variant_name: string;
      variant_content: string;
      regional_segment: string;
      description?: string;
      hypothesis?: string;
    }) => api.createRegionalVariant(data),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['learning', 'regional', 'variants'] });
    },
  });
}

// Refresh only active detail/history queries; list refresh already coalesces server events.
export function invalidateOrderContext(queryClient: ReturnType<typeof useQueryClient>) {
  queryClient.invalidateQueries({ queryKey: ['infinite-conversations'] });
  queryClient.invalidateQueries({ predicate: (query) =>
    (query.queryKey[0] === 'conversation' && query.queryKey.length === 2) ||
    (query.queryKey[0] === 'customer' && query.queryKey[2] === 'orders')
  });
}
