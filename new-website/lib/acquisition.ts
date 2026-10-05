/** Bounded first website-paid touch. This is browser-reported provenance, not a
 * native WhatsApp referral or proof of Meta attribution. No click IDs/PII stored. */
export type Acquisition = {
  experiment?: string;
  arm?: "prospecting" | "retargeting";
  campaign_id?: string;
  adset_id?: string;
  ad_id?: string;
  utm_source?: string;
  utm_medium?: string;
  utm_campaign?: string;
  utm_content?: string;
  first_touch_at: string;
  landing_path: string;
  provenance: "website_click";
};

export const ACQUISITION_KEY = "cc_acquisition_v1";
export const ACQUISITION_WINDOW_MS = 7 * 24 * 60 * 60 * 1000;
const SESSION_GAP_MS = 30 * 60 * 1000;
const UTM_FIELDS = ["utm_source", "utm_medium", "utm_campaign", "utm_content"] as const;
// Explicit launch identities; unknown experiments retain only generic paid UTMs/IDs.
// Creative labels are browser-reported context, never a replacement for the raw ad ID.
const EXPERIMENTS = {
  D01: ["prospecting", "retargeting"],
  D02: ["prospecting"],
  P03: ["prospecting"],
  T01: ["prospecting"],
  AE01: ["prospecting"],
} as const;
const D02_CREATIVES = new Set([
  "ace-control", "trader-challenger", "lucky-number",
  "ace-discovery", "crown-discovery", "zodiac-cancer",
  "ace-hv23", "crown-hv23", "millionaires-hv23", "bitcoin-hv23", "company-hv23",
  "name-crown-p27", "scrooge-p27", "portrait-p05", "monopoly-p05",
]);
const T01_CREATIVES = new Set(["ace", "trader", "crown", "cancer"]);
const P03_CREATIVES = new Set(["ace-control", "trader-reference", "lucky-number"]);
type StorageLike = Pick<Storage, "getItem" | "setItem" | "removeItem">;
type AnalyticsSession = { id: string; utm: Record<string, string>; collection_mode: "session" | "memory" };
const unavailableStorage: StorageLike = { getItem() { throw Error("unavailable"); }, setItem() { throw Error("unavailable"); }, removeItem() {} };
const memorySessions = new WeakMap<StorageLike, { id: string; t: number; utm: Record<string, string> }>();
let initializedBrowserWindow: Window | undefined;
const UUID_RE = /^[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}$/i;
export const newObservationId = (): string => {
  try { if (typeof crypto !== "undefined" && typeof crypto.randomUUID === "function") return crypto.randomUUID(); } catch { /* optional telemetry */ }
  // Compatibility-only opaque observation ID, never an authorisation token.
  const bytes = new Uint8Array(16);
  let randomized = false;
  try { if (typeof crypto !== "undefined" && typeof crypto.getRandomValues === "function") { crypto.getRandomValues(bytes); randomized = true; } } catch { /* optional telemetry */ }
  if (!randomized) for (let i = 0; i < bytes.length; i++) bytes[i] = Math.floor(Math.random() * 256);
  bytes[6] = (bytes[6] & 0x0f) | 0x40; bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = Array.from(bytes, byte => byte.toString(16).padStart(2, "0")).join("");
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
};
const label = (v: unknown, max = 100): string | undefined =>
  typeof v === "string" && /^[A-Za-z0-9_. -]+$/.test(v) ? v.trim().slice(0, max) || undefined : undefined;
const metaId = (v: unknown): string | undefined =>
  typeof v === "string" && /^\d{5,32}$/.test(v) ? v : undefined;

