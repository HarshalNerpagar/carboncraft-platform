import { useState } from 'react';
import {
  ShoppingBag,
  TrendingUp,
  DollarSign,
  CheckCircle,
  XCircle,
  Clock,
  Package,
  Truck,
  Loader2,
  RefreshCw,
  IndianRupee,
  Target,
  ChevronRight,
  User,
  CreditCard,
} from 'lucide-react';
import clsx from 'clsx';
import Card from '../components/ui/Card';
import Badge from '../components/ui/Badge';
import Button from '../components/ui/Button';
import { useAuth } from '../contexts/AuthContext';
import { useMyConversions, useMyOrderPerformance } from '../hooks/useApi';
import { formatDistanceToNow, format } from 'date-fns';
import { OrderDetails } from '../components/orders';

// Status configuration for display
const statusConfig: Record<string, { label: string; variant: 'success' | 'warning' | 'error' | 'info' | 'default'; icon: any; color: string; bgColor: string }> = {
  pending: { label: 'Pending', variant: 'warning', icon: Clock, color: 'text-amber-600', bgColor: 'bg-amber-50' },
  confirmed: { label: 'Confirmed', variant: 'info', icon: CheckCircle, color: 'text-blue-600', bgColor: 'bg-blue-50' },
  advance_received: { label: 'Advance Paid', variant: 'info', icon: DollarSign, color: 'text-blue-600', bgColor: 'bg-blue-50' },
  design_pending: { label: 'Design Pending', variant: 'warning', icon: Clock, color: 'text-amber-600', bgColor: 'bg-amber-50' },
  design_approved: { label: 'Design OK', variant: 'success', icon: CheckCircle, color: 'text-green-600', bgColor: 'bg-green-50' },
  in_production: { label: 'In Production', variant: 'info', icon: Package, color: 'text-indigo-600', bgColor: 'bg-indigo-50' },
  quality_check: { label: 'QC', variant: 'info', icon: CheckCircle, color: 'text-indigo-600', bgColor: 'bg-indigo-50' },
  ready_to_ship: { label: 'Ready', variant: 'success', icon: Package, color: 'text-green-600', bgColor: 'bg-green-50' },
  shipped: { label: 'Shipped', variant: 'success', icon: Truck, color: 'text-green-600', bgColor: 'bg-green-50' },
  out_for_delivery: { label: 'Out for Delivery', variant: 'success', icon: Truck, color: 'text-green-600', bgColor: 'bg-green-50' },
  delivered: { label: 'Delivered', variant: 'success', icon: CheckCircle, color: 'text-emerald-600', bgColor: 'bg-emerald-50' },
  cancelled: { label: 'Cancelled', variant: 'error', icon: XCircle, color: 'text-red-600', bgColor: 'bg-red-50' },
  refunded: { label: 'Refunded', variant: 'error', icon: XCircle, color: 'text-red-600', bgColor: 'bg-red-50' },
};

// Card type display mapping
const cardTypeDisplay: Record<string, { label: string; icon: string }> = {
  matte_black: { label: 'Matte Black', icon: '⬛' },
  glossy: { label: 'Glossy', icon: '✨' },
  gold: { label: 'Gold', icon: '🥇' },
  rose_gold: { label: 'Rose Gold', icon: '🌸' },
  custom: { label: 'Custom', icon: '🎨' },
  american_express: { label: 'Amex Style', icon: '💳' },
  website_design: { label: 'Website', icon: '🌐' },
  custom_design: { label: 'Custom', icon: '🎨' },
};

interface OrderItem {
  id: string;
  order_number?: string;
  customer_id: string;
  customer?: { name: string | null; phone: string };
  conversation_id: string | null;
  card_type: string;
  amount: string | number;
  status: string;
  payment_status?: string;
  created_at: string;
}

