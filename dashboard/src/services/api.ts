import axios, { AxiosError } from 'axios';
import type {
  Customer,
  Conversation,
  Message,
  Order,
  DashboardStats,
  PaginatedResponse,
  Product,
  OrderCreate,
  OrderUpdate,
  Payment,
  Shipment,
  ShipmentPreview,
  ServiceabilityResponse,
  ReadyToShipResponse,
  WalletInfo,
  PrintJob,
  PrinterStatus,
  ShipmentStats,
} from '../types';
import { apiUrl, isDevelopment } from '../config';

// ===========================================
// API Client Configuration
// ===========================================
// IMPORTANT: No fallback URL. Configuration must be explicitly set.
// See frontend/src/config.ts for validation logic.

const api = axios.create({
  baseURL: apiUrl,
  // Enable sending cookies with cross-origin requests
  // Required for HTTP-only cookie authentication
  withCredentials: true,
  // Reasonable timeout to prevent hanging requests
  timeout: 30000,
});

// ===========================================
// Request Interceptor
// ===========================================
api.interceptors.request.use((config) => {
  // Don't set Content-Type for FormData - let browser set it with boundary
  if (config.data instanceof FormData) {
    // Remove Content-Type so browser auto-sets multipart/form-data with boundary
    delete config.headers['Content-Type'];
  } else if (!config.headers['Content-Type']) {
    // Default to JSON for non-FormData requests
    config.headers['Content-Type'] = 'application/json';
  }
  return config;
});

// ===========================================
// Response Interceptor - Error Handling
// ===========================================
// Single in-flight token refresh shared across concurrent 401s, so a burst of
// 401s triggers exactly one /auth/refresh instead of a stampede.
let refreshPromise: Promise<unknown> | null = null;

api.interceptors.response.use(
  (response) => {
    // Track rate limit headers if present
    const remaining = response.headers['x-ratelimit-remaining'];
    if (remaining && parseInt(remaining, 10) < 10) {
      if (isDevelopment) {
        console.warn(`[API] Approaching rate limit. Remaining: ${remaining}`);
      }
    }
    return response;
  },
  async (error: AxiosError) => {
    const original = error.config as
      | (NonNullable<AxiosError['config']> & { _retried?: boolean })
      | undefined;

    // Handle specific error cases
    if (error.response) {
      const { status, data } = error.response;
      const url = original?.url || '';
      const isAuthEndpoint =
        url.includes('/auth/login') ||
        url.includes('/auth/refresh') ||
        url.includes('/auth/logout');

      // 401 on a normal endpoint: try ONE silent token refresh + retry before
      // giving up. Only clear the session (→ login) if the refresh itself fails.
      // This stops a single transient / expired-by-a-moment request from logging
      // an agent out mid-shift. Concurrent 401s share one in-flight refresh.
      if (status === 401 && !isAuthEndpoint && original && !original._retried) {
        original._retried = true;
        try {
          if (!refreshPromise) {
            refreshPromise = api.post('/auth/refresh').finally(() => {
              refreshPromise = null;
            });
          }
          await refreshPromise;
          return api(original); // retry the original request with the refreshed cookie
        } catch {
          localStorage.removeItem('carboncraft_agent');
          window.dispatchEvent(new Event('auth:expired'));
          return Promise.reject(error);
        }
      }

      switch (status) {
        case 401: {
          // Reached here = an auth endpoint itself 401'd, or the refresh+retry
          // above was already attempted and failed.
          if (!isAuthEndpoint) {
            // Clear stored auth data — AuthContext will detect and redirect to login
            localStorage.removeItem('carboncraft_agent');
            // Dispatch event so AuthContext clears its React state
            window.dispatchEvent(new Event('auth:expired'));
          }
          if (isDevelopment) {
            console.error('[API] Unauthorized - session expired');
          }
          break;
        }

        case 403:
          // Forbidden - user doesn't have permission
          if (isDevelopment) {
            console.error('[API] Forbidden - insufficient permissions');
          }
          break;

        case 429:
          // Rate limited
          const retryAfter = error.response.headers['retry-after'];
          if (isDevelopment) {
            console.warn(`[API] Rate limited. Retry after: ${retryAfter || 60}s`);
          }
          // Could implement automatic retry with backoff here
          break;

        case 500:
        case 502:
        case 503:
        case 504:
          // Server errors
          if (isDevelopment) {
            console.error(`[API] Server error (${status}):`, data);
          }
          break;

        default:
          if (isDevelopment) {
            console.error(`[API] Error (${status}):`, data);
          }
      }
    } else if (error.request) {
      // Request was made but no response received (network error)
      if (isDevelopment) {
        console.error('[API] Network error - no response received');
      }
    }

    return Promise.reject(error);
  }
);

// Dashboard
export const getDashboardStats = async (): Promise<DashboardStats> => {
  const { data } = await api.get('/dashboard/stats');
  return data;
};

// Lead Distribution
export const getLeadDistribution = async () => {
  const { data } = await api.get('/dashboard/leads/distribution');
  return data;
};

// Card Type Performance
export const getCardTypePerformance = async () => {
  const { data } = await api.get('/dashboard/card-types/performance');
  return data;
};

// Conversation Metrics (for Analytics)
export const getConversationMetrics = async (days = 7) => {
  const { data } = await api.get(`/dashboard/conversations/metrics?days=${days}`);
  return data;
};

// Revenue Trend
export const getRevenueTrend = async (months = 6) => {
  const { data } = await api.get(`/dashboard/revenue/trend?months=${months}`);
  return data;
};

// Lifecycle Counts (for Inbox sidebar)
export const getLifecycleCounts = async () => {
  const { data } = await api.get('/dashboard/lifecycle/counts');
  return data;
};

// Order Stats (for Orders page)
export const getOrderStats = async () => {
  const { data } = await api.get('/dashboard/orders/stats');
  return data;
};

// Conversations

// One creative in the counts payload's ad breakdown.
export interface AdSlugCount {
  slug: string;
  count: number;
}

// Counts response type
export interface ConversationCounts {
  all: number;
  my: number;
  unassigned: number;
  ai_handling: number;
  human_handling: number;
  needs_escalation: number;
  window_active: number;
  window_expiring: number;
  replied_waiting: number;
  // Ad attribution (growth stack contract §2.3). Optional: absent on a backend
  // that predates the ad-referral migration, so every reader must default.
  ads?: number;
  ads_unassigned?: number;
  ad_slugs?: AdSlugCount[];
}

/**
 * Get conversation counts in a single query.
 * Use this instead of fetching all conversations just for badge counts.
 */
export const getConversationCounts = async (
  brandId?: string,
  channel?: string,
  source?: string,
  adSlug?: string
): Promise<ConversationCounts> => {
  const params = new URLSearchParams();
  if (brandId) params.append('brand_id', brandId);
  if (channel) params.append('channel', channel);
  // Acquisition scope, sent so the folder/window counts can follow the active
  // filter. The endpoint declares only brand_id/channel today (contract §2.3) and
  // ignores these, which is the safe default: `ads` / `ads_unassigned` /
  // `ad_slugs` are the source picker's OWN numbers and must never be narrowed by
  // them — that would erase the list you pick creatives from.
  if (source) params.append('source', source);
  if (adSlug) params.append('ad_slug', adSlug);
  const qs = params.toString();
  const { data } = await api.get(`/conversations/counts${qs ? `?${qs}` : ''}`);
  return data;
};

export interface ConversationQueryParams {
  page?: number;
  pageSize?: number;
  status?: string;
  search?: string;
  assignedTo?: 'me' | 'unassigned' | string;
}

