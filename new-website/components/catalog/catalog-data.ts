import { getCatalogueDesign, catalogueDesigns } from "@/lib/catalogue-designs";
// components/catalog/catalog-data.ts — normalization + merchandising layer over
// lib/data/designs.json (snake_case, freeform finishes) into a clean typed shape.
// This module OWNS category display mapping, non-empty-category discipline,
// finish swatches, and the category-aware copy (intro / story / SEO) that the
// catalog + PDP surfaces render. Zero prices here — money lives in lib/constants.
import designsJson from "@/lib/data/designs.json";

/* ─────────────────────────  RAW ↔ NORMALIZED  ───────────────────────────── */

interface RawDesign {
  slug: string;
  legacy_name: string;
  display_name: string;
  category: string;
  tags: string[];
  finishes: string[];
  bestseller: boolean;
  story_line: string;
  description?: string;
  image_note?: string;
  show_review_summary?: boolean;
  show_price_anchor?: boolean;
  name_slot: {
    x: number;
    y: number;
    maxWidth: number;
    align: "left" | "center" | "right";
    color: "ink" | "steel" | "paper";
  };
  render_status: "pipeline" | "flat-crop";
  production_type: "laser" | "color";
  images: { main: string; variants: string[] };
}

export type ProductionType = "laser" | "color";

export interface CatalogDesign {
  slug: string;
  name: string;
  description?: string;
  imageNote?: string;
  showReviewSummary?: boolean;
  showPriceAnchor?: boolean;
  /** Internal category key (e.g. "signature"). */
  category: string;
  /** Display label (e.g. "Pop Culture"). */
  categoryLabel: string;
  /** URL segment for /designs/[category] (e.g. "pop-culture"). */
  categorySlug: string;
  tags: string[];
  finishes: string[];
  productionType: ProductionType;
  renderStatus: "pipeline" | "flat-crop";
  image: string;
  variants: string[];
  nameSlot: RawDesign["name_slot"];
}

/**
 * Lean tile record — the ONLY fields a gallery tile renders (DesignTile uses slug/name/
 * image; category/categorySlug drive chips + links). The catalog surfaces serialize this
 * to the client instead of the full CatalogDesign (216 full records were ~277KB of Flight
 * payload for tiles that read 3 fields). Structurally a SUBSET of CatalogDesign, so a full
 * record is assignable wherever a CatalogTile is expected (PDP related row needs no edits).
 */
export interface CatalogTile {
  slug: string;
  name: string;
  image: string;
  category: string;
  categorySlug: string;
}

/* ─────────────────────────  CATEGORY MAP (display discipline)  ───────────── */
// 'signature' renders as "Pop Culture". devotional & cricket are EMPTY in the
// data — they are intentionally absent here so no empty surface is ever rendered.
// Display order is the merchandising order from plan/04.

interface CategoryMeta {
  key: string;
  label: string;
  slug: string;
  /** Merchandising intro shown on the category page (English only). */
  intro: string;
  /** Short category-aware story line shown on the PDP. */
  story: string;
  /** SEO intent paragraph (plan/05 long-tail). */
  seo: string;
}

const CATEGORY_META: CategoryMeta[] = [
  {
    key: "executive",
    label: "Executive",
    slug: "executive",
    intro:
      "Your bank. Your name. Real metal. Understated black, gold and gunmetal finishes for the card you actually hand over at the counter.",
    story: "Your bank, your name, real metal. The card that gets noticed at the counter.",
    seo:
      "Turn your existing debit or credit card into a hand-finished executive metal card. A custom metal credit card in India: same chip, same bank, same number. Made in our Nashik workshop, delivered across India in days.",
  },
  {
    key: "signature",
    label: "Pop Culture",
    slug: "pop-culture",
    intro:
      "The characters and moments you love, engraved into your own card. Same account, new legend. Matched by hand on real metal.",
    story: "The characters you love, engraved in metal. Same card, new legend.",
    seo:
      "Custom pop-culture metal cards made from your own card. We transfer your chip into a hand-finished metal card, same number, same bank, delivered across India.",
  },
  {
    key: "anime",
    label: "Anime",
    slug: "anime",
    intro:
      "Anime line-art laser-engraved into metal, then your chip moves across. Your card, your fandom. Nothing about your money changes.",
    story: "Your fandom in engraved metal. Same chip, same account, new face.",
    seo:
      "Custom anime metal debit and credit cards in India. Made from your existing card, chip transferred by hand, same number, hand-finished in Nashik and shipped across India.",
  },
  {
    key: "crypto",
    label: "Crypto & Trader",
    slug: "crypto",
    intro:
      "For the ones who watch the charts. Crypto and trader marks engraved in metal, on the card already in your wallet.",
    story: "For the ones who watch the charts. Engraved in metal, still your account.",
    seo:
      "Crypto and trader metal cards custom-made from your own card. A metal card India traders actually carry, with the same chip, same bank and same number, delivered in days.",
  },
  {
    key: "gaming",
    label: "Gaming",
    slug: "gaming",
    intro:
      "Player-one energy in machined metal. Gaming designs engraved into your existing card. Same chip, real weight.",
    story: "Player-one energy in machined metal. Your same card, reborn.",
    seo:
      "Custom gaming metal cards in India, made from your existing debit or credit card. Chip transferred by hand, hand-finished in our Nashik workshop, shipped across India.",
  },
  {
    key: "zodiac",
    label: "Zodiac",
    slug: "zodiac",
    intro:
      "Your sign, engraved in steel. Twelve zodiac designs on the card you already carry. Same account, same number.",
    story: "Your sign engraved in steel. Same account, same number, real metal.",
    seo:
      "Zodiac metal cards custom-made from your own card. A custom metal debit card in India with your star sign, same chip, same bank, delivered across India in days.",
  },
  {
    key: "minimal",
    label: "Minimal",
    slug: "minimal",
    intro:
      "Nothing extra. Clean lines and quiet finishes for people who want the metal, not the noise, on their own card.",
    story: "Clean lines, quiet finish. The metal, not the noise, on your own card.",
    seo:
      "Minimal metal cards in India, hand-finished from your existing card. Same chip, same number, same bank: a plain metal credit card made from the one already in your wallet.",
  },
];

