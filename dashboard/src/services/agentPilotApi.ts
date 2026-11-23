import api from './api';

export type PilotValue = string | number | boolean | null | PilotValue[] | { [key: string]: PilotValue };
export interface PilotLead {
  heat: 'hot' | 'warm' | 'cold' | 'unknown';
  intent: 'buying' | 'browsing' | 'support' | 'not_interested' | 'other';
  goal?: string;
  reason: string;
  next_action?: string;
  source: string;
  updated_at?: string;
}
export interface PilotFollowup {
  id: string; status: string; due_at: string; reason: string;
  created_at?: string | null; purpose?: string | null; step?: number | null; policy_version?: string | null;
  expires_at?: string | null; terminal_reason?: string | null;
  attempted_at?: string | null; accepted_at?: string | null; delivered_at?: string | null; read_at?: string | null;
  one_time?: boolean;
}
export interface PilotOrder {
  id: string; order_number: string; status: string; payment_status: string;
  amount_inr: string; advance_paid_inr: string; balance_paid_inr: string;
  payment_verified: boolean; details_received: boolean; address_received: boolean; needs_review: boolean;
}
export interface PilotDesign { id: string; status: string; brief: string; finish_id: string; error: string | null; created_at: string; }
export interface PilotSession {
  id: string; conversation_id: string; status: string; owner: string; updated_at: string;
  summary: string | null; last_error: string | null; last_inbound_at: string | null; last_reply_at: string | null;
  customer_name: string; phone_masked: string; needs_attention: boolean; open_task_count: number;
  lead: PilotLead | null; last_action: { status: string; reply: string | null; created_at: string } | null;
  design_jobs: PilotDesign[]; orders: PilotOrder[]; followups?: PilotFollowup[];
}
export interface PilotTask {
  id: string; session_id: string; kind: string; title: string; summary: string; status: string;
  created_at: string; resolution_note?: string | null;
}
export interface PilotRun {
  id: string; session_id: string; status: string; created_at: string; reply: string | null;
  quote: PilotValue; metrics?: PilotValue; designs: PilotValue; tasks: PilotValue; error: string | null; latency_ms: number | null;
}
export interface QuotaWindow { used_percent: number; window_minutes: number; resets_at: number; }
export interface PilotAttemptGroup {
  attempts: number; measured_attempts: number;
  input_tokens: number; cached_input_tokens: number; output_tokens: number;
}
export interface PilotAttemptUsage extends PilotAttemptGroup {
  reported_attempts: number; unreported_attempts: number; reasoning_output_tokens: number;
  image_attachments: number; since: string; sample_capped: boolean;
  scope: string; legacy_usage_overlaps: boolean; subscription_billing_conversion_known: boolean;
  by_workload: Partial<Record<'chat' | 'founder' | 'followup' | 'design' | 'staff' | 'staff_design', PilotAttemptGroup>>;
  by_model: Record<string, PilotAttemptGroup>;
}
export interface AgentPilotOverview {
  enabled: boolean; configured: boolean; recipient_masked: string | null; model: string | null;
  mode: 'production' | 'founder_pilot' | 'simulation'; real_payments: boolean; native_payment_ready: boolean;
  payment_mechanism: string; payment_ready: boolean;
  sessions: PilotSession[]; tasks: PilotTask[]; recent_runs: PilotRun[];
  total_sessions: number; offset: number; limit: number;
  subscription_tier?: string | null;
  learning_review?: PilotLearningReview;
  usage_today: { runs: number; measured_runs: number; input_tokens: number; cached_input_tokens: number; output_tokens: number;
    failed_runs: number; average_latency_ms: number | null; since: string; sample_capped: boolean; };
  attempt_usage_today?: PilotAttemptUsage;
  quota_history?: { at: string; quota: { plan_type?: string; primary?: QuotaWindow; secondary?: QuotaWindow; }; }[];
  runtime_health?: { state: string; cooldown_until?: number | null; updated_at?: string;
    quota?: { plan_type?: string; primary?: QuotaWindow; secondary?: QuotaWindow; }; } | null;
}
export interface PilotLearningReview {
  enabled: boolean; cadence: string; next_due_at: string | null; runtime_version: string;
  automatic_publication: boolean;
  analysis_history?: { id: string; window_start: string; window_end: string; analysis: PilotLearningAnalysis }[];
  last_review: {
    id: string; status: string; window_start: string; window_end: string;
    counts: { sessions_sampled: number; mira_runs: number; staff_entries: number; human_continuations: number; successful_orders: number; failed_runs: number };
    candidates: { kind: string; label: string; count: number; evidence?: { conversation_id?: string }[] }[];
    coverage?: {
      session_cap: number; session_sample_capped: boolean; record_caps: Record<string, boolean>;
      older_history_omitted: boolean; founder_and_excluded_tests_omitted: boolean;
    };
    analysis?: PilotLearningAnalysis;
  } | null;
}
export interface PilotLearningAnalysis {
  status: 'queued' | 'running' | 'retry_wait' | 'ready' | 'failed' | 'deferred' | 'no_evidence';
  reason?: string; attempts: number; model?: string;
  started_at?: string; finished_at?: string; retry_at?: string; automatic_publication: boolean;
  coverage?: { eligible_case_pool: number; pool_capped: boolean; cases_sampled: number; max_cases: number;
    prompt_chars: number; redacted: boolean; text_only: boolean; case_char_limit: number };
  cases?: { alias: string; conversation_id: string; categories: string[]; truncated: boolean }[];
  result?: {
    summary: string;
    findings: { category: 'strength' | 'conversation' | 'knowledge_gap' | 'capability_gap' | 'runtime' | 'uncertain';
      case_aliases: string[]; diagnosis: string; evidence: string }[];
    // Reports saved before the 3-lesson format carry applies_when instead of situation, stages and evidence.
    lesson_candidates: { case_aliases: string[]; lesson: string; situation?: string; applies_when?: string; stages?: string[]; evidence?: string; counterexample: string; evaluation_scenario: string }[];
    questions: { case_aliases: string[]; question: string }[];
    limitations: string[];
  };
  attempt_usage: { attempt: number; outcome: string; model: string; reported: boolean;
    metrics: { input_tokens?: number; output_tokens?: number; cached_input_tokens?: number; [key: string]: unknown } }[];
}
export interface PilotLesson {
  id: string; short_id: string; status: 'candidate' | 'live' | 'retired'; situation: string; lesson: string; stages: string[];
  source: 'founder' | 'staff' | 'self_review'; created_by: string | null; created_at: string;
  reviewed_by: string | null; reviewed_at: string | null; retired_reason: string | null;
  uses: number; last_used_at: string | null; conversation_id: string | null;
  evaluation?: { evidence: string; counterexample: string; evaluation_scenario: string; report_id: string | null };
}
// Where live lessons reach: owner-brain chats only, or (flag lessons.base_brain) every Mira chat they fit.
export type LessonReach = 'all_chats' | 'owner_brain_only';
export type PilotLessonText = Pick<PilotLesson, 'situation' | 'lesson' | 'stages'>;
const lessonPath = (id: string) => `/customer-pilot/lessons/${encodeURIComponent(id)}`;
export async function getPilotLessons(signal?: AbortSignal): Promise<{ lessons: PilotLesson[]; built_in_count: number; live_reach?: LessonReach }> {
  return (await api.get('/customer-pilot/lessons', { signal })).data;
}
export async function addPilotLesson(body: PilotLessonText): Promise<void> {
  await api.post('/customer-pilot/lessons', body);
}
export async function editPilotLesson(id: string, body: PilotLessonText): Promise<void> {
  await api.patch(lessonPath(id), body);
}
export async function approvePilotLesson(id: string): Promise<void> {
  await api.post(`${lessonPath(id)}/approve`);
}
export async function retirePilotLesson(id: string, reason: string): Promise<void> {
  await api.post(`${lessonPath(id)}/retire`, { reason });
}
export async function getAgentPilot(signal?: AbortSignal, offset = 0): Promise<AgentPilotOverview> {
  return (await api.get('/customer-pilot', { signal, params: { offset, limit: 100 } })).data;
}
export async function controlPilotSession(id: string, action: 'pause' | 'resume'): Promise<void> {
  await api.post(`/customer-pilot/sessions/${encodeURIComponent(id)}/control`, { action });
}
export async function resolvePilotTask(id: string, note: string): Promise<void> {
  await api.post(`/customer-pilot/tasks/${encodeURIComponent(id)}/resolve`, { note });
}
export async function reviewPilotLead(id: string, review: Pick<PilotLead, 'heat' | 'intent' | 'reason'>): Promise<void> {
  await api.post(`/customer-pilot/sessions/${encodeURIComponent(id)}/lead`, review);
}
export async function cancelPilotFollowup(id: string): Promise<void> {
  await api.post(`/customer-pilot/followups/${encodeURIComponent(id)}/cancel`);
}

