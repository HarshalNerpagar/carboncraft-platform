import { type AdvanceOffer, offerEvidence } from "./advance-offer";
import { sendGoogleEvent } from "./google-analytics";
/**
 * Funnel analytics — the single event interface (plan/09 event map).
 * P1 pages call track(); the GA4/Meta script wiring decides where events go.
 * Without analytics IDs configured this is a safe no-op (console.debug in dev).
 */
import { browserAnalyticsSession, getAcquisition, newObservationId } from "./acquisition";
import { getJourneyContext } from "./journey";
import { pixelPageContext, sendMetaEvent } from "./meta-pixel";

export type FunnelEvent = ({ currency?: "INR" | "AED"; market?: "IN" | "AE" } & (
  | { name: "advance_offer_exposure"; offer: AdvanceOffer; surface: string }
  | { name: "view_lp"; campaign: string }
  | { name: "view_design"; slug: string }
  | { name: "compat_check_opened"; slug?: string }
  | { name: "method_selected"; method: "self" | "full"; surface: "pdp" | "checkout" | "go" | "home" }
  | { name: "tier_selected"; tier: "classic" | "tapnpay"; surface: "pdp" | "checkout" | "go" }
  | { name: "reserve_click"; plan: "deposit" | "cod"; slug?: string; campaign?: string }
  | { name: "checkout_started"; plan: "deposit" | "cod"; slug: string; campaign?: string }
  | { name: "payment_started"; plan: "deposit" | "cod"; slug: string; campaign?: string }
  | { name: "custom_book_click"; tier: "classic" | "tapnpay"; method: "self" | "full"; images: number }
  | { name: "custom_booked"; value: number }
  | { name: "pickup_toggled"; on: boolean }
  | { name: "payment_pending" }
  | { name: "payment_success"; plan: "deposit" | "cod"; value: number; paymentVerified: true; eventId: string; slug?: string }
  | { name: "payment_failed"; reason?: string }
  | { name: "details_completed"; orderId: string }
  | { name: "balance_paid"; value: number }
  | { name: "cod_confirmed" }
  | { name: "whatsapp_click"; context: string; refCode?: string }
  | { name: "video_open"; id: string; context: string }
  | { name: "order_guide_prompt_shown" | "order_guide_prompt_dismissed"; id: string; context: string }
  | { name: "video_play"; id: string; context: string }
  | { name: "faq_open"; q: string }
  | { name: "proof_video_progress"; percent: 25 | 50 | 75 | 100 }
  | { name: "ticker_pause" }));

type GtagWindow = Window & {
  gtag?: (...args: unknown[]) => void;
  fbq?: (...args: unknown[]) => void;
  dataLayer?: unknown[];
  __ccGaExternalPageView?: boolean;
};

/* ────────────── first-party beacon (admin Website Analytics) ──────────────
 * Every funnel event (plus page_view via PageViewTracker) is also beaconed to
 * our own backend through /api/track — powering the dashboard's admin-only
 * Website Analytics page. No cookies or persistent visitor id
 * client-side (the backend derives a daily-rotating hash). A separate bounded
 * first-paid acquisition record preserves marketing provenance. Session id lives in
 * sessionStorage and rotates after 30 min of inactivity. Observed tagged entries
 * append within that session; they do not establish a person's identity.
 */

const TRACK_URL = "/api/track";

