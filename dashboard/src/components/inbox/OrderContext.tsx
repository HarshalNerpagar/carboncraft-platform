import { Link } from 'react-router-dom';
import { Package, ArrowUpRight, Clock } from 'lucide-react';
import type { ConversationOrderContext, ConversationOrderSummary } from '../../types';

export const orderStatusLabel = (status: string) => ({
  pending: 'Pending', confirmed: 'Confirmed', in_production: 'In production',
  shipped: 'Shipped', delivered: 'Delivered', cancelled: 'Cancelled', refunded: 'Refunded',
  advance_received: 'Advance received', design_pending: 'Design pending', design_approved: 'Design approved',
  quality_check: 'Quality check', ready_to_ship: 'Ready to ship',
}[status] || status.replace(/_/g, ' ').replace(/^./, (letter) => letter.toUpperCase()));

export const orderMoney = (amount: string | number) =>
  `₹${Number(String(amount).replace(/[₹,]/g, '')).toLocaleString('en-IN')}`;

export function OrderCustomerBadge({ context, compact = false }: {
  context?: ConversationOrderContext | null; compact?: boolean;
}) {
  if (!context?.total_orders) return null;
  const buyer = context.purchased_orders > 0;
  const pending = context.pending_orders > 0;
  const label = buyer ? 'Buyer' : pending ? 'Order pending' : 'Order history';
  const Icon = buyer ? Package : Clock;
  return (
    <span
      className={`inline-flex flex-shrink-0 items-center gap-1 rounded-full px-1.5 py-0.5 text-[10px] font-semibold whitespace-nowrap ${buyer ? 'bg-emerald-50 text-emerald-700' : pending ? 'bg-amber-50 text-amber-700' : 'bg-gray-100 text-gray-600'}`}
      title={`${context.purchased_orders} purchased · ${context.pending_orders} pending · ${context.total_orders} total orders`}
      aria-label={`${label}: ${context.total_orders} ${context.total_orders === 1 ? 'order' : 'orders'}`}
    >
      <Icon className="h-3 w-3" aria-hidden="true" />
      {compact && !buyer && pending ? 'Pending' : label}
      {buyer && context.purchased_orders > 1 && <span>{context.purchased_orders}</span>}
    </span>
  );
}

export function OrderPaymentLabel({ order }: { order: ConversationOrderSummary }) {
  if (order.payment_screenshot_verification_needed) return <span className="text-amber-700">Payment screenshot · verification needed</span>;
  if (order.needs_payment_verification) return <span className="text-amber-700">Verify payment</span>;
  if (order.status === 'cancelled') return null;
  if (order.payment_status === 'refunded' || order.status === 'refunded') return <span className="text-gray-500">Refunded</span>;
  if (order.payment_status === 'cod') return <span className="text-gray-600">{Number(order.balance_due) > 0 ? `${orderMoney(order.balance_due)} due on delivery` : 'Cash on delivery'}</span>;
  if (Number(order.paid_amount) <= 0 && !['paid', 'fully_paid'].includes(order.payment_status)) return <span className="text-amber-700">Awaiting payment</span>;
  if (Number(order.balance_due) > 0) return <span className="text-orange-700">{orderMoney(order.balance_due)} due</span>;
  return <span className="text-emerald-700">Paid</span>;
}

export function OrderContextBar({ context, onShowHistory }: {
  context?: ConversationOrderContext | null; onShowHistory?: () => void;
}) {
  const order = context?.primary_order || context?.latest_order;
  if (!context?.total_orders || !order) return null;
  return (
    <div className="flex-shrink-0 border-b border-blue-100 bg-blue-50/70 px-3 py-2 flex items-center gap-3" aria-label="Customer order">
      <Package className="hidden sm:block h-4 w-4 text-blue-600 flex-shrink-0" aria-hidden="true" />
      <Link
        to={`/orders?order=${encodeURIComponent(order.id)}`}
        className="min-w-0 flex-1 group rounded focus-visible:outline focus-visible:outline-2 focus-visible:outline-blue-500"
      >
        <span className="flex items-center gap-1.5 text-xs font-semibold text-blue-700">
          <span className="truncate">{order.order_number}</span>
          <ArrowUpRight className="w-3.5 h-3.5 flex-shrink-0" />
          <span className="font-normal hidden sm:inline group-hover:underline">Open order</span>
        </span>
        <span className="flex gap-2 flex-wrap text-[11px] mt-0.5 text-gray-600">
          <span>{orderStatusLabel(order.status)}</span>
          <span aria-hidden="true">·</span>
          <OrderPaymentLabel order={order} />
        </span>
      </Link>
      {onShowHistory && (
        <button onClick={onShowHistory} className="text-xs text-blue-700 font-medium hover:underline rounded py-2 flex-shrink-0">
          {context.total_orders === 1 ? 'Order details' : `All ${context.total_orders} orders`}
        </button>
      )}
    </div>
  );
}
