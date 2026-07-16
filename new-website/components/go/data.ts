// components/go/data.ts — data access for the /go ad-LP system.
// Reads the FROZEN lib/data JSON (raw snake_case) and exposes the minimal,
// serialisable shape the LP client islands need. Never invents a number — all
// money comes from lib/constants; this only carries design identity + campaign config.
import campaignsRaw from "@/lib/data/campaigns.json";
import designsRaw from "@/lib/data/designs.json";
import type { DesignCategory, NameSlot } from "@/lib/types";

/** Raw per-design record as stored in designs.json (snake_case, CDN images). */
interface RawDesign {
  slug: string;
  legacy_name: string;
  display_name: string;
  category: string;
  tags: string[];
  finishes: string[];
  bestseller: boolean;
  story_line?: string;
  name_slot: NameSlot;
  render_status: "pipeline" | "flat-crop";
  production_type?: string;
  images?: { main?: string; variants?: string[] };
  tapnpay_eligible?: boolean;
}

/** Raw campaign config as stored in campaigns.json. */
interface RawCampaign {
  campaign: string;
  design_slug: string;
  headline_variant: string;
  reel_embed_id: string | null;
  utm_defaults: Record<string, string>;
  ref_code: string;
}

const DESIGNS = designsRaw as unknown as RawDesign[];
const CAMPAIGNS = campaignsRaw as unknown as RawCampaign[];

const BY_SLUG = new Map(DESIGNS.map((d) => [d.slug, d]));
const BY_ID = new Map(CAMPAIGNS.map((c) => [c.campaign, c]));

/** Serialisable design view for LP islands — the fields the buy box actually reads. */
export interface LpDesign {
  slug: string;
  name: string;
  category: DesignCategory;
  categoryLabel: string;
  image: string | null;
  finishes: string[];
  storyLine: string;
  tapnpayEligible: boolean;
}

/** Full resolved landing view = campaign config + the (possibly ?d=-overridden) design. */
export interface LpView {
  campaign: string;
  refCode: string;
  headlineVariant: string;
  reelEmbedId: string | null;
  utmDefaults: Record<string, string>;
  design: LpDesign;
}

/**
 * Category display map (ground rule): internal 'signature' surfaces as "Pop Culture".
 * Others title-cased; 'crypto' reads "Crypto & Trader" per plan/04 merchandising.
 */
export function categoryLabel(category: string): string {
  switch (category) {
    case "signature":
      return "Pop Culture";
    case "crypto":
      return "Crypto & Trader";
    case "executive":
      return "Executive";
    case "anime":
      return "Anime";
    case "gaming":
      return "Gaming";
    case "zodiac":
      return "Zodiac";
    case "minimal":
      return "Minimal";
    case "devotional":
      return "Devotional";
    case "cricket":
      return "Cricket";
    default:
      return category.charAt(0).toUpperCase() + category.slice(1);
  }
}

function toLpDesign(d: RawDesign): LpDesign {
  return {
    slug: d.slug,
    name: d.display_name,
    category: d.category as DesignCategory,
    categoryLabel: categoryLabel(d.category),
    image: d.images?.main ?? null,
    finishes: d.finishes ?? [],
    storyLine: d.story_line ?? "",
    tapnpayEligible: d.tapnpay_eligible ?? false,
  };
}

/** All campaign ids — feeds generateStaticParams. */
export function allCampaignIds(): string[] {
  return CAMPAIGNS.map((c) => c.campaign);
}

/**
 * Resolve a campaign + optional ?d=<slug> override into the full landing view.
 * The `d` override only applies to campaigns that opt in (currently 'yt' — the
 * YouTube pinned-comment link locks the LP to that video's exact card). An
 * unknown/foreign slug is ignored so the page always renders a real design.
 */
export function resolveLpView(
  campaignId: string,
  dParam?: string,
): LpView | null {
  const c = BY_ID.get(campaignId);
  if (!c) return null;

  let design = BY_SLUG.get(c.design_slug);
  if (c.campaign === "yt" && dParam) {
    const override = BY_SLUG.get(dParam);
    if (override) design = override;
  }
  if (!design) return null;

  return {
    campaign: c.campaign,
    refCode: c.ref_code,
    headlineVariant: c.headline_variant,
    reelEmbedId: c.reel_embed_id,
    utmDefaults: c.utm_defaults,
    design: toLpDesign(design),
  };
}
