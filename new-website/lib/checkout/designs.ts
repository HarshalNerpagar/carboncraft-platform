// lib/checkout/designs.ts — minimal, self-contained design lookup for checkout.
// Reads lib/data/designs.json directly (snake_case shape) rather than depending on a
// parallel agent's gallery loader, so the money path never breaks on their landing.
// Only the fields checkout needs: slug, display name, hero image.

import designsRaw from "@/lib/data/designs.json";

type RawDesign = {
  slug: string;
  display_name?: string;
  legacy_name?: string;
  category?: string;
  images?: { main?: string; variants?: string[] };
};

export type CheckoutDesign = {
  slug: string;
  name: string;
  image: string | null;
};

const ALL = designsRaw as RawDesign[];

const BY_SLUG = new Map<string, CheckoutDesign>(
  ALL.map((d) => [
    d.slug,
    {
      slug: d.slug,
      name: d.display_name || d.slug,
      image: d.images?.main || null,
    },
  ]),
);

/** Look up a design for the checkout summary card. Returns null if the slug is unknown. */
export function getCheckoutDesign(slug: string | null | undefined): CheckoutDesign | null {
  if (!slug) return null;
  return BY_SLUG.get(slug) ?? null;
}
