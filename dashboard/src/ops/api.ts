import axios, { AxiosError, type AxiosProgressEvent } from 'axios';
import { apiUrl } from '../config';
import { tg } from './telegram';
import type {
  ApiErrorBody, CardDetails, MeResponse, OrderDetail, OrderItem, PhotoResponse, SessionResponse, Summary, WriteResponse,
} from './types';

// The dashboard's VITE_API_URL points at …/admin; the board lives at /api/v1/ops on the same API host.
export const OPS_API = `${new URL(apiUrl, window.location.origin).origin}/api/v1/ops`;
const TOKEN_KEY = 'ops.session';

interface Stored { token: string; expires_at: string }
let session: Stored | null = null;

function storage(): Storage | null {
  // Telegram sessions live per WebView launch; browser link logins survive a reload for their 12 h.
  try { return tg() ? sessionStorage : localStorage; } catch { return null; }
}

export function loadSession(): Stored | null {
  if (session) return session;
  try {
    const raw = storage()?.getItem(TOKEN_KEY);
    const s = raw ? (JSON.parse(raw) as Stored) : null;
    if (s && new Date(s.expires_at).getTime() > Date.now() + 60_000) session = s;
  } catch { /* corrupt or blocked storage */ }
  return session;
}

export function saveSession(s: SessionResponse | null): void {
  session = s ? { token: s.token, expires_at: s.expires_at } : null;
  try {
    if (session) storage()?.setItem(TOKEN_KEY, JSON.stringify(session));
    else storage()?.removeItem(TOKEN_KEY);
  } catch { /* ignore */ }
}

export const http = axios.create({ baseURL: OPS_API, withCredentials: true, timeout: 20000 });

http.interceptors.request.use((cfg) => {
  const s = loadSession();
  if (s) cfg.headers.Authorization = `Bearer ${s.token}`;
  return cfg;
});

// Inside Telegram an expired ops token is renewed silently from initData, once per request.
let renewing: Promise<boolean> | null = null;
http.interceptors.response.use(undefined, async (error: AxiosError) => {
  const cfg = error.config as (NonNullable<AxiosError['config']> & { _renewed?: boolean }) | undefined;
  const wa = tg();
  if (error.response?.status === 401 && wa?.initData && cfg && !cfg._renewed && !String(cfg.url).startsWith('/auth/')) {
    cfg._renewed = true;
    renewing ??= signInTelegram(wa.initData).then(() => true, () => false).finally(() => { renewing = null; });
    if (await renewing) return http(cfg);
  }
  if (error.response?.status === 401) window.dispatchEvent(new Event('ops:signed-out'));
  return Promise.reject(error);
});

export class OpsApiError extends Error {
  code: string;
  status: number;
  body: ApiErrorBody | null;
  constructor(status: number, body: ApiErrorBody | null, fallback: string) {
    super(body?.message || fallback);
    this.code = body?.code || (status === 0 ? 'offline' : 'error');
    this.status = status;
    this.body = body;
  }
}

export function asApiError(e: unknown): OpsApiError {
  if (e instanceof OpsApiError) return e;
  const ax = e as AxiosError<ApiErrorBody>;
  if (ax?.isAxiosError) {
    if (!ax.response) return new OpsApiError(0, null, 'No connection. Check the internet and try again');
    const body = ax.response.data && typeof ax.response.data === 'object' && 'message' in ax.response.data
      ? ax.response.data : null;
    return new OpsApiError(ax.response.status, body, 'Something went wrong. Try again');
  }
  return new OpsApiError(0, null, 'Something went wrong. Try again');
}

async function call<T>(p: Promise<{ data: T }>): Promise<T> {
  try { return (await p).data; } catch (e) { throw asApiError(e); }
}

export async function signInTelegram(initData: string): Promise<SessionResponse> {
  const s = await call(http.post<SessionResponse>('/auth/telegram', { init_data: initData }));
  saveSession(s);
  return s;
}

export async function signInLink(token: string): Promise<SessionResponse> {
  const s = await call(http.post<SessionResponse>('/auth/link', { token }));
  saveSession(s);
  return s;
}

export const api = {
  me: () => call(http.get<MeResponse>('/me')),
  summary: () => call(http.get<Summary>('/summary')),
  orders: (params: { stage?: string; q?: string; mine?: boolean } = {}) =>
    call(http.get<{ items: OrderItem[] }>('/orders', { params })).then((r) => r.items),
  order: (n: string) => call(http.get<OrderDetail>(`/orders/${encodeURIComponent(n)}`)),
  resolve: (text: string) =>
    call(http.get<{ order_number?: string; matches?: OrderItem[] }>('/resolve', { params: { text } })),
  transition: (n: string, body: { transition: string; params?: Record<string, unknown>; expected_version: number | null; note?: string | null }) =>
    call(http.post<WriteResponse>(`/orders/${encodeURIComponent(n)}/transition`, body)),
  undo: (n: string, eventId: number) =>
    call(http.post<WriteResponse>(`/orders/${encodeURIComponent(n)}/undo`, { event_id: eventId })),
  note: (n: string, text: string) => call(http.post<WriteResponse>(`/orders/${encodeURIComponent(n)}/note`, { text })),
  cardDetails: (n: string) => call(http.get<CardDetails>(`/orders/${encodeURIComponent(n)}/card-details`)),
  photo: (n: string, file: Blob, opts: { kind: string; markMade: boolean; expectedVersion: number | null },
    onProgress?: (fraction: number) => void) => {
    const fd = new FormData();
    fd.append('file', file, 'photo.jpg');
    fd.append('kind', opts.kind);
    fd.append('mark_made', String(opts.markMade));
    if (opts.expectedVersion != null) fd.append('expected_version', String(opts.expectedVersion));
    return call(http.post<PhotoResponse>(`/orders/${encodeURIComponent(n)}/photo`, fd, {
      timeout: 120000,
      onUploadProgress: (ev: AxiosProgressEvent) => onProgress?.(ev.total ? ev.loaded / ev.total : 0),
    }));
  },
  triage: () => call(http.get<{ items: OrderItem[]; total: number }>('/triage')),
  adopt: (items: { order_number: string; stage?: string | null }[]) =>
    call(http.post<{ message: string; results: { order_number: string; ok: boolean; message: string; stage?: string }[] }>(
      '/triage/adopt', items)),
  dismiss: (orderNumbers: string[]) => call(http.post<{ count: number }>('/triage/dismiss', { order_numbers: orderNumbers })),
};

export function fileUrl(relative: string): string {
  return OPS_API + relative;
}
