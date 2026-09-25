"use client";
// lib/checkout/session.ts — carries order context across the reserve → details → done
// routes without putting the sensitive order token in the URL. sessionStorage-scoped:
// survives the same-tab redirect after payment, gone when the tab closes. If it's
// missing (e.g. the customer opened the details link fresh from WhatsApp), the details
// page degrades gracefully and points them to their WhatsApp thread.

import type { Method, PaymentPlan, Tier } from "@/lib/types";
import type { Acquisition } from "../acquisition";

export type CheckoutSession = {
  orderNumber: string;
  /** Authorises the post-payment details update (from the create response). */
  orderToken?: string;
  /** "custom" for a bring-your-own-design booking (drives the /checkout/done variant);
   *  absent/"catalog" for a normal reserve. */
  kind?: "custom" | "catalog";
  /** Number of reference images attached to a custom brief (for the done-page recap). */
  customImageCount?: number;
  designSlug: string;
  designName: string;
  tier: Tier;
  method: Method;
  plan: PaymentPlan;
  phone: string;
  email?: string;
  /** Online order total in ₹ (deposit + balance, before COD surcharge). */
  total: number;
  /** Amount paid now in ₹. */
  payNow: number;
  /** Balance collected before dispatch (deposit/full plans), ₹. */
  balanceBeforeDispatch: number;
  /** Cash due on delivery for COD (₹), else 0. */
  codCashDue: number;
  /** Whether the customer took the +₹400 doorstep-pickup add-on (full-service only). */
  pickup: boolean;
  /** The pickup fee actually charged (₹400 when taken, else 0). */
  pickupFee: number;
  campaign?: string;
  acquisition?: Acquisition;
};

const KEY = (order: string) => `cc_checkout_${order.toUpperCase()}`;

export function saveSession(s: CheckoutSession): void {
  try {
    sessionStorage.setItem(KEY(s.orderNumber), JSON.stringify(s));
  } catch {
    /* private mode / disabled storage — the flow still works via the URL order number */
  }
}

export function loadSession(orderNumber: string): CheckoutSession | null {
  try {
    const raw = sessionStorage.getItem(KEY(orderNumber));
    return raw ? (JSON.parse(raw) as CheckoutSession) : null;
  } catch {
    return null;
  }
}

export function clearSession(orderNumber: string): void {
  try {
    sessionStorage.removeItem(KEY(orderNumber));
  } catch {
    /* ignore */
  }
}

/* ─────────────────────────  custom-design draft (upload → checkout)  ─────────
 * The /custom page uploads the reference files (getting durable refs back) BEFORE it
 * hands off to /checkout, so the money path stays a single flow. The refs + the optional
 * note ride this sessionStorage draft across the /custom → /checkout redirect; checkout
 * reads it to show "{N} design files attached" and to build the order requirements. If it
 * is missing (someone opened /checkout?design=custom fresh), checkout degrades gracefully
 * and notes the files will be collected on WhatsApp. */
export type CustomDraft = {
  /** Durable upload refs + original names from /api/custom/upload (may be testMode refs). */
  refs: { ref: string; name: string }[];
  /** The optional "anything we should know?" line. Empty string when skipped. */
  note: string;
};

const CUSTOM_DRAFT_KEY = "cc_custom_draft";

export function saveCustomDraft(d: CustomDraft, market: "IN" | "AE" = "IN"): void {
  try {
    sessionStorage.setItem(market === "AE" ? `${CUSTOM_DRAFT_KEY}_ae` : CUSTOM_DRAFT_KEY, JSON.stringify(d));
  } catch {
    /* private mode / disabled storage — checkout degrades to the WhatsApp-collect path */
  }
}

export function loadCustomDraft(market: "IN" | "AE" = "IN"): CustomDraft | null {
  try {
    const raw = sessionStorage.getItem(market === "AE" ? `${CUSTOM_DRAFT_KEY}_ae` : CUSTOM_DRAFT_KEY);
    return raw ? (JSON.parse(raw) as CustomDraft) : null;
  } catch {
    return null;
  }
}

export function clearCustomDraft(): void {
  try {
    sessionStorage.removeItem(CUSTOM_DRAFT_KEY);
  } catch {
    /* ignore */
  }
}

/** Marker set right before opening Razorpay, so a WebView-killed return can show the
 *  pending screen instead of a blank reserve form (plan/09 UPI app-switch reality). */
const PENDING_KEY = "cc_checkout_pending";

export function markPending(context: { designSlug: string; tier: Tier; method: Method; plan: PaymentPlan }): void {
  try {
    sessionStorage.setItem(PENDING_KEY, JSON.stringify({ ...context, at: Date.now() }));
  } catch {
    /* ignore */
  }
}

export function readPending(): { designSlug: string; tier: Tier; method: Method; plan: PaymentPlan; at: number } | null {
  try {
    const raw = sessionStorage.getItem(PENDING_KEY);
    return raw ? JSON.parse(raw) : null;
  } catch {
    return null;
  }
}

export function clearPending(): void {
  try {
    sessionStorage.removeItem(PENDING_KEY);
  } catch {
    /* ignore */
  }
}
