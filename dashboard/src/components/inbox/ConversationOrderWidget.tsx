/**
 * Order Widget for Conversation Sidebar
 * Shows existing order or create order option.
 */

import { useState } from 'react';
import { format } from 'date-fns';
import {
  Package,
  Plus,
  Truck,
  CheckCircle,
  Clock,
  ExternalLink,
  CreditCard,
  Loader2,
} from 'lucide-react';
import clsx from 'clsx';

import { useConversationOrder } from '../../hooks/useOrders';
import CreateOrderModal from '../orders/CreateOrderModal';

interface ConversationOrderWidgetProps {
  conversationId: string;
  customerId: string;
  customerName?: string;
  customerPhone?: string;
}

export function ConversationOrderWidget({
  conversationId,
  customerId,
  customerName,
  customerPhone,
}: ConversationOrderWidgetProps) {
  const [showCreateModal, setShowCreateModal] = useState(false);
  const { data: order, isLoading, refetch } = useConversationOrder(conversationId);

  if (isLoading) {
    return (
      <div className="p-4 bg-gray-50 rounded-lg animate-pulse">
        <div className="h-4 bg-gray-200 rounded w-1/2 mb-2"></div>
        <div className="h-3 bg-gray-200 rounded w-3/4"></div>
      </div>
    );
  }

  // No order linked - show create button
  if (!order) {
    return (
      <>
        <div className="p-4 bg-gray-50 rounded-lg border border-dashed border-gray-300">
          <div className="text-center">
            <Package className="w-8 h-8 text-gray-400 mx-auto mb-2" />
            <p className="text-sm text-gray-500 mb-3">No order linked to this chat</p>
            <button
              onClick={() => setShowCreateModal(true)}
              className="flex items-center gap-2 px-4 py-2 bg-primary-600 text-white text-sm rounded-lg hover:bg-primary-700 mx-auto transition-colors"
            >
              <Plus className="w-4 h-4" />
              Create Order
            </button>
          </div>
        </div>

        {showCreateModal && (
          <CreateOrderModal
            isOpen={showCreateModal}
            onClose={() => setShowCreateModal(false)}
            preselectedCustomerId={customerId}
          />
        )}
      </>
    );
  }

  // Order exists - show summary
  const getStatusIcon = () => {
    switch (order.status) {
      case 'delivered':
        return <CheckCircle className="w-4 h-4 text-green-500" />;
      case 'shipped':
        return <Truck className="w-4 h-4 text-blue-500" />;
      default:
        return <Clock className="w-4 h-4 text-yellow-500" />;
    }
  };

  const getPaymentStatusStyle = () => {
    switch (order.payment_status) {
      case 'paid':
        return 'bg-green-100 text-green-700';
      case 'partial':
        return 'bg-blue-100 text-blue-700';
      default:
        return 'bg-yellow-100 text-yellow-700';
    }
  };

  // Parse balance due
  const balanceDue =
    typeof order.balance_due === 'string'
      ? parseFloat(order.balance_due.replace(/[₹,]/g, '')) || 0
      : order.balance_due || 0;

  return (
    <div className="bg-white border rounded-lg overflow-hidden">
      {/* Header */}
      <div className="px-4 py-3 bg-gray-50 border-b flex items-center justify-between">
        <div className="flex items-center gap-2">
          <Package className="w-4 h-4 text-gray-500" />
          <span className="font-medium text-sm">
            {order.order_number || `#${order.id.slice(0, 8)}`}
          </span>
        </div>
        <a
          href={`/orders?search=${order.order_number || order.id}`}
          className="text-primary-600 hover:text-primary-800"
        >
          <ExternalLink className="w-4 h-4" />
        </a>
      </div>

      {/* Content */}
      <div className="p-4 space-y-3">
        {/* Status */}
        <div className="flex items-center justify-between">
          <span className="text-sm text-gray-500">Status</span>
          <div className="flex items-center gap-1.5">
            {getStatusIcon()}
            <span className="text-sm font-medium capitalize">
              {order.status.replace(/_/g, ' ')}
            </span>
          </div>
        </div>

        {/* Product */}
        <div className="flex items-center justify-between">
          <span className="text-sm text-gray-500">Product</span>
          <span className="text-sm capitalize">
            {order.card_design?.replace(/_/g, ' ') || order.card_type?.replace(/_/g, ' ') || 'Metal Card'}
          </span>
        </div>

        {/* Amount */}
        <div className="flex items-center justify-between">
          <span className="text-sm text-gray-500">Amount</span>
          <div className="text-right">
            <span className="text-sm font-medium">{order.amount}</span>
            {balanceDue > 0 && (
              <p className="text-xs text-orange-600">{order.balance_due} due</p>
            )}
          </div>
        </div>

        {/* Tracking */}
        {order.tracking_number && (
          <div className="pt-2 border-t">
            <div className="flex items-center justify-between">
              <span className="text-sm text-gray-500">Tracking</span>
              <a
                href={`https://www.delhivery.com/track/package/${order.tracking_number}`}
                target="_blank"
                rel="noopener noreferrer"
                className="text-sm text-primary-600 hover:underline font-mono"
              >
                {order.tracking_number}
              </a>
            </div>
          </div>
        )}

        {/* Payment Status */}
        <div className="pt-2 border-t">
          <div
            className={clsx(
              'inline-flex items-center gap-1.5 px-2 py-1 rounded-full text-xs',
              getPaymentStatusStyle()
            )}
          >
            <CreditCard className="w-3 h-3" />
            {order.payment_status?.replace(/_/g, ' ') || 'Pending'}
          </div>
        </div>

        {/* Date */}
        <div className="text-xs text-gray-400">
          Created {format(new Date(order.created_at), 'dd MMM yyyy')}
        </div>
      </div>
    </div>
  );
}
