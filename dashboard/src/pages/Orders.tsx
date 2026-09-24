import { orderCardTier } from '../utils/cardTier';
import {parseMoney as parseAmount, formatMoney as formatCurrency} from '../utils/money';
import { useState, useEffect } from 'react';
import { useSearchParams } from 'react-router-dom';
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
  ChevronLeft,
  ChevronRight,
  IndianRupee,
  Filter,
} from 'lucide-react';
import clsx from 'clsx';
import Button from '../components/ui/Button';
import BrandLogo from '../components/BrandLogo';
import { OrderDetails, CreateOrderModal, BulkShipBar } from '../components/orders';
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

// Service type display mapping (DIY is shown to staff as "Self-Transfer")
const serviceTypeDisplay: Record<string, string> = {
  diy: 'Self-Transfer',
  diy_kit: 'Self-Transfer',
  full_service: 'Full Service',
};

const orderDateFormatter = new Intl.DateTimeFormat('en-IN', {
  day: '2-digit',
  month: 'short',
  year: 'numeric',
  timeZone: 'Asia/Kolkata',
});

function OrderDate({ createdAt }: { createdAt: string }) {
  const date = new Date(createdAt);
  if (!createdAt || Number.isNaN(date.getTime())) return null;

  return (
    <time
      dateTime={createdAt}
      title="Order date (India time)"
      className="block text-xs text-gray-500 mt-0.5 whitespace-nowrap"
    >
      Ordered {orderDateFormatter.format(date)}
    </time>
  );
}

// Map the per-brand order-number prefix to a brand for orders that predate the
// brand_id column (legacy rows return brand: null). The prefix is authoritative —
// each brand has its own numbering (CC-…, ME-…).
const ORDER_PREFIX_BRAND: Record<string, { slug: string; name: string }> = {
  CC: { slug: 'carboncraft', name: 'CarbonCraft' },
  ME: { slug: 'metalexpress', name: 'Metal Express' },
};

interface OrderBrand {
  slug?: string | null;
  name?: string | null;
  color?: string | null;
}

// Prefer the brand the backend tagged the order with; fall back to the
// order-number prefix so every row still shows a logo.
function getOrderBrand(order: { brand?: OrderBrand | null; order_number?: string }): OrderBrand {
  if (order.brand?.slug) return order.brand;
  const prefix = (order.order_number || '').split('-')[0]?.toUpperCase();
  return (prefix && ORDER_PREFIX_BRAND[prefix]) || {};
}