export const getConversations = async (
  page = 1,
  status?: string,
  pageSize = 50,
  search?: string,
  assignedTo?: string,
  brandId?: string,
  channel?: string,
  /** 'ads' | 'organic' — first_ad_at IS NOT NULL / IS NULL (server-side). */
  source?: string,
  /** Narrow to one ad creative, e.g. 'ace-of-spades' (server-side). */
  adSlug?: string
): Promise<PaginatedResponse<Conversation>> => {
  const params = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  });
  if (status) params.append('status', status);
  if (search?.trim()) params.append('search', search.trim());
  if (assignedTo) params.append('assigned_to', assignedTo);
  if (brandId) params.append('brand_id', brandId);
  if (channel) params.append('channel', channel);
  if (source) params.append('source', source);
  if (adSlug) params.append('ad_slug', adSlug);
  const { data } = await api.get(`/conversations?${params}`);
  return data;
};

export interface Brand {
  id: string;
  slug: string;
  name: string;
  color: string;
  is_active?: boolean;
}

export const getBrands = async (): Promise<{ brands: Brand[] }> => {
  const { data } = await api.get('/brands');
  return data;
};

export const getConversation = async (id: string): Promise<Conversation> => {
  const { data } = await api.get(`/conversations/${id}`);
  return data;
};

export const getConversationMessages = async (
  conversationId: string,
  page = 1,
  pageSize = 50,
  sortOrder = 'desc',
  around?: string
): Promise<PaginatedResponse<Message>> => {
  const { data } = await api.get(`/conversations/${conversationId}/messages`, {
    params: { page, page_size: pageSize, sort_order: sortOrder, around },
  });
  return data;
};

// ===========================================
// Secure Media URLs
// ===========================================

export interface ConversationMediaUrls {
  conversation_id: string;
  urls: Record<string, string>;
  expires_in_seconds: number;
  generated_at: string;
}

/**
 * Get signed URLs for all media in a conversation.
 * These URLs include time-limited tokens for secure access.
 */
export const getConversationMediaUrls = async (
  conversationId: string,
  expiresIn = 3600
): Promise<ConversationMediaUrls> => {
  const { data } = await api.get(
    `/conversations/${conversationId}/media-urls?expires_in=${expiresIn}`
  );
  return data;
};

/**
 * Get the URL for a specific media message.
 * Uses the signed URL if available in the mediaUrls map.
 */
export const getMediaUrl = (
  messageId: string,
  mediaUrls?: Record<string, string>,
  variant: 'original' | 'preview' = 'original'
): string => {
  // If we have a signed URL, use it
  if (mediaUrls && mediaUrls[messageId]) {
    // Ensure the URL is absolute
    const signedUrl = mediaUrls[messageId];
    if (signedUrl.startsWith('/')) {
      return `${apiUrl.replace('/admin', '')}${signedUrl}${variant === 'preview' ? `${signedUrl.includes('?') ? '&' : '?'}variant=preview` : ''}`;
    }
    return `${signedUrl}${variant === 'preview' ? `${signedUrl.includes('?') ? '&' : '?'}variant=preview` : ''}`;
  }

  // Fallback to the legacy URL pattern (deprecated)
  return `${apiUrl}/conversations/media/${messageId}${variant === 'preview' ? '?variant=preview' : ''}`;
};

export const sendMessage = async (
  conversationId: string,
  content: string,
  replyToMessageId?: string
): Promise<Message> => {
  const payload: { content: string; reply_to_message_id?: string } = { content };
  if (replyToMessageId) {
    payload.reply_to_message_id = replyToMessageId;
  }
  const { data } = await api.post(`/conversations/${conversationId}/messages`, payload);
  return data;
};

export const sendCatalogue = async (
  conversationId: string
): Promise<Message> => {
  const { data } = await api.post(`/conversations/${conversationId}/send-catalogue`, {});
  return data;
};

export const uploadFile = async (
  conversationId: string,
  file: File,
  caption?: string
): Promise<Message> => {
  const formData = new FormData();
  formData.append('file', file);
  if (caption) {
    formData.append('caption', caption);
  }

  console.log('uploadFile called:', {
    conversationId,
    fileName: file.name,
    fileType: file.type,
    fileSize: file.size,
    formDataEntries: Array.from(formData.entries()).map(([k, v]) =>
      [k, v instanceof File ? `File: ${v.name}` : v]
    ),
  });

  // Note: Do NOT set Content-Type header manually for FormData
  // Axios will automatically set it with the correct boundary
  const { data } = await api.post(`/conversations/${conversationId}/upload`, formData);
  console.log('uploadFile response:', data);
  return data;
};

export const updateConversationStatus = async (
  id: string,
  status?: string,
  aiEnabled?: boolean,
  needsAttention?: boolean
): Promise<Conversation> => {
  const body: Record<string, any> = {};
  if (status !== undefined) body.status = status;
  if (aiEnabled !== undefined) body.ai_enabled = aiEnabled;
  if (needsAttention !== undefined) body.needs_attention = needsAttention;
  const { data } = await api.patch(`/conversations/${id}`, body);
  return data;
};

// My Conversations (assigned to current agent)
export const getMyConversations = async (
  page = 1,
  status?: string,
  pageSize = 100
): Promise<PaginatedResponse<Conversation>> => {
  const params = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  });
  if (status) params.append('status', status);
  const { data } = await api.get(`/conversations/agent/my-conversations?${params}`);
  return data;
};

// Unassigned Conversations
export const getUnassignedConversations = async (
  page = 1,
  pageSize = 100
): Promise<PaginatedResponse<Conversation>> => {
  const params = new URLSearchParams({
    page: String(page),
    page_size: String(pageSize),
  });
  const { data } = await api.get(`/conversations/agent/unassigned?${params}`);
  return data;
};

// Assign conversation to agent
export const assignConversation = async (
  conversationId: string,
  agentId: string
): Promise<any> => {
  const { data } = await api.post(`/conversations/${conversationId}/assign`, { agent_id: agentId });
  return data;
};

// Unassign conversation (return to pool)
export const unassignConversation = async (
  conversationId: string
): Promise<any> => {
  const { data } = await api.post(`/conversations/${conversationId}/unassign`);
  return data;
};

// Transfer conversation to another agent
export const transferConversation = async (
  conversationId: string,
  toAgentId: string,
  note?: string
): Promise<any> => {
  const { data } = await api.post(`/conversations/${conversationId}/transfer`, {
    to_agent_id: toAgentId,
    note,
  });
  return data;
};

// Get all agents (for assignment dropdown)
export const getAgents = async (): Promise<any> => {
  const { data } = await api.get('/auth/agents');
  return data;
};

// Customers
export const getCustomers = async (
  page = 1,
  status?: string,
  search?: string
): Promise<PaginatedResponse<Customer>> => {
  const params = new URLSearchParams({ page: String(page) });
  if (status) params.append('lead_status', status);
  if (search) params.append('search', search);
  const { data } = await api.get(`/customers?${params}`);
  return data;
};

export const getCustomer = async (id: string): Promise<Customer> => {
  const { data } = await api.get(`/customers/${id}`);
  return data;
};

export const updateCustomer = async (
  id: string,
  updates: Partial<Customer>
): Promise<Customer> => {
  const { data } = await api.patch(`/customers/${id}`, updates);
  return data;
};

// Orders
export const getOrders = async (
  page = 1,
  status?: string,
  needsVerification?: boolean,
  search?: string
): Promise<PaginatedResponse<Order>> => {
  const params = new URLSearchParams({ page: String(page) });
  if (status) params.append('status', status);
  if (needsVerification) params.append('needs_verification', 'true');
  if (search && search.trim()) params.append('search', search.trim());
  const { data } = await api.get(`/orders?${params}`);
  // Transform backend response (orders, per_page) to frontend format (items, page_size)
  return {
    items: data.orders || [],
    total: data.total || 0,
    page: data.page || 1,
    page_size: data.per_page || 20,
    total_pages: data.total_pages || 1,
  };
};

