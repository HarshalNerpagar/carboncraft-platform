import api from "./api";

export type LeadQueue =
  | "support"
  | "ready"
  | "advice"
  | "exploring"
  | "resolved"
  | "stopped";
export interface QualificationFilters {
  days: number;
  version: string;
  cohort: string;
  owner?: "all" | "mine" | "unassigned";
  search?: string;
}
export interface QualificationLead {
  conversation_id: string;
  customer_name: string | null;
  phone: string | null;
  queue: LeadQueue;
  priority_score: number;
  priority_reasons: string[];
  status: string;
  response_state:
    | "needs_reply"
    | "waiting_customer"
    | "bot_active"
    | "recovery"
    | "resolved"
    | "stopped";
  waiting_since?: string | null;
  last_human_reply_at?: string | null;
  last_customer_preview?: string | null;
  assigned_agent_id?: string | null;
  assigned_agent_name?: string | null;
  stage: string;
  language: string | null;
  service?: string | null;
  colour?: string | null;
  product_family?: string | null;
  design?: string | null;
  last_activity_at: string | null;
  button_selections: number;
  link_opens: number;
  flow_version: string;
  cohort: string;
}
export interface QualificationOverview {
  generated_at: string;
  tracking_since?: string | null;
  rollout: { enabled: boolean; version: string; cohort: string };
  totals: {
    people: number;
    conversations?: number;
    awaiting_team: number;
    ready: number;
    button_selections: number;
    link_open_people: number;
    handoffs: number;
    verified_advance_people?: number;
    accepted_messages?: number;
    delivered_messages?: number;
    read_messages?: number;
    failed_messages?: number;
    provider_rejected_messages?: number;
    local_validation_failures?: number;
    ambiguous_messages?: number;
    cancelled_messages?: number;
    receipt_failed_messages?: number;
    pending_messages?: number;
  };
  queues: Record<string, number>;
  steps: {
    key: string;
    label: string;
    sent: number;
    selected: number;
    people: number;
  }[];
  cards?: {
    key: string;
    label: string;
    sent: number;
    selected: number;
    people: number;
  }[];
  actions: { key: string; label: string; selections: number; people: number }[];
  links: {
    key: string;
    label: string;
    opens: number;
    people: number;
    accepted_recipients?: number;
  }[];
  versions: string[];
  cohorts: string[];
}
export interface QualificationDetail {
  lead: QualificationLead;
  events: {
    id: string;
    event_type: string;
    label: string;
    occurred_at: string;
    detail?: string | null;
  }[];
}

export const getQualificationOverview = async (
  params: QualificationFilters,
): Promise<QualificationOverview> =>
  (await api.get("/qualification/overview", { params })).data;
export const getQualificationLeads = async (
  params: QualificationFilters & {
    queue: string;
    search: string;
    limit: number;
    offset: number;
  },
): Promise<{
  items: QualificationLead[];
  total: number;
  limit: number;
  offset: number;
}> => (await api.get("/qualification/leads", { params })).data;
export const getQualificationLead = async (
  id: string,
): Promise<QualificationDetail> =>
  (await api.get(`/qualification/leads/${encodeURIComponent(id)}`)).data;
export const actOnQualificationLead = async (
  id: string,
  action: "claim" | "release" | "resolve",
): Promise<void> => {
  await api.post(`/qualification/leads/${encodeURIComponent(id)}/${action}`);
};
