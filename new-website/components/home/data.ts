// components/home/data.ts — server-side shaping of lib/data for the home surfaces.
// designs.json ships snake_case; this normalises to a clean, serialisable shape that
// crosses the server→client boundary (Hero is a client component). NO prices live
// here — money comes from lib/constants only.
import designsRaw from "@/lib/data/designs.json";
import reviewsRaw from "@/lib/data/reviews.json";
import tickerRaw from "@/lib/data/ticker.json";

/* ─────────────────────────  designs  ───────────────────────── */

interface RawDesign {
  slug: string;
  display_name: string;
  category: string;
  tags: string[];
  finishes: string[];
  bestseller: boolean;
  story_line?: string;
  render_status: "pipeline" | "flat-crop";
  production_type?: string;
  images: { main: string; variants?: string[] };
}

export interface HomeDesign {
  slug: string;
  name: string;
  category: string;
  categoryLabel: string;
  finishes: string[];
  renderStatus: "pipeline" | "flat-crop";
  image: string;
  bestseller: boolean;
}

const RAW = designsRaw as unknown as RawDesign[];

/**
 * Category display map. Internal 'signature' renders as "Pop Culture" (ground rules).
 * devotional & cricket are intentionally ABSENT from the data — we never render an
 * empty-category surface, so they never appear here.
 */
export const CATEGORY_LABEL: Record<string, string> = {
  executive: "Executive",
  signature: "Pop Culture",
  minimal: "Minimal",
  anime: "Anime",
  gaming: "Gaming",
  zodiac: "Zodiac",
  crypto: "Crypto & Trader",
};

/**
 * URL slug per category. Internal 'signature' resolves to the public "pop-culture"
 * route (matches /designs/[category] generateStaticParams); the rest are identity.
 */
export const CATEGORY_URL_SLUG: Record<string, string> = {
  executive: "executive",
  signature: "pop-culture",
  minimal: "minimal",
  anime: "anime",
  gaming: "gaming",
  zodiac: "zodiac",
  crypto: "crypto",
};

/**
 * Chip order for the hero (plan/06 H1 intent order, empty categories dropped).
 * "Your Design" is appended separately by the hero as a /custom link.
 */
const CATEGORY_ORDER = [
  "executive",
  "signature",
  "anime",
  "gaming",
  "crypto",
  "zodiac",
  "minimal",
];

function shape(d: RawDesign): HomeDesign {
  return {
    slug: d.slug,
    name: d.display_name,
    category: d.category,
    categoryLabel: CATEGORY_LABEL[d.category] ?? d.category,
    finishes: d.finishes ?? [],
    renderStatus: d.render_status,
    image: d.images?.main ?? "",
    bestseller: !!d.bestseller,
  };
}

/** Categories that actually have designs, in hero order. */
export function activeCategories(): string[] {
  const present = new Set(RAW.map((d) => d.category));
  return CATEGORY_ORDER.filter((c) => present.has(c) && CATEGORY_LABEL[c]);
}

/**
 * Deterministic "featured" design per category = the first in file order
 * (bestseller if the category has a real one, else first). Stable across builds.
 */
export function featuredByCategory(): Record<string, HomeDesign> {
  const out: Record<string, HomeDesign> = {};
  for (const cat of activeCategories()) {
    const inCat = RAW.filter((d) => d.category === cat);
    const pick = inCat.find((d) => d.bestseller) ?? inCat[0];
    if (pick) out[cat] = shape(pick);
  }
  return out;
}

/**
 * The lead executive black metal card — Premier Onyx (mirror black) if present,
 * else the first executive design. Used as the hero render and the first gallery tile.
 */
export function executiveBlack(): HomeDesign {
  const exec = RAW.filter((d) => d.category === "executive");
  const onyx = RAW.find((d) => d.slug === "premier-onyx");
  return shape(onyx ?? exec.find((d) => d.bestseller) ?? exec[0] ?? RAW[0]);
}

/**
 * Uniform gallery: N tiles, all the same size. First tile = the executive black card,
 * then one featured design per remaining active category, backfilled from the catalogue.
 */
export function galleryUniform(count = 8): HomeDesign[] {
  const lead = executiveBlack();
  const out: HomeDesign[] = [lead];
  const used = new Set([lead.slug]);
  const feats = featuredByCategory();
  for (const cat of activeCategories()) {
    if (out.length >= count) break;
    const f = feats[cat];
    if (f && !used.has(f.slug)) {
      used.add(f.slug);
      out.push(f);
    }
  }
  if (out.length < count) {
    for (const d of RAW) {
      if (out.length >= count) break;
      if (!used.has(d.slug)) {
        used.add(d.slug);
        out.push(shape(d));
      }
    }
  }
  return out.slice(0, count);
}

/* ─────────────────────────  reviews summary (COMPUTED, never hardcoded)  ───── */

interface RawReview {
  stars: number;
}

export interface ReviewSummary {
  count: number;
  /** Average to one decimal, e.g. "4.9". */
  average: string;
  /** Average to two decimals, e.g. "4.99" (trust-strip precision). */
  average2: string;
  /** 5→1 distribution as { stars, count, pct }. */
  distribution: { stars: number; count: number; pct: number }[];
}