export const getOrder = async (id: string): Promise<Order> => {
  const { data } = await api.get(`/orders/${id}`);
  return data;
};

export interface CardEngravingDetails {
  name_on_card?: string | null;
  card_number?: string | null;
  expiry?: string | null;
  cvv?: string | null;
  front_code?: string | null;
  note?: string | null;
  submitted_at?: string | null;
}

// Reveal the decrypted card-engraving details (agent action; auth-gated server-side).
export const getOrderCardDetails = async (id: string): Promise<CardEngravingDetails> => {
  const { data } = await api.get(`/orders/${id}/card-details`);
  return data;
};

// Permanently delete the stored card-engraving details (manual purge).
export const deleteOrderCardDetails = async (id: string): Promise<void> => {
  await api.delete(`/orders/${id}/card-details`);
};

// Record an order paid by UPI/QR in chat (advance held for supervisor verification).
export interface QrOrderPayload {
  conversation_id: string;
  card_type: string;
  card_design?: string;
  service_type: string;
  total_amount: number;
  advance_amount: number;
  upi_ref?: string;
}

export const recordQrOrder = async (
  payload: QrOrderPayload
): Promise<{ success: boolean; order: Order; card_link_token: string; link_sent: boolean }> => {
  const { data } = await api.post('/orders/record-qr-order', payload);
  return data;
};

// Supervisor verifies a QR/UPI advance (after reviewing the payment screenshot).
export const verifyOrderPayment = async (id: string, proofId?: string): Promise<Order> => {
  const { data } = await api.post(`/orders/${id}/verify-payment`, proofId ? { proof_attachment_id: proofId } : undefined);
  return data;
};

export const updateOrder = async (
  id: string,
  updates: Partial<Order>
): Promise<Order> => {
  const { data } = await api.patch(`/orders/${id}`, updates);
  return data;
};

export const getCustomerOrders = async (customerId: string, brandId?: string): Promise<Order[]> => {
  const { data } = await api.get(`/customers/${customerId}/orders`, { params: { brand_id: brandId } });
  return data;
};

// ===========================================
// Shipments / Logistics (Shiprocket)
// ===========================================

export const previewShipment = async (orderIds: string[]): Promise<ShipmentPreview> => {
  const { data } = await api.post('/shipments/preview', { order_ids: orderIds });
  return data;
};

export const checkShipmentServiceability = async (
  orderIds: string[],
  opts?: { weight_kg?: number; length_cm?: number; breadth_cm?: number; height_cm?: number }
): Promise<ServiceabilityResponse> => {
  const { data } = await api.post('/shipments/serviceability', { order_ids: orderIds, ...opts });
  return data;
};

export const createShipment = async (payload: {
  order_ids: string[];
  weight_kg: number;
  courier_id?: number;
  length_cm?: number;
  breadth_cm?: number;
  height_cm?: number;
  idempotency_key?: string;
}): Promise<Shipment> => {
  const { data } = await api.post('/shipments', payload);
  return data;
};

export const getShipment = async (id: string): Promise<Shipment> => {
  const { data } = await api.get(`/shipments/${id}`);
  return data;
};

export const listShipments = async (
  opts?: { brand_id?: string; shipment_status?: string; limit?: number }
): Promise<{ shipments: Shipment[]; total: number }> => {
  const params = new URLSearchParams();
  if (opts?.brand_id) params.append('brand_id', opts.brand_id);
  if (opts?.shipment_status) params.append('shipment_status', opts.shipment_status);
  if (opts?.limit) params.append('limit', String(opts.limit));
  const { data } = await api.get(`/shipments?${params}`);
  return data;
};

export const scheduleShipmentPickup = async (id: string): Promise<Shipment> => {
  const { data } = await api.post(`/shipments/${id}/pickup`);
  return data;
};

export const generateShipmentDocuments = async (
  id: string,
  opts: { manifest?: boolean; invoice?: boolean; label?: boolean }
): Promise<Shipment> => {
  const { data } = await api.post(`/shipments/${id}/documents`, opts);
  return data;
};

export const cancelShipment = async (id: string): Promise<Shipment> => {
  const { data } = await api.post(`/shipments/${id}/cancel`);
  return data;
};

export const retryShipment = async (id: string): Promise<Shipment> => {
  const { data } = await api.post(`/shipments/${id}/retry`);
  return data;
};

export const refreshShipmentTracking = async (id: string): Promise<Shipment> => {
  const { data } = await api.post(`/shipments/${id}/refresh-tracking`);
  return data;
};

export const getReadyToShip = async (brandId?: string, createdHere = true): Promise<ReadyToShipResponse> => {
  const params = new URLSearchParams();
  if (brandId) params.append('brand_id', brandId);
  params.append('created_here', String(createdHere));
  const { data } = await api.get(`/shipments/ready-to-ship?${params}`);
  return data;
};

export const getShipmentWallet = async (): Promise<WalletInfo> => {
  const { data } = await api.get('/shipments/wallet');
  return data;
};

// ---- Office label printing ----
export const printShipmentLabel = async (id: string): Promise<PrintJob> => {
  const { data } = await api.post(`/shipments/${id}/print`);
  return data;
};

export const printShipmentLabelsBatch = async (
  shipmentIds: string[]
): Promise<{ created: PrintJob[]; errors: { shipment_id: string; detail: string }[] }> => {
  const { data } = await api.post('/shipments/print-batch', { shipment_ids: shipmentIds });
  return data;
};

export const getShipmentPrintJobs = async (id: string): Promise<{ jobs: PrintJob[] }> => {
  const { data } = await api.get(`/shipments/${id}/print-jobs`);
  return data;
};

export const getPrinterStatus = async (): Promise<PrinterStatus> => {
  const { data } = await api.get('/shipments/printer-status');
  return data;
};

export const getShipmentStats = async (brandId?: string): Promise<ShipmentStats> => {
  const params = new URLSearchParams();
  if (brandId) params.append('brand_id', brandId);
  const qs = params.toString();
  const { data } = await api.get(`/shipments/stats${qs ? `?${qs}` : ''}`);
  return data;
};

// Agent Performance Stats
export interface AgentPerformanceStats {
  conversations_today: number;
  conversations_this_week: number;
  conversations_this_month: number;
  messages_sent_today: number;
  messages_sent_this_week: number;
  avg_response_time_minutes: number;
  active_conversations: number;
  resolved_today: number;
  resolved_this_week: number;
  customer_satisfaction: number;
  ai_handoffs: number;
}

export interface AgentActivityItem {
  type: string;
  description: string;
  timestamp: string;
  conversation_id?: string;
  customer_name?: string;
}

export interface DailyPerformance {
  date: string;
  conversations: number;
  messages_sent: number;
  avg_response_time: number;
}

export const getAgentStats = async (): Promise<AgentPerformanceStats> => {
  const { data } = await api.get('/dashboard/agent/stats');
  return data;
};

export const getAgentActivity = async (limit = 10): Promise<{ activities: AgentActivityItem[] }> => {
  const { data } = await api.get(`/dashboard/agent/activity?limit=${limit}`);
  return data;
};

export const getAgentPerformanceTrend = async (days = 7): Promise<DailyPerformance[]> => {
  const { data } = await api.get(`/dashboard/agent/performance-trend?days=${days}`);
  return data;
};

// Tags
export interface Tag {
  id: string;
  name: string;
  label: string;
  emoji: string | null;
  color: string;
  is_active: boolean;
  created_at: string | null;
}

