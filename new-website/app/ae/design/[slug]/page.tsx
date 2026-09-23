import { notFound } from "next/navigation";
import Link from "next/link";
import { getCatalogueDesign, catalogueGallery } from "@/lib/catalogue-designs";
import { ProductConfigurator } from "@/components/product/ProductConfigurator";
import { PdpSelectionProvider } from "@/components/product/pdp-state";
export default async function Page({
  params,
}: {
  params: Promise<{ slug: string }>;
}) {
  const { slug } = await params;
  const sourceDesign = getCatalogueDesign(slug);
  if (!sourceDesign) notFound();
  const design = {
    ...sourceDesign,
    image: sourceDesign.image.replace(/^https:\/\/carboncraft\.in/, ""),
  };
  return (
    <main className="mx-auto w-full max-w-[1200px] px-5 pb-28 pt-8">
      <nav className="mb-6 text-sm text-text-muted">
        <Link href="/ae/designs">All designs</Link> /{" "}
        <Link href={`/ae/designs/${design.categorySlug}`}>
          {design.categoryLabel}
        </Link>{" "}
        / {design.name}
      </nav>
      <PdpSelectionProvider>
        <ProductConfigurator
          design={design}
          rating={{ average: "", count: 0 }}
          galleryViews={catalogueGallery(design)}
          market="AE"
        />
      </PdpSelectionProvider>
      <section className="mt-12 max-w-2xl border-t border-steel-light pt-8">
        <h2 className="display text-3xl">Before you choose.</h2>
        <p className="mt-4 text-text-muted">
          This is a personalised metal body for your existing bank card, not a
          new bank account or credit card. Your bank relationship stays the
          same. Card and chip compatibility must be checked before ordering.
        </p>
        <p className="mt-4 text-text-muted">
          The UAE offer is self-transfer only. Delivery estimates, import
          charges and after-sales arrangements will be clearly confirmed before
          payment becomes available.
        </p>
      </section>
    </main>
  );
}
