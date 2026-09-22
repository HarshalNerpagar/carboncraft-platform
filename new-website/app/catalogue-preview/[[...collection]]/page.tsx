import type { Metadata } from 'next';
import { notFound } from 'next/navigation';
import CataloguePreview from '@/components/catalogue-preview/CataloguePreview';
import data from '@/components/catalogue-preview/catalogue.json';

export const metadata: Metadata = {
  title: 'Explore the new collection',
  description: 'Find your metal card among 310 designs, organised around what matters to you.',
  robots: { index: false, follow: false },
};

export default async function CataloguePreviewPage({ params }: { params: Promise<{ collection?: string[] }> }) {
  const { collection } = await params;
  if (collection && (collection.length !== 1 || !data.collections.some(c => c.id === collection[0]))) notFound();
  // AnnouncementBar, Header and Footer are inherited unchanged from app/layout.tsx.
  return <CataloguePreview key={collection?.[0] || 'all'} collection={collection?.[0] || 'all'} />;
}