export default function MyConversions() {
  const { agent } = useAuth();
  const [selectedPeriod, setSelectedPeriod] = useState<number>(30);
  const [selectedOrder, setSelectedOrder] = useState<string | null>(null);

  // Fetch data
  const {
    data: conversions,
    isLoading: conversionsLoading,
    error: conversionsError,
    refetch: refetchConversions
  } = useMyConversions(selectedPeriod);

  const {
    data: performance,
    isLoading: performanceLoading,
    error: performanceError,
    refetch: refetchPerformance
  } = useMyOrderPerformance(selectedPeriod);

  const orders = (conversions || []) as OrderItem[];
  const metrics = performance?.metrics;
  const hasError = conversionsError || performanceError;
  const isLoading = conversionsLoading && performanceLoading;

  const handleRefresh = () => {
    refetchConversions();
    refetchPerformance();
  };

  // Format currency
  const formatCurrency = (amount: number) => {
    if (amount >= 100000) {
      return `₹${(amount / 100000).toFixed(1)}L`;
    }
    if (amount >= 1000) {
      return `₹${(amount / 1000).toFixed(1)}K`;
    }
    return new Intl.NumberFormat('en-IN', {
      style: 'currency',
      currency: 'INR',
      maximumFractionDigits: 0,
    }).format(amount);
  };

  const formatFullCurrency = (amount: number) => {
    return new Intl.NumberFormat('en-IN', {
      style: 'currency',
      currency: 'INR',
      maximumFractionDigits: 0,
    }).format(amount);
  };

  // Parse amount helper
  const parseAmount = (amount: string | number): number => {
    if (typeof amount === 'number') return amount;
    return parseFloat(String(amount).replace(/[₹,]/g, '')) || 0;
  };

  // Loading state
  if (isLoading) {
    return (
      <div className="h-full flex items-center justify-center">
        <Loader2 className="w-8 h-8 text-primary-600 animate-spin" />
      </div>
    );
  }

  return (
    <div className="p-4 md:p-6 max-w-7xl mx-auto space-y-6">
      {/* Header */}
      <div className="flex flex-col md:flex-row md:items-center md:justify-between gap-4">
        <div className="flex items-center gap-4">
          <div className="w-14 h-14 bg-gradient-to-br from-emerald-400 to-emerald-600 rounded-full flex items-center justify-center text-white shadow-lg">
            <Target className="w-7 h-7" />
          </div>
          <div>
            <h1 className="text-2xl font-bold text-gray-900">My Conversions</h1>
            <p className="text-gray-500">Track your sales performance & incentives</p>
          </div>
        </div>

        {/* Period Selector & Refresh */}
        <div className="flex items-center gap-3">
          <div className="flex bg-gray-100 rounded-lg p-1">
            {[
              { value: 7, label: '7D' },
              { value: 30, label: '30D' },
              { value: 90, label: '90D' },
              { value: 365, label: '1Y' },
            ].map((period) => (
              <button
                key={period.value}
                onClick={() => setSelectedPeriod(period.value)}
                className={clsx(
                  'px-3 py-1.5 text-sm font-medium rounded-md transition-all',
                  selectedPeriod === period.value
                    ? 'bg-white text-gray-900 shadow-sm'
                    : 'text-gray-600 hover:text-gray-900'
                )}
              >
                {period.label}
              </button>
            ))}
          </div>
          <button
            onClick={handleRefresh}
            disabled={conversionsLoading || performanceLoading}
            className="p-2 text-gray-500 hover:text-gray-700 hover:bg-gray-100 rounded-lg transition-colors"
          >
            <RefreshCw className={clsx('w-5 h-5', (conversionsLoading || performanceLoading) && 'animate-spin')} />
          </button>
        </div>
      </div>

      {/* Error Display */}
      {hasError && (
        <div className="p-4 bg-red-50 border border-red-200 rounded-xl">
          <div className="flex items-center gap-3">
            <div className="w-10 h-10 bg-red-100 rounded-full flex items-center justify-center">
              <XCircle className="w-5 h-5 text-red-600" />
            </div>
            <div>
              <p className="font-medium text-red-800">Failed to load data</p>
              <p className="text-sm text-red-600">
                {(conversionsError as Error)?.message || (performanceError as Error)?.message || 'Please try refreshing.'}
              </p>
            </div>
          </div>
        </div>
      )}

      {/* Stats Grid */}
      <div className="grid grid-cols-2 lg:grid-cols-4 gap-4">
        {/* Total Orders */}
        <div className="bg-white rounded-xl border border-gray-200 p-5 hover:shadow-md transition-shadow">
          <div className="flex items-center justify-between mb-3">
            <div className="w-10 h-10 bg-blue-100 rounded-lg flex items-center justify-center">
              <ShoppingBag className="w-5 h-5 text-blue-600" />
            </div>
            <span className="text-xs font-medium text-gray-400 uppercase tracking-wide">Orders</span>
          </div>
          <p className="text-3xl font-bold text-gray-900">
            {performanceLoading ? '...' : metrics?.total_orders_created || 0}
          </p>
          <p className="text-sm text-gray-500 mt-1">Total created</p>
        </div>

        {/* Paid Orders */}
        <div className="bg-white rounded-xl border border-gray-200 p-5 hover:shadow-md transition-shadow">
          <div className="flex items-center justify-between mb-3">
            <div className="w-10 h-10 bg-green-100 rounded-lg flex items-center justify-center">
              <CheckCircle className="w-5 h-5 text-green-600" />
            </div>
            <span className="text-xs font-medium text-gray-400 uppercase tracking-wide">Converted</span>
          </div>
          <p className="text-3xl font-bold text-green-600">
            {performanceLoading ? '...' : metrics?.paid_orders || 0}
          </p>
          <div className="flex items-center gap-2 mt-1">
            {metrics && metrics.total_orders_created > 0 && (
              <span className={clsx(
                'text-sm font-medium px-2 py-0.5 rounded-full',
                metrics.conversion_rate >= 50 ? 'bg-green-100 text-green-700' :
                metrics.conversion_rate >= 25 ? 'bg-amber-100 text-amber-700' :
                'bg-red-100 text-red-700'
              )}>
                {metrics.conversion_rate.toFixed(0)}% rate
              </span>
            )}
          </div>
        </div>

        {/* Revenue */}
        <div className="bg-white rounded-xl border border-gray-200 p-5 hover:shadow-md transition-shadow">
          <div className="flex items-center justify-between mb-3">
            <div className="w-10 h-10 bg-emerald-100 rounded-lg flex items-center justify-center">
              <IndianRupee className="w-5 h-5 text-emerald-600" />
            </div>
            <span className="text-xs font-medium text-gray-400 uppercase tracking-wide">Revenue</span>
          </div>
          <p className="text-3xl font-bold text-emerald-600">
            {performanceLoading ? '...' : formatCurrency(metrics?.paid_revenue || 0)}
          </p>
          <p className="text-sm text-gray-500 mt-1">
            of {formatCurrency(metrics?.total_revenue || 0)} total
          </p>
        </div>

        {/* Cancelled */}
        <div className="bg-white rounded-xl border border-gray-200 p-5 hover:shadow-md transition-shadow">
          <div className="flex items-center justify-between mb-3">
            <div className="w-10 h-10 bg-red-100 rounded-lg flex items-center justify-center">
              <XCircle className="w-5 h-5 text-red-600" />
            </div>
            <span className="text-xs font-medium text-gray-400 uppercase tracking-wide">Lost</span>
          </div>
          <p className="text-3xl font-bold text-red-600">
            {performanceLoading ? '...' : metrics?.cancelled_orders || 0}
          </p>
          <div className="flex items-center gap-2 mt-1">
            {metrics && metrics.total_orders_created > 0 && metrics.cancellation_rate > 0 && (
              <span className="text-sm font-medium px-2 py-0.5 rounded-full bg-red-100 text-red-700">
                {metrics.cancellation_rate.toFixed(0)}% cancel rate
              </span>
            )}
          </div>
        </div>
      </div>

      {/* Orders List */}
      <div className="bg-white rounded-xl border border-gray-200 overflow-hidden">
        <div className="px-5 py-4 border-b border-gray-100 flex items-center justify-between">
          <div>
            <h2 className="text-lg font-semibold text-gray-900">Recent Orders</h2>
            <p className="text-sm text-gray-500">{orders.length} order{orders.length !== 1 ? 's' : ''} in the last {selectedPeriod} days</p>
          </div>
        </div>

        {conversionsLoading ? (
          <div className="flex items-center justify-center py-16">
            <Loader2 className="w-8 h-8 animate-spin text-primary-600" />
          </div>
        ) : orders.length === 0 ? (
          <div className="text-center py-16">
            <div className="w-16 h-16 bg-gray-100 rounded-full flex items-center justify-center mx-auto mb-4">
              <ShoppingBag className="w-8 h-8 text-gray-400" />
            </div>
            <h3 className="text-lg font-medium text-gray-900">No orders yet</h3>
            <p className="text-gray-500 mt-1 max-w-sm mx-auto">
              Orders you create from conversations will appear here for incentive tracking.
            </p>
          </div>
        ) : (
          <div className="divide-y divide-gray-100">
            {orders.map((order) => {
              const config = statusConfig[order.status] || statusConfig.pending;
              const StatusIcon = config.icon;
              const cardInfo = cardTypeDisplay[order.card_type] || { label: order.card_type, icon: '💳' };
              const amount = parseAmount(order.amount);

              return (
                <div
                  key={order.id}
                  onClick={() => setSelectedOrder(order.id)}
                  className="px-5 py-4 flex items-center gap-4 cursor-pointer transition-all hover:bg-gray-50"
                >
                  {/* Status Icon */}
                  <div className={clsx(
                    'w-11 h-11 rounded-xl flex items-center justify-center flex-shrink-0',
                    config.bgColor
                  )}>
                    <StatusIcon className={clsx('w-5 h-5', config.color)} />
                  </div>

                  {/* Order Info */}
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2 flex-wrap">
                      <span className="font-semibold text-gray-900">
                        {order.order_number || `#${order.id.slice(0, 8)}`}
                      </span>
                      <Badge variant={config.variant}>
                        {config.label}
                      </Badge>
                    </div>
                    <div className="flex items-center gap-3 mt-1 text-sm text-gray-500">
                      <span className="flex items-center gap-1">
                        <User className="w-3.5 h-3.5" />
                        {order.customer?.name || order.customer?.phone || 'Customer'}
                      </span>
                      <span className="flex items-center gap-1">
                        <CreditCard className="w-3.5 h-3.5" />
                        {cardInfo.label}
                      </span>
                    </div>
                  </div>

                  {/* Amount & Time */}
                  <div className="text-right flex-shrink-0">
                    <p className="text-lg font-bold text-gray-900">
                      {formatFullCurrency(amount)}
                    </p>
                    <p className="text-xs text-gray-400">
                      {formatDistanceToNow(new Date(order.created_at), { addSuffix: true })}
                    </p>
                  </div>

                  {/* Chevron */}
                  <ChevronRight className="w-5 h-5 text-gray-300 flex-shrink-0" />
                </div>
              );
            })}
          </div>
        )}
      </div>

      {/* Order Details Modal */}
      {selectedOrder && (
        <OrderDetails
          orderId={selectedOrder}
          onClose={() => setSelectedOrder(null)}
        />
      )}
    </div>
  );
}
