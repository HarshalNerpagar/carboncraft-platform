// app/legacy-designs/page.tsx — the gallery (plan/06 /legacy-designs). Server shell: a compact header
// (the ONE price for this surface), then the client filter island over all 216 designs.
// The image is the product here — the header stays out of the way. Price from lib/constants.
import type { Metadata } from "next";
import { CatalogBrowser } from "@/components/catalog/CatalogBrowser";
import {
  getTiles,
  categoriesWithCounts,
} from "@/components/catalog/catalog-data";
import { PRICING, formatINR } from "@/lib/constants";

export const metadata: Metadata = {
  title: "Legacy metal card designs",
  description:
    "Browse every CarbonCraft metal card design: executive, pop culture, anime, crypto, gaming, zodiac and minimal. Every design from ₹2,999 · free shipping · made from your own card in our Nashik workshop.",
  alternates: { canonical: "/legacy-designs" },
};

export default function DesignsPage() {
  const designs = getTiles();
  const categories = categoriesWithCounts();
  const price = formatINR(PRICING.classic.self);

  return (
    <main className="mx-auto w-full max-w-[1440px] px-5 py-8 sm:py-10">
      {/* Compact header — the ONE price for this surface (plan/04) */}
      <header className="mb-5">
        <h1 className="display display-h2 text-ink">The original collection.</h1>
        <p className="mt-2 text-base text-ink">
          {designs.length} designs · every one from <span className="price-lockup">{price}</span> ·{" "}
          <span className="text-verify">free shipping</span>
        </p>
      </header>

      <CatalogBrowser basePath="/legacy-designs" designs={designs} categories={categories} />
    </main>
  );
}
