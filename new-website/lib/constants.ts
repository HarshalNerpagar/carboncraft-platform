// lib/constants.ts — THE single source of truth for money, contact, claims & copy.
// RULE (plan/04 + plan/09): no magic pricing numbers anywhere else, ever. Import from here.
// Every business number is either derived by a helper below or tagged OWNER-VERIFY / OWNER-CONFIRM.

import type { Method, Tier } from "./types";

/* ─────────────────────────  CONTACT (the ONE number)  ───────────────────── */

/** Canonical WhatsApp number — the ONLY number, everywhere (plan ground rules + plan/09). */
export const WHATSAPP_NUMBER = "918999010753";
/** Human-readable form for on-page display (plan/04 official-channels copy). */
export const WHATSAPP_DISPLAY = "+91 89990 10753";
export const SITE_DOMAIN = "carboncraft.in";

/**
 * Build a wa.me deep link with prefilled text and an optional attribution ref code.
 * Ref codes ride EVERY prefill so chat-attributed reserves reconcile per campaign (plan/09).
 * e.g. waLink("Hi! Looking at Mahakaal", "M7-K3")
 */
export function waLink(context: string, refCode?: string): string {
  const parts = [context.trim()];
  if (refCode) parts.push(`[${refCode}]`);
  return `https://wa.me/${WHATSAPP_NUMBER}?text=${encodeURIComponent(parts.join(" "))}`;
}

/* ─────────────────────────  PRICING MODEL (plan/04 v3)  ──────────────────── */

/**
 * Reserve deposit, PER TIER (plan/04 v3): Classic reserves with ₹1,000, TapNpay with
 * ₹2,000. Refundable until engraving starts. Always read it via depositFor(tier) — never
 * assume a single site-wide deposit again.
 */
export const DEPOSIT: Record<Tier, number> = { classic: 1000, tapnpay: 2000 };
/** The reserve deposit charged online now for a tier (₹). */
export function depositFor(tier: Tier): number {
  return DEPOSIT[tier];
}
/** COD adds +20% ON THE BALANCE (never on the deposit) (plan/04). */
export const COD_SURCHARGE_RATE = 0.2;
/** Classic's full-service premium: insured-courier-both-ways cost, never a "DIY discount" (plan/04). */
export const FULL_SERVICE_PREMIUM = 500;
/** Re-Transfer service: new chip into your existing metal card (plan/04, ~65 expiry objections). */
export const RE_TRANSFER_PRICE = 499;
/**
 * Doorstep card-pickup add-on for Full-Service orders (₹). Optional, never pre-selected.
 * Charged UPFRONT with the reserve deposit (the pickup happens before dispatch), so it
 * rides pay-now + order total but never changes the balance/COD math. SINGLE SOURCE OF TRUTH.
 */
export const PICKUP_FEE = 400;
/** The pickup fee actually charged for an order — ₹400 when taken, else 0. */
export function pickupFee(on: boolean): number {
  return on ? PICKUP_FEE : 0;
}

/**
 * Bring-your-own-design surcharge (₹): a flat ₹1,000 added on top of the tier + method a
 * custom customer picks (owner 2026-07-17). It pays for the bespoke work a catalog card
 * doesn't need — the design team reviews the uploaded art, prepares an engrave-ready proof
 * on WhatsApp, and confirms it can be cut cleanly before crafting. Custom is CLASSIC-ONLY in
 * V1, so a custom self-transfer is 2,999 + 1,000 = ₹3,999 and a custom full-service is
 * 3,499 + 1,000 = ₹4,499. The booking deposit is still the tier deposit (depositFor) —
 * Classic ₹1,000, collected upfront to open the order (the owner's "₹1,000 to book"); the
 * balance follows before dispatch. SINGLE SOURCE OF TRUTH for the surcharge.
 */
export const CUSTOM_SURCHARGE = 1000;
/** Max reference images a customer may attach to a custom brief (owner: "four to five"). */
export const MAX_CUSTOM_IMAGES = 5;
/** Per-file upload ceiling for custom reference images (bytes). */
export const MAX_CUSTOM_IMAGE_BYTES = 12 * 1024 * 1024; // 12 MB
/**
 * Total for a custom order = the chosen tier + method price + the flat custom surcharge.
 * Composes with the existing method/deposit/COD/pickup helpers: feed customTotal() into
 * balanceFor/codBalance/payNowAmount exactly like a catalog total.
 */