function beacon(name: string, params: Record<string, unknown>, offer?: AdvanceOffer): void {
  try {
    const session = browserAnalyticsSession();
    if (!session) return;
    const journey = getJourneyContext();
    // Legacy analytics value aggregates are INR-only; AED remains labelled in metadata.
    const value = typeof params.value === "number" && params.currency !== "AED" ? params.value : undefined;
    // The event store has campaign columns but no utm_content column. Keep the
    // bounded creative label in its supported metadata field for cell reporting.
    const latestTouch = journey?.touches.at(-1);
    const meta = { ...params, ...(session.utm.utm_content ? { utm_content: session.utm.utm_content } : {}),
      ...(latestTouch ? { journey_touch_id: latestTouch.event_id } : {}) };
    const payload = JSON.stringify({
      ...(offer ? { advance_offer: offer } : {}),
      events: [
        {
          event: name,
          event_id: name === "payment_success" && typeof params.eventId === "string" ? params.eventId.replace(/^cc-first-paid-/, "") : newObservationId(),
          occurred_at: new Date().toISOString(),
          session_id: session.id,
          journey_context: journey,
          path: window.location.pathname,
          referrer: document.referrer ? document.referrer.slice(0, 500) : undefined,
          ...session.utm,
          value,
          meta: Object.keys(meta).length ? meta : undefined,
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

let lastPixelPath: string | undefined;
/** One explicit page view per pathname transition for both SDKs. */
export function trackPageView(): void {
  if (typeof window !== "undefined" && /^\/(?:delivery\/address|pickup\/forward|card-details)\//.test(window.location.pathname)) return;
  if (typeof window === "undefined") return;
  getAcquisition();
  if (lastPixelPath !== window.location.pathname) {
    const initialView = lastPixelPath === undefined;
    lastPixelPath = window.location.pathname;
    sendMetaEvent("track", "PageView", pixelPageContext());
    // Hosting's Google tag already sends the document's first view. App Router
    // transitions still need explicit events; local builds own their first view too.
    if (!initialView || !(window as GtagWindow).__ccGaExternalPageView) {
      sendGoogleEvent("page_view", { ...pixelPageContext(), page_title:document.title });
    }
  }
  beacon("page_view", {});
}

/**
 * Funnel event → Meta Pixel STANDARD event mapping. Standard events feed Meta's
 * ad optimisation/attribution directly; everything unmapped goes out as a
 * trackCustom with the funnel name. Purchase means one verified first payment per
 * order. Later balance cash is a custom event, never another acquired order.
 */
const META_STANDARD_EVENTS: Partial<Record<FunnelEvent["name"], string>> = {
  view_design: "ViewContent",
  checkout_started: "InitiateCheckout",
  payment_success: "Purchase",
  details_completed: "CompleteRegistration",
  whatsapp_click: "Contact",
};

/** Fire a funnel event to every configured sink. Safe to call anywhere client-side. */
export function track(event: FunnelEvent): void {
  if (typeof window !== "undefined" && /^\/(?:delivery\/address|pickup\/forward|card-details)\//.test(window.location.pathname)) return;
  if (typeof window === "undefined") return;
  getAcquisition(); // Also covers a tagged entry on the same pathname before navigation.
  if (event.name === "payment_success" && (event.paymentVerified !== true ||
      !/^cc-first-paid-[a-f0-9-]{36}$/i.test(event.eventId) || !Number.isFinite(event.value) || event.value <= 0)) return;
  const isUae = /^\/ae(?:\/|$)/.test(window.location.pathname);
  // Monetary UAE events must carry verified currency; never infer payment money from URL.
  if ("value" in event && isUae && !event.currency) return;
  if (event.currency !== undefined && event.currency !== "INR" && event.currency !== "AED") return;
  const currency = event.currency ?? (isUae ? "AED" : "INR");
  const market = event.market ?? (isUae ? "AE" : "IN");
  const w = window as GtagWindow;
  const { name, ...rawParams } = event;
  const offer = "offer" in event ? event.offer : undefined;
  const params: Record<string, unknown> = { ...rawParams, ...offerEvidence(offer || null), currency, market };
  delete params.advance_visitor; // Assignment identity stays first-party.
  delete params.offer; // Signed quote travels only to the same-origin ingest proxy.
  try {
    const id = event.name === 'payment_success' ? event.eventId : undefined;
    const gaParams:Record<string,unknown> = {...params,...('value' in params && typeof params.value === 'number' ? {currency} : {})};
    sendGoogleEvent(name,gaParams,id);
    if(event.name === 'view_design' || event.name === 'checkout_started') {
      sendGoogleEvent(event.name === 'view_design' ? 'view_item' : 'begin_checkout', {currency,items:[{item_id:event.slug}]});
    }
    if(event.name === 'payment_success') {
      sendGoogleEvent('purchase',{transaction_id:event.eventId,value:event.value,currency,...(event.slug ? {items:[{item_id:event.slug,quantity:1}]} : {})},event.eventId);
    }
    w.dataLayer?.push({ event: name, ...params });
  } catch { /* A failing analytics sink must not suppress the other sinks. */ }
  try {
      const fbParams: Record<string, unknown> = { ...params, ...pixelPageContext() };
      // Value and currency travel together; order money is never silently relabelled.
      if (typeof fbParams.value === "number") fbParams.currency = currency;
      if (name === "view_design" || name === "checkout_started") {
        fbParams.currency = currency;
        if ("slug" in event && event.slug) {
          fbParams.content_ids = [event.slug];
          fbParams.content_type = "product";
        }
      }
      const standard = META_STANDARD_EVENTS[name];
      if (name === "payment_success" && event.name === "payment_success") {
        sendMetaEvent("track", "Purchase", { value: event.value, currency }, event.eventId);
      } else if (standard) sendMetaEvent("track", standard, fbParams);
      else sendMetaEvent("trackCustom", name, fbParams);
  } catch { /* analytics must never break the funnel */ }
  beacon(name, params, offer);
  if (process.env.NODE_ENV !== "production") {
    console.debug("[analytics]", name, params);
  }
}