export function reviewSummary(): ReviewSummary {
  const rows = reviewsRaw as unknown as RawReview[];
  const count = rows.length;
  const total = rows.reduce((s, r) => s + (r.stars || 0), 0);
  const average = count ? (total / count).toFixed(1) : "0.0";
  const average2 = count ? (total / count).toFixed(2) : "0.00";
  const buckets = new Map<number, number>();
  for (const r of rows) buckets.set(r.stars, (buckets.get(r.stars) ?? 0) + 1);
  const distribution = [5, 4, 3, 2, 1].map((stars) => {
    const c = buckets.get(stars) ?? 0;
    return { stars, count: c, pct: count ? Math.round((c / count) * 100) : 0 };
  });
  return { count, average, average2, distribution };
}

/* ─────────────────────────  ticker (verbatim, price-safe)  ───────────────── */

interface RawTicker {
  quote: string;
  handle: string | null;
  platform: string;
  likes: number;
  source_url: string | null;
}

export interface TickerItem {
  quote: string;
  handle: string | null;
  platform: string;
  likes: number;
  sourceUrl: string | null;
}

/**
 * Verbatim field-report quotes for H2. EXCLUDES the one price-contradicting quote
 * (cites a ₹3,349 total, which fights the ₹2,999 headline) by content match, per spec.
 */
export function tickerQuotes(): TickerItem[] {
  const rows = tickerRaw as unknown as RawTicker[];
  return rows
    .filter((r) => !/3[,\s]?349/.test(r.quote)) // drop the ₹3,349 total quote
    .map((r) => ({
      quote: r.quote,
      handle: r.handle,
      platform: r.platform,
      likes: r.likes,
      sourceUrl: r.source_url,
    }));
}

/**
 * English-only guard for on-site copy. Rejects Devanagari, romanised-Hindi markers,
 * and rupee amounts — nothing Hinglish or price-contradicting ever renders (rule 1).
 * This is the single STRONG guard reused by the home Reviews teaser AND the /reviews
 * archive (app/reviews/page.tsx imports isEnglishText). It is a superset of the older
 * per-surface guards: the extra connectors below (yaar, aur, bhi, thi, hoon, paisa/paise
 * vasool, ekdum, sach, saare, sab, karwana, etc.) catch mixed "English + Hindi tail"
 * reviews that slipped through before.
 */
const NON_ENGLISH =
  /[ऀ-ॿ]|₹|\b(hai|hain|yeh|mera|mere|meri|apna|apni|khud|kholna|ruko|haan|nahi|nahin|bhai|bro+|mujhe|karo|karta|karna|karwana|kravaya|banaya|bana|rha|rho|karte|toh|mein|hu|hoon|thi|jab|accha|acha|achha|ekdum|bahut|bohut|saare|sundar|khatarnak|dikh|yaar|aur|bhi|hota|raha|rahi|milte|milta|paisa|paise|vasool|baaki|baari|mann|sahi|agla|jagah|sab|mast|kya|kaise|bharosa|sach)\b/i;

/** Curated handles preferred first — the warmest product-praise quotes. */
const PREFERRED_QUOTE_HANDLES = ["@SumitDeshmukh5", "@ITZzzcyberOG", "@Blue-God"];

/** Short, English-only field-report quotes with a handle + platform (block 2). */
export function englishQuotes(limit = 3): TickerItem[] {
  const rows = tickerRaw as unknown as RawTicker[];
  const pool = rows
    .filter((r) => r.handle && r.quote.length <= 60 && !NON_ENGLISH.test(r.quote))
    .map((r) => ({
      quote: r.quote,
      handle: r.handle,
      platform: r.platform,
      likes: r.likes,
      sourceUrl: r.source_url,
    }));
  const rank = (h: string | null) => {
    const i = h ? PREFERRED_QUOTE_HANDLES.indexOf(h) : -1;
    return i === -1 ? PREFERRED_QUOTE_HANDLES.length : i;
  };
  return pool.sort((a, b) => rank(a.handle) - rank(b.handle)).slice(0, limit);
}

/** True when a review's on-site text is clean English (rule 1). */
export function isEnglishText(text: string): boolean {
  return !NON_ENGLISH.test(text);
}

/* ─────────────────────────  finish swatches (H6 finish dots)  ─────────────── */

/** Map a finish name to a CSS colour (or gradient) for the finish-dot device. */
export function finishSwatch(name: string): string {
  const n = name.toLowerCase();
  if (/rainbow/.test(n))
    return "conic-gradient(from 180deg,#c98,#9bd,#9db,#dd9,#d9b,#c98)";
  if (/rose gold/.test(n)) return "#b76e79";
  if (/carbon/.test(n)) return "#2a2c2e";
  if (/(brass|brushed gold|mirror gold|gold)/.test(n)) return "#b08d57";
  if (/(sapphire|blue)/.test(n)) return "#2c4a73";
  if (/(neo|lime|green)/.test(n)) return "#3e6b3a";
  if (/red/.test(n)) return "#a23b2e";
  if (/white/.test(n)) return "#edeeef";
  if (/(silver|mirror)/.test(n)) return "#c7cace";
  if (/black/.test(n)) return "#131312";
  return "#9ba1a8"; // steel default
}
