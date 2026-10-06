import type { Metadata } from 'next';
import ForwardPickupForm from '@/components/shipping/ForwardPickupForm';

export const metadata: Metadata = {
  title: 'Arrange your card collection | CarbonCraft',
  robots: { index: false, follow: false }, referrer: 'no-referrer',
};
export const dynamic = 'force-dynamic';

export default async function Page({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  return <main className="mx-auto w-full max-w-xl px-5 py-12"><ForwardPickupForm token={token} /></main>;
}
