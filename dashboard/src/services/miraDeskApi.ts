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
export type DeskAction = 'open_chat' | 'resolve_tasks' | 'return_to_mira';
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
  waiting_since: string | null;
  value_inr: number | string | null;
  order_number: string | null;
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
export interface MiraDesk {
  generated_at: string;
  mira: DeskMira;
  today: DeskToday;
  counts: DeskCounts;
  items: DeskItem[];
  activity: DeskActivity[];
  backlog: DeskBacklog;
}

export const miraDeskQueryKey = ['mira-desk'] as const;
export const STALE_TASK_DAYS = 7;

export async function getMiraDesk(signal?: AbortSignal): Promise<MiraDesk> {
  return (await api.get('/customer-pilot/desk', { signal })).data;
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