/** Strip unknown/unbounded metadata both before storage and at the server proxy. */
export function normalizeAcquisition(value: unknown, now = Date.now()): Acquisition | undefined {
  if (!value || typeof value !== "object" || Array.isArray(value)) return undefined;
  const v = value as Record<string, unknown>;
  const timestamp = typeof v.first_touch_at === "string" ? Date.parse(v.first_touch_at) : NaN;
  if (v.provenance !== "website_click" || !Number.isFinite(timestamp) ||
      timestamp > now + 60_000 || now - timestamp > ACQUISITION_WINDOW_MS) return undefined;
  const path = typeof v.landing_path === "string" ? v.landing_path : "";
  // Public catalogue routes only: never retain checkout/order tokens or query strings.
  if (!/^\/(?:ae(?:\/|$))?(?:design\/[a-z0-9-]+|designs(?:\/[a-z0-9-]+)?|go\/[a-z0-9-]+)?$/.test(path) || path.length > 200) return undefined;
  const out: Acquisition = {
    first_touch_at: new Date(timestamp).toISOString(), landing_path: path, provenance: "website_click",
  };
  for (const [experiment, arms] of Object.entries(EXPERIMENTS)) {
    if ((v.experiment === experiment || v.experiment === `CC-202609-${experiment}`) &&
        typeof v.arm === "string" && (arms as readonly string[]).includes(v.arm)) {
      out.experiment = experiment;
      out.arm = v.arm as Acquisition["arm"];
    }
  }
  for (const key of ["campaign_id", "adset_id", "ad_id"] as const) {
    const id = metaId(v[key]); if (id) out[key] = id;
  }
  for (const key of UTM_FIELDS) {
    const text = label(v[key]); if (text) out[key] = text;
  }
  if (!(out.experiment && out.arm) && !(out.utm_source && /^(paid_social|cpc|ppc|paid)$/i.test(out.utm_medium ?? ""))) return undefined;
  return out;
}

export function acquisitionFromUrl(search: string, pathname: string, now = Date.now()): Acquisition | undefined {
  const q = new URLSearchParams(search);
  return normalizeAcquisition({
    ...Object.fromEntries([...UTM_FIELDS, "experiment", "arm", "campaign_id", "adset_id", "ad_id"].map(k => [k, q.get(k)])),
    experiment: q.get("experiment") ?? ({ "cc-web-d01": "D01", "cc-web-d02": "D02", "cc-web-p03": "P03", "cc-web-t01": "T01", "cc-web-ae01": "AE01" } as Record<string, string>)[q.get("campaign") ?? ""],
    arm: q.get("arm") ?? q.get("cc_arm"),
    campaign_id: q.get("campaign_id") ?? q.get("cc_campaign_id"),
    adset_id: q.get("adset_id") ?? q.get("cc_adset_id"),
    ad_id: q.get("ad_id") ?? q.get("cc_ad_id"),
    first_touch_at: new Date(now).toISOString(), landing_path: pathname, provenance: "website_click",
  }, now);
}

export function captureAcquisition(storage: StorageLike, search: string, pathname: string, now = Date.now()): Acquisition | undefined {
  let saved: Acquisition | undefined;
  try { saved = normalizeAcquisition(JSON.parse(storage.getItem(ACQUISITION_KEY) ?? "null"), now); } catch { /* corrupted/blocked storage */ }
  if (saved) return saved; // A retargeting assist never overwrites the first paid touch.
  const incoming = acquisitionFromUrl(search, pathname, now);
  try {
    if (incoming) storage.setItem(ACQUISITION_KEY, JSON.stringify(incoming));
    else storage.removeItem(ACQUISITION_KEY);
  } catch { /* metadata is optional; checkout remains available */ }
  return incoming;
}

let memoryAcquisition: Acquisition | undefined;
export function getAcquisition(): Acquisition | undefined {
  if (typeof window === "undefined") return undefined;
  try {
    const saved = captureAcquisition(window.localStorage, window.location.search, window.location.pathname);
    memoryAcquisition = saved ?? normalizeAcquisition(memoryAcquisition);
  } catch {
    memoryAcquisition = normalizeAcquisition(memoryAcquisition) ?? acquisitionFromUrl(window.location.search, window.location.pathname);
  }
  return memoryAcquisition;
}

