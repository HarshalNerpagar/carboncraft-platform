import { analyticsSession, browserAnalyticsSession, newObservationId } from "./acquisition";

/** Observations from this browser session, not identified ad views or causal credit.
 * No cookie, cross-session visitor identifier, IP matching or customer data. The
 * existing seven-day acquisition record remains a separate first-touch claim. */
export type JourneyTouch = {
  event_id: string;
  occurred_at: string;
  session_id: string;
  landing_path: string;
  campaign_id?: string;
  adset_id?: string;
  ad_id?: string;
  experiment?: string;
  arm?: string;
  utm_source?: string;
  utm_medium?: string;
  utm_campaign?: string;
  utm_content?: string;
};
export type JourneyContext = {
  schema_version: 1;
  session_id: string;
  checkout_key?: string;
  collection_mode: "session" | "memory";
  touches: JourneyTouch[];
  truncated: boolean;
};
type StorageLike = Pick<Storage, "getItem" | "setItem" | "removeItem">;
type JourneyState = JourneyContext & { last_entry?: string };
export const JOURNEY_KEY = "cc_journey_v1";
export const MAX_JOURNEY_TOUCHES = 40;
const MAX_AGE_MS = 7 * 24 * 60 * 60 * 1000;
const LABELS = ["experiment", "arm", "utm_source", "utm_medium", "utm_campaign", "utm_content"] as const;
const IDS = ["campaign_id", "adset_id", "ad_id"] as const;
const memoryStates = new WeakMap<StorageLike, JourneyState>();
const unavailableStorage: StorageLike = { getItem() { throw Error("unavailable"); }, setItem() { throw Error("unavailable"); }, removeItem() {} };
const object = (value: unknown): Record<string, unknown> | undefined => value && typeof value === "object" && !Array.isArray(value) ? value as Record<string, unknown> : undefined;
const id = (value: unknown): string | undefined => typeof value === "string" && /^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/i.test(value) ? value : undefined;
const label = (value: unknown, max = 100): string | undefined => typeof value === "string" && value.length <= max && /^[A-Za-z0-9_. -]+$/.test(value) ? value.trim() || undefined : undefined;
const metaId = (value: unknown): string | undefined => typeof value === "string" && /^\d{5,32}$/.test(value) ? value : undefined;

/** Never retain query strings or checkout/order tokens in touch destinations. */
export function safeJourneyPath(path: unknown): string | undefined {
  return typeof path === "string" && path.length <= 200 &&
    /^\/(?:ae(?:\/|$))?(?:design\/[a-z0-9-]+|designs(?:\/[a-z0-9-]+)?|go\/[a-z0-9-]+|custom|how-it-works|faq|reviews|contact)?$/.test(path) ? path : undefined;
}

export function normalizeJourneyContext(value: unknown, now = Date.now()): JourneyContext | undefined {
  const raw = object(value);
  if (!raw || raw.schema_version !== 1 || !id(raw.session_id) ||
      !["session", "memory"].includes(String(raw.collection_mode)) || !Array.isArray(raw.touches)) return undefined;
  const seen = new Set<string>();
  const touches: JourneyTouch[] = [];
  // Bound work as well as output; discard oversized client arrays instead of walking them.
  if (raw.touches.length > MAX_JOURNEY_TOUCHES) return undefined;
  for (const input of raw.touches) {
    const touch = object(input);
    if (!touch || !id(touch.event_id) || touch.session_id !== raw.session_id || !safeJourneyPath(touch.landing_path)) continue;
    const time = typeof touch.occurred_at === "string" && /(?:Z|[+-]\d{2}:\d{2})$/.test(touch.occurred_at) ? Date.parse(touch.occurred_at) : NaN;
    if (!Number.isFinite(time) || time > now + 60_000 || now - time > MAX_AGE_MS || seen.has(String(touch.event_id))) continue;
    const clean: JourneyTouch = { event_id: String(touch.event_id), occurred_at: new Date(time).toISOString(), session_id: String(raw.session_id), landing_path: String(touch.landing_path) };
    for (const key of IDS) { const parsed = metaId(touch[key]); if (parsed) clean[key] = parsed; }
    for (const key of LABELS) { const parsed = label(touch[key], key === "experiment" || key === "arm" ? 64 : 100); if (parsed) clean[key] = parsed; }
    if (!IDS.some(key => clean[key]) && !clean.utm_source && !clean.utm_campaign && !clean.experiment) continue;
    seen.add(clean.event_id); touches.push(clean);
  }
  touches.sort((a, b) => Date.parse(a.occurred_at) - Date.parse(b.occurred_at));
  const checkoutKey = id(raw.checkout_key);
  return { schema_version: 1, session_id: String(raw.session_id), collection_mode: raw.collection_mode as JourneyContext["collection_mode"], touches,
    truncated: raw.truncated === true, ...(checkoutKey ? { checkout_key: checkoutKey } : {}) };
}

