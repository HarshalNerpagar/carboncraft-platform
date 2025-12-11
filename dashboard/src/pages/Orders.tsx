import { useState, useMemo } from 'react';
import {
  Search,
  MoreVertical,
  Package,
  Truck,
  CheckCircle,
  Clock,
  XCircle,
  AlertCircle,
  Loader2,
  Plus,
  Eye,
  User,
  Globe,
  Bot,
} from 'lucide-react';
import clsx from 'clsx';
import Card from '../components/ui/Card';
import Badge from '../components/ui/Badge';
import Button from '../components/ui/Button';
import { OrderDetails, CreateOrderModal } from '../components/orders';
import { useOrders, useOrderStats } from '../hooks/useApi';
import { formatDistanceToNow } from 'date-fns';

// Card type display mapping
const cardTypeDisplay: Record<string, string> = {
  matte_black: 'Matte Black Metal Card',
  glossy: 'Glossy Finish Metal Card',
  gold: 'Gold Metal Card',
  rose_gold: 'Rose Gold Metal Card',
  custom: 'Custom Design Card',
};

const statusConfig = {
  pending: { label: 'Pending', variant: 'warning', icon: Clock, color: 'bg-yellow-500' },
  confirmed: { label: 'Confirmed', variant: 'info', icon: CheckCircle, color: 'bg-blue-500' },
  in_production: { label: 'In Production', variant: 'info', icon: Package, color: 'bg-indigo-500' },
  shipped: { label: 'Shipped', variant: 'success', icon: Truck, color: 'bg-green-500' },
  delivered: { label: 'Delivered', variant: 'success', icon: CheckCircle, color: 'bg-emerald-500' },
  cancelled: { label: 'Cancelled', variant: 'error', icon: XCircle, color: 'bg-red-500' },
} as const;

// Map frontend filter value to backend status
const filterToBackendStatus: Record<string, string | undefined> = {
  all: undefined,
  pending: 'pending',
  confirmed: 'confirmed',
  in_production: 'in_production',
  shipped: 'shipped',
  delivered: 'delivered',
};

// Define a type for order items from API
interface OrderItem {
  id: string;
  order_number?: string;
  customer_id: string;
  customer?: { name: string | null; phone: string };
  conversation_id: string | null;
  card_type: string;
  service_type?: string;
  amount: string;
  advance_paid?: string;
  balance_paid?: string;
  balance_amount?: string;
  balance_due?: string;
  status: string;
  payment_status?: string;
  tracking_number: string | null;
  shipping_address: string | null;
  design_description: string | null;
  created_at: string;
  updated_at: string;
  created_by_type?: 'website' | 'agent' | 'system';
  created_by_agent?: { id: string; name: string } | null;
}

// Helper to parse amount string to number
const parseAmount = (amount: string | number | undefined): number => {
  if (amount === undefined || amount === null) return 0;
  if (typeof amount === 'number') return amount;
  return parseFloat(amount.replace(/[₹,]/g, '')) || 0;
};

// Helper to format currency
const formatCurrency = (amount: number): string => {
  return `₹${amount.toLocaleString('en-IN', { minimumFractionDigits: 0, maximumFractionDigits: 0 })}`;
};