/** Session UTM rotation is independent from the seven-day acquisition record. */
export function analyticsSession(storage: StorageLike, search: string, now = Date.now()): AnalyticsSession {
  const q = new URLSearchParams(search);
  const incoming: Record<string, string> = {};
  for (const key of UTM_FIELDS) {
    const value = label(q.get(key) ?? (key === "utm_campaign" ? q.get("ref") : null));
    if (value) incoming[key] = value;
  }
  try {
    let previous: { id?: string; t?: number } = {};
    try { previous = JSON.parse(storage.getItem("cc_s") ?? "{}") ?? {}; } catch { /* reset below */ }
    const active = typeof previous.id === "string" && UUID_RE.test(previous.id) && typeof previous.t === "number" && now >= previous.t && now - previous.t < SESSION_GAP_MS;
    const id = active ? previous.id! : newObservationId();
    if (!active) storage.removeItem("cc_utm");
    let utm: Record<string, string> = {};
    try {
      const raw = JSON.parse(storage.getItem("cc_utm") ?? "{}");
      for (const key of UTM_FIELDS) { const v = label(raw?.[key]); if (v) utm[key] = v; }
    } catch { /* malformed attribution does not break analytics */ }
    // Empty first page must not lock out a later explicit tagged entry in this session.
    if (!Object.keys(utm).length) utm = incoming;
    storage.setItem("cc_s", JSON.stringify({ id, t: now }));
    storage.setItem("cc_utm", JSON.stringify(utm));
    return { id, utm, collection_mode: "session" };
  } catch {
    // A blocked browser gets a page-local session, never a shared identity.
    const previous = memorySessions.get(storage);
    const active = previous && now >= previous.t && now - previous.t < SESSION_GAP_MS;
    const session = { id: active ? previous.id : newObservationId(), t: now,
      utm: active && Object.keys(previous.utm).length ? previous.utm : incoming };
    memorySessions.set(storage, session);
    return { id: session.id, utm: session.utm, collection_mode: "memory" };
  }
}

export function browserAnalyticsSession(now = Date.now()): AnalyticsSession | undefined {
  if (typeof window === "undefined") return undefined;
  let storage = unavailableStorage;
  try { storage = window.sessionStorage; } catch { /* property access itself may fail */ }
  if (initializedBrowserWindow !== window) {
    initializedBrowserWindow = window;
    try {
      // Browsers can clone the opener's sessionStorage into a new tab. Isolate
      // that document instead of silently joining two browsing timelines.
      const navigation = window.performance?.getEntriesByType("navigation")[0] as PerformanceNavigationTiming | undefined;
      if (window.opener && navigation?.type !== "reload") {
        for (const key of ["cc_s", "cc_utm", "cc_journey_v1"]) storage.removeItem(key);
        memorySessions.delete(storage);
      }
    } catch { /* blocked storage still falls back to page-local memory below */ }
  }
  return analyticsSession(storage, window.location.search, now);
}

export function attributedWhatsAppUrl(href: string, acquisition: Acquisition | undefined): string {
  if (!acquisition?.arm) return href;
  const experiment = acquisition.experiment;
  if (!(experiment === "D01" && EXPERIMENTS.D01.includes(acquisition.arm)) &&
      !((experiment === "D02" || experiment === "P03" || experiment === "T01") && acquisition.arm === "prospecting")) return href;
  try {
    const url = new URL(href);
    if (url.protocol !== "https:" || url.hostname !== "wa.me" || url.pathname !== "/918999010753") return href;
    const creatives = experiment === "D02" ? D02_CREATIVES : experiment === "P03" ? P03_CREATIVES : experiment === "T01" ? T01_CREATIVES : undefined;
    const creative = creatives?.has(acquisition.utm_content ?? "") ? `-${acquisition.utm_content}` : "";
    const marker = `[ad:web-${experiment.toLowerCase()}-${acquisition.arm}${creative}]`;
    const context = (url.searchParams.get("text") ?? "").replace(/\s*\[ad:web-(?:d01-(?:prospecting|retargeting)|d02-prospecting(?:-(?:ace-control|trader-challenger|lucky-number|ace-discovery|crown-discovery|zodiac-cancer|ace-hv23|crown-hv23|millionaires-hv23|bitcoin-hv23|company-hv23|name-crown-p27|scrooge-p27|portrait-p05|monopoly-p05))?|p03-prospecting(?:-(?:ace-control|trader-reference|lucky-number))?|t01-prospecting(?:-(?:ace|trader|crown|cancer))?)\]/g, "");
    url.searchParams.set("text", `${context.trim()} ${marker}`.trim());
    return url.toString();
  } catch { return href; }
}
