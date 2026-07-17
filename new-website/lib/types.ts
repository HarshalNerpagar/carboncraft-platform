// lib/types.ts — shared domain types (schemas mirror plan/09-tech-architecture.md)
// Single source of pricing VALUES is lib/constants.ts. These are shapes only.

/** Product tier. Classic = chip/ATM/swipe/online (no tap); TapNpay = everything incl. tap. */
export type Tier = "classic" | "tapnpay";

/** Fulfilment method. self = self-transfer kit; full = insured full-service courier. */
export type Method = "self" | "full";

/** How the customer pays. deposit = tier reserve (Classic ₹1,000 / TapNpay ₹2,000) + balance before dispatch; cod = same reserve + cash balance on delivery (+20%). */
export type PaymentPlan = "deposit" | "cod";

/** Order lifecycle for the /track timeline (plan/09 "status enum for the track timeline"). */
export type OrderStatus =
  | "reserved"
  | "details_pending"
  | "details_completed"
  | "crafting"
  | "ready_to_dispatch"
  | "balance_due"
  | "dispatched"
  | "in_transit"
  | "delivered"
  | "refunded"
  | "cancelled";

/** Gallery merchandising categories (plan/04 design-gallery merchandising). */
export type DesignCategory =
  | "executive"
  | "devotional"
  | "cricket"
  | "anime"
  | "crypto"
  | "gaming"
  | "zodiac"
  | "minimal"
  | "your-design";

/** Card finishes produced by the render pipeline (plan/07 imagery). */
export type Finish = "matte-black" | "gold" | "gunmetal" | "silver" | "holo";

/** Engrave-preview name slot coordinates, per design (plan/07 live-engrave + plan/09 designs.json). */
export interface NameSlot {
  x: number;
  y: number;
  maxWidth: number;
  align: "left" | "center" | "right";
  color: "ink" | "steel" | "paper";
}

/** Per-design metadata layer — designs.json (plan/09). */
export interface Design {
  slug: string;
  legacyName: string;
  displayName: string;
  category: DesignCategory;
  tags: string[];
  finishes: Finish[];
  /** Real sales only — never fabricated (plan/04 claims discipline). */
  bestseller: boolean;
  storyLine?: string;
  nameSlot: NameSlot;
  /** Interim tile honesty: 'pipeline' render vs interim 'flat-crop' (plan/07). */
  renderStatus: "pipeline" | "flat-crop";
  customerPhotos: string[];
  tapnpayEligible?: boolean;
}

/** Post-cleanup review — reviews.json (plan/09, cleaned per plan/08). */
export interface Review {
  id: string;
  name: string;
  city: string | null;
  /** ISO date string. */
  date: string;
  stars: number;
  text: string;
  photo: string | null;
  /** Product image from the original review, when present. */
  product_image?: string | null;
  design_slug: string | null;
  source: string;
  verified: boolean;
  /** Flagged as a hard/skeptical case we answer openly (plan/04 voice). */
  skeptic_flag: boolean;
  permission: boolean;
}

/** Self-verifying social proof quote — ticker.json (plan/09). */
export interface TickerQuote {
  quote: string;
  handle: string;
  platform: string;
  likes: number;
  /** Self-verifying link back to the original comment/post. */
  sourceUrl: string;
}

/** Campaign landing config — campaigns.json (plan/09). */
export interface Campaign {
  campaign: string;
  designSlug: string;
  headlineVariant: string;
  reelEmbedId?: string;
  utmDefaults: Record<string, string>;
  refCode: string;
}