export function customTotal(tier: Tier, method: Method): number {
  return methodTotal(tier, method) + CUSTOM_SURCHARGE;
}

export interface TierPricing {
  tier: Tier;
  name: string;
  /** Declared MRP anchor for the strikethrough (owner declares as printed MRP — plan/04). */
  anchor: number;
  /**
   * Fulfilment methods this tier offers. Classic offers both self & full. TapNpay is
   * FULL-SERVICE ONLY (plan/04 v3): the tap antenna is rebuilt in our workshop, so it can
   * never be a home self-transfer. Drives availableMethods() and the PDP/LP method cards.
   */
  methods: Method[];
  /** Self-transfer total. Present ONLY when the tier offers self-transfer (Classic). */
  self?: number;
  /** Headline total: Classic full = self + premium; TapNpay's single full-service price. */
  full: number;
}

/** Classic keeps both methods and its self headline (typed so classic.self stays a number). */
const CLASSIC: TierPricing & { self: number } = {
  tier: "classic",
  name: "Classic Metal",
  anchor: 5999,
  methods: ["self", "full"],
  self: 2999,
  full: 3499, // = self + FULL_SERVICE_PREMIUM
};

/** TapNpay is full-service ONLY at a single ₹6,999 price — no self price exists (plan/04 v3). */
const TAPNPAY: TierPricing = {
  tier: "tapnpay",
  name: "TapNpay Metal",
  anchor: 12000,
  methods: ["full"],
  full: 6999,
};

export const PRICING = { classic: CLASSIC, tapnpay: TAPNPAY };

/** One-line honest diff shown in the tier selector (plan/04 tier story). */
export const TIER_TAP: Record<Tier, "yes" | "no"> = { classic: "no", tapnpay: "yes" };

/* ─────────────────────────  PRICING HELPERS (no magic numbers)  ──────────── */

/** Fulfilment methods a tier offers. TapNpay is full-service only (plan/04 v3). */
export function availableMethods(tier: Tier): Method[] {
  return PRICING[tier].methods;
}

/**
 * Total price for a tier + method. TapNpay is full-service only, so it NORMALISES any
 * method argument (including a legacy ?method=self link) to its single ₹6,999 price.
 */
export function methodTotal(tier: Tier, method: Method): number {
  const p = PRICING[tier];
  if (method === "self" && p.methods.includes("self") && p.self != null) return p.self;
  return p.full;
}

/** Full-service premium over self, per tier (₹). Classic ₹500; TapNpay 0 (it has no self). */
export function fullServicePremium(tier: Tier): number {
  const p = PRICING[tier];
  return p.self != null ? p.full - p.self : 0;
}

/** Balance payable before dispatch after the tier's deposit (deposit/full plans). */
export function balanceFor(tier: Tier, total: number): number {
  return total - depositFor(tier);
}

/** Cash balance under COD = balance + 20% surcharge, rounded to the nearest rupee. */
export function codBalance(tier: Tier, total: number): number {
  return Math.round(balanceFor(tier, total) * (1 + COD_SURCHARGE_RATE));
}

/** Full COD amount actually paid = the tier's online deposit + cash balance. */
export function codTotal(tier: Tier, total: number): number {
  return depositFor(tier) + codBalance(tier, total);
}

/** How much a COD buyer pays over the online total — shown so they can choose to save it. */
export function codSurcharge(tier: Tier, total: number): number {
  return codTotal(tier, total) - total;
}

/**
 * Amount charged to Razorpay now (plan/09 create-order amounts) = the tier's reserve
 * deposit (Classic ₹1,000 / TapNpay ₹2,000) PLUS the optional doorstep-pickup add-on when
 * taken (charged upfront, before dispatch). Both plans reserve online; the balance is
 * collected later — before dispatch (deposit) or in cash on delivery (cod). The pickup add
 * only ever touches pay-now + order total, never the balance/COD math.
 */
export function payNowAmount(tier: Tier, pickup = false): number {
  return depositFor(tier) + pickupFee(pickup);
}

/* ─────────────────────────  CURRENCY FORMAT (₹, Indian grouping)  ────────── */

/** Indian digit grouping (12,34,567) without relying on runtime ICU. */
function groupIndian(value: number): string {
  const s = Math.abs(Math.round(value)).toString();
  if (s.length <= 3) return s;
  const last3 = s.slice(-3);
  const rest = s.slice(0, -3);
  return rest.replace(/\B(?=(\d{2})+(?!\d))/g, ",") + "," + last3;
}