const statusConfig = {
  pending: { label: 'Pending', color: 'bg-yellow-100 text-yellow-700', icon: Clock, dot: 'bg-yellow-500' },
  confirmed: { label: 'Confirmed', color: 'bg-blue-100 text-blue-700', icon: CheckCircle, dot: 'bg-blue-500' },
  in_production: { label: 'In Production', color: 'bg-indigo-100 text-indigo-700', icon: Package, dot: 'bg-indigo-500' },
  shipped: { label: 'Shipped', color: 'bg-green-100 text-green-700', icon: Truck, dot: 'bg-green-500' },
  delivered: { label: 'Delivered', color: 'bg-emerald-100 text-emerald-700', icon: CheckCircle, dot: 'bg-emerald-500' },
  cancelled: { label: 'Cancelled', color: 'bg-red-100 text-red-700', icon: XCircle, dot: 'bg-red-500' },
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

function CardTierBadge({ notes }: { notes?: string | null }) {
  const tier = orderCardTier(notes);
  return <span className={clsx(
    'inline-flex mt-1.5 px-2 py-0.5 text-[11px] font-medium rounded-full whitespace-nowrap',
    tier === 'tapnpay' ? 'bg-violet-50 text-violet-700' : tier === 'classic' ? 'bg-slate-100 text-slate-700' : 'bg-amber-50 text-amber-700'
  )}>{tier === 'tapnpay' ? 'Tap-and-pay card' : tier === 'classic' ? 'Classic metal card' : 'Card type not specified'}</span>;
}

// Define a type for order items from API
interface OrderItem {
  currency?: string;
  market?: string;
  id: string;
  order_number?: string;
  customer_id: string;
  customer?: { name: string | null; phone: string };
  conversation_id: string | null;
  card_type: string;
  customization_notes?: string | null;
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
  brand?: { id: string; slug: string; name: string; color?: string | null } | null;
  needs_payment_verification?: boolean;
  card_details_submitted_at?: string | null;
  shipment_id?: string | null;
  shipment?: { id: string; status: string; awb_code?: string | null } | null;
}

// An order can be added to a new shipment only if it isn't already on one and
// hasn't already shipped/cancelled.
function isShippable(order: OrderItem): boolean {
  return !order.shipment_id && !['shipped', 'delivered', 'cancelled'].includes(order.status);
}

// Stat Card Component
function StatCard({
  label,
  value,
  icon: Icon,
  iconBg,
  iconColor,
  isActive,
  onClick,
}: {
  label: string;
  value: number;
  icon: any;
  iconBg: string;
  iconColor: string;
  isActive?: boolean;
  onClick?: () => void;
}) {
  return (
    <button
      onClick={onClick}
      className={clsx(
        'flex items-center gap-2 sm:gap-3 p-3 sm:p-4 bg-white rounded-xl sm:rounded-2xl border transition-all duration-200 text-left w-full active:scale-[0.98]',
        isActive
          ? 'border-primary-200 ring-2 ring-primary-100 shadow-md'
          : 'border-gray-100 hover:border-gray-200 hover:shadow-md'
      )}
    >
      <div className={clsx('w-9 h-9 sm:w-12 sm:h-12 rounded-full flex items-center justify-center flex-shrink-0', iconBg)}>
        <Icon className={clsx('w-4 h-4 sm:w-5 sm:h-5', iconColor)} />
      </div>
      <div className="min-w-0">
        <p className="text-lg sm:text-2xl font-bold text-gray-900">{value}</p>
        <p className="text-xs sm:text-sm text-gray-500 truncate">{label}</p>
      </div>
    </button>
  );
}

// Status Badge Component
function StatusBadge({ status }: { status: string }) {
  const config = statusConfig[status as keyof typeof statusConfig] || statusConfig.pending;

  return (
    <span className={clsx(
      'inline-flex items-center gap-1.5 px-2.5 py-1 text-xs font-medium rounded-full',
      config.color
    )}>
      <span className={clsx('w-1.5 h-1.5 rounded-full', config.dot)} />
      {config.label}
    </span>
  );
}

// Created By Badge Component
function CreatedByBadge({ type, agent }: { type?: string; agent?: { name: string } | null }) {
  if (type === 'website') {
    return (
      <div className="flex items-center gap-2">
        <div className="w-7 h-7 rounded-full bg-blue-100 flex items-center justify-center">
          <Globe className="w-3.5 h-3.5 text-blue-600" />
        </div>
        <span className="text-sm text-gray-600">Website</span>
      </div>
    );
  }

  if (type === 'agent' && agent) {
    return (
      <div className="flex items-center gap-2">
        <div className="w-7 h-7 rounded-full bg-purple-100 flex items-center justify-center">
          <User className="w-3.5 h-3.5 text-purple-600" />
        </div>
        <span className="text-sm text-gray-600">{agent.name}</span>
      </div>
    );
  }

  if (type === 'system') {
    return (
      <div className="flex items-center gap-2">
        <div className="w-7 h-7 rounded-full bg-gray-100 flex items-center justify-center">
          <Bot className="w-3.5 h-3.5 text-gray-600" />
        </div>
        <span className="text-sm text-gray-600">System</span>
      </div>
    );
  }

  return <span className="text-sm text-gray-400">—</span>;
}

export default function Orders() {
  const [filterStatus, setFilterStatus] = useState<string>('all');
  const [searchQuery, setSearchQuery] = useState('');
  const [debouncedSearch, setDebouncedSearch] = useState('');
  const [page, setPage] = useState(1);
  const [selectedOrderId, setSelectedOrderId] = useState<string | null>(null);
  const [isCreateModalOpen, setIsCreateModalOpen] = useState(false);
  const [activeRowMenu, setActiveRowMenu] = useState<string | null>(null);
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());

  // URL is the source of truth for the open order, so other pages (e.g. Logistics)
  // can deep-link with /orders?order=<id> and the detail drawer opens automatically.
  const [searchParams, setSearchParams] = useSearchParams();
  useEffect(() => {
    setSelectedOrderId(searchParams.get('order'));
  }, [searchParams]);
  const openOrder = (id: string) => {
    const next = new URLSearchParams(searchParams);
    next.set('order', id);
    setSearchParams(next);
  };
  const closeOrder = () => {
    const next = new URLSearchParams(searchParams);
    next.delete('order');
    setSearchParams(next);
  };

  const toggleSelect = (id: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });
  };
  const clearSelection = () => setSelectedIds(new Set());

  // Selection is per-page; reset when the page or filter changes to avoid
  // shipping orders the agent can no longer see.
  useEffect(() => {
    setSelectedIds(new Set());
  }, [page, filterStatus]);

  // Debounce the search box so we hit the API at most ~once per pause, not per keystroke.
  useEffect(() => {
    const t = setTimeout(() => setDebouncedSearch(searchQuery.trim()), 300);
    return () => clearTimeout(t);
  }, [searchQuery]);

  // A new search must start from page 1 — results span the WHOLE table (server-side
  // search), not just the current page.
  useEffect(() => {
    setPage(1);
  }, [debouncedSearch]);

  // Use the API hook to fetch orders. "Needs verification" is its own queue
  // (agent QR orders awaiting supervisor payment verification), not a status.
  const needsVerification = filterStatus === 'needs_verification';
  const backendStatus = needsVerification ? undefined : filterToBackendStatus[filterStatus];
  const { data, isLoading, error } = useOrders(
    page,
    backendStatus,
    needsVerification,
    debouncedSearch || undefined
  );
  const { data: orderStats } = useOrderStats();

  const orders: OrderItem[] = data?.items || [];
  const totalCount = data?.total || 0;

  // Search is performed SERVER-SIDE (see useOrders + debouncedSearch), so it spans the
  // WHOLE table — including customer name/phone and orders on other pages — not just the
  // ~20 rows currently loaded. `orders` is already the filtered result.
  const filteredOrders = orders;

  // Bulk-ship selection helpers (per visible page)
  const selectableOnPage = filteredOrders.filter(isShippable);
  const allSelected =
    selectableOnPage.length > 0 && selectableOnPage.every((o) => selectedIds.has(o.id));
  const toggleSelectAll = () => {
    setSelectedIds(allSelected ? new Set() : new Set(selectableOnPage.map((o) => o.id)));
  };

  // Stats configuration
  const stats = [
    {
      label: 'Total Orders',
      value: orderStats?.total || 0,
      icon: Package,
      iconBg: 'bg-blue-100',
      iconColor: 'text-blue-600',
      filter: 'all',
    },
    {
      label: 'Pending',
      value: orderStats?.pending || 0,
      icon: Clock,
      iconBg: 'bg-yellow-100',
      iconColor: 'text-yellow-600',
      filter: 'pending',
    },
    {
      label: 'In Production',
      value: orderStats?.in_production || 0,
      icon: Package,
      iconBg: 'bg-indigo-100',
      iconColor: 'text-indigo-600',
      filter: 'in_production',
    },
    {
      label: 'Shipped',
      value: orderStats?.shipped || 0,
      icon: Truck,
      iconBg: 'bg-green-100',
      iconColor: 'text-green-600',
      filter: 'shipped',
    },
    {
      label: 'Delivered',
      value: orderStats?.delivered || 0,
      icon: CheckCircle,
      iconBg: 'bg-emerald-100',
      iconColor: 'text-emerald-600',
      filter: 'delivered',
    },
    {
      label: 'Needs Verify',
      value: orderStats?.needs_verification || 0,
      icon: AlertCircle,
      iconBg: 'bg-amber-100',
      iconColor: 'text-amber-600',
      filter: 'needs_verification',
    },
  ];

  if (error) {
    return (
      <div className="p-6 min-h-screen bg-gray-50">
        <div className="flex items-center justify-center h-[60vh]">
          <div className="text-center bg-white rounded-2xl p-8 shadow-sm border border-gray-100">
            <div className="w-16 h-16 bg-red-100 rounded-full flex items-center justify-center mx-auto mb-4">
              <AlertCircle className="w-8 h-8 text-red-500" />
            </div>
            <h2 className="text-xl font-semibold text-gray-900 mb-2">Failed to load orders</h2>
            <p className="text-gray-500">{(error as Error).message}</p>
          </div>
        </div>
      </div>
    );
  }

  return (
    <div className="p-4 sm:p-6 min-h-screen bg-gray-50">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4 sm:mb-6">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-gray-900">Orders</h1>
          <p className="text-sm text-gray-500 mt-0.5 sm:mt-1">Track and manage customer orders</p>
        </div>
        <Button onClick={() => setIsCreateModalOpen(true)} className="self-start sm:self-auto">
          <Plus className="w-4 h-4 mr-2" />
          Create Order
        </Button>
      </div>

      {/* Stats Row */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 sm:gap-4 mb-4 sm:mb-6">
        {stats.map((stat) => (
          <StatCard
            key={stat.label}
            label={stat.label}
            value={stat.value}
            icon={stat.icon}
            iconBg={stat.iconBg}
            iconColor={stat.iconColor}
            isActive={filterStatus === stat.filter}
            onClick={() => {
              setFilterStatus(stat.filter);
              setPage(1);
            }}
          />
        ))}
      </div>

      {/* Search & Filters */}
      <div className="bg-white rounded-xl sm:rounded-2xl border border-gray-100 p-3 sm:p-4 mb-4 sm:mb-6">
        <div className="flex flex-col sm:flex-row sm:items-center gap-3 sm:gap-4">
          <div className="relative flex-1 sm:max-w-md">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
            <input
              type="text"
              placeholder="Search by ID, customer or phone..."
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              className="w-full pl-10 pr-4 py-2.5 text-sm bg-gray-50 border border-gray-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-primary-500 focus:border-transparent focus:bg-white transition-all"
            />
          </div>

          <div className="flex items-center gap-1 p-1 bg-gray-100 rounded-xl overflow-x-auto scrollbar-hide -mx-1 px-1">
            {['all', 'needs_verification', 'pending', 'confirmed', 'in_production', 'shipped', 'delivered'].map((status) => (
              <button
                key={status}
                onClick={() => {
                  setFilterStatus(status);
                  setPage(1);
                }}
                className={clsx(
                  'px-2.5 sm:px-3 py-1.5 text-xs sm:text-sm font-medium rounded-lg capitalize transition-all whitespace-nowrap flex-shrink-0',
                  filterStatus === status
                    ? 'bg-white text-gray-900 shadow-sm'
                    : 'text-gray-500 hover:text-gray-700 active:bg-white/50'
                )}
              >
                {status.replace('_', ' ')}
              </button>
            ))}
          </div>
        </div>
      </div>

      {/* Orders Table */}
      <div className="bg-white rounded-xl sm:rounded-2xl border border-gray-100 overflow-hidden">
        {isLoading ? (
          <div className="flex items-center justify-center h-64">
            <Loader2 className="w-8 h-8 text-primary-500 animate-spin" />
          </div>
        ) : filteredOrders.length === 0 ? (
          <div className="flex items-center justify-center h-64">
            <div className="text-center">
              <div className="w-14 h-14 sm:w-16 sm:h-16 bg-gray-100 rounded-full flex items-center justify-center mx-auto mb-4">
                <Package className="w-7 h-7 sm:w-8 sm:h-8 text-gray-400" />
              </div>
              <h3 className="text-gray-900 font-medium mb-1">No orders found</h3>
              {(searchQuery || filterStatus !== 'all') && (
                <p className="text-sm text-gray-500">Try adjusting your filters</p>
              )}
            </div>
          </div>
        ) : (
          <>
            {/* Mobile: Card View */}
            <div className="sm:hidden divide-y divide-gray-100">
              {filteredOrders.map((order) => {
                const totalPaid = parseAmount(order.advance_paid) + parseAmount(order.balance_paid);
                const balance = parseAmount(order.balance_amount);

                return (
                  <div
                    key={order.id}
                    className={clsx(
                      'p-4 active:bg-gray-50 transition-colors cursor-pointer',
                      selectedOrderId === order.id && 'bg-primary-50/50'
                    )}
                    onClick={() => openOrder(order.id)}
                  >
                    <div className="flex items-start justify-between gap-3 mb-3">
                      <div className="flex items-start gap-2.5 min-w-0">
                        {isShippable(order) && (
                          <input
                            type="checkbox"
                            checked={selectedIds.has(order.id)}
                            onClick={(e) => e.stopPropagation()}
                            onChange={() => toggleSelect(order.id)}
                            className="w-4 h-4 mt-1 rounded border-gray-300 text-primary-600 focus:ring-primary-500 cursor-pointer flex-shrink-0"
                          />
                        )}
                        {(() => {
                          const brand = getOrderBrand(order);
                          return (
                            <BrandLogo
                              slug={brand.slug}
                              name={brand.name}
                              color={brand.color}
                              className="w-7 h-7 mt-0.5"
                            />
                          );
                        })()}
                        <div className="min-w-0">
                          <span className="text-sm font-semibold text-primary-600">
                            #{order.order_number || order.id.slice(0, 8)}
                          </span>
                          <OrderDate createdAt={order.created_at} />
                          <p className="text-sm font-medium text-gray-900 mt-1">
                            {order.customer?.name || 'Unknown'}
                          </p>
                          <p className="text-xs text-gray-500">
                            {order.customer?.phone || '—'}
                          </p>
                        </div>
                      </div>
                      <div className="flex flex-col items-end gap-1">
                        <StatusBadge status={order.status} />
                        {order.needs_payment_verification && (
                          <span className="inline-flex items-center gap-1 px-2 py-0.5 text-[11px] font-medium rounded-full bg-amber-100 text-amber-700">
                            <AlertCircle className="w-3 h-3" />
                            Verify
                          </span>
                        )}
                      </div>
                    </div>
                    <div className="mb-3">
                      <CreatedByBadge type={order.created_by_type} agent={order.created_by_agent} />
                      <CardTierBadge notes={order.customization_notes} />
                    </div>
                    <div className="grid grid-cols-3 gap-2 text-center bg-gray-50 rounded-lg p-2">
                      <div>
                        <p className="text-xs text-gray-500">Amount</p>
                        <p className="text-sm font-semibold text-gray-900">
                          {formatCurrency(parseAmount(order.amount), order.currency)}
                        </p>
                      </div>
                      <div>
                        <p className="text-xs text-gray-500">Paid</p>
                        <p className={clsx(
                          'text-sm font-semibold',
                          totalPaid > 0 ? 'text-green-600' : 'text-gray-400'
                        )}>
                          {totalPaid > 0 ? formatCurrency(totalPaid, order.currency) : '—'}
                        </p>
                      </div>
                      <div>
                        <p className="text-xs text-gray-500">Balance</p>
                        <p className={clsx(
                          'text-sm font-semibold',
                          balance === 0 ? 'text-green-600' : 'text-orange-600'
                        )}>
                          {formatCurrency(balance, order.currency)}
                        </p>
                      </div>
                    </div>
                  </div>
                );
              })}
            </div>

            {/* Desktop: Table View */}
            <div className="hidden sm:block overflow-x-auto">
              <table className="w-full">
                <thead>
                  <tr className="bg-gray-50 border-b border-gray-100">
                    <th className="px-4 py-4 w-10">
                      <input
                        type="checkbox"
                        checked={allSelected}
                        onChange={toggleSelectAll}
                        title="Select all shippable orders on this page"
                        className="w-4 h-4 rounded border-gray-300 text-primary-600 focus:ring-primary-500 cursor-pointer"
                      />
                    </th>
                    <th className="px-6 py-4 text-left text-xs font-semibold text-gray-500 uppercase tracking-wider">
                      Order
                    </th>
                    <th className="px-6 py-4 text-left text-xs font-semibold text-gray-500 uppercase tracking-wider">
                      Customer
                    </th>
                    <th className="px-6 py-4 text-left text-xs font-semibold text-gray-500 uppercase tracking-wider">
                      Amount
                    </th>
                    <th className="px-6 py-4 text-left text-xs font-semibold text-gray-500 uppercase tracking-wider">
                      Paid
                    </th>
                    <th className="px-6 py-4 text-left text-xs font-semibold text-gray-500 uppercase tracking-wider">
                      Balance
                    </th>
                    <th className="px-6 py-4 text-left text-xs font-semibold text-gray-500 uppercase tracking-wider">
                      Status
                    </th>
                    <th className="px-6 py-4 text-left text-xs font-semibold text-gray-500 uppercase tracking-wider">
                      Created By
                    </th>
                    <th className="px-6 py-4 w-12"></th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-gray-50">
                  {filteredOrders.map((order) => {
                    const totalPaid = parseAmount(order.advance_paid) + parseAmount(order.balance_paid);
                    const balance = parseAmount(order.balance_amount);

                    return (
                      <tr
                        key={order.id}
                        className={clsx(
                          'hover:bg-gray-50/80 transition-colors cursor-pointer group',
                          selectedOrderId === order.id && 'bg-primary-50/50'
                        )}
                        onClick={() => openOrder(order.id)}
                      >
                        <td className="px-4 py-4" onClick={(e) => e.stopPropagation()}>
                          {isShippable(order) ? (
                            <input
                              type="checkbox"
                              checked={selectedIds.has(order.id)}
                              onChange={() => toggleSelect(order.id)}
                              className="w-4 h-4 rounded border-gray-300 text-primary-600 focus:ring-primary-500 cursor-pointer"
                            />
                          ) : order.shipment_id ? (
                            <Truck className="w-4 h-4 text-green-500" />
                          ) : null}
                        </td>
                        <td className="px-6 py-4">
                          <div className="flex items-center gap-3">
                            {(() => {
                              const brand = getOrderBrand(order);
                              return (
                                <BrandLogo
                                  slug={brand.slug}
                                  name={brand.name}
                                  color={brand.color}
                                  className="w-8 h-8"
                                />
                              );
                            })()}
                            <div>
                              <span className="text-sm font-semibold text-primary-600">
                                #{order.order_number || order.id.slice(0, 8)}
                              </span>
                              {order.service_type && (
                                <p className="text-xs text-gray-400 mt-0.5">
                                  {serviceTypeDisplay[order.service_type] || order.service_type}
                                </p>
                              )}
                              <OrderDate createdAt={order.created_at} />
                            </div>
                          </div>
                        </td>
                        <td className="px-6 py-4">
                          <div>
                            <p className="text-sm font-medium text-gray-900">
                              {order.customer?.name || 'Unknown'}
                            </p>
                            <p className="text-xs text-gray-500 mt-0.5">
                              {order.customer?.phone || '—'}
                            </p>
                          </div>
                        </td>
                        <td className="px-6 py-4">
                          <span className="text-sm font-semibold text-gray-900">
                            {formatCurrency(parseAmount(order.amount), order.currency)}
                          </span>
                        </td>
                        <td className="px-6 py-4">
                          <span className={clsx(
                            'text-sm font-medium',
                            totalPaid > 0 ? 'text-green-600' : 'text-gray-400'
                          )}>
                            {totalPaid > 0 ? formatCurrency(totalPaid, order.currency) : '—'}
                          </span>
                        </td>
                        <td className="px-6 py-4">
                          <span className={clsx(
                            'text-sm font-medium',
                            balance === 0 ? 'text-green-600' : 'text-orange-600'
                          )}>
                            {formatCurrency(balance, order.currency)}
                          </span>
                        </td>
                        <td className="px-6 py-4">
                          <div className="flex flex-col items-start gap-1">
                            <StatusBadge status={order.status} />
                            {order.needs_payment_verification && (
                              <span className="inline-flex items-center gap-1 px-2 py-0.5 text-[11px] font-medium rounded-full bg-amber-100 text-amber-700">
                                <AlertCircle className="w-3 h-3" />
                                Verify payment
                              </span>
                            )}
                          </div>
                        </td>
                        <td className="px-6 py-4">
                          <CreatedByBadge
                            type={order.created_by_type}
                            agent={order.created_by_agent}
                          />
                          <CardTierBadge notes={order.customization_notes} />
                        </td>
                        <td className="px-6 py-4">
                          <div className="relative">
                            <button
                              onClick={(e) => {
                                e.stopPropagation();
                                setActiveRowMenu(activeRowMenu === order.id ? null : order.id);
                              }}
                              className="p-2 hover:bg-gray-100 rounded-lg transition-colors opacity-0 group-hover:opacity-100"
                            >
                              <MoreVertical className="w-4 h-4 text-gray-500" />
                            </button>

                            {activeRowMenu === order.id && (
                              <div className="absolute right-0 mt-1 w-44 bg-white rounded-xl shadow-lg border border-gray-200 z-10 overflow-hidden">
                                <button
                                  onClick={(e) => {
                                    e.stopPropagation();
                                    openOrder(order.id);
                                    setActiveRowMenu(null);
                                  }}
                                  className="w-full flex items-center gap-2 px-4 py-2.5 text-sm text-gray-700 hover:bg-gray-50 transition-colors"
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
          </>
        )}

        {/* Pagination */}
        {totalCount > 20 && (
          <div className="flex flex-col sm:flex-row items-center justify-between gap-3 px-4 sm:px-6 py-3 sm:py-4 border-t border-gray-100 bg-gray-50/50">
            <p className="text-xs sm:text-sm text-gray-500 order-2 sm:order-1">
              Showing <span className="font-medium text-gray-700">{(page - 1) * 20 + 1}</span>-
              <span className="font-medium text-gray-700">{Math.min(page * 20, totalCount)}</span> of{' '}
              <span className="font-medium text-gray-700">{totalCount}</span>
            </p>
            <div className="flex items-center gap-2 order-1 sm:order-2 w-full sm:w-auto">
              <button
                disabled={page === 1}
                onClick={() => setPage(p => p - 1)}
                className={clsx(
                  'flex items-center justify-center gap-1 px-3 py-2 text-sm font-medium rounded-lg transition-colors flex-1 sm:flex-initial',
                  page === 1
                    ? 'text-gray-400 cursor-not-allowed'
                    : 'text-gray-700 hover:bg-gray-100 active:bg-gray-200'
                )}
              >
                <ChevronLeft className="w-4 h-4" />
                <span className="hidden sm:inline">Previous</span>
                <span className="sm:hidden">Prev</span>
              </button>
              <div className="hidden sm:flex items-center gap-1">
                {Array.from({ length: Math.min(5, Math.ceil(totalCount / 20)) }, (_, i) => i + 1).map((p) => (
                  <button
                    key={p}
                    onClick={() => setPage(p)}
                    className={clsx(
                      'w-8 h-8 text-sm font-medium rounded-lg transition-colors',
                      page === p
                        ? 'bg-primary-600 text-white'
                        : 'text-gray-700 hover:bg-gray-100'
                    )}
                  >
                    {p}
                  </button>
                ))}
              </div>
              <span className="sm:hidden text-sm text-gray-600 font-medium">
                {page} / {Math.ceil(totalCount / 20)}
              </span>
              <button
                disabled={page * 20 >= totalCount}
                onClick={() => setPage(p => p + 1)}
                className={clsx(
                  'flex items-center justify-center gap-1 px-3 py-2 text-sm font-medium rounded-lg transition-colors flex-1 sm:flex-initial',
                  page * 20 >= totalCount
                    ? 'text-gray-400 cursor-not-allowed'
                    : 'text-gray-700 hover:bg-gray-100 active:bg-gray-200'
                )}
              >
                Next
                <ChevronRight className="w-4 h-4" />
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Order Details Sidebar */}
      {selectedOrderId && (
        <OrderDetails
          orderId={selectedOrderId}
          onClose={closeOrder}
        />
      )}

      {/* Create Order Modal */}
      <CreateOrderModal
        isOpen={isCreateModalOpen}
        onClose={() => setIsCreateModalOpen(false)}
      />

      {/* Bulk "Ship together" action bar */}
      <BulkShipBar orderIds={Array.from(selectedIds)} onClear={clearSelection} />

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
