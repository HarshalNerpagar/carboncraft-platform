import type { Metadata } from 'next';
import DeliveryAddressForm from '@/components/shipping/DeliveryAddressForm';
export const metadata: Metadata = {
  title: 'Your delivery address | CarbonCraft',
  robots: { index: false, follow: false },
  referrer: 'no-referrer',
};
export const dynamic = 'force-dynamic';
export default async function Page({ params }: { params: Promise<{ token: string }> }) {
  const { token } = await params;
  return <DeliveryAddressForm token={token} />;
}
