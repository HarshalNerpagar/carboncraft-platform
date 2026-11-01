import api from './api';
import { miraApi } from './miraApi';
import type { PilotLearningReview } from './agentPilotApi';

/** Triage console contract for `/agent-pilot`. All writes leave customer messaging to the Inbox. */
export type DeskLane = 'money' | 'waiting' | 'unanswered' | 'fulfil' | 'problems' | 'mira_requests' | 'leads';
export type MiraDeskState = 'live' | 'limited' | 'offline' | 'off';
/** The backend may send ISO strings or epoch seconds (the older runtime health did); both are accepted. */
export type DeskTimestamp = string | number;

export interface DeskQuotaWindow { used_percent: number; resets_at: DeskTimestamp | null }
export interface DeskMira {
  state: MiraDeskState;
  detail: string | null;
  model: string | null;
  mode: string | null;
  runtime_updated_at: DeskTimestamp | null;
  cooldown_until: DeskTimestamp | null;
  quota: { primary: DeskQuotaWindow | null; secondary: DeskQuotaWindow | null } | null;
}
export interface DeskToday {
  conversations: number;
  customer_messages: number;
  mira_replies: number;
  human_replies: number;
  mira_median_response_seconds: number | null;
  unanswered_now: number;
  orders: number;
  advance_collected_inr: number | string;
  payment_requests_sent: number;
  failures: number;
}
export type DeskCounts = Record<DeskLane, number>;
export type DeskAction = 'open_chat' | 'resolve_tasks' | 'return_to_mira' | 'close_answered' | 'verify_payment';
export interface DeskCustomer { name: string | null; phone_masked: string | null }
export interface DeskHandler { state: string; label: string; assigned_to: string | null; continue_blocked_reason: string | null }
export interface DeskItem {
  id: string;
  lane: DeskLane;
  signals: DeskLane[];
  priority: number;
  conversation_id: string;
  session_id: string | null;
  customer: DeskCustomer | null;
  title: string;
  why: string;
  mira_says: string | null;
  /** When the item started waiting (first unanswered message, payment image or task). */
  waiting_since: string | null;
  /** The customer's latest message: the main sort key and the main time shown. */
  last_customer_at?: string | null;
  /** A teammate sent a delivered message after the item started waiting. */
  team_replied_after?: boolean;
  /** A free-form WhatsApp reply is still possible (customer wrote within the service window). */
  window_open?: boolean;
  value_inr: number | string | null;
  order_number: string | null;
  /** Money items only: the order a pending advance belongs to. */
  order_id?: string | null;
  /** Open payment_review tasks behind a money item. */
  payment_task_ids?: string[];
  /** A payment was verified after this claim; it may be a balance claim. */
  needs_check?: boolean;
  handler: DeskHandler;
  task_ids: string[];
  actions: DeskAction[];
}
export type DeskActivityKind = 'payment_request' | 'order' | 'quote' | 'design' | 'followup' | 'handback' | 'returned' | 'failure';
export interface DeskActivity {
  at: string;
  kind: DeskActivityKind;
  conversation_id: string;
  customer: string | DeskCustomer | null;
  text: string;
}
export interface DeskBacklog { stale_tasks: number; stale_conversations: number; oldest_task_at: string | null }
/** Payment checks on chats whose payment was already verified after the claim. */
export interface DeskHygiene { paid_money_tasks: string[]; paid_money_tasks_total?: number; paid_money_chats: number }
/** Invariant watcher: customers with nobody responsible. `intent_unowned` is the one number to keep at zero. */
export interface DeskStuck { intent_unowned: number; inv1_unanswered: number; inv2_no_end: number }
export interface MiraDesk {
  generated_at: string;
  mira: DeskMira;
  stuck?: DeskStuck;
  today: DeskToday;
  /** Per lane, inside the chosen time window, before any cut. */
  counts: DeskCounts;
  /** Per lane, ignoring the time window. */
  counts_all?: DeskCounts;
  /** Items matching the filter (excluding the pinned strip). */
  total?: number;
  items: DeskItem[];
  /** Payments to confirm, any age, newest customer message first (all and needs views only). */
  pinned?: DeskItem[];
  pinned_count?: number;
  pinned_total_inr?: number;
  hygiene?: DeskHygiene;
  activity: DeskActivity[];
  backlog: DeskBacklog;
}

export const miraDeskQueryKey = ['mira-desk'] as const;
export const STALE_TASK_DAYS = 7;

export type DeskSort = 'recent' | 'waiting' | 'value' | 'priority';
export type DeskWithin = '1h' | '6h' | '24h' | '3d' | '7d' | 'all';
/** What the queue shows. `lane` is `needs`, `all`, one lane key, or a comma list of lane keys. */
export interface DeskView { lane: string; sort: DeskSort; within: DeskWithin; limit: number }
export const DESK_PAGE = 50;
export const DESK_MAX = 200;
export const DEFAULT_DESK_VIEW: DeskView = { lane: 'needs', sort: 'recent', within: 'all', limit: DESK_PAGE };

export async function getMiraDesk(view: DeskView = DEFAULT_DESK_VIEW, signal?: AbortSignal): Promise<MiraDesk> {
  return (await api.get('/customer-pilot/desk', { signal, params: { lane: view.lane, sort: view.sort, within: view.within, limit: view.limit } })).data;
}
/** Records a staff outcome on every listed task. `note` must be 5..500 characters. */
export async function resolveDeskTasks(taskIds: string[], note: string): Promise<{ resolved: number; skipped: number }> {
  return (await api.post('/customer-pilot/desk/tasks/resolve', { task_ids: taskIds, note })).data;
}
export async function closeStaleDeskTasks(note: string, olderThanDays = STALE_TASK_DAYS): Promise<{ closed: number }> {
  return (await api.post('/customer-pilot/desk/backlog/close-stale', { older_than_days: olderThanDays, note })).data;
}
/** Same server path and idempotency key as the Inbox Mira panel's Continue control. */
export async function returnToMira(conversationId: string, requestKey: string) {
  return miraApi.control(conversationId, 'continue', requestKey);
}
/** The desk payload has no learning review; read it from the existing overview with the smallest page. */
export async function getLearningReview(signal?: AbortSignal): Promise<PilotLearningReview | null> {
  return (await api.get('/customer-pilot', { signal, params: { offset: 0, limit: 1 } })).data?.learning_review ?? null;
}