const META_BY_KEY = new Map(CATEGORY_META.map((m) => [m.key, m]));
const META_BY_SLUG = new Map(CATEGORY_META.map((m) => [m.slug, m]));

function labelFor(key: string): string {
  return META_BY_KEY.get(key)?.label ?? key;
}
function slugForCategory(key: string): string {
  return META_BY_KEY.get(key)?.slug ?? key;
}

/* ─────────────────────────  NORMALIZED DATASET  ─────────────────────────── */

const ALL: CatalogDesign[] = (designsJson as unknown as RawDesign[]).map((d) => ({
  slug: d.slug,
  name: d.display_name,
  description: d.description,
  imageNote: d.image_note,
  showReviewSummary: d.show_review_summary,
  showPriceAnchor: d.show_price_anchor,
  category: d.category,
  categoryLabel: labelFor(d.category),
  categorySlug: slugForCategory(d.category),
  tags: d.tags ?? [],
  finishes: d.finishes ?? [],
  productionType: d.production_type,
  renderStatus: d.render_status,
  image: d.images?.main ?? "",
  variants: d.images?.variants ?? [],
  nameSlot: d.name_slot,
}));

const BY_SLUG = new Map(ALL.map((d) => [d.slug, d]));

/* ─────────────────────────  PUBLIC ACCESSORS  ──────────────────────────── */

export interface CategoryView extends CategoryMeta {
  count: number;
}

/** Non-empty categories only, in merchandising order, with live counts. */
export function categoriesWithCounts(): CategoryView[] {
  const counts = new Map<string, number>();
  for (const d of ALL) counts.set(d.category, (counts.get(d.category) ?? 0) + 1);
  return CATEGORY_META.filter((m) => (counts.get(m.key) ?? 0) > 0).map((m) => ({
    ...m,
    count: counts.get(m.key) ?? 0,
  }));
}

export function getAllDesigns(): CatalogDesign[] {
  return ALL;
}

export function getDesign(slug: string): CatalogDesign | undefined {
  return getCatalogueDesign(slug) ?? BY_SLUG.get(slug);
}

export function getByCategoryKey(key: string): CatalogDesign[] {
  return ALL.filter((d) => d.category === key);
}

/* ─────────────────────────  LEAN TILE ACCESSORS  ───────────────────────── */
// Return only the fields a tile renders, so /designs ships a lean client payload.

function toTile(d: CatalogDesign): CatalogTile {
  return {
    slug: d.slug,
    name: d.name,
    image: d.image,
    category: d.category,
    categorySlug: d.categorySlug,
  };
}

/** Every design as a lean tile record, in curated data-file order (the /designs surface). */
export function getTiles(): CatalogTile[] {
  return ALL.map(toTile);
}

/** Lean tiles for one category KEY only — the per-category surface never ships all 216. */
export function tilesByCategoryKey(key: string): CatalogTile[] {
  return ALL.filter((d) => d.category === key).map(toTile);
}

/** Resolve a URL category slug (e.g. "pop-culture") to its meta + designs. */
export function getCategoryBySlug(
  slug: string,
): { meta: CategoryView; designs: CatalogDesign[] } | undefined {
  const meta = META_BY_SLUG.get(slug);
  if (!meta) return undefined;
  const designs = getByCategoryKey(meta.key);
  if (designs.length === 0) return undefined;
  return { meta: { ...meta, count: designs.length }, designs };
}

/**
 * Related designs: a deterministic per-design WINDOW of its category. Instead of every PDP
 * linking the first 4 (which left ~90 designs with zero inbound links), we take the NEXT n
 * designs after this one in category order, wrapping around cyclically. Each PDP then links a
 * different set, so internal links spread across the whole category. Fully deterministic
 * (index-based, no randomness) so it stays stable across SSG builds.
 */
export function relatedDesigns(design: CatalogDesign, n = 4): CatalogDesign[] {
  const inCategory = (getCatalogueDesign(design.slug) ? catalogueDesigns : ALL).filter((d) => d.category === design.category);
  const idx = inCategory.findIndex((d) => d.slug === design.slug);
  if (idx === -1) {
    return inCategory.filter((d) => d.slug !== design.slug).slice(0, n);
  }
  const take = Math.min(n, inCategory.length - 1);
  const result: CatalogDesign[] = [];
  for (let i = 1; result.length < take; i++) {
    result.push(inCategory[(idx + i) % inCategory.length]);
  }
  return result;
}
