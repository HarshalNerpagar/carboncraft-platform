// components/product/reviews-data.ts — review selection + COMPUTED rating for the PDP.
// Zero fake: the rating is computed from lib/data/reviews.json, never hardcoded.
// design_slug is currently null on every review, so the PDP shows the global top set
// labelled "from CarbonCraft customers" (per task). Deterministic ordering → stable SSR.
import reviewsJson from "@/lib/data/reviews.json";

export interface ReviewCard {
  id: string;
  name: string;
  city: string | null;
  date: string;
  stars: number;
  text: string;
  /** Best available image: local customer photo isn't shipped yet, so prefer the CDN product image. */
  image: string | null;
  verified: boolean;
}

interface RawReview {
  id: string;
  name: string;
  city: string | null;
  date: string;
  stars: number;
  text: string;
  photo: string | null;
  product_image?: string | null;
  design_slug: string | null;
  verified: boolean;
  permission: boolean;
  skeptic_flag: boolean;
}

const ALL = reviewsJson as unknown as RawReview[];

// English-only gate for on-site quotes (owner rule: zero Hinglish/romanized Hindi in UI).
// The source data is frozen, so we filter here — any row whose text hits a romanized-Hindi
// token or the Devanagari range is excluded from the DISPLAYED set. Numeric rating still
// computes from the full pool (no text is shown from it).
const HINGLISH =
  /[ऀ-ॿ]|\b(hai|hain|hota|raha|rahi|mujhe|ekdum|aur|toh|mera|meri|milte|milta|karwana|karna|karo|paisa|paise|vasool|baaki|bhi|baari|mann|sahi|agla|jagah|nahi|nahin|yeh|yaar|log|sab|mast|kya|kaise|apna|khud|ruko|haan|acha|achha|bharosa)\b/i;

function isEnglish(text: string): boolean {
  return !HINGLISH.test(text);
}

// Customer photos that must never render on-site: video-frame screenshots with a baked
// play button that cannot play (reads as broken). The review text still counts and
// renders as a text card; only the photo is dropped. Full 312-photo audit pending.
const PHOTO_DENYLIST = new Set(["/customer_images/Tra9ZXG5G.jpg"]);

/** Null out photos that are unusable on-site (baked play buttons etc.). */
export function usablePhoto(path: string | null | undefined): string | null {
  if (!path) return null;
  return PHOTO_DENYLIST.has(path) ? null : path;
}

export interface RatingSummary {
  /** Two-decimal honest average, e.g. "4.99" (never rounded up to a flat 5.0). */
  average: string;
  averageValue: number;
  count: number;
  /** Star → count, 5..1. */
  distribution: Record<number, number>;
}

export function computeRating(pool: RawReview[] = ALL): RatingSummary {
  const count = pool.length;
  const sum = pool.reduce((a, r) => a + r.stars, 0);
  const avg = count ? sum / count : 0;
  const distribution: Record<number, number> = { 5: 0, 4: 0, 3: 0, 2: 0, 1: 0 };
  for (const r of pool) distribution[r.stars] = (distribution[r.stars] ?? 0) + 1;
  const average = Number.isInteger(avg) ? avg.toFixed(0) : avg.toFixed(2);
  return { average, averageValue: avg, count, distribution };
}

/** Pick photo-first cards for a design (falls back to the global set — see note). */
export function pickReviews(designSlug: string, n = 4): ReviewCard[] {
  const scoped = ALL.filter((r) => r.design_slug === designSlug);
  const pool = scoped.length ? scoped : ALL;
  return pool
    .filter((r) => r.permission && isEnglish(r.text))
    .slice()
    .sort((a, b) => {
      // photo-first, then higher stars, then longer text — deterministic.
      const ap = a.product_image ? 1 : 0;
      const bp = b.product_image ? 1 : 0;
      if (ap !== bp) return bp - ap;
      if (a.stars !== b.stars) return b.stars - a.stars;
      return b.text.length - a.text.length;
    })
    .slice(0, n)
    .map((r) => ({
      id: r.id,
      name: r.name,
      city: r.city,
      date: r.date,
      stars: r.stars,
      text: r.text,
      image: usablePhoto(r.product_image) ?? usablePhoto(r.photo),
      verified: r.verified,
    }));
}

/** Whether the PDP is showing global (not design-scoped) reviews — drives the label. */
export function isGlobalPool(designSlug: string): boolean {
  return !ALL.some((r) => r.design_slug === designSlug);
}