function entryFromUrl(search: string, pathname: string): Omit<JourneyTouch, "session_id" | "event_id" | "occurred_at"> | undefined {
  const path = safeJourneyPath(pathname);
  if (!path || search.length > 4096) return undefined;
  const q = new URLSearchParams(search);
  const entry: Omit<JourneyTouch, "session_id" | "event_id" | "occurred_at"> = { landing_path: path };
  for (const key of IDS) { const parsed = metaId(q.get(key) ?? q.get(`cc_${key}`)); if (parsed) entry[key] = parsed; }
  for (const key of LABELS) { const parsed = label(q.get(key) ?? (key === "arm" ? q.get("cc_arm") : null), key === "experiment" || key === "arm" ? 64 : 100); if (parsed) entry[key] = parsed; }
  if (!entry.utm_campaign) { const parsed = label(q.get("campaign") ?? q.get("ref")); if (parsed) entry.utm_campaign = parsed; }
  return IDS.some(key => entry[key]) || entry.utm_source || entry.utm_campaign || entry.experiment ? entry : undefined;
}

/** Append a changed tagged arrival; rendering/reloading the same tagged entry is
 * idempotent. An untagged navigation keeps evidence but ends that entry marker. */
export function captureJourney(storage: StorageLike, search: string, pathname: string, now = Date.now(), suppliedSession?: ReturnType<typeof analyticsSession>): JourneyContext {
  const session = suppliedSession ?? analyticsSession(storage, search, now);
  let previous = memoryStates.get(storage);
  if (session.collection_mode === "session") {
    try {
      const parsed = object(JSON.parse(storage.getItem(JOURNEY_KEY) ?? "null"));
      const normalized = normalizeJourneyContext(parsed, now);
      if (normalized) previous = { ...normalized, last_entry: typeof parsed?.last_entry === "string" ? parsed.last_entry.slice(0, 1500) : undefined };
    } catch { /* in-memory state still available */ }
  }
  const state: JourneyState = previous?.session_id === session.id ? previous : {
    schema_version: 1, session_id: session.id, touches: [], collection_mode: session.collection_mode, truncated: false,
  };
  state.collection_mode = session.collection_mode;
  const incoming = entryFromUrl(search, pathname);
  // Identity tags define an entry; an internal route carrying those tags is not another ad click.
  const signature = incoming ? JSON.stringify(Object.fromEntries([...IDS, ...LABELS].map(key => [key, incoming[key]]))) : undefined;
  if (incoming && signature !== state.last_entry) {
    state.touches.push({ ...incoming, event_id: newObservationId(), occurred_at: new Date(now).toISOString(), session_id: session.id });
    if (state.touches.length > MAX_JOURNEY_TOUCHES) {
      state.touches = [state.touches[0], ...state.touches.slice(-(MAX_JOURNEY_TOUCHES - 1))];
      state.truncated = true;
    }
  }
  state.last_entry = signature;
  memoryStates.set(storage, state);
  try { if (session.collection_mode === "session") storage.setItem(JOURNEY_KEY, JSON.stringify(state)); } catch { state.collection_mode = "memory"; }
  return { schema_version: 1, session_id: state.session_id, collection_mode: state.collection_mode, touches: state.touches.map(touch => ({ ...touch })), truncated: state.truncated };
}

export function getJourneyContext(checkoutKey?: string, now = Date.now()): JourneyContext | undefined {
  if (typeof window === "undefined") return undefined;
  try {
    const session = browserAnalyticsSession(now);
    if (!session) return undefined;
    let storage = unavailableStorage;
    try { storage = window.sessionStorage; } catch { /* property access may fail */ }
    const journey = captureJourney(storage, window.location.search, window.location.pathname, now, session);
    return { ...journey, ...(id(checkoutKey) ? { checkout_key: checkoutKey } : {}) };
  } catch { return undefined; /* optional evidence must never block checkout */ }
}