export interface PickupTask {
  id: string; order_id: string; order_number: string; customer_name: string | null;
  phone: string | null; status: string; notice_state: string | null; created_at: string; note: string | null;
  forward_intent?: ForwardPickupIntent | null;
}
export interface ForwardPickupIntent {
  id: string; state: string; order_number?: string | null; message?: string | null;
  order_id?: string | null; customer_name?: string | null; customer_phone?: string | null;
  address?: { name?: string; phone?: string; city?: string; state?: string; pincode?: string; address?: string } | null;
  card_count?: number | null; created_at?: string | null; tracking_at?: string | null;
  pickup_token?: string | null; workshop_received_at?: string | null;
  can_record_receipt?: boolean;
  receipt_count_mismatch?: boolean;
  workshop_receipt?: { received_at: string; agent_id: string; card_count: number; note?: string | null } | null;
  steps?: { step: string; state: string; updated_at?: string | null;
    validation?: { http_status: number; fields: Record<string, string> } | null }[];
  tracking_events?: { status: string; provider_at?: string | null; recorded_at: string; source: string }[];
  notifications?: { kind: string; state: string; reason?: string | null; delivery_status?: string | null; updated_at?: string | null }[];
  awb?: string | null; courier?: string | null; pickup_date?: string | null;
  label_ready?: boolean; trial_url?: string | null; customer_url?: string | null;
  failed_step?: string | null; is_trial?: boolean;
  purpose?: string; tracking_status?: string | null;
}
export interface ForwardPickupOverview {
  enabled: boolean; mode?: string; seller_session?: { state: string }; intents: ForwardPickupIntent[];
  total?: number; truncated?: boolean;
  counts?: { awaiting: number; scheduled: number; travelling: number; carrier_delivered: number; received: number; attention: number; cards_travelling: number; cards_travelling_unknown?: number };
}
export async function getForwardPickups(orderId?: string): Promise<ForwardPickupOverview> {
  return (await api.get('/forward-pickups', { params: orderId ? { order_id: orderId } : undefined })).data;
}
export async function getForwardPickupDesk(params: { offset: number; bucket: string; search: string; show_trials: boolean }): Promise<ForwardPickupOverview> {
  return (await api.get('/forward-pickups', { params: { ...params, limit: 50 } })).data;
}
export async function createForwardPickupTrial(): Promise<{ url: string; intent: ForwardPickupIntent }> {
  return (await api.post('/forward-pickups/trials', {})).data;
}
export async function recordForwardPickupReceipt(id: string, body: { physically_received: boolean; card_count: number; note?: string }) {
  return (await api.post(`/forward-pickups/${encodeURIComponent(id)}/receipt`, body)).data;
}
export async function downloadForwardPickupLabel(id: string): Promise<void> {
  const response = await api.get(`/forward-pickups/${encodeURIComponent(id)}/label`, { responseType: 'blob' });
  const url = URL.createObjectURL(response.data);
  const anchor = document.createElement('a'); anchor.href = url; anchor.download = 'carboncraft-pickup-label.pdf'; anchor.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
export async function getPickupTasks(): Promise<PickupTask[]> {
  return (await api.get('/customer-pilot/pickups')).data;
}
export async function updatePickupTask(id: string, action: 'verify_address' | 'complete' | 'cancel', note: string) {
  return (await api.post(`/customer-pilot/pickups/${id}`, { action, note })).data;
}
