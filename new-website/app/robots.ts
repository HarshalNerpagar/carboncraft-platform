// app/robots.ts — allow all, reference the sitemap (plan/09 SEO). Cached static route handler.
// We do NOT Disallow /style-guide, /checkout or /track here: robots-blocking a URL stops
// Google from ever fetching it, which means it never sees the noindex meta those pages
// carry (style-guide's own, plus the checkout/track segment-layout robots.index:false).
// A blocked-but-linked URL can still surface as a bare "no info available" result, so the
// correct pattern is ALLOW crawl + let the noindex meta keep them out of the index.
// host is still part of the Next 16 Robots object (MetadataRoute.Robots) — kept.
import type { MetadataRoute } from "next";
import { SITE_DOMAIN } from "@/lib/constants";

const BASE = `https://${SITE_DOMAIN}`;

export default function robots(): MetadataRoute.Robots {
  return {
    rules: {
      userAgent: "*",
      allow: "/",
    },
    sitemap: `${BASE}/sitemap.xml`,
    host: BASE,
  };
}
