/**
 * CarbonCraft Inbox - Order History
 *
 * Recent orders for the customer, surfacing outstanding balance (key follow-up
 * signal: which orders still owe money before dispatch).
 */

import { memo } from 'react';
import type { ElementType } from 'react';
import { Package, Truck, CheckCircle2, Clock, AlertCircle } from 'lucide-react';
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

interface OrderHistoryProps {
  customerId: string;
}

function OrderHistory({ customerId }: OrderHistoryProps) {
  const { data: orders, isLoading } = useCustomerOrders(customerId);

  return (
    <div>
      <h3 className="text-[11px] font-semibold text-ink-faint uppercase tracking-wider mb-2">
        Orders{orders && orders.length ? ` (${orders.length})` : ''}
      </h3>

      {isLoading ? (
        <p className="text-sm text-ink-faint">Loading…</p>
      ) : !orders || orders.length === 0 ? (
        <p className="text-sm text-ink-faint">No orders yet</p>
      ) : (
        <div className="space-y-2">
          {orders.slice(0, 5).map((order: Order) => {
            const config = statusConfig[order.status] || statusConfig.pending;
            const StatusIcon = config.icon;
            const amount = order.amount ? `₹${Number(order.amount).toLocaleString('en-IN')}` : '';
            const date = order.created_at
              ? new Date(order.created_at).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })
              : '';
            const balanceNum = order.balance_amount != null ? Number(order.balance_amount) : NaN;
            const showBalance = order.payment_status !== 'paid' && !Number.isNaN(balanceNum) && balanceNum > 0;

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
                  {amount && <span className="text-xs font-medium text-ink tabular-nums">{amount}</span>}
                </div>
                {showBalance && (
                  <div className="mt-1.5 text-xs font-medium text-status-urgent tabular-nums">
                    ₹{balanceNum.toLocaleString('en-IN')} balance due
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