export interface TagOptionsResponse {
  tags: Tag[];
}

export interface TagCreateRequest {
  name: string;
  label: string;
  emoji?: string;
  color?: string;
}

export interface TagUpdateRequest {
  label?: string;
  emoji?: string;
  color?: string;
}

export const getTagOptions = async (): Promise<TagOptionsResponse> => {
  const { data } = await api.get('/conversations/tags/options');
  return data;
};

// Admin Tag Management
export const getTags = async (includeInactive = false): Promise<{ tags: Tag[] }> => {
  const { data } = await api.get(`/tags${includeInactive ? '?include_inactive=true' : ''}`);
  return data;
};

export const createTag = async (tag: TagCreateRequest): Promise<Tag> => {
  const { data } = await api.post('/tags', tag);
  return data;
};

export const updateTag = async (tagId: string, update: TagUpdateRequest): Promise<Tag> => {
  const { data } = await api.put(`/tags/${tagId}`, update);
  return data;
};

export const deleteTag = async (tagId: string): Promise<void> => {
  await api.delete(`/tags/${tagId}`);
};

export const restoreTag = async (tagId: string): Promise<Tag> => {
  const { data } = await api.post(`/tags/${tagId}/restore`);
  return data;
};

export const updateConversationTags = async (
  conversationId: string,
  tags: string[]
): Promise<Conversation> => {
  const { data } = await api.put(`/conversations/${conversationId}/tags`, { tags });
  return data;
};

// Performance Tracking API

// ---- Team Performance (rebuilt: conversion & advance-led, brand/channel-aware) ----

/** Optional brand/channel slice applied to most performance queries. */
export interface PerfFilters {
  startDate?: string;
  endDate?: string;
  brandId?: string;
  channel?: string; // 'whatsapp' | 'instagram'
}

function perfParams(f: PerfFilters = {}, extra: Record<string, string> = {}): string {
  const p = new URLSearchParams();
  if (f.startDate) p.append('start_date', f.startDate);
  if (f.endDate) p.append('end_date', f.endDate);
  if (f.brandId) p.append('brand_id', f.brandId);
  if (f.channel) p.append('channel', f.channel);
  for (const [k, v] of Object.entries(extra)) p.append(k, v);
  return p.toString();
}

export type AgentTier = 'top_performer' | 'on_track' | 'needs_coaching' | string;

export interface PerfAgentMeta {
  id: string;
  name: string;
  email: string;
  role: string;
  avatar_url: string | null;
  is_online: boolean;
  last_seen_at: string | null;
}

export interface AgentPerfRow {
  agent: PerfAgentMeta;
  rank: number;
  conversations_handled: number;
  messages_sent: number;
  new_chats_engaged: number;
  avg_first_response_seconds: number | null;
  avg_first_response_formatted: string;
  avg_response_seconds: number | null;
  avg_response_formatted: string;
  orders_created: number;
  paid_orders: number;
  conversion_rate: number;
  advance_collected: number;
  revenue_collected: number;
  total_order_value: number;
  avg_order_value: number;
  score: number;
  tier: AgentTier;
  target_achievement: { conversations: number; conversions: number; first_response: number | null };
  // detail-only enrichments
  funnel?: { conversations_handled: number; orders_created: number; advance_paid: number; fully_paid: number };
  brand_channel_mix?: { brand: string; channel: string; conversations: number }[];
  targets?: PerformanceTargets;
  total_agents?: number;
  period?: { start_date: string; end_date: string };
}

export interface WaitingBacklog {
  count: number;
  oldest_minutes: number;
}

export interface TeamOverview {
  period: { start_date: string; end_date: string };
  filters: { brand_id: string | null; channel: string | null };
  active_agents: number;
  online_agents: number;
  conversations_handled: number;
  messages_sent: number;
  new_chats_engaged: number;
  avg_first_response_seconds: number | null;
  avg_first_response_formatted: string;
  orders_created: number;
  paid_orders: number;
  conversion_rate: number;
  advance_collected: number;
  revenue_collected: number;
  waiting_backlog: WaitingBacklog;
  top_performer: { id: string; name: string; advance_collected: number; conversion_rate: number; score: number } | null;
}

export interface PerformanceTargets {
  id?: string | null;
  agent_id?: string | null;
  daily_conversations_target: number;
  daily_messages_target: number;
  daily_resolutions_target: number;
  target_first_response_seconds: number;
  target_avg_response_seconds: number;
  target_resolution_rate: number;
  target_satisfaction: number;
  daily_conversions_target: number;
}

export interface AgentTrendPoint {
  date: string;
  messages_sent: number;
  conversations_handled: number;
  orders_created: number;
  paid_orders: number;
  advance_collected: number;
}

export interface RankingData {
  rank: number | null;
  total_agents: number;
  metric: string;
  my_metrics: {
    conversations_handled: number;
    messages_sent: number;
    conversion_rate: number;
    advance_collected: number;
    score: number;
    tier: AgentTier;
  };
  percentile: number;
}

export const getTeamOverview = async (f: PerfFilters = {}): Promise<TeamOverview> => {
  const { data } = await api.get(`/performance/overview?${perfParams(f)}`);
  return data;
};

export const getAllAgentsPerformance = async (
  f: PerfFilters = {},
  sortBy = 'advance_collected',
  order = 'desc'
): Promise<AgentPerfRow[]> => {
  const { data } = await api.get(`/performance/agents?${perfParams(f, { sort_by: sortBy, order })}`);
  return data;
};

export const getAgentPerformanceById = async (agentId: string, f: PerfFilters = {}): Promise<AgentPerfRow> => {
  const { data } = await api.get(`/performance/agents/${agentId}?${perfParams(f)}`);
  return data;
};

export const getAgentTrendById = async (agentId: string, days = 30, f: PerfFilters = {}): Promise<AgentTrendPoint[]> => {
  const { data } = await api.get(`/performance/agents/${agentId}/trend?${perfParams(f, { days: String(days) })}`);
  return data;
};

export const getPerformanceLeaderboard = async (
  metric = 'advance_collected',
  f: PerfFilters = {},
  limit = 5
): Promise<AgentPerfRow[]> => {
  const { data } = await api.get(`/performance/leaderboard?${perfParams(f, { metric, limit: String(limit) })}`);
  return data;
};

export const getWaitingBacklog = async (f: PerfFilters = {}): Promise<WaitingBacklog> => {
  const { data } = await api.get(`/performance/backlog?${perfParams({ brandId: f.brandId, channel: f.channel })}`);
  return data;
};

export const getPerformanceTargets = async (agentId?: string): Promise<PerformanceTargets> => {
  const params = agentId ? `?agent_id=${agentId}` : '';
  const { data } = await api.get(`/performance/targets${params}`);
  return data;
};

export const setPerformanceTargets = async (
  targets: Partial<PerformanceTargets> & { agent_id?: string }
): Promise<{ message: string; target_id: string }> => {
  const { data } = await api.post('/performance/targets', targets);
  return data;
};

// Agent self-service
export const getMyPerformance = async (f: PerfFilters = {}): Promise<AgentPerfRow> => {
  const { data } = await api.get(`/performance/my-performance?${perfParams(f)}`);
  return data;
};

export const getMyTrend = async (days = 30, f: PerfFilters = {}): Promise<AgentTrendPoint[]> => {
  const { data } = await api.get(`/performance/my-trend?${perfParams(f, { days: String(days) })}`);
  return data;
};

export const getMyTargets = async (): Promise<PerformanceTargets> => {
  const { data } = await api.get('/performance/my-targets');
  return data;
};

export const getMyRanking = async (metric = 'advance_collected', f: PerfFilters = {}): Promise<RankingData> => {
  const { data } = await api.get(`/performance/my-ranking?${perfParams(f, { metric })}`);
  return data;
};

