/**
 * Funnel analytics — the single event interface (plan/09 event map).
 * P1 pages call track(); the GA4/Meta script wiring decides where events go.
 * Without analytics IDs configured this is a safe no-op (console.debug in dev).
 */

export type FunnelEvent =
  | { name: "view_lp"; campaign: string }
  | { name: "view_design"; slug: string }
  | { name: "compat_check_opened"; slug?: string }
  | { name: "method_selected"; method: "self" | "full"; surface: "pdp" | "checkout" | "go" | "home" }
  | { name: "tier_selected"; tier: "classic" | "tapnpay"; surface: "pdp" | "checkout" | "go" }
  | { name: "reserve_click"; plan: "deposit" | "cod"; slug?: string; campaign?: string }
  | { name: "custom_book_click"; tier: "classic" | "tapnpay"; method: "self" | "full"; images: number }
  | { name: "custom_booked"; value: number }
  | { name: "pickup_toggled"; on: boolean }
  | { name: "payment_pending" }
  | { name: "payment_success"; plan: "deposit" | "cod"; value: number }
  | { name: "payment_failed"; reason?: string }
  | { name: "details_completed"; orderId: string }
  | { name: "balance_paid"; value: number }
  | { name: "cod_confirmed" }
  | { name: "whatsapp_click"; context: string; refCode?: string }
  | { name: "video_play"; id: string; context: string }
  | { name: "faq_open"; q: string }
  | { name: "proof_video_progress"; percent: 25 | 50 | 75 | 100 }
  | { name: "ticker_pause" };

type GtagWindow = Window & {
  gtag?: (...args: unknown[]) => void;
  fbq?: (...args: unknown[]) => void;
  dataLayer?: unknown[];
};

/* ────────────── first-party beacon (admin Website Analytics) ──────────────
 * Every funnel event (plus page_view via PageViewTracker) is also beaconed to
 * our own backend through /api/track — powering the dashboard's admin-only
 * Website Analytics page. Privacy-clean: no cookies, no persistent visitor id
 * client-side (the backend derives a daily-rotating hash). Session id lives in
 * sessionStorage and rotates after 30 min of inactivity (Plausible model).
 */

const TRACK_URL = "/api/track";
const SESSION_KEY = "cc_s";
const UTM_KEY = "cc_utm";
const SESSION_GAP_MS = 30 * 60 * 1000;

function sessionId(): string {
  try {
    const now = Date.now();
    const raw = sessionStorage.getItem(SESSION_KEY);
    if (raw) {
      const s = JSON.parse(raw) as { id?: string; t?: number };
      if (s.id && typeof s.t === "number" && now - s.t < SESSION_GAP_MS) {
        sessionStorage.setItem(SESSION_KEY, JSON.stringify({ id: s.id, t: now }));
        return s.id;
      }
    }
    const id =
      typeof crypto !== "undefined" && "randomUUID" in crypto
        ? crypto.randomUUID()
        : `${now.toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
    sessionStorage.setItem(SESSION_KEY, JSON.stringify({ id, t: now }));
    return id;
  } catch {
    return "no-storage";
  }
}

/** First-touch UTM/ref attribution, captured once per session. */
function sessionUtm(): Record<string, string> {
  try {
    const raw = sessionStorage.getItem(UTM_KEY);
    if (raw) return JSON.parse(raw) as Record<string, string>;
    const q = new URLSearchParams(window.location.search);
    const utm: Record<string, string> = {};
    const src = q.get("utm_source");
    const med = q.get("utm_medium");
    const camp = q.get("utm_campaign") || q.get("ref");
    if (src) utm.utm_source = src.slice(0, 100);
    if (med) utm.utm_medium = med.slice(0, 100);
    if (camp) utm.utm_campaign = camp.slice(0, 100);
    sessionStorage.setItem(UTM_KEY, JSON.stringify(utm));
    return utm;
  } catch {
    return {};
  }
}

function beacon(name: string, params: Record<string, unknown>): void {
  try {
    const value = typeof params.value === "number" ? params.value : undefined;
    const payload = JSON.stringify({
      events: [
        {
          event: name,
          session_id: sessionId(),
          path: window.location.pathname,
          referrer: document.referrer ? document.referrer.slice(0, 500) : undefined,
          ...sessionUtm(),
          value,
          meta: Object.keys(params).length ? params : undefined,
        },
      ],
    });
    // sendBeacon survives tab-close; same-origin so the JSON blob needs no CORS dance.
    const blob = new Blob([payload], { type: "application/json" });
    if (navigator.sendBeacon?.(TRACK_URL, blob)) return;
    fetch(TRACK_URL, {
      method: "POST",
      body: payload,
      keepalive: true,
      headers: { "Content-Type": "application/json" },
    }).catch(() => {});
  } catch {
    /* analytics must never break the funnel */
  }
}

/** Page view beacon — fired by PageViewTracker on every route change.
 *  First-party only (GA4's enhanced measurement handles its own page_views). */
export function trackPageView(): void {
  if (typeof window === "undefined") return;
  beacon("page_view", {});
}

/**
 * Funnel event → Meta Pixel STANDARD event mapping. Standard events feed Meta's
 * ad optimisation/attribution directly; everything unmapped goes out as a
 * trackCustom with the funnel name. Purchase fires only on money actually moving
 * (payment_success = deposit, balance_paid = balance) so ROAS reads real rupees.
 */
const META_STANDARD_EVENTS: Partial<Record<FunnelEvent["name"], string>> = {
  view_design: "ViewContent",
  reserve_click: "InitiateCheckout",
  custom_book_click: "InitiateCheckout",
  payment_success: "Purchase",
  balance_paid: "Purchase",
  details_completed: "CompleteRegistration",
  whatsapp_click: "Contact",
};

/** Fire a funnel event to every configured sink. Safe to call anywhere client-side. */
export function track(event: FunnelEvent): void {
  if (typeof window === "undefined") return;
  const w = window as GtagWindow;
  const { name, ...params } = event;
  try {
    w.gtag?.("event", name, params);
    w.dataLayer?.push({ event: name, ...params });
    if (w.fbq) {
      const fbParams: Record<string, unknown> = { ...params };
      // Meta requires currency alongside value (Purchase etc.); all values are INR.
      if (typeof fbParams.value === "number") fbParams.currency = "INR";
      const standard = META_STANDARD_EVENTS[name];
      if (standard) w.fbq("track", standard, fbParams);
      else w.fbq("trackCustom", name, fbParams);
    }
    beacon(name, params);
    if (process.env.NODE_ENV !== "production") {
      console.debug("[analytics]", name, params);
    }
  } catch {
    /* analytics must never break the funnel */
  }
}
