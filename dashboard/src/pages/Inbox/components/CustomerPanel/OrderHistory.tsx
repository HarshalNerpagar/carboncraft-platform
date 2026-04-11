import { memo } from 'react';
import type { ElementType } from 'react';
import { Package, Truck, CheckCircle, Clock, AlertCircle } from 'lucide-react';
import { useCustomerOrders } from '../../../../hooks/useApi';
import type { Order } from '../../../../types';

// Status badge colors and icons
const statusConfig: Record<string, { color: string; icon: ElementType; label: string }> = {
  pending: { color: 'bg-yellow-100 text-yellow-700', icon: Clock, label: 'Pending' },
  confirmed: { color: 'bg-blue-100 text-blue-700', icon: Package, label: 'Confirmed' },
  in_production: { color: 'bg-purple-100 text-purple-700', icon: Package, label: 'Production' },
  shipped: { color: 'bg-indigo-100 text-indigo-700', icon: Truck, label: 'Shipped' },
  delivered: { color: 'bg-green-100 text-green-700', icon: CheckCircle, label: 'Delivered' },
  cancelled: { color: 'bg-red-100 text-red-700', icon: AlertCircle, label: 'Cancelled' },
};

interface OrderHistoryProps {
  customerId: string;
}

function OrderHistory({ customerId }: OrderHistoryProps) {
  const { data: orders, isLoading } = useCustomerOrders(customerId);

  if (isLoading) {
    return (
      <div className="px-4 py-3">
        <h3 className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-2">Order History</h3>
        <p className="text-sm text-gray-400">Loading...</p>
      </div>
    );
  }

  if (!orders || orders.length === 0) {
    return (
      <div className="px-4 py-3">
        <h3 className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-2">Order History</h3>
        <p className="text-sm text-gray-400">No orders yet</p>
      </div>
    );
  }

  return (
    <div className="px-4 py-3">
      <h3 className="text-xs font-semibold text-gray-500 uppercase tracking-wider mb-2">
        Order History ({orders.length})
      </h3>
      <div className="space-y-2">
        {orders.slice(0, 5).map((order: Order) => {
          const config = statusConfig[order.status] || statusConfig.pending;
          const StatusIcon = config.icon;
          const amount = order.amount ? `\u20B9${Number(order.amount).toLocaleString('en-IN')}` : '';
          const date = order.created_at
            ? new Date(order.created_at).toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })
            : '';

          return (
            <div key={order.id} className="flex items-center gap-2 p-2 bg-gray-50 rounded-lg">
              <StatusIcon className="w-4 h-4 flex-shrink-0 text-gray-500" />
              <div className="flex-1 min-w-0">
                <div className="flex items-center justify-between gap-1">
                  <span className="text-xs font-medium text-gray-900 truncate">
                    {order.order_number || `#${order.id.slice(0, 8)}`}
                  </span>
                  <span className="text-xs text-gray-500 flex-shrink-0">{date}</span>
                </div>
                <div className="flex items-center justify-between gap-1 mt-0.5">
                  <span className={`text-xs px-1.5 py-0.5 rounded-full ${config.color}`}>
                    {config.label}
                  </span>
                  {amount && <span className="text-xs font-medium text-gray-700">{amount}</span>}
                </div>
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export default memo(OrderHistory);
