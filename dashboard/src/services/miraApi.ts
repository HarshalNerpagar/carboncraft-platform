import api from './api';
import type { PilotFollowup } from './agentPilotApi';

export interface MiraHandling {
  mode: 'auto' | 'temporary' | 'human_only' | 'blocked';
  reason: string | null;
  human_until: string | null;
  rescue_due_at: string | null;
  activity_until: string | null;
  waiting_since: string | null;
  enabled: boolean;
}

export interface MiraOrderTerms { design: string; card_type: string; service_type: string; total_inr: string; advance_inr: string; pickup_requested: boolean }

export interface MiraEntry {
  id: string; kind: string; content: string; status: string; author: string; created_at: string;
  sent_message_id?: string | null;
  result: { answer?: string; draft?: string; next_actions?: string[]; error?: string; approved_text?: string; review_token?: string; review_context_token?: string;
    engineering?: { phase: string; summary: string; changed_files?: string[]; tests?: string; risk?: string; package_id?: string; base_commit?: string; release_commit?: string; review_reason?: string; auto_release?: boolean };
    engineering_patch?: string;
    receipt_evidence?: { status: string; source_message_id?: string; reference?: string | null; observed_amount_paise?: number | null; payment_state?: string } | null;
    action_preview?: { kind: 'record_qr_advance' | 'send_order_details' | 'add_pickup' | 'send_advance_request' | 'create_order' | 'create_paid_order' | 'update_order_terms' | 'link_order'; order_number: string | null; amount_inr: string | null; paid_before_inr: string; paid_after_inr: string; balance_after_inr: string; status_before: string; status_after: string; method: string | null; send_details: boolean; pickup_fee_inr?: string; total_before_inr?: string; total_after_inr?: string; pickup_address_available?: boolean; total_inr?: string; product?: string; service?: string; payment_plan?: string; new_order?: boolean; order_before?: MiraOrderTerms | null; order_after?: MiraOrderTerms; receipt_difference_inr?: string; customer_before?: { customer_id: string; name: string | null; phone: string | null }; customer_after?: { customer_id: string; name: string | null; phone: string | null }; already_linked?: boolean; evidence?: { entry_id: string; instruction: string; approved_text: string }[] };
    payment_request_saved?: boolean; order_number?: string;
    preparation_note?: string; preparation_failure?: { code: string; stage: string }; operation_issue?: { kind: string; summary: string }; order_saved?: boolean; order_linked?: boolean; ledger_saved?: boolean; pickup_saved?: boolean; executed_at?: string;
    notifications?: { kind: string; status: string; message_id?: string; provider_id?: string; accepted_at?: string }[];
    resource?: { id: 'self_transfer' | 'order_guide' | 'design_catalogue' | 'amex_centurion_sample' | 'amex_forest_sample' | 'amex_platinum_sample' | 'amex_satellite_sample' | 'amex_gold_sample' | 'amex_gold_video' | 'amex_platinum_video'; type: 'video' | 'image' | 'document'; url: string; title: string; preview_url?: string; filename?: string; bytes?: number; count?: number };
    has_preview?: boolean; design_request?: { brief: string; finish_id: string };
    lesson?: { id: string; status: 'live' | 'candidate' | 'retired'; situation: string; lesson: string; source: string } } | null;
}
export interface MiraOverview {
  review_contract?: { version: number; compatible: boolean };
  capabilities?: Record<string, string>;
  handling?: MiraHandling;
  session_id: string; owner: string; status: string; summary: string; summary_at: string | null;
  last_inbound_at: string | null; can_edit: boolean; window_open: boolean; runtime_ready: boolean; last_error: string | null;
  can_verify_payment?: boolean;
  operation_pending?: boolean;
  continue_available?: boolean;
  continue_blocked_reason?: string | null;
  reply_recovery_available?: boolean;
  operation_blocked_reason?: string | null;
  can_cancel_followups?: boolean;
  followups?: PilotFollowup[];
  guidance: { id: string; guidance: string; author_id: string; recorded_at: string }[];
  tasks: { id: string; title: string; summary: string; status: string; outcome: string }[];
  orders: { order_number: string; status: string; paid_inr: string; balance_inr: string; payment_needs_review: boolean; pickup_status: string | null }[];
  entries: MiraEntry[];
  actions: { id: string; status: string; error: string | null; created_at: string; reply: string }[];
}
export interface MiraHandler {
  handling?: MiraHandling;
  state: 'mira' | 'human' | 'paused' | 'flow' | 'unavailable' | 'unassigned' | 'closed';
  label: string; detail: string; assigned_to: string | null; needs_attention: boolean; checked_at: string;
}
export interface MiraWaitingDesk {
  enabled: boolean;
  limit: number;
  items: { conversation_id: string; customer_name: string; owner: string; session_status: string;
    assigned_to: string | null; handling: MiraHandling; last_inbound_at: string | null; needs_attention: boolean }[];
}
const path = (id: string) => `/conversations/${id}/mira`;
const reviewHeaders = { 'X-Mira-Review-Version': '4' };
export const miraApi = {
  engineering: async (id: string, entryId: string, action: 'release' | 'cancel', packageId?: string): Promise<{ status: string }> =>
    (await api.post(`${path(id)}/entries/${entryId}/engineering`, { action, package_id: packageId || null })).data,
  waiting: async (signal?: AbortSignal): Promise<MiraWaitingDesk> =>
    (await api.get('/customer-pilot/handback-waiting', { signal })).data,
  handler: async (id: string): Promise<MiraHandler> => (await api.get(`${path(id)}/handler`)).data,
  previewUrl: (id: string, entryId: string) => api.getUri({ url: `${path(id)}/entries/${entryId}/preview` }),
  receiptUrl: (id: string, entryId: string) => api.getUri({ url: `${path(id)}/entries/${entryId}/receipt-image` }),
  readReceipt: async (id: string, entryId: string) => (await api.post(`${path(id)}/entries/${entryId}/read-receipt`)).data,
  retryNotifications: async (id: string, entryId: string): Promise<{ status: string }> =>
    (await api.post(`${path(id)}/entries/${entryId}/retry-notifications`)).data,
  review: async (id: string, entryId: string, contextToken: string) => (await api.post(`${path(id)}/entries/${entryId}/review`, { context_token: contextToken })).data,
  overview: async (id: string): Promise<MiraOverview> => (await api.get(path(id), { headers: reviewHeaders })).data,
  create: async (id: string, kind: 'draft' | 'guidance', text: string, key: string) =>
    (await api.post(`${path(id)}/entries`, { kind, text, request_key: key })).data,
  control: async (id: string, action: 'pause' | 'continue' | 'hold', key: string, reason?: string) =>
    (await api.post(`${path(id)}/control`, { action, request_key: key, ...(reason ? { reason } : {}) })).data,
  activity: async (id: string): Promise<{ handling?: MiraHandling }> =>
    (await api.post(`${path(id)}/activity`, {})).data,
  revoke: async (id: string, entryId: string, key: string) =>
    (await api.post(`${path(id)}/entries/${entryId}/revoke`, { request_key: key })).data,
  resolve: async (id: string, taskId: string, text: string, key: string) =>
    (await api.post(`${path(id)}/tasks/${taskId}/resolve`, { text, request_key: key })).data,
  send: async (id: string, entryId: string, text: string): Promise<{ status: string }> =>
    (await api.post(`${path(id)}/entries/${entryId}/send`, { text })).data,
  execute: async (id: string, entryId: string, receiptConfirmed: boolean, reference: string, reviewToken: string): Promise<{ status: string }> =>
    (await api.post(`${path(id)}/entries/${entryId}/execute`, { receipt_confirmed: receiptConfirmed, reference: reference || null, review_token: reviewToken }, { headers: reviewHeaders })).data,
};
