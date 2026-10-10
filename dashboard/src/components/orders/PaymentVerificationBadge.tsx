import { ReceiptText } from 'lucide-react';

export default function PaymentVerificationBadge({ order }: { order: {
  needs_payment_verification?: boolean; payment_screenshot_verification_needed?: boolean;
} }) {
  if (!order.needs_payment_verification && !order.payment_screenshot_verification_needed) return null;
  return <span className="inline-flex items-center gap-1 px-2 py-0.5 text-[11px] font-medium rounded-full bg-amber-100 text-amber-800" title={order.payment_screenshot_verification_needed ? 'Payment screenshot received · verification needed' : 'Payment verification needed'}>
    <ReceiptText className="w-3 h-3 flex-shrink-0" aria-hidden="true" />
    {order.payment_screenshot_verification_needed ? 'Verify screenshot' : 'Verify payment'}
  </span>;
}
