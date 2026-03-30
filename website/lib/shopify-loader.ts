import type { ImageLoaderProps } from "next/image";

/**
 * Check if a URL is hosted on Shopify CDN.
 */
export function isShopifyCdnUrl(src: string): boolean {
  try {
    const url = new URL(src);
    return url.hostname === "cdn.shopify.com";
  } catch {
    return false;
  }
}

/**
 * Next.js Image loader for Shopify CDN images.
 * Appends &width=N to the URL so Shopify serves a resized image directly,
 * bypassing VPS-side Sharp processing.
 */
export function shopifyLoader({ src, width, quality }: ImageLoaderProps): string {
  const url = new URL(src);
  url.searchParams.set("width", String(width));
  if (quality) {
    url.searchParams.set("quality", String(quality));
  }
  return url.toString();
}

/**
 * Get a plain Shopify CDN URL with width parameter.
 * Used server-side for <link rel="preload"> href values.
 */
export function getShopifyImageUrl(src: string, width: number): string {
  const url = new URL(src);
  url.searchParams.set("width", String(width));
  return url.toString();
}
