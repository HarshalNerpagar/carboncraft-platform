// Shapes returned by /api/v1/ops (backend/app/api/ops.py + services/ops/board.py).

export type Phase = 'money' | 'prep' | 'make' | 'ship' | 'done' | 'hold' | 'issue' | 'closed';

export interface StageMeta {
  key: string;
  emoji: string;
  word: string;
  title: string;
  phase: Phase;
  side: boolean;
  owners: string[];
}

export interface StaffMe {
  id: string | null;
  key: string;
  display_name: string;
  roles: string[];
  lang: string;
  via: 'telegram' | 'link' | 'admin';
  can: { view: boolean; note: boolean; photo: boolean; card_details: boolean; setup: boolean; undo_any: boolean };
}

export interface MeResponse {
  staff: StaffMe;
  stages: StageMeta[];
  hub: { enabled: boolean; board: boolean; bot_username: string };
  server_time: string;
}

export interface SessionResponse {
  token: string;
  expires_at: string;
  staff: StaffMe;
  start_param?: string | null;
}

export interface OrderItem {
  order_number: string;
  stage: string | null;
  live: boolean;
  stage_since: string | null;
  version: number | null;
  due_at: string | null;
  hold_reason: string | null;
  assignee_id: string | null;
  customer_name: string | null;
  phone: string | null;
  what: string;
  quantity: number | null;
  service: 'diy' | 'full_service';
  currency: string;
  amount: number;
  paid: number;
  balance: number;
  is_cod: boolean;
  intl: boolean;
  flags: Record<string, unknown>;
  awb: string | null;
  status: string;
  created_at: string | null;
  // triage only
  inferred_stage?: string | null;
  reason?: string;
}

export interface Field {
  name: string;
  label: string;
  kind: 'text' | 'awb' | 'money';
  required: boolean;
  choices?: string[];
  default?: number | string | null;
  target: 'params' | 'note';
}

export interface TransitionView {
  name: string;
  label: string;
  emoji: string;
  text: string;
  style: 'success' | 'danger' | 'primary' | null;
  primary: boolean;
  danger: boolean;
  to_stage: string;
  fields: Field[];
  undo_window_s: number;
}

export interface TimelineItem {
  id: number;
  kind: string;
  transition: string | null;
  from_stage: string | null;
  to_stage: string | null;
  actor: string;
  actor_kind: string;
  source: string;
  note: string | null;
  title: string;
  created_at: string;
  undo_until: string | null;
  file_id: string | null;
}

export interface FileView {
  id: string;
  kind: string;
  mime: string | null;
  bytes: number | null;
  created_at: string;
  url: string;
  thumb_url: string;
  stored: boolean;
}

export interface OrderDetail extends OrderItem {
  order_id: string;
  inferred_stage: string | null;
  held_from_stage: string | null;
  promised_date: string | null;
  flags_all: Record<string, unknown>;
  make: {
    what: string; card_type: string | null; design: string | null; description: string | null; notes: string | null;
    name_on_card: string | null; quantity: number | null; service: 'diy' | 'full_service'; details_in: boolean;
    card_received: boolean; design_approved: boolean;
  };
  money: {
    currency: string; amount: number; advance_paid: number; balance_paid: number; paid: number; balance: number;
    is_cod: boolean; payment_status: string; cod_amount: string | number | null;
  };
  customer: {
    name: string | null; phone: string | null; tel: string | null; whatsapp: string | null; address: string | null;
    city: string | null; state: string | null; pincode: string | null; country: string | null;
  };
  shipping: { awb: string | null; courier: string | null; tracking_number: string | null };
  transitions: TransitionView[];
  timeline: TimelineItem[];
  undo: { event_id: number; until: string; title: string } | null;
  files: FileView[];
  can: { note: boolean; photo: boolean; card_details: boolean; adopt: boolean };
  // client-only: optimistic move in flight
  _pending?: string;
}

export interface Summary {
  counts: Record<string, number>;
  total_live: number;
  stuck: number;
  my_tasks: OrderItem[];
  triage_count: number | null;
}

export interface ApplyResultView {
  ok: boolean;
  code: string;
  message: string;
  transition: string | null;
  from_stage: string | null;
  to_stage: string | null;
  version: number | null;
  event_id: number | null;
  undo_until: string | null;
}

export interface WriteResponse {
  ok: boolean;
  message: string;
  result?: ApplyResultView;
  order: OrderDetail;
}

export interface PhotoResponse extends WriteResponse {
  file: FileView | null;
  created: boolean;
  made: ApplyResultView | null;
}

export interface CardDetails {
  name_on_card: string | null;
  card_number: string | null;
  expiry: string | null;
  cvv: string | null;
  front_code: string | null;
  member_since: string | null;
  note: string | null;
  submitted_at: string | null;
}

export interface ApiErrorBody {
  code: string;
  message: string;
  order?: OrderDetail;
}