// ================================
// Analytics API (founder cockpit) — reuses PerfFilters {brandId, channel, startDate, endDate}
// ================================

export interface MetricDelta {
  value: number;
  delta: number | null; // % change vs previous equal period
}

export interface AnalyticsOverview {
  period: { start_date: string; end_date: string };
  filters: { brand_id: string | null; channel: string | null };
  conversations: MetricDelta;
  customers_engaged: MetricDelta;
  orders: MetricDelta;
  conversion_rate: MetricDelta;
  cash_collected: MetricDelta;
  booked_revenue: MetricDelta;
  waiting_backlog: { count: number; oldest_minutes: number };
}

export interface ChannelHealth {
  total: number;
  attended: number;
  unreplied: number;
  avg_first_response_seconds: number | null;
  avg_first_response_formatted: string;
  waiting: number;
}

export interface AnalyticsConversations {
  period: { start_date: string; end_date: string };
  channels: { whatsapp: ChannelHealth; instagram: ChannelHealth };
  brand_channel: { brand: string; channel: string; total: number }[];
  activity: { date: string; whatsapp: number; instagram: number }[];
  peak_hours: { hour: number; whatsapp: number; instagram: number }[];
}

export interface AnalyticsSales {
  period: { start_date: string; end_date: string };
  funnel: { created: number; advance_paid: number; fully_paid: number };
  aov: number;
  booked_revenue: number;
  collected_by_type: { type: string; amount: number; count: number }[];
  collected_by_method: { method: string; amount: number; count: number }[];
  by_status: { status: string; count: number }[];
  by_source: { source: string; count: number }[];
  aov_by_brand: { brand: string; aov: number; orders: number }[];
  verification_queue: number;
  trend: { month: string; booked: number; collected: number }[];
}

export const getAnalyticsOverview = async (f: PerfFilters = {}): Promise<AnalyticsOverview> => {
  const { data } = await api.get(`/analytics/overview?${perfParams(f)}`);
  return data;
};

export const getAnalyticsConversations = async (f: PerfFilters = {}): Promise<AnalyticsConversations> => {
  const { data } = await api.get(`/analytics/conversations?${perfParams(f)}`);
  return data;
};

export const getAnalyticsSales = async (f: PerfFilters = {}, trendMonths = 6): Promise<AnalyticsSales> => {
  const { data } = await api.get(`/analytics/sales?${perfParams(f, { trend_months: String(trendMonths) })}`);
  return data;
};

// ================================
// Website Analytics API (admin-only, first-party storefront events)
// ================================

export interface WebsiteAnalyticsOverview {
  period: { start_date: string; end_date: string };
  cards: {
    visitors: MetricDelta;
    sessions: MetricDelta;
    pageviews: MetricDelta;
    bounce_rate: MetricDelta;
    avg_session_seconds: MetricDelta;
    conversion_rate: MetricDelta;
    paid_orders: MetricDelta;
    collected: MetricDelta;
  };
  extras: { reserve_sessions: number; whatsapp_sessions: number; advance_collected: number };
}

export interface WebsiteAnalyticsTimeseries {
  period: { start_date: string; end_date: string };
  series: { date: string; visitors: number; sessions: number; pageviews: number }[];
}

export interface WebsiteFunnelStep {
  key: string;
  label: string;
  count: number;
  pct_of_total: number;
  pct_of_prev: number;
}

export interface WebsiteAnalyticsFunnel {
  period: { start_date: string; end_date: string };
  steps: WebsiteFunnelStep[];
  custom_branch: { book_click_sessions: number; booked_sessions: number; paid_custom_orders: number };
  paid_sessions_beacon: number;
}

export interface WebsiteAnalyticsBreakdowns {
  period: { start_date: string; end_date: string };
  top_pages: { path: string; views: number; sessions: number }[];
  entry_pages: { path: string; sessions: number }[];
  exit_pages: { path: string; sessions: number }[];
  sources: { source: string; sessions: number }[];
  campaigns: { campaign: string; sessions: number; reserve_sessions: number }[];
  countries: { country: string; visitors: number; sessions: number }[];
  buyer_states: { state: string; orders: number; collected: number }[];
  devices: { device: string; sessions: number }[];
  browsers: { browser: string; sessions: number }[];
  design_conversion: { slug: string; viewers: number; reservers: number }[];
}

export const getWebsiteAnalyticsOverview = async (f: PerfFilters = {}): Promise<WebsiteAnalyticsOverview> => {
  const { data } = await api.get(`/website-analytics/overview?${perfParams(f)}`);
  return data;
};

export const getWebsiteAnalyticsTimeseries = async (f: PerfFilters = {}): Promise<WebsiteAnalyticsTimeseries> => {
  const { data } = await api.get(`/website-analytics/timeseries?${perfParams(f)}`);
  return data;
};

export const getWebsiteAnalyticsFunnel = async (f: PerfFilters = {}): Promise<WebsiteAnalyticsFunnel> => {
  const { data } = await api.get(`/website-analytics/funnel?${perfParams(f)}`);
  return data;
};

export const getWebsiteAnalyticsBreakdowns = async (f: PerfFilters = {}): Promise<WebsiteAnalyticsBreakdowns> => {
  const { data } = await api.get(`/website-analytics/breakdowns?${perfParams(f)}`);
  return data;
};

export const getWebsiteAnalyticsLive = async (): Promise<{ active_sessions: number }> => {
  const { data } = await api.get('/website-analytics/live');
  return data;
};

// ================================
// Products API
// ================================

export const getProducts = async (
  page = 1,
  activeOnly = true
): Promise<PaginatedResponse<Product>> => {
  const params = new URLSearchParams({ page: String(page) });
  if (activeOnly) params.append('active_only', 'true');
  const { data } = await api.get(`/products?${params}`);
  return data;
};

export const getProduct = async (id: string): Promise<Product> => {
  const { data } = await api.get(`/products/${id}`);
  return data;
};

export const createProduct = async (product: Omit<Product, 'id' | 'created_at' | 'updated_at'>): Promise<Product> => {
  const { data } = await api.post('/products', product);
  return data;
};

export const updateProduct = async (
  id: string,
  updates: Partial<Product>
): Promise<Product> => {
  const { data } = await api.patch(`/products/${id}`, updates);
  return data;
};

// ================================
// Enhanced Orders API
// ================================

export const createOrder = async (order: OrderCreate): Promise<Order> => {
  const { data } = await api.post('/orders', order);
  return data;
};

export const updateOrderStatus = async (
  id: string,
  status: string,
  trackingNumber?: string
): Promise<Order> => {
  const payload: { status: string; tracking_number?: string } = { status };
  if (trackingNumber) payload.tracking_number = trackingNumber;
  const { data } = await api.patch(`/orders/${id}/status`, payload);
  return data;
};

export const getOrderTimeline = async (id: string): Promise<any[]> => {
  const { data } = await api.get(`/orders/${id}/timeline`);
  return data;
};

export const getOrderAttachments = async (id: string): Promise<any[]> => {
  const { data } = await api.get(`/files/order/${id}`);
  return data;
};

export const getOrderAttachmentBlob = async (id: string, signal?: AbortSignal): Promise<Blob> => {
  const { data } = await api.get(`/files/${id}/download`, { responseType: 'blob', signal });
  return data;
};

export const reviewRecordedPaymentProof = async (orderId: string, attachmentId: string) => {
  const { data } = await api.post(`/orders/${orderId}/payment-proofs/${attachmentId}/review`);
  return data;
};

// ================================
// Agent Conversions & Performance API
// ================================

