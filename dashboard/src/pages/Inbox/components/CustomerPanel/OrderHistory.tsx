import {formatMoney, totalsByCurrency} from '../../../../utils/money';
import UpiPaymentPanel from '../../../../components/payments/UpiPaymentPanel';
/**
 * CarbonCraft Inbox - Orders & payment
 *
 * Leads with outstanding BALANCE DUE (the key follow-up signal: collect before
 * dispatch), then a compact recent-orders list.
 */

import { memo, useState } from 'react';
import { Link } from 'react-router-dom';
import type { ElementType } from 'react';
import { Package, Truck, CheckCircle2, Clock, AlertCircle, IndianRupee } from 'lucide-react';
import { useCustomerOrders } from '../../../../hooks/useApi';
import { orderStatusLabel } from '../../../../components/inbox/OrderContext';
import type { Order } from '../../../../types';

// Status badge tone + icon (color = pipeline status)
const statusConfig: Record<string, { tone: string; icon: ElementType; label: string }> = {
  pending: { tone: 'bg-status-waiting-tint text-status-waiting', icon: Clock, label: 'Pending' },
  confirmed: { tone: 'bg-accent-soft text-accent', icon: Package, label: 'Confirmed' },
  in_production: { tone: 'bg-accent-soft text-accent', icon: Package, label: 'Production' },
  shipped: { tone: 'bg-accent-soft text-accent', icon: Truck, label: 'Shipped' },
  delivered: { tone: 'bg-status-healthy-tint text-status-healthy', icon: CheckCircle2, label: 'Delivered' },
  cancelled: { tone: 'bg-status-urgent-tint text-status-urgent', icon: AlertCircle, label: 'Cancelled' },
};


const balanceOf = (o: Order) =>
  !['paid', 'fully_paid', 'refunded'].includes(o.payment_status) && !['cancelled', 'refunded'].includes(o.status) && o.balance_amount != null
    ? Math.max(0, Number(o.balance_amount))
    : 0;

interface OrderHistoryProps {
  customerId: string;
  brandId?: string;
  brandName?: string;
}

function OrderHistory({ customerId, brandId, brandName }: OrderHistoryProps) {
  const { data: orders, isLoading, isError, refetch } = useCustomerOrders(customerId, brandId);
  const [showAll, setShowAll] = useState(false);
  const [paymentOrderId, setPaymentOrderId] = useState<string | null>(null);

  const sorted = (orders ?? []).slice().sort((a, b) =>
    new Date(b.created_at || 0).getTime() - new Date(a.created_at || 0).getTime()
  );
  const outstanding = Object.entries(totalsByCurrency(sorted, balanceOf)).filter(([, amount]) => amount > 0);

  return (
    <div>
      <p className="text-[11px] font-semibold text-ink-faint uppercase tracking-wider mb-2">
        {brandName ? `${brandName} orders` : 'Orders & payment'}{sorted.length ? ` (${sorted.length})` : ''}
      </p>

      {!brandId ? (
        <p className="text-sm text-ink-faint">Order history unavailable for this channel</p>
      ) : isError ? (
        <button className="text-sm text-accent hover:underline" onClick={() => refetch()}>Could not load orders. Retry</button>
      ) : isLoading ? (
        <p className="text-sm text-ink-faint">Loading…</p>
      ) : sorted.length === 0 ? (
        <p className="text-sm text-ink-faint">No orders yet</p>
      ) : (
        <div className="space-y-2">
          {/* Outstanding balance — the hero follow-up signal */}
          {outstanding.length > 0 && (
            <div className="flex items-center gap-2 px-3 py-2 rounded-lg bg-status-urgent-tint">
              <IndianRupee className="w-4 h-4 text-status-urgent flex-shrink-0" />
              <div className="min-w-0">
                <p className="text-sm font-semibold text-status-urgent tabular-nums leading-tight">
                  {outstanding.map(([currency, amount]) => formatMoney(amount, currency)).join(' + ')} balance due
                </p>
                <p className="text-[11px] text-status-urgent/80 leading-tight">Collect before dispatch</p>
              </div>
            </div>
          )}

          {/* Recent orders */}
          {(showAll ? sorted : sorted.slice(0, 5)).map((order: Order) => {
            const config = statusConfig[order.status] || { tone: 'bg-surface-inset text-ink-muted', icon: Package, label: orderStatusLabel(order.status) };
            const StatusIcon = config.icon;
            const date = order.created_at
              ? new Date(order.created_at).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })
              : '';
            const bal = balanceOf(order);

            return (
              <div key={order.id}><Link to={`/orders?order=${encodeURIComponent(order.id)}`} aria-label={`Open order ${order.order_number}`} className="block p-2.5 bg-surface-subtle rounded-lg hover:bg-accent-soft focus-visible:outline focus-visible:outline-2 focus-visible:outline-accent">
                <div className="flex items-center justify-between gap-2">
                  <span className="inline-flex items-center gap-1.5 min-w-0">
                    <StatusIcon className="w-3.5 h-3.5 flex-shrink-0 text-ink-faint" />
                    <span className="text-xs font-medium text-ink truncate">
                      {order.order_number || `#${order.id.slice(0, 8)}`}
                    </span>
                  </span>
                  <span className="text-xs text-ink-faint flex-shrink-0">{date}</span>
                </div>
                <div className="flex items-center justify-between gap-2 mt-1.5">
                  <span className={`text-xs px-1.5 py-0.5 rounded-full font-medium ${config.tone}`}>
                    {order.payment_screenshot_verification_needed ? 'Verify screenshot' : order.needs_payment_verification ? 'Verify payment' : config.label}
                  </span>
                  {order.amount && <span className="text-xs font-medium text-ink tabular-nums">{formatMoney(Number(order.amount), order.currency)}</span>}
                </div>
                {bal > 0 && (
                  <div className="mt-1.5 text-xs font-medium text-status-urgent tabular-nums">
                    {formatMoney(bal, order.currency)} due
                  </div>
                )}
              </Link>
              {(!order.currency || order.currency === 'INR') && (bal > 0 || paymentOrderId === order.id) && <button className="mt-1 text-xs text-accent" onClick={() => setPaymentOrderId(paymentOrderId === order.id ? null : order.id)}>{paymentOrderId === order.id ? 'Hide payment links' : 'Collect via UPI'}</button>}
              {(!order.currency || order.currency === 'INR') && paymentOrderId === order.id && <UpiPaymentPanel key={order.id} orderId={order.id} orderNumber={order.order_number || order.id.slice(0, 8)} />}
              </div>
            );
          })}
          {!showAll && sorted.length > 5 && <button onClick={() => setShowAll(true)} className="text-xs text-accent hover:underline">View all {sorted.length} orders</button>}
        </div>
      )}
    </div>
  );
}

export default memo(OrderHistory);
