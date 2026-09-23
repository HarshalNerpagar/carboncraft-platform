import { notFound } from "next/navigation";
import Link from "next/link";
import { getCatalogueDesign, catalogueGallery } from "@/lib/catalogue-designs";
import { relatedDesigns } from "@/components/catalog/catalog-data";
import { ProductPageTemplate } from "@/components/product/ProductPageTemplate";
import { computeRating } from "@/components/product/reviews-data";
import { CardImage } from "@/components/ui/CardImage";

export default async function Page({ params }: { params: Promise<{ slug: string }> }) {
  const { slug } = await params;
  const sourceDesign = getCatalogueDesign(slug);
  if (!sourceDesign) notFound();
  const design = { ...sourceDesign, image: sourceDesign.image.replace(/^https:\/\/carboncraft\.in/, "") };
  const rating = computeRating();
  const related = relatedDesigns(design, 4);
  return <ProductPageTemplate
    market="AE"
    design={design}
    rating={{ average: rating.average, count: rating.count }}
    galleryViews={catalogueGallery(design)}
    catalogueHref="/ae/designs"
    categoryHref={`/ae/designs/${design.categorySlug}`}
    related={related.length ? related.map(d => <Link key={d.slug} href={`/ae/design/${d.slug}`}>
      <div className="relative aspect-[1.53] overflow-hidden rounded-lg bg-surface"><CardImage src={d.image.replace(/^https:\/\/carboncraft\.in/, "")} alt={`${d.name} metal card`} className="absolute top-0 left-0 h-auto w-full" /></div>
      <p className="mt-1.5 text-[13px] font-semibold text-ink">{d.name}</p>
    </Link>) : undefined}
  />;
}
