import type { ReactNode } from "react";
import Link from "next/link";
import type { CatalogDesign } from "@/components/catalog/catalog-data";
import { ProductConfigurator, type ProductGalleryView } from "./ProductConfigurator";
import { AfterTransfer } from "./AfterTransfer";
import { PdpSelectionProvider } from "./pdp-state";
import { ProductFAQ } from "./ProductFAQ";
import { SectionEyebrow } from "@/components/ui";

/** Shared product-page structure for the live catalogue and the new collection. */
export function ProductPageTemplate({ design, rating, related, children, catalogueHref = "/designs", categoryHref, purchaseEnabled = true, galleryViews, market = "IN" }: {
  market?: "IN" | "AE";
  design: CatalogDesign;
  rating: { average: string; count: number };
  related?: ReactNode;
  children?: ReactNode;
  catalogueHref?: string;
  categoryHref?: string;
  purchaseEnabled?: boolean;
  galleryViews?: ProductGalleryView[];
}) {
  return <main className="mx-auto w-full max-w-[1200px] px-5 pt-6 pb-28 sm:pt-10 lg:pb-12">
    {children}
      {/* Compact breadcrumb */}
      <nav className="mb-5 text-[13px] text-text-muted">
        <Link href={catalogueHref} className="link">
          All designs
        </Link>{" "}
        <span aria-hidden>/</span>{" "}
        <Link href={categoryHref ?? `/designs/${design.categorySlug}`} className="link">
          {design.categoryLabel}
        </Link>{" "}
        <span aria-hidden>/</span> {design.name}
      </nav>

      {/* BEATS 1-3 share one selection context so AFTER THE TRANSFER tracks the chosen tier.
          The client provider wrapping server children keeps this page statically generated. */}
      <PdpSelectionProvider>
        {/* BEAT 1 · THE DESIGN + BEAT 2 · THE CHOICE (reads ?tier/?method/?campaign client-side) */}
        <ProductConfigurator
          market={market}
          design={design}
          rating={rating}
          purchaseEnabled={purchaseEnabled}
          galleryViews={galleryViews}
        />

        {/* BEAT 3 · AFTER THE TRANSFER */}
        <section className="mt-12">
          <SectionEyebrow>AFTER THE TRANSFER</SectionEyebrow>
          <p className="mt-4 text-base text-ink">
            Same chip, same bank, same account. Only the body becomes metal.
          </p>
          <div className="mt-4">
            <AfterTransfer />
          </div>
        </section>
      </PdpSelectionProvider>

      {/* BEAT 5 · QUICK ANSWERS */}
      <section className="mt-12">
        <SectionEyebrow>QUICK ANSWERS</SectionEyebrow>
        <div className="mt-4">
          <ProductFAQ market={market} />
        </div>
      </section>

      {/* BEAT 6 · MORE IN {CATEGORY} */}
      {related && (
        <section className="mt-14">
          <SectionEyebrow>{`More in ${design.categoryLabel}`}</SectionEyebrow>
          <div className="mt-4 grid grid-cols-2 gap-4 md:grid-cols-4">
            {related}
          </div>
        </section>
      )}
  </main>;
}