export interface AgentOrderPerformance {
  agent_id: string;
  agent_name: string;
  period_days: number;
  metrics: {
    total_orders_created: number;
    paid_orders: number;
    cancelled_orders: number;
    flagged_orders: number;
    conversion_rate: number;
    cancellation_rate: number;
    total_revenue: number;
    paid_revenue: number;
  };
}

export const getMyConversions = async (days: number = 30): Promise<Order[]> => {
  const { data } = await api.get(`/orders/my-conversions?days=${days}`);
  return data;
};

export const getMyOrderPerformance = async (days: number = 30): Promise<AgentOrderPerformance> => {
  const { data } = await api.get(`/orders/my-performance?days=${days}`);
  return data;
};

export const getAgentOrderPerformance = async (agentId: string, days: number = 30): Promise<AgentOrderPerformance> => {
  const { data } = await api.get(`/orders/agent/${agentId}/performance?days=${days}`);
  return data;
};

// ================================
// Payments API
// ================================

export const getOrderPayments = async (orderId: string): Promise<Payment[]> => {
  const { data } = await api.get(`/payments/order/${orderId}`);
  return data;
};

export const createRazorpayOrder = async (
  orderId: string,
  amount: number
): Promise<{ razorpay_order_id: string; amount: number; currency: string }> => {
  const { data } = await api.post('/payments/create-razorpay-order', {
    order_id: orderId,
    amount,
  });
  return data;
};

export const verifyPayment = async (
  razorpayOrderId: string,
  razorpayPaymentId: string,
  razorpaySignature: string
): Promise<Payment> => {
  const { data } = await api.post('/payments/verify', {
    razorpay_order_id: razorpayOrderId,
    razorpay_payment_id: razorpayPaymentId,
    razorpay_signature: razorpaySignature,
  });
  return data;
};

export const recordManualPayment = async (
  orderId: string,
  amount: number,
  method: 'cod' | 'bank_transfer',
  reference?: string,
  notes?: string
): Promise<Payment> => {
  const endpoint = method === 'cod' ? '/payments/cod' : '/payments/bank-transfer';
  const { data } = await api.post(endpoint, {
    order_id: orderId,
    amount,
    reference,
    notes,
  });
  return data;
};

// ================================
// Files API
// ================================

export const uploadOrderFile = async (
  file: File,
  orderId?: string
): Promise<{ id: string; file_url: string; file_name: string }> => {
  const formData = new FormData();
  formData.append('file', file);
  if (orderId) formData.append('order_id', orderId);

  const { data } = await api.post('/files/upload', formData);
  return data;
};

export const linkFilesToOrder = async (
  orderId: string,
  attachmentIds: string[]
): Promise<{ linked_count: number }> => {
  const { data } = await api.post('/files/link-to-order', {
    order_id: orderId,
    attachment_ids: attachmentIds,
  });
  return data;
};

// ================================
// WhatsApp Payment API
// ================================

export interface WhatsAppPaymentProduct {
  key: string;
  id: string;
  name: string;
  base_price: number;
}

export interface WhatsAppPaymentCatalog {
  products: WhatsAppPaymentProduct[];
  expiry_options: Array<{ value: number; label: string }>;
}

export interface CreateWhatsAppPaymentRequest {
  customer_phone: string;
  customer_name: string;
  amount: number;
  product_type: string;
  description?: string;
  expiry_minutes?: number;
}

export interface WhatsAppPaymentOrder {
  id: string;
  order_number: string;
  customer_name: string;
  customer_phone: string;
  amount: number;
  product: string;
  status: string;
  payment_status: string;
  created_at: string;
  reference_id?: string;
}

export interface WhatsAppPaymentOrderResponse {
  success: boolean;
  order_id: string;
  order_number: string;
  reference_id: string;
  whatsapp_message_id?: string;
  status: string;
  amount?: number;
  currency?: string;
  product?: string;
  customer_phone?: string;
  customer_name?: string;
  expires_at?: string;
  payment_id?: string;
}

export interface WhatsAppPaymentOrderListResponse {
  orders: WhatsAppPaymentOrder[];
  total: number;
  page: number;
  per_page: number;
  total_pages: number;
}

export const getWhatsAppPaymentCatalog = async (): Promise<WhatsAppPaymentCatalog> => {
  const { data } = await api.get('/whatsapp-payments/catalog');
  return data;
};

export const getWhatsAppPaymentOrders = async (
  page = 1,
  status?: string
): Promise<WhatsAppPaymentOrderListResponse> => {
  const params = new URLSearchParams({ page: String(page) });
  if (status) params.append('status', status);
  const { data } = await api.get(`/whatsapp-payments?${params}`);
  return data;
};

export const createWhatsAppPaymentOrder = async (
  request: CreateWhatsAppPaymentRequest
): Promise<WhatsAppPaymentOrderResponse> => {
  const { data } = await api.post('/whatsapp-payments/create', request);
  return data;
};

export const resendWhatsAppPayment = async (
  orderId: string,
  expiryMinutes = 60
): Promise<WhatsAppPaymentOrderResponse> => {
  const { data } = await api.post(`/whatsapp-payments/${orderId}/resend`, {
    expiry_minutes: expiryMinutes,
  });
  return data;
};

export const cancelWhatsAppPaymentOrder = async (
  orderId: string,
  reason?: string
): Promise<WhatsAppPaymentOrderResponse> => {
  const { data } = await api.post(`/whatsapp-payments/${orderId}/cancel`, {
    reason,
  });
  return data;
};

// ================================
// Real-Time Analytics
// ================================

export interface InboxMetrics {
  total_active: number;
  unread_count: number;
  ai_handling: number;
  human_handling: number;
  avg_response_time_seconds: number;
  messages_today: number;
  conversations_today: number;
  ai_resolution_rate: number;
}

export interface HourlyVolume {
  hour: string;
  count: number;
}

export interface AgentPerformanceMetrics {
  agent_id: string;
  agent_name: string;
  conversations_handled: number;
  messages_sent: number;
  avg_response_time_seconds: number;
  resolution_rate: number;
}

export const getInboxMetrics = async (
  timeRangeHours = 24
): Promise<InboxMetrics> => {
  const { data } = await api.get('/analytics/inbox-metrics', {
    params: { time_range_hours: timeRangeHours },
  });
  return data;
};

export const getHourlyVolume = async (
  hours = 24
): Promise<HourlyVolume[]> => {
  const { data } = await api.get('/analytics/hourly-volume', {
    params: { hours },
  });
  return data;
};

export const getInboxAgentsAnalytics = async (
  timeRangeHours = 24
): Promise<AgentPerformanceMetrics[]> => {
  const { data } = await api.get('/analytics/agent-performance', {
    params: { time_range_hours: timeRangeHours },
  });
  return data;
};

// ================================
// Settings API
// ================================

export interface SystemSettings {
  ai: {
    enabled: boolean;
    model: string;
    temperature: number;
    max_tokens: number;
    confidence_threshold: number;
    escalation_keywords: string[];
  };
  business_hours: {
    enabled: boolean;
    start: string | null;
    end: string | null;
    days: number[];
    after_hours_message: string | null;
  };
  greetings: {
    welcome_enabled: boolean;
    welcome_message: string | null;
    returning_message: string | null;
  };
  response: {
    typing_indicator_enabled: boolean;
    typing_delay_ms: number;
    response_delay_ms: number;
  };
  lead_scoring: {
    enabled: boolean;
    hot_threshold: number;
    warm_threshold: number;
    decay_enabled: boolean;
    decay_hours: number;
  };
  notifications: {
    email_enabled: boolean;
    email: string | null;
    slack_enabled: boolean;
    slack_webhook_url: string | null;
  };
  updated_at: string | null;
}

