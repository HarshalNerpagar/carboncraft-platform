import type { Metadata } from 'next';
import { notFound, permanentRedirect } from 'next/navigation';
import CataloguePreview from '@/components/catalogue-preview/CataloguePreview';
import data from '@/components/catalogue-preview/catalogue.json';
import { getCategoryBySlug, categoriesWithCounts } from '@/components/catalog/catalog-data';
type Params = Promise<{ category: string }>;
export const dynamicParams = false;
export function generateStaticParams() { return [...new Set([...data.collections.map(c => c.id), ...categoriesWithCounts().map(c => c.slug)])].map(category => ({category})); }
export async function generateMetadata({params}: {params:Params}): Promise<Metadata> {
  const { category } = await params;
  const collection = data.collections.find(c => c.id === category);
  return collection ? { title: `${collection.name} metal cards`, description: collection.description,
    alternates: {canonical:`/designs/${category}`} } : {};
}
export default async function CategoryPage({params}: {params:Params}) {
  const { category } = await params;
  if (!data.collections.some(c => c.id === category)) {
    if (getCategoryBySlug(category)) permanentRedirect(`/legacy-designs/${category}`);
    notFound();
  }
  return <CataloguePreview key={category} collection={category} basePath="/designs" productBase="/design" />;
}
