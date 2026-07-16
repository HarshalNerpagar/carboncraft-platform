// components/go/reviews.ts — computed social proof for the /go reviews strip.
// Zero-fake rule (ground rules): the rating is COMPUTED from lib/data, never hardcoded.
import reviewsInitial from "@/lib/data/reviews_initial.json";
import type { Review } from "@/lib/types";

const INITIAL = reviewsInitial as unknown as Review[];

// English-only gate for on-site quotes (owner rule: zero Hinglish in UI). Source data is
// frozen, so we filter romanized-Hindi/Devanagari rows out of the DISPLAYED set here.
const HINGLISH =
  /[ऀ-ॿ]|\b(hai|hain|hota|raha|rahi|mujhe|ekdum|aur|toh|mera|meri|milte|milta|karwana|karna|karo|paisa|paise|vasool|baaki|bhi|baari|mann|sahi|agla|jagah|nahi|nahin|yeh|yaar|log|sab|mast|kya|kaise|apna|khud|ruko|haan|acha|achha|bharosa)\b/i;

function isEnglish(text: string): boolean {
  return !HINGLISH.test(text);
}

export interface ReviewSummary {
  /** Average stars, one decimal, computed from the source rows. */
  rating: string;
  /** Real count of the rows we're showing proof from. */
  count: number;
}

export function reviewSummary(rows: Review[] = INITIAL): ReviewSummary {
  const count = rows.length;
  const avg = count ? rows.reduce((s, r) => s + r.stars, 0) / count : 0;
  return { rating: avg.toFixed(1), count };
}

/** Top N photo-first reviews for the LP strip (initial seed set — always permissioned). */
export function topReviews(n = 4): Review[] {
  return INITIAL.filter((r) => r.permission && isEnglish(r.text)).slice(0, n);
}

/** Full initial seed set (for computing the honest aggregate). */
export function initialReviews(): Review[] {
  return INITIAL;
}