export interface AIStatus {
  ai_enabled: boolean;
  within_business_hours: boolean;
  effective_status: boolean;
  model: string;
}

export const getSettings = async (): Promise<SystemSettings> => {
  const { data } = await api.get('/settings');
  return data;
};

export const updateSettings = async (
  settings: Partial<{
    ai?: Partial<SystemSettings['ai']>;
    business_hours?: Partial<SystemSettings['business_hours']>;
    greetings?: Partial<SystemSettings['greetings']>;
    response?: Partial<SystemSettings['response']>;
    lead_scoring?: Partial<SystemSettings['lead_scoring']>;
    notifications?: Partial<SystemSettings['notifications']>;
  }>
): Promise<SystemSettings> => {
  const { data } = await api.put('/settings', settings);
  return data;
};

export const updateAISettings = async (
  settings: Partial<SystemSettings['ai']>
): Promise<SystemSettings> => {
  const { data } = await api.patch('/settings/ai', settings);
  return data;
};

export const updateBusinessHours = async (
  settings: Partial<SystemSettings['business_hours']>
): Promise<SystemSettings> => {
  const { data } = await api.patch('/settings/business-hours', settings);
  return data;
};

export const updateGreetings = async (
  settings: Partial<SystemSettings['greetings']>
): Promise<SystemSettings> => {
  const { data } = await api.patch('/settings/greetings', settings);
  return data;
};

export const updateLeadScoring = async (
  settings: Partial<SystemSettings['lead_scoring']>
): Promise<SystemSettings> => {
  const { data } = await api.patch('/settings/lead-scoring', settings);
  return data;
};

export const getAIStatus = async (): Promise<AIStatus> => {
  const { data } = await api.get('/settings/ai/status');
  return data;
};

export const toggleAI = async (): Promise<{ ai_enabled: boolean; message: string }> => {
  const { data } = await api.post('/settings/ai/toggle');
  return data;
};

// ================================
// Learning System API
// ================================

export interface LearningOverview {
  current_conversion_rate: number | null;
  previous_conversion_rate: number | null;
  conversion_trend: 'up' | 'down' | 'stable';
  active_prompt_version: string | null;
  total_prompt_versions: number;
  total_patterns: number;
  active_patterns: number;
  high_performing_patterns: number;
  total_cycles: number;
  last_cycle_date: string | null;
  last_cycle_status: string | null;
  total_conversations_analyzed: number;
  converted_conversations: number;
  lost_conversations: number;
  ai_handle_rate: number | null;
  avg_response_quality: number | null;
  total_training_cost_usd: number;
  avg_cost_per_cycle: number;
}

export interface PromptVariant {
  id: string;
  version: string;
  version_type: string | null;
  is_active: boolean;
  is_baseline: boolean;
  conversations_handled: number;
  conversion_rate: number | null;
  avg_customer_satisfaction: number | null;
  avg_response_quality: number | null;
  change_summary: string | null;
  generated_by: string | null;
  patterns_added_count: number;
  patterns_removed_count: number;
  created_at: string;
  activated_at: string | null;
  deactivated_at: string | null;
}

export interface PatternPerformance {
  id: string;
  pattern_type: string;
  pattern_name: string;
  description: string | null;
  success_rate: number | null;
  times_observed: number;
  success_count: number;
  conversion_count: number;
  positive_response_count: number;
  engagement_rate: number;
  partial_reward_score: number | null;
  avg_effectiveness_score: number | null;
  trigger_phrases: string[];
  response_template: string | null;
  example_exchange: any | null;
  is_active: boolean;
  first_observed_at: string | null;
  last_observed_at: string | null;
}

export interface LearningCycleHistory {
  id: string;
  cycle_number: number;
  cycle_type: string;
  status: string;
  conversations_analyzed: number;
  converted_count: number;
  lost_count: number;
  new_patterns_discovered: number;
  patterns_reinforced: number;
  patterns_deprecated: number;
  drift_detected: boolean;
  drift_severity: string | null;
  prompt_updated: boolean;
  old_prompt_version: string | null;
  new_prompt_version: string | null;
  total_tokens_used: number;
  total_cost_usd: number;
  cycle_summary: string | null;
  key_insights: any | null;
  started_at: string | null;
  completed_at: string | null;
}

export interface ConversionTrendData {
  trend: Array<{
    date: string;
    conversion_rate: number;
    total_conversations: number;
    converted: number;
    lost: number;
    ai_handled: number;
    total_order_value: number;
  }>;
  days: number;
  date_range: {
    start: string | null;
    end: string | null;
  };
}

export interface PatternTypeSummary {
  pattern_types: Array<{
    pattern_type: string;
    count: number;
    avg_success_rate: number;
    avg_partial_reward: number;
    total_observations: number;
    total_conversions: number;
  }>;
  total_types: number;
}

export interface LearningHealth {
  status: 'excellent' | 'good' | 'fair' | 'needs_attention';
  health_score: number;
  warnings: string[];
  recommendations: string[];
  checks: {
    active_prompt: boolean;
    recent_learning_cycle: boolean;
    sufficient_patterns: boolean;
    conversion_rate_acceptable: boolean;
  };
}

export const getLearningOverview = async (): Promise<LearningOverview> => {
  const { data } = await api.get('/learning/overview');
  return data;
};

export const getPromptVariants = async (params?: {
  limit?: number;
  offset?: number;
  activeOnly?: boolean;
}): Promise<PromptVariant[]> => {
  const queryParams = new URLSearchParams();
  if (params?.limit) queryParams.append('limit', String(params.limit));
  if (params?.offset) queryParams.append('offset', String(params.offset));
  if (params?.activeOnly) queryParams.append('active_only', 'true');
  const { data } = await api.get(`/learning/variants?${queryParams}`);
  return data;
};

export const getPatternPerformance = async (params?: {
  limit?: number;
  offset?: number;
  patternType?: string;
  minSuccessRate?: number;
  sortBy?: 'success_rate' | 'times_observed' | 'partial_reward_score';
  activeOnly?: boolean;
}): Promise<PatternPerformance[]> => {
  const queryParams = new URLSearchParams();
  if (params?.limit) queryParams.append('limit', String(params.limit));
  if (params?.offset) queryParams.append('offset', String(params.offset));
  if (params?.patternType) queryParams.append('pattern_type', params.patternType);
  if (params?.minSuccessRate !== undefined) queryParams.append('min_success_rate', String(params.minSuccessRate));
  if (params?.sortBy) queryParams.append('sort_by', params.sortBy);
  if (params?.activeOnly !== undefined) queryParams.append('active_only', String(params.activeOnly));
  const { data } = await api.get(`/learning/patterns?${queryParams}`);
  return data;
};

export const getLearningCycles = async (params?: {
  limit?: number;
  offset?: number;
  cycleType?: string;
  status?: string;
}): Promise<LearningCycleHistory[]> => {
  const queryParams = new URLSearchParams();
  if (params?.limit) queryParams.append('limit', String(params.limit));
  if (params?.offset) queryParams.append('offset', String(params.offset));
  if (params?.cycleType) queryParams.append('cycle_type', params.cycleType);
  if (params?.status) queryParams.append('status', params.status);
  const { data } = await api.get(`/learning/cycles?${queryParams}`);
  return data;
};

export const getPatternTypeSummary = async (): Promise<PatternTypeSummary> => {
  const { data } = await api.get('/learning/patterns/types');
  return data;
};

export const getConversionTrend = async (params?: {
  days?: number;
}): Promise<ConversionTrendData> => {
  const queryParams = new URLSearchParams();
  if (params?.days) queryParams.append('days', String(params.days));
  const { data } = await api.get(`/learning/metrics/trend?${queryParams}`);
  return data;
};