/** Format rupees as ₹2,999. In .price-lockup the ₹ renders in Fraunces (latin-ext
 *  subset); on plain sans surfaces it renders in Archivo (also latin-ext). */
export function formatINR(value: number): string {
  return (value < 0 ? "-" : "") + "₹" + groupIndian(value);
}

/** Headline price label — always qualified "from", never unqualified "all-inclusive" (plan/04). */
export const FROM_PRICE_LABEL = `from ${formatINR(CLASSIC.self)}`;

/* ─────────────────────────  DELIVERY / FULFILMENT  ───────────────────────── */

export const FREE_SHIPPING = true;
/** Delivery windows by method (plan/04 method spec + ground rules). */
export const DELIVERY = {
  self: "2–4 days",
  full: "~7–10 days",
} as const satisfies Record<Method, string>;

/* ─────────────────────────  MEDIA (brand video)  ─────────────────────────── */

/**
 * The self-transfer how-to (unlisted YouTube Short). Clicking opens YouTube in a new tab,
 * which is intentional (owner: it also drives channel engagement). The 1280x720 poster lives
 * in /public and is shown on /how-it-works (self flow) and the self-transfer order
 * confirmation so customers can see the whole chip move done before they do it themselves.
 * SINGLE SOURCE OF TRUTH for the video id, link and poster.
 */
export const SELF_TRANSFER_VIDEO = {
  id: "Jsb9TZ8msFQ",
  url: "https://www.youtube.com/shorts/Jsb9TZ8msFQ",
  poster: "/how-it-works/self-transfer-poster.webp",
  title: "Watch the full self-transfer",
} as const;

/* ─────────────────────────  GUARANTEES  ──────────────────────────────────── */

export const GUARANTEES = {
  chipSafe: "Chip-Safe Guarantee",
  reTransfer: "Re-Transfer Promise",
  transit: "Transit Promise",
} as const;

/* ─────────────────────────  CLAIMS (each OWNER-VERIFY)  ──────────────────── */
// Zero fake anything. These placeholders MUST be confirmed against real data before launch.

export const CLAIMS = {
  subscribers: "100k+", // OWNER-VERIFY: confirm real subscriber count before publishing
  views: "60M+", //        OWNER-VERIFY: confirm real cumulative view count
  customers: "5,000+", //  OWNER-VERIFY: confirm real customer count
} as const;

/* ─────────────────────────  SUPPORT  ─────────────────────────────────────── */

export const SUPPORT_HOURS = "10:00–20:00 IST"; // OWNER-VERIFY: confirm actual support hours

/* ─────────────────────────  CORE COPY (hero + escape hatch)  ─────────────── */
// Banked, QA'd copy from plan/04. Kept here so surfaces stay in lockstep with pricing.

export const COPY = {
  heroEyebrow: "YOUR BANK CARD · REBORN IN METAL",
  heroH1: "Your card. Reborn in metal.",
  heroSub:
    "We rebuild your existing bank card in solid metal. Same chip, same bank, same number.",
  heroReassurance: `from ${formatINR(depositFor("classic"))} to reserve · refundable until engraving · Secured by Razorpay`,
  ctaDepositNote: `Reserve it from ${formatINR(depositFor("classic"))}`,
  ctaPremade: "Pre-made designs",
  ctaDesignYourOwn: "Design your own",
  ctaChooseDesign: "Choose your design",
  ctaReserve: `Reserve yours from ${formatINR(depositFor("classic"))}`,
  /** Tier-aware: renders "…for ₹1,000" (Classic) or "…for ₹2,000" (TapNpay). */
  ctaReserveDesign: (tier: Tier) => `Reserve this design for ${formatINR(depositFor(tier))}`,
  escapeHatch:
    "Refundable until engraving starts · dispatched in a few days or auto-refund · Secured by Razorpay",
  freeShipping: "free shipping",
  /** Security line only (owner 2026-07-16): the old "we are carboncraft.in and
   *  +91…, nothing else" claim is GONE site-wide. Other numbers also contact
   *  customers, so the exclusivity claim confused people. Never reintroduce it. */
  securityNote: "We NEVER ask for your PIN, OTP or bank passwords.",
} as const;
