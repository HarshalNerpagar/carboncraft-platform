// app/legacy-designs/[category]/page.tsx — per-category gallery view (plan/06 /legacy-designs,
// plan/05 SEO). generateStaticParams from NON-EMPTY categories only (devotional &
// cricket never render). Category intro (merchandising voice) + SEO intent block,
// then the same filter island preset to this category. Price from lib/constants.
import type { Metadata } from "next";
import Link from "next/link";
import { notFound } from "next/navigation";
import { CatalogBrowser } from "@/components/catalog/CatalogBrowser";
import {
  categoriesWithCounts,
  getCategoryBySlug,
  tilesByCategoryKey,
} from "@/components/catalog/catalog-data";
import { PRICING, SITE_DOMAIN, depositFor, formatINR } from "@/lib/constants";
import { jsonLdString } from "@/lib/seo/jsonld";

type Params = Promise<{ category: string }>;

export function generateStaticParams() {
  return categoriesWithCounts().map((c) => ({ category: c.slug }));
}

export async function generateMetadata({
  params,
}: {
  params: Params;
}): Promise<Metadata> {
  const { category } = await params;
  const found = getCategoryBySlug(category);
  if (!found) return {};
  const { meta } = found;
  return {
    title: `${meta.label} metal cards`,
    description: meta.seo,
    alternates: { canonical: `/legacy-designs/${meta.slug}` },
  };
}

export default async function CategoryPage({ params }: { params: Params }) {
  const { category } = await params;
  const found = getCategoryBySlug(category);
  if (!found) notFound();
  const { meta } = found;

  const price = formatINR(PRICING.classic.self);

  // BreadcrumbList JSON-LD (Home → All designs → {label}) with absolute URLs, escaped via
  // jsonLdString so a category label can never break out of the <script> element.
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
        item: `https://${SITE_DOMAIN}/legacy-designs`,
      },
      {
        "@type": "ListItem",
        position: 3,
        name: meta.label,
        item: `https://${SITE_DOMAIN}/legacy-designs/${meta.slug}`,
      },
    ],
  };

  return (
    <main className="mx-auto w-full max-w-[1440px] px-5 py-10 sm:py-14">
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: jsonLdString(breadcrumbJsonLd) }}
      />

      <nav className="mb-4 text-sm text-text-muted">
        <Link href="/legacy-designs" className="link">
          All designs
        </Link>{" "}
        <span aria-hidden>/</span> {meta.label}
      </nav>

      <header className="mb-5 max-w-2xl">
        <h1 className="display display-h2 text-ink">{meta.label} metal cards</h1>
        <p className="mt-2 text-base text-ink">
          {meta.count} designs · every one from <span className="price-lockup">{price}</span>{" "}
          · <span className="text-verify">free shipping</span>
        </p>
        <p className="mt-2 text-sm text-text-muted">{meta.intro}</p>
      </header>

      <CatalogBrowser basePath="/legacy-designs"
        designs={tilesByCategoryKey(meta.key)}
        categories={categoriesWithCounts()}
        activeCategorySlug={meta.slug}
      />

      {/* SEO intent block (plan/05 long-tail) */}
      <section className="mt-14 max-w-2xl border-t border-steel-light pt-8">
        <h2 className="text-lg font-semibold text-ink">
          About {meta.label} metal cards
        </h2>
        <p className="mt-3 text-base text-text-muted">{meta.seo}</p>
        <p className="mt-3 text-base text-text-muted">
          Your chip moves from your existing plastic card into the metal one. Same
          account, same number, nothing about your money changes. Reserve from{" "}
          {formatINR(depositFor("classic"))}, refundable until engraving starts.
        </p>
      </section>
    </main>
  );
}