export const getLearningHealth = async (): Promise<LearningHealth> => {
  const { data } = await api.get('/learning/health');
  return data;
};

export const triggerLearningCycle = async (cycleType: 'manual' | 'triggered' = 'manual'): Promise<any> => {
  const { data } = await api.post('/learning/trigger', { cycle_type: cycleType });
  return data;
};

// ================================
// ULTRATHINK+ API (Steps 7 & 8)
// ================================

// Hard Negatives (Step 7)
export interface HardNegative {
  id: string;
  pattern_id: string | null;
  analysis_id: string | null;
  negative_response: string;
  why_fails: string;
  failure_type: string | null;
  trigger_context: string | null;
  correct_response: string | null;
  plausibility_score: number;
  contrastiveness_score: number;
  is_active: boolean;
  used_in_training_count: number;
  created_at: string;
}

export interface HardNegativesListResponse {
  items: HardNegative[];
  total: number;
  failure_type_stats: Record<string, number>;
}

export const getHardNegatives = async (params?: {
  limit?: number;
  patternType?: string;
  failureType?: string;
  minPlausibility?: number;
}): Promise<HardNegativesListResponse> => {
  const urlParams = new URLSearchParams();
  if (params?.limit) urlParams.append('limit', params.limit.toString());
  if (params?.patternType) urlParams.append('pattern_type', params.patternType);
  if (params?.failureType) urlParams.append('failure_type', params.failureType);
  if (params?.minPlausibility) urlParams.append('min_plausibility', params.minPlausibility.toString());

  const { data } = await api.get(`/learning/hard-negatives?${urlParams.toString()}`);
  return data;
};

export const getContrastivePairs = async (params?: {
  limit?: number;
  patternType?: string;
  failureType?: string;
}): Promise<{ pairs: any[]; count: number }> => {
  const urlParams = new URLSearchParams();
  if (params?.limit) urlParams.append('limit', params.limit.toString());
  if (params?.patternType) urlParams.append('pattern_type', params.patternType);
  if (params?.failureType) urlParams.append('failure_type', params.failureType);

  const { data } = await api.get(`/learning/hard-negatives/contrastive-pairs?${urlParams.toString()}`);
  return data;
};

// Reasoning Traces (Step 8)
export interface ReasoningTrace {
  id: string;
  pattern_id: string | null;
  analysis_id: string | null;
  reasoning_chain: { step: number; element: string; content: string }[];
  causal_mechanism: string;
  psychological_principle: string | null;
  context_conditions: string[];
  counter_indications: string[];
  confidence_score: number;
  validated: boolean;
  transferability: string | null;
  created_at: string;
}

export interface ReasoningTracesListResponse {
  items: ReasoningTrace[];
  total: number;
  principle_stats: Record<string, number>;
  transferability_stats: Record<string, number>;
}

export const getReasoningTraces = async (params?: {
  limit?: number;
  patternId?: string;
  principle?: string;
  validatedOnly?: boolean;
}): Promise<ReasoningTracesListResponse> => {
  const urlParams = new URLSearchParams();
  if (params?.limit) urlParams.append('limit', params.limit.toString());
  if (params?.patternId) urlParams.append('pattern_id', params.patternId);
  if (params?.principle) urlParams.append('principle', params.principle);
  if (params?.validatedOnly) urlParams.append('validated_only', 'true');

  const { data } = await api.get(`/learning/reasoning-traces?${urlParams.toString()}`);
  return data;
};

export const validateReasoningTrace = async (traceId: string, validated: boolean): Promise<any> => {
  const { data } = await api.post(`/learning/reasoning-traces/${traceId}/validate?validated=${validated}`);
  return data;
};

// Regional A/B Testing
export interface RegionalPerformance {
  region: string;
  total_conversations: number;
  closed_conversations: number;
  close_rate: number;
}

export interface RegionalVariant {
  id: string;
  prompt_version_id: string;
  variant_name: string;
  regional_segment: string | null;
  description: string | null;
  hypothesis: string | null;
  success_count: number;
  failure_count: number;
  total_uses: number;
  conversion_rate: number | null;
  is_active: boolean;
  created_at: string;
}

export const getRegionalPerformance = async (days = 30): Promise<{
  regions: RegionalPerformance[];
  total_regions: number;
  days_analyzed: number;
}> => {
  const { data } = await api.get(`/learning/regional/performance?days=${days}`);
  return data;
};

export const getRegionalVariants = async (region?: string): Promise<{
  variants: RegionalVariant[];
  total: number;
}> => {
  const urlParams = region ? `?region=${region}` : '';
  const { data } = await api.get(`/learning/regional/variants${urlParams}`);
  return data;
};

export const getAllRegions = async (): Promise<{ regions: string[]; count: number }> => {
  const { data } = await api.get('/learning/regional/regions');
  return data;
};

export const createRegionalVariant = async (variant: {
  prompt_version_id: string;
  variant_name: string;
  variant_content: string;
  regional_segment: string;
  description?: string;
  hypothesis?: string;
}): Promise<RegionalVariant> => {
  const { data } = await api.post('/learning/regional/variants', variant);
  return data;
};

// ================================
// Quick Replies API
// ================================

export interface QuickReply {
  id: string;
  text: string;
  category: string;
  display_order: number;
  is_active: boolean;
  created_at: string | null;
  updated_at: string | null;
}

export interface QuickRepliesListResponse {
  quick_replies: QuickReply[];
  categories: string[];
}

export interface QuickRepliesByCategoryResponse {
  categories: Record<string, QuickReply[]>;
}

export interface QuickReplyCreateRequest {
  text: string;
  category: string;
  display_order?: number;
}

export interface QuickReplyUpdateRequest {
  text?: string;
  category?: string;
  display_order?: number;
}

export const getQuickReplies = async (
  category?: string,
  includeInactive = false
): Promise<QuickRepliesListResponse> => {
  const params = new URLSearchParams();
  if (category) params.append('category', category);
  if (includeInactive) params.append('include_inactive', 'true');
  const queryString = params.toString();
  const { data } = await api.get(`/quick-replies${queryString ? `?${queryString}` : ''}`);
  return data;
};

export const getQuickRepliesByCategory = async (): Promise<QuickRepliesByCategoryResponse> => {
  const { data } = await api.get('/quick-replies/by-category');
  return data;
};

export const getQuickReplyCategories = async (): Promise<{ categories: string[] }> => {
  const { data } = await api.get('/quick-replies/categories');
  return data;
};

export const createQuickReply = async (
  quickReply: QuickReplyCreateRequest
): Promise<QuickReply> => {
  const { data } = await api.post('/quick-replies', quickReply);
  return data;
};

export const updateQuickReply = async (
  quickReplyId: string,
  update: QuickReplyUpdateRequest
): Promise<QuickReply> => {
  const { data } = await api.put(`/quick-replies/${quickReplyId}`, update);
  return data;
};

export const deleteQuickReply = async (quickReplyId: string): Promise<void> => {
  await api.delete(`/quick-replies/${quickReplyId}`);
};

export const restoreQuickReply = async (quickReplyId: string): Promise<QuickReply> => {
  const { data } = await api.post(`/quick-replies/${quickReplyId}/restore`);
  return data;
};

export default api;


export interface OrderConversationTarget {
  conversation_id: string | null;
  brand_slug: string | null;
  customer_id: string;
  order_id: string;
  ambiguous: boolean;
  candidates: Array<{
    conversation_id: string;
    channel: string;
    channel_name: string | null;
    last_message_at: string | null;
  }>;
}

export const getOrderConversation = async (orderId: string): Promise<OrderConversationTarget> => {
  const { data } = await api.get(`/orders/${orderId}/conversation`);
  return data;
};
