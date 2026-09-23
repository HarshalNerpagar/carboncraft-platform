// app/page.tsx — HOME. Compact, mobile-first, English-only, 8-block structure.
// Server component: selects the current catalogue showcase, composes the tree.
// All prices/claims/copy come from lib/constants via the child components.
import type { Metadata } from "next";
import { homepageHeroDesigns } from "@/components/home/featured-designs";
import { Hero } from "@/components/home/Hero";
import { HonestPart } from "@/components/home/HonestPart";
import { HowItWorks } from "@/components/home/HowItWorks";
import { GalleryPreview } from "@/components/home/GalleryPreview";
import { Reviews } from "@/components/home/Reviews";
import { FinalCta } from "@/components/home/FinalCta";
import { HomeStickyBar } from "@/components/home/HomeStickyBar";

// Home-specific SEO. title.absolute overrides the "%s · CarbonCraft Metal Cards" template so
// the homepage owns a full keyword title. Description is truthful and method-aware (same
// chip/bank/number — we modify the card you already own, we do not issue a new one).
export const metadata: Metadata = {
  title: {
    absolute: "Custom Metal Cards for the UAE · CarbonCraft",
  },
  description:
    "Personalised metal cards with a self-transfer kit for the UAE. AED 349 including shipping and import charges; AED 49 advance and AED 300 before dispatch.",
  alternates: { canonical: "/ae" },
};

export default function Home() {
  return (
    <main className="flex flex-col">
      {/* 1 — HERO (rotating catalogue showcase, claim, price, dual CTAs) */}
      <Hero designs={homepageHeroDesigns} market="AE" />

      {/* Trust strip + works-table removed (owner review): the table lives on every
          design page + FAQ; home keeps only first-viewer signals. */}

      {/* 2 — HOW IT WORKS (owner: steps come right after the hero) */}
      <HowItWorks market="AE" />

      {/* 3 — THE HONEST PART (below the process, per owner review) */}
      <HonestPart market="AE" />

      {/* 4 — GALLERY */}
      <GalleryPreview market="AE" />

      {/* 5 — REVIEWS */}
      <Reviews market="AE" />

      {/* 6 — FINAL CTA */}
      <FinalCta market="AE" />

      {/* Mobile furniture */}
      <HomeStickyBar market="AE" />
    </main>
  );
}