export default function Orders() {
  const [filterStatus, setFilterStatus] = useState<string>('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [page, setPage] = useState(1);
  const [selectedOrderId, setSelectedOrderId] = useState<string | null>(null);
  const [isCreateModalOpen, setIsCreateModalOpen] = useState(false);
  const [activeRowMenu, setActiveRowMenu] = useState<string | null>(null);

  // Use the API hook to fetch orders
  const backendStatus = filterToBackendStatus[filterStatus];
  const { data, isLoading, error } = useOrders(page, backendStatus);
  const { data: orderStats } = useOrderStats();

  const orders: OrderItem[] = data?.items || [];
  const totalCount = data?.total || 0;

  // Client-side search filtering (API doesn't support search parameter currently)
  const filteredOrders = useMemo(() => {
    if (!searchQuery) return orders;
    const query = searchQuery.toLowerCase();
    return orders.filter((order) =>
      order.id.toLowerCase().includes(query) ||
      (order.order_number || '').toLowerCase().includes(query) ||
      (order.customer?.name || '').toLowerCase().includes(query) ||
      (order.customer?.phone || '').includes(query)
    );
  }, [orders, searchQuery]);

  // Format revenue for display
  const formatRevenue = (amount: number) => {
    if (amount >= 100000) return `₹${(amount / 100000).toFixed(2)}L`;
    if (amount >= 1000) return `₹${(amount / 1000).toFixed(0)}K`;
    return `₹${amount.toFixed(0)}`;
  };

  // Use order stats API for accurate counts
  const stats = [
    {
      label: 'Total Orders',
      value: orderStats?.total || 0,
      amount: formatRevenue(orderStats?.total_revenue || 0),
      icon: Package,
      bgColor: 'bg-primary-50',
      iconColor: 'text-primary-600',
    },
    {
      label: 'Pending',
      value: orderStats?.pending || 0,
      icon: Clock,
      bgColor: 'bg-yellow-50',
      iconColor: 'text-yellow-600',
    },
    {
      label: 'In Production',
      value: orderStats?.in_production || 0,
      icon: Package,
      bgColor: 'bg-indigo-50',
      iconColor: 'text-indigo-600',
    },
    {
      label: 'Shipped',
      value: orderStats?.shipped || 0,
      icon: Truck,
      bgColor: 'bg-green-50',
      iconColor: 'text-green-600',
    },
    {
      label: 'Delivered',
      value: orderStats?.delivered || 0,
      icon: CheckCircle,
      bgColor: 'bg-emerald-50',
      iconColor: 'text-emerald-600',
    },
  ];

  // Format created date
  const formatCreatedAt = (dateStr: string) => {
    try {
      return formatDistanceToNow(new Date(dateStr), { addSuffix: true });
    } catch {
      return 'Unknown';
    }
  };

  // Get card type display name
  const getCardTypeDisplay = (cardType: string) => {
    return cardTypeDisplay[cardType] || cardType;
  };

  if (error) {
    return (
      <div className="p-6">
        <div className="flex items-center justify-center h-64">
          <div className="text-center">
            <AlertCircle className="w-12 h-12 text-red-500 mx-auto mb-4" />
            <p className="text-gray-600">Failed to load orders</p>
            <p className="text-sm text-gray-400 mt-1">{(error as Error).message}</p>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="p-6">
      {/* Header */}
      <div className="flex items-center justify-between mb-6">
        <div>
          <h1 className="text-2xl font-semibold text-gray-900">Orders</h1>
          <p className="text-gray-500 mt-1">Track and manage all orders</p>
        </div>
        <Button onClick={() => setIsCreateModalOpen(true)}>
          <Plus className="w-4 h-4 mr-2" />
          Create Order
        </Button>
      </div>

      {/* Stats */}
      <div className="grid gap-4 mb-6 grid-cols-5">
        {stats.map((stat) => (
          <Card key={stat.label} className="flex items-center gap-3">
            <div className={clsx('w-10 h-10 rounded-lg flex items-center justify-center', stat.bgColor)}>
              <stat.icon className={clsx('w-5 h-5', stat.iconColor)} />
            </div>
            <div>
              <p className="text-2xl font-semibold text-gray-900">{stat.value}</p>
              <p className="text-sm text-gray-500">{stat.label}</p>
              {'amount' in stat && stat.amount && (
                <p className="text-sm font-medium text-green-600">{stat.amount}</p>
              )}
            </div>
          </Card>
        ))}
      </div>

      {/* Filters */}
      <Card className="mb-6">
        <div className="flex items-center gap-4">
          <div className="relative flex-1 max-w-md">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
            <input
              type="text"
              placeholder="Search by order ID, customer name or phone..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full pl-9 pr-4 py-2 text-sm border border-gray-200 rounded-lg focus:outline-none focus:ring-2 focus:ring-primary-500 focus:border-transparent"
            />
          </div>
          <div className="flex gap-2">
            {['all', 'pending', 'confirmed', 'in_production', 'shipped', 'delivered'].map((status) => (
              <button
                key={status}
                onClick={() => {
                  setFilterStatus(status);
                  setPage(1); // Reset to first page on filter change
                }}
                className={clsx(
                  'px-3 py-2 text-sm font-medium rounded-lg capitalize transition-colors whitespace-nowrap',
                  filterStatus === status
                    ? 'bg-primary-100 text-primary-700'
                    : 'text-gray-500 hover:bg-gray-100'
                )}
              >
                {status.replace('_', ' ')}
              </button>
            ))}
          </div>
        </div>
      </Card>

      {/* Orders Table */}
      <Card padding="none">
        {isLoading ? (
          <div className="flex items-center justify-center h-64">
            <Loader2 className="w-8 h-8 text-primary-500 animate-spin" />
          </div>
        ) : filteredOrders.length === 0 ? (
          <div className="flex items-center justify-center h-64">
            <div className="text-center">
              <Package className="w-12 h-12 text-gray-300 mx-auto mb-4" />
              <p className="text-gray-500">No orders found</p>
              {(searchQuery || filterStatus !== 'all') && (
                <p className="text-sm text-gray-400 mt-1">Try adjusting your filters</p>
              )}
            </div>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full">
              <thead>
                <tr className="border-b border-gray-200">
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Order
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Customer
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Amount
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Paid
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Balance
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Status
                  </th>
                  <th className="px-6 py-3 text-left text-xs font-medium text-gray-500 uppercase tracking-wider">
                    Created By
                  </th>
                  <th className="px-6 py-3"></th>
                </tr>
              </thead>
              <tbody className="divide-y divide-gray-100">
                {filteredOrders.map((order) => {
                  const config = statusConfig[order.status as keyof typeof statusConfig] || statusConfig.pending;
                  const StatusIcon = config.icon;
                  return (
                    <tr
                      key={order.id}
                      className={clsx(
                        'hover:bg-gray-50 transition-colors cursor-pointer',
                        selectedOrderId === order.id && 'bg-primary-50'
                      )}
                      onClick={() => setSelectedOrderId(order.id)}
                    >
                      <td className="px-6 py-4">
                        <div>
                          <span className="text-sm font-medium text-primary-600">
                            #{order.order_number || order.id.slice(0, 8)}
                          </span>
                          {order.service_type && (
                            <p className="text-xs text-gray-400 capitalize">
                              {order.service_type.replace('_', ' ')}
                            </p>
                          )}
                        </div>
                      </td>
                      <td className="px-6 py-4">
                        <div>
                          <p className="text-sm font-medium text-gray-900">
                            {order.customer?.name || 'Unknown'}
                          </p>
                          <p className="text-xs text-gray-500">
                            {order.customer?.phone || '—'}
                          </p>
                        </div>
                      </td>
                      <td className="px-6 py-4">
                        <span className="text-sm font-medium text-gray-900">
                          {formatCurrency(parseAmount(order.amount))}
                        </span>
                      </td>
                      <td className="px-6 py-4">
                        {(() => {
                          const totalPaid = parseAmount(order.advance_paid) + parseAmount(order.balance_paid);
                          return (
                            <span className={clsx(
                              'text-sm font-medium',
                              totalPaid > 0 ? 'text-green-600' : 'text-gray-400'
                            )}>
                              {totalPaid > 0 ? formatCurrency(totalPaid) : '—'}
                            </span>
                          );
                        })()}
                      </td>
                      <td className="px-6 py-4">
                        {(() => {
                          const balance = parseAmount(order.balance_amount);
                          return (
                            <span className={clsx(
                              'text-sm font-medium',
                              balance === 0 ? 'text-green-600' : 'text-orange-600'
                            )}>
                              {balance === 0 ? '₹0' : formatCurrency(balance)}
                            </span>
                          );
                        })()}
                      </td>
                      <td className="px-6 py-4">
                        <Badge variant={config.variant as 'success' | 'warning' | 'error' | 'info' | 'default'}>
                          <StatusIcon className="w-3 h-3 mr-1" />
                          {config.label}
                        </Badge>
                      </td>
                      <td className="px-6 py-4">
                        <div className="flex items-center gap-2">
                          {order.created_by_type === 'website' ? (
                            <>
                              <div className="w-6 h-6 rounded-full bg-blue-100 flex items-center justify-center">
                                <Globe className="w-3 h-3 text-blue-600" />
                              </div>
                              <span className="text-sm text-gray-600">Website</span>
                            </>
                          ) : order.created_by_type === 'agent' && order.created_by_agent ? (
                            <>
                              <div className="w-6 h-6 rounded-full bg-purple-100 flex items-center justify-center">
                                <User className="w-3 h-3 text-purple-600" />
                              </div>
                              <span className="text-sm text-gray-600">{order.created_by_agent.name}</span>
                            </>
                          ) : order.created_by_type === 'system' ? (
                            <>
                              <div className="w-6 h-6 rounded-full bg-gray-100 flex items-center justify-center">
                                <Bot className="w-3 h-3 text-gray-600" />
                              </div>
                              <span className="text-sm text-gray-600">System</span>
                            </>
                          ) : (
                            <span className="text-sm text-gray-400">—</span>
                          )}
                        </div>
                      </td>
                      <td className="px-6 py-4">
                        <div className="relative">
                          <button
                            onClick={(e) => {
                              e.stopPropagation();
                              setActiveRowMenu(activeRowMenu === order.id ? null : order.id);
                            }}
                            className="p-2 hover:bg-gray-100 rounded-lg transition-colors"
                          >
                            <MoreVertical className="w-4 h-4 text-gray-500" />
                          </button>

                          {/* Row Menu */}
                          {activeRowMenu === order.id && (
                            <div className="absolute right-0 mt-1 w-40 bg-white rounded-lg shadow-lg border border-gray-200 z-10">
                              <button
                                onClick={(e) => {
                                  e.stopPropagation();
                                  setSelectedOrderId(order.id);
                                  setActiveRowMenu(null);
                                }}
                                className="w-full flex items-center gap-2 px-4 py-2 text-sm text-gray-700 hover:bg-gray-50"
                              >
                                <Eye className="w-4 h-4" />
                                View Details
                              </button>
                            </div>
                          )}
                        </div>
                      </td>
                    </tr>
                  );
                })}
              </tbody>
            </table>
          </div>
        )}

        {/* Pagination */}
        {totalCount > 20 && (
          <div className="flex items-center justify-between px-6 py-4 border-t border-gray-200">
            <p className="text-sm text-gray-500">
              Showing {(page - 1) * 20 + 1} to {Math.min(page * 20, totalCount)} of {totalCount} orders
            </p>
            <div className="flex gap-2">
              <Button
                variant="secondary"
                size="sm"
                disabled={page === 1}
                onClick={() => setPage(p => p - 1)}
              >
                Previous
              </Button>
              <Button
                variant="secondary"
                size="sm"
                disabled={page * 20 >= totalCount}
                onClick={() => setPage(p => p + 1)}
              >
                Next
              </Button>
            </div>
          </div>
        )}
      </Card>

      {/* Order Details Sidebar */}
      {selectedOrderId && (
        <OrderDetails
          orderId={selectedOrderId}
          onClose={() => setSelectedOrderId(null)}
        />
      )}

      {/* Create Order Modal */}
      <CreateOrderModal
        isOpen={isCreateModalOpen}
        onClose={() => setIsCreateModalOpen(false)}
      />

      {/* Click outside to close row menu */}
      {activeRowMenu && (
        <div
          className="fixed inset-0 z-0"
          onClick={() => setActiveRowMenu(null)}
        />
      )}
    </div>
  );
}
