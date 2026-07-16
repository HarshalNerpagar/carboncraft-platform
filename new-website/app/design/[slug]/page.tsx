// app/design/[slug]/page.tsx — the true buy box (plan/06 v2 PDP rebuild). Static-generated
// for all 216 designs. Beats, in order: THE DESIGN (hero) + THE CHOICE (buy box) via
// ProductConfigurator, then AFTER THE TRANSFER (one compact card that tracks the selected
// tier), QUICK ANSWERS (FAQ) and MORE IN {category} (related). The on-page reviews section
// was removed (owner call). The Product JSON-LD carries a merchant-grade Offer (sku, free
// shipping across India) plus a BreadcrumbList; it deliberately carries NO aggregateRating
// (reviews are not design-scoped yet — see the comment on the Product block). The visible
// star display in ProductConfigurator is unaffected. params are async in this Next (16.2.10).
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import {
  getAllDesigns,
  getDesign,
  relatedDesigns,
} from "@/components/catalog/catalog-data";
import { DesignTile } from "@/components/catalog/DesignTile";
import { ProductConfigurator } from "@/components/product/ProductConfigurator";
import { AfterTransfer } from "@/components/product/AfterTransfer";
import { PdpSelectionProvider } from "@/components/product/pdp-state";
import { ProductFAQ } from "@/components/product/ProductFAQ";
import { computeRating } from "@/components/product/reviews-data";
import { SectionEyebrow } from "@/components/ui";
import { PRICING, SITE_DOMAIN } from "@/lib/constants";
import { jsonLdString } from "@/lib/seo/jsonld";

type Params = Promise<{ slug: string }>;

export function generateStaticParams() {
  return getAllDesigns().map((d) => ({ slug: d.slug }));
}

export async function generateMetadata({
  params,
}: {
  params: Params;
}): Promise<Metadata> {
  const { slug } = await params;
  const design = getDesign(slug);
  if (!design) return {};
  const title = `${design.name} metal card`;
  const description = `${design.name} is a hand-finished ${design.categoryLabel} metal card made from your own card. Same chip, same bank, same number, from ₹2,999. Reserve from ₹1,000, refundable until engraving starts.`;
  return {
    title,
    description,
    alternates: { canonical: `/design/${design.slug}` },
    openGraph: {
      // Next 16 merges metadata shallowly: a page-level openGraph REPLACES the root
      // layout's openGraph wholesale (it is not deep-merged), so siteName/url must be
      // re-stated here or they are dropped for this route. Keep the per-design image.
      title,
      description,
      siteName: "CarbonCraft",
      url: `/design/${design.slug}`,
      images: design.image ? [{ url: design.image }] : undefined,
      type: "website",
    },
  };
}

export default async function DesignPage({ params }: { params: Params }) {
  const { slug } = await params;
  const design = getDesign(slug);
  if (!design) notFound();

  const related = relatedDesigns(design, 4);
  const rating = computeRating();

  // Product JSON-LD. NO aggregateRating on purpose: 0 of 136 reviews carry a design_slug,
  // so every one of the 216 PDPs would emit an identical site-wide average — Google's
  // review-snippet policy requires product-specific ratings, and identical rich-result
  // markup at scale is the classic manual-action trigger that can strip snippets sitewide.
  // The visible star display in ProductConfigurator is copy, not markup, and stays.
  // Re-add a per-design aggregateRating ONLY once reviews carry design_slug and the
  // slug-scoped count > 0 (reviews-data.ts pickReviews already scopes by slug).
  const jsonLd = {
    "@context": "https://schema.org",
    "@type": "Product",
    name: `${design.name} Metal Card`,
    image: design.image ? [design.image] : undefined,
    description: `A hand-finished ${design.categoryLabel} metal card made from your existing bank card. Same chip, same bank, same number.`,
    brand: { "@type": "Brand", name: "CarbonCraft" },
    category: design.categoryLabel,
    sku: design.slug,
    offers: {
      "@type": "Offer",
      price: PRICING.classic.self,
      priceCurrency: "INR",
      availability: "https://schema.org/InStock",
      url: `https://${SITE_DOMAIN}/design/${design.slug}`,
      // Free shipping across India is a verified site-wide claim (lib/constants FREE_SHIPPING).
      shippingDetails: {
        "@type": "OfferShippingDetails",
        shippingRate: {
          "@type": "MonetaryAmount",
          value: 0,
          currency: "INR",
        },
        shippingDestination: {
          "@type": "DefinedRegion",
          addressCountry: "IN",
        },
      },
    },
  };

  // BreadcrumbList mirrors the visible trail (Home is the site root, then the on-page
  // All designs / category / name). Absolute URLs from SITE_DOMAIN so they resolve
  // independent of the rendering origin.
  const breadcrumbJsonLd = {
    "@context": "https://schema.org",
    "@type": "BreadcrumbList",
    itemListElement: [
      {
        "@type": "ListItem",
        position: 1,
        name: "Home",
        item: `https://${SITE_DOMAIN}/`,
      },
      {
        "@type": "ListItem",
        position: 2,
        name: "All designs",
        item: `https://${SITE_DOMAIN}/designs`,
      },
      {
        "@type": "ListItem",
        position: 3,
        name: design.categoryLabel,
        item: `https://${SITE_DOMAIN}/designs/${design.categorySlug}`,
      },
      {
        "@type": "ListItem",
        position: 4,
        name: design.name,
        item: `https://${SITE_DOMAIN}/design/${design.slug}`,
      },
    ],
  };

  return (
    <main className="mx-auto w-full max-w-[1200px] px-5 pt-6 pb-28 sm:pt-10 lg:pb-12">
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: jsonLdString(jsonLd) }}
      />
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: jsonLdString(breadcrumbJsonLd) }}
      />

      {/* Compact breadcrumb */}
      <nav className="mb-5 text-[13px] text-text-muted">
        <Link href="/designs" className="link">
          All designs
        </Link>{" "}
        <span aria-hidden>/</span>{" "}
        <Link href={`/designs/${design.categorySlug}`} className="link">
          {design.categoryLabel}
        </Link>{" "}
        <span aria-hidden>/</span> {design.name}
      </nav>

      {/* BEATS 1-3 share one selection context so AFTER THE TRANSFER tracks the chosen tier.
          The client provider wrapping server children keeps this page statically generated. */}
      <PdpSelectionProvider>
        {/* BEAT 1 · THE DESIGN + BEAT 2 · THE CHOICE (reads ?tier/?method/?campaign client-side) */}
        <ProductConfigurator
          design={design}
          rating={{ average: rating.average, count: rating.count }}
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
          <ProductFAQ />
        </div>
      </section>

      {/* BEAT 6 · MORE IN {CATEGORY} */}
      {related.length > 0 && (
        <section className="mt-14">
          <SectionEyebrow>{`More in ${design.categoryLabel}`}</SectionEyebrow>
          <div className="mt-4 grid grid-cols-2 gap-4 md:grid-cols-4">
            {related.map((d) => (
              <DesignTile key={d.slug} design={d} />
            ))}
          </div>
        </section>
      )}
    </main>
  );
}
