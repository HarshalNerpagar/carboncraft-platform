import collection from "@/components/catalogue-preview/catalogue.json";
// app/sitemap.ts — organic sitemap (plan/09 SEO): static routes + non-empty category
// pages + 216 design pages. Cached static route handler (no request-time APIs).
// Deliberately EXCLUDED: /go/* paid landers (they duplicate the home pitch and must not
// be submitted for organic indexing) and transactional surfaces (/checkout, /track are
// noindex). Category URLs are built from the catalog's own .slug field (single source of
// truth) so we never emit a 404 segment or omit a real one. No lastModified is emitted —
// a synthetic new Date() on every entry lies to crawlers about freshness.
import type { MetadataRoute } from "next";
import { SITE_DOMAIN } from "@/lib/constants";
import { categoriesWithCounts } from "@/components/catalog/catalog-data";
import designsRaw from "@/lib/data/designs.json";

const BASE = `https://${SITE_DOMAIN}`;

interface RawDesign {
  slug: string;
}
const DESIGNS = designsRaw as unknown as RawDesign[];

export default function sitemap(): MetadataRoute.Sitemap {
  const staticRoutes: { path: string; priority: number; changeFrequency: MetadataRoute.Sitemap[number]["changeFrequency"] }[] = [
    { path: "/", priority: 1, changeFrequency: "weekly" },
    { path: "/designs", priority: 0.9, changeFrequency: "weekly" },
    { path: "/legacy-designs", priority: 0.5, changeFrequency: "monthly" },
    { path: "/how-it-works", priority: 0.8, changeFrequency: "monthly" },
    // Restore { path: "/trust", … } and { path: "/business", … } when those routes ship
    // (they do not exist yet — submitting them would emit 404s to crawlers).
    { path: "/reviews", priority: 0.7, changeFrequency: "weekly" },
    { path: "/faq", priority: 0.7, changeFrequency: "monthly" },
    { path: "/contact", priority: 0.5, changeFrequency: "yearly" },
    { path: "/custom", priority: 0.7, changeFrequency: "monthly" },
    { path: "/refund-policy", priority: 0.3, changeFrequency: "yearly" },
    { path: "/shipping-policy", priority: 0.3, changeFrequency: "yearly" },
    { path: "/terms-of-service", priority: 0.3, changeFrequency: "yearly" },
    { path: "/privacy-policy", priority: 0.3, changeFrequency: "yearly" },
  ];

  const entries: MetadataRoute.Sitemap = staticRoutes.map((r) => ({
    url: `${BASE}${r.path}`,
    changeFrequency: r.changeFrequency,
    priority: r.priority,
  }));

  // Non-empty category pages — URL segment is the catalog's canonical .slug (e.g.
  // "pop-culture"), never the raw designs.json category key (which would emit
  // /designs/signature, a 404, and omit the real /designs/pop-culture).
  for (const cat of categoriesWithCounts()) {
    entries.push({
      url: `${BASE}/legacy-designs/${cat.slug}`,
      changeFrequency: "weekly",
      priority: 0.6,
    });
  }

  for (const c of collection.collections) entries.push({url:`${BASE}/designs/${c.id}`,changeFrequency:'weekly',priority:0.7});
  for (const d of collection.designs) entries.push({url:`${BASE}/design/${d.id.toLowerCase()}`,changeFrequency:'monthly',priority:0.7});
  // Preserve every legacy product URL.
  for (const d of DESIGNS) {
    entries.push({
      url: `${BASE}/design/${d.slug}`,
      changeFrequency: "monthly",
      priority: 0.6,
    });
  }

  return entries;
}
