/**
 * CarbonCraft Inbox - Orders & payment
 *
 * Leads with outstanding BALANCE DUE (the key follow-up signal: collect before
 * dispatch), then a compact recent-orders list.
 */

import { memo } from 'react';
import type { ElementType } from 'react';
import { Package, Truck, CheckCircle2, Clock, AlertCircle, IndianRupee } from 'lucide-react';
import { useCustomerOrders } from '../../../../hooks/useApi';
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

const inr = (v: string | number) => `₹${Number(v).toLocaleString('en-IN')}`;
const balanceOf = (o: Order) =>
  o.payment_status !== 'paid' && o.status !== 'cancelled' && o.balance_amount != null
    ? Number(o.balance_amount)
    : 0;

interface OrderHistoryProps {
  customerId: string;
}

function OrderHistory({ customerId }: OrderHistoryProps) {
  const { data: orders, isLoading } = useCustomerOrders(customerId);

  const sorted = (orders ?? []).slice().sort((a, b) =>
    new Date(b.created_at || 0).getTime() - new Date(a.created_at || 0).getTime()
  );
  const outstanding = sorted.reduce((sum, o) => sum + balanceOf(o), 0);

  return (
    <div>
      <p className="text-[11px] font-semibold text-ink-faint uppercase tracking-wider mb-2">
        Orders &amp; payment{sorted.length ? ` (${sorted.length})` : ''}
      </p>

      {isLoading ? (
        <p className="text-sm text-ink-faint">Loading…</p>
      ) : sorted.length === 0 ? (
        <p className="text-sm text-ink-faint">No orders yet</p>
      ) : (
        <div className="space-y-2">
          {/* Outstanding balance — the hero follow-up signal */}
          {outstanding > 0 && (
            <div className="flex items-center gap-2 px-3 py-2 rounded-lg bg-status-urgent-tint">
              <IndianRupee className="w-4 h-4 text-status-urgent flex-shrink-0" />
              <div className="min-w-0">
                <p className="text-sm font-semibold text-status-urgent tabular-nums leading-tight">
                  {inr(outstanding)} balance due
                </p>
                <p className="text-[11px] text-status-urgent/80 leading-tight">Collect before dispatch</p>
              </div>
            </div>
          )}

          {/* Recent orders */}
          {sorted.slice(0, 5).map((order: Order) => {
            const config = statusConfig[order.status] || statusConfig.pending;
            const StatusIcon = config.icon;
            const date = order.created_at
              ? new Date(order.created_at).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })
              : '';
            const bal = balanceOf(order);

            return (
              <div key={order.id} className="p-2.5 bg-surface-subtle rounded-lg">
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
                    {config.label}
                  </span>
                  {order.amount && <span className="text-xs font-medium text-ink tabular-nums">{inr(order.amount)}</span>}
                </div>
                {bal > 0 && (
                  <div className="mt-1.5 text-xs font-medium text-status-urgent tabular-nums">
                    {inr(bal)} due
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

export default memo(OrderHistory);
