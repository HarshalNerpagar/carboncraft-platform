import { catalogueDesigns, getCatalogueDesign, catalogueGallery } from "@/lib/catalogue-designs";
import { CardImage } from "@/components/ui/CardImage";
// app/design/[slug]/page.tsx — the true buy box (plan/06 v2 PDP rebuild). Static-generated
// for all 216 designs. Beats, in order: THE DESIGN (hero) + THE CHOICE (buy box) via
// ProductConfigurator, then AFTER THE TRANSFER (one compact card that tracks the selected
// tier), QUICK ANSWERS (FAQ) and MORE IN {category} (related). The on-page reviews section
// was removed (owner call). The Product JSON-LD carries a merchant-grade Offer (sku, free
// shipping across India) plus a BreadcrumbList; it deliberately carries NO aggregateRating
// (reviews are not design-scoped yet — see the comment on the Product block). The visible
// star display in ProductConfigurator is unaffected. params are async in this Next (16.2.10).
import type { Metadata } from "next";
import { notFound } from "next/navigation";
import {
  getAllDesigns,
  getDesign,
  relatedDesigns,
} from "@/components/catalog/catalog-data";
import { ProductPageTemplate } from "@/components/product/ProductPageTemplate";
import { DesignTile } from "@/components/catalog/DesignTile";
import { computeRating } from "@/components/product/reviews-data";
import { PRICING, SITE_DOMAIN } from "@/lib/constants";
import { jsonLdString } from "@/lib/seo/jsonld";

type Params = Promise<{ slug: string }>;
export const dynamicParams = false;

export function generateStaticParams() {
  return [...getAllDesigns(), ...catalogueDesigns].map((d) => ({ slug: d.slug }));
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

  const isNew = Boolean(getCatalogueDesign(slug));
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
        item: `https://${SITE_DOMAIN}${isNew ? "/designs" : "/legacy-designs"}/${design.categorySlug}`,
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
    <ProductPageTemplate
      design={design}
      galleryViews={isNew ? catalogueGallery(design) : undefined}
      catalogueHref={isNew ? "/designs" : "/legacy-designs"}
      categoryHref={`${isNew ? "/designs" : "/legacy-designs"}/${design.categorySlug}`}
      rating={{ average: rating.average, count: rating.count }}
      related={related.length ? related.map(d => isNew ? <a key={d.slug} href={`/design/${d.slug}`}>
        <div className="relative aspect-[1.53] overflow-hidden rounded-lg bg-surface"><CardImage src={d.image} alt={`${d.name} metal card`} className="absolute top-0 left-0 h-auto w-full" /></div>
        <p className="mt-1.5 text-[13px] font-semibold text-ink">{d.name}</p>
      </a> : <DesignTile key={d.slug} design={d} />) : undefined}
    >
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: jsonLdString(jsonLd) }}
      />
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: jsonLdString(breadcrumbJsonLd) }}
      />

    </ProductPageTemplate>
  );
}
