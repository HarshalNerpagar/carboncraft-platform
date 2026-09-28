import api from './api';

export type PilotValue = string | number | boolean | null | PilotValue[] | { [key: string]: PilotValue };

export interface PilotSession {
  id: string;
  conversation_id: string;
  status: string;
  owner: string;
  updated_at: string;
  summary: string | null;
  last_error: string | null;
  last_inbound_at: string | null;
  last_reply_at: string | null;
}

export interface PilotTask {
  id: string;
  session_id: string;
  kind: string;
  title: string;
  summary: string;
  status: string;
  created_at: string;
  resolution_note?: string | null;
}

export interface PilotRun {
  id: string;
  session_id: string;
  status: string;
  created_at: string;
  reply: string | null;
  quote: PilotValue;
  metrics?: PilotValue;
  designs: PilotValue;
  tasks: PilotValue;
  error: string | null;
  latency_ms: number | null;
}

export interface AgentPilotOverview {
  enabled: boolean;
  configured: boolean;
  recipient_masked: string | null;
  model: string | null;
  mode: 'simulation';
  real_payments: boolean;
  native_payment_ready: boolean;
  sessions: PilotSession[];
  tasks: PilotTask[];
  recent_runs: PilotRun[];
}

export async function getAgentPilot(signal?: AbortSignal): Promise<AgentPilotOverview> {
  return (await api.get('/customer-pilot', { signal })).data;
}

export async function controlPilotSession(id: string, action: 'pause' | 'resume'): Promise<void> {
  await api.post(`/customer-pilot/sessions/${encodeURIComponent(id)}/control`, { action });
}

export async function resolvePilotTask(id: string, note: string): Promise<void> {
  await api.post(`/customer-pilot/tasks/${encodeURIComponent(id)}/resolve`, { note });
}
