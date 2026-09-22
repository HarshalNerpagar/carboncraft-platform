import type { Metadata } from 'next';
import CataloguePreview from '@/components/catalogue-preview/CataloguePreview';
import data from '@/components/catalogue-preview/catalogue.json';
export const metadata: Metadata = {
  title: `Explore ${data.count} metal card designs`,
  description: 'Find your metal card: prestige, signatures, motorsport, travel and more. Explore 13 collections, from ₹2,999.',
  alternates: { canonical: '/designs' },
};
export default function DesignsPage() {
  return <CataloguePreview collection="all" basePath="/designs" productBase="/design" />;
}
