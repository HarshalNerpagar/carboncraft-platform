// lib/shopify-image.ts — size Shopify CDN art via URL transforms (?width=). The CDN
// resizes on the fly AND auto-negotiates WebP from the browser's Accept header, so a
// sized request is ~7x lighter than the original PNG (verified 2026-07-17 against a
// live asset: 394KB original PNG → 57KB webp at width=540). This keeps the deliberate
// raw-<img> architecture of the catalog (no Next optimizer billing/limits for 216
// remote images) while never shipping an original-resolution file to a tile.

const SHOPIFY_CDN = "cdn.shopify.com";

/** Default srcset ladder for card-art frames (900×573 renders). */
const DEFAULT_WIDTHS = [360, 540, 720, 1080];

/** The given CDN URL resized to `width` px (passes non-Shopify URLs through untouched). */
export function shopifySized(src: string, width: number): string {
  try {
    const u = new URL(src);
    if (u.hostname !== SHOPIFY_CDN) return src;
    u.searchParams.set("width", String(width));
    return u.toString();
  } catch {
    return src;
  }
}

/** A srcset across the width ladder, or undefined for non-Shopify sources. */
export function shopifySrcSet(
  src: string,
  widths: number[] = DEFAULT_WIDTHS,
): string | undefined {
  try {
    const u = new URL(src);
    if (u.hostname !== SHOPIFY_CDN) return undefined;
  } catch {
    return undefined;
  }
  return widths.map((w) => `${shopifySized(src, w)} ${w}w`).join(", ");
}
