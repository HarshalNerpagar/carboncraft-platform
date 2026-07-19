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

/**
 * Stamp the order context with the selected design's catalog image (productImage) so the
 * backend can attach it to the order — agents then see the exact card that was bought.
 * SERVER-SIDE ONLY, called by the /api/razorpay/order and /api/orders/create proxies:
 * any client-sent productImage is always discarded (the URL must come from our catalog,
 * never the browser), then re-derived from product.id. Custom orders carry real uploads
 * instead, so they get no catalog image.
 */
export function withCatalogImage(order: Record<string, unknown>): Record<string, unknown> {
  const rest = { ...order };
  delete rest.productImage; // client-sent value is never forwarded
  const product = rest.product as { id?: unknown } | undefined;
  const slug = typeof product?.id === "string" ? product.id : null;
  const image = rest.kind === "custom" ? null : (getCheckoutDesign(slug)?.image ?? null);
  return image ? { ...rest, productImage: image } : rest;
}
