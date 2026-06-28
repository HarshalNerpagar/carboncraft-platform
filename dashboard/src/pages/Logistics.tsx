/**
 * Logistics — fulfillment cockpit.
 *
 * Shipments are CREATED from the Orders page (per-order or bulk "Ship together").
 * This page is the operations cockpit, organised around CUSTOMERS/ORDERS (not
 * shipment numbers):
 *   - KPI tiles (counts by stage + in-flight value), clickable to filter
 *   - Delivery performance (last 30 days)
 *   - "Needs attention" queue (failed / RTO / pickup overdue / stuck) with actions
 *   - Customer-first rows whose order numbers deep-link to the order drawer
 *   - Brand split, search, label/print/track/refresh + bulk print
 * KPI/perf totals come from /shipments/stats (accurate across all shipments); the
 * row list is the recent window (re-fetched every 60s; webhook + poll keep it live).
 */

import { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import {
  Truck,
  Loader2,
  Download,
  RefreshCw,
  Wallet,
  AlertTriangle,
  MapPin,
  ExternalLink,
  Printer,
  Search,
  RotateCcw,
  CornerUpLeft,
  Clock,
  Package,
  IndianRupee,
  CheckCircle2,
  ChevronRight,
} from 'lucide-react';
import clsx from 'clsx';
import Button from '../components/ui/Button';
import BrandLogo from '../components/BrandLogo';
import PrintLabelButton, { PrinterIndicator } from '../components/orders/PrintControls';
import {
  useShipments,
  useShipmentWallet,
  useShipmentStats,
  useRefreshShipmentTracking,
  useRetryShipment,
  useScheduleShipmentPickup,
  usePrintLabelsBatch,
  useBrands,
} from '../hooks/useApi';
import type { Shipment, ShipmentStatus } from '../types';

// ---------------------------------------------------------------- helpers

const canPrintShipment = (s: Shipment) =>
  s.status !== 'cancelled' && !!(s.label_url || s.awb_code);

const STATUS_BADGE: Record<ShipmentStatus, { label: string; cls: string }> = {
  draft: { label: 'Draft', cls: 'bg-gray-100 text-gray-700' },
  sr_order_created: { label: 'Order created', cls: 'bg-blue-100 text-blue-700' },
  awb_assigned: { label: 'AWB assigned', cls: 'bg-indigo-100 text-indigo-700' },
  label_generated: { label: 'Label ready', cls: 'bg-indigo-100 text-indigo-700' },
  pickup_scheduled: { label: 'Pickup scheduled', cls: 'bg-violet-100 text-violet-700' },
  in_transit: { label: 'In transit', cls: 'bg-cyan-100 text-cyan-700' },
  out_for_delivery: { label: 'Out for delivery', cls: 'bg-teal-100 text-teal-700' },
  delivered: { label: 'Delivered', cls: 'bg-emerald-100 text-emerald-700' },
  rto: { label: 'Return (RTO)', cls: 'bg-orange-100 text-orange-700' },
  cancelled: { label: 'Cancelled', cls: 'bg-red-100 text-red-700' },
  failed: { label: 'Failed', cls: 'bg-red-100 text-red-700' },
};

const money = (v?: string | number | null) => {
  const n = typeof v === 'number' ? v : parseFloat(String(v ?? '0'));
  return `₹${(isNaN(n) ? 0 : n).toLocaleString('en-IN', { maximumFractionDigits: 0 })}`;
};

const hoursSince = (iso?: string | null) =>
  iso ? (Date.now() - new Date(iso).getTime()) / 3.6e6 : Infinity;
const daysSince = (iso?: string | null) => hoursSince(iso) / 24;
const eddPassed = (s: Shipment) => (s.edd ? Date.now() > new Date(`${s.edd}T23:59:59`).getTime() : false);

// Needs-attention buckets (client-side, mirrors backend stats predicates)
const isFailed = (s: Shipment) => s.status === 'failed';
const isRto = (s: Shipment) => s.status === 'rto';
const isPickupOverdue = (s: Shipment) =>
  ['awb_assigned', 'label_generated'].includes(s.status) &&
  !s.pickup_token_number &&
  hoursSince(s.created_at) > 24;
const isInTransitStale = (s: Shipment) =>
  s.status === 'in_transit' && (eddPassed(s) || daysSince(s.last_tracked_at || s.created_at) > 5);
const needsAttention = (s: Shipment) =>
  isFailed(s) || isRto(s) || isPickupOverdue(s) || isInTransitStale(s);

function attentionReason(s: Shipment): { label: string; cls: string } {
  if (isFailed(s)) return { label: 'Shipment failed', cls: 'bg-red-100 text-red-700' };
  if (isRto(s)) return { label: 'Returning (RTO)', cls: 'bg-orange-100 text-orange-700' };
  if (isPickupOverdue(s)) return { label: 'Pickup not scheduled', cls: 'bg-amber-100 text-amber-800' };
  return { label: 'Stuck in transit', cls: 'bg-amber-100 text-amber-800' };
}

const customerOf = (s: Shipment) =>
  s.orders?.[0]?.customer_name || s.ship_to?.name || 'Customer';

const matchesSearch = (s: Shipment, q: string) => {
  if (!q) return true;
  const hay = [
    s.shipment_number,
    s.awb_code,
    s.courier_name,
    s.ship_to?.name,
    s.ship_to?.city,
    s.ship_to?.pincode,
    ...(s.orders || []).flatMap((o) => [o.order_number, o.customer_name]),
  ]
    .filter(Boolean)
    .join(' ')
    .toLowerCase();
  return hay.includes(q.toLowerCase());
};

// ---------------------------------------------------------------- small components

function WalletBanner() {
  const { data } = useShipmentWallet();
  if (!data) return null;
  return (
    <div
      className={clsx(
        'flex items-center gap-2 px-4 py-2 rounded-xl text-sm',
        data.low_balance ? 'bg-amber-50 text-amber-800' : 'bg-gray-50 text-gray-700'
      )}
    >
      {data.low_balance ? <AlertTriangle className="w-4 h-4" /> : <Wallet className="w-4 h-4" />}
      <span>
        Wallet: <b>{money(data.balance_amount)}</b>
        {data.low_balance && ' — top up'}
      </span>
    </div>
  );
}

function KpiCard({
  label,
  value,
  sub,
  icon: Icon,
  iconBg,
  iconColor,
  active,
  onClick,
}: {
  label: string;
  value: string | number;
  sub?: string;
  icon: any;
  iconBg: string;
  iconColor: string;
  active?: boolean;
  onClick?: () => void;
}) {
  return (
    <button
      onClick={onClick}
      disabled={!onClick}
      className={clsx(
        'text-left bg-white rounded-xl border p-3 sm:p-4 transition-all',
        onClick && 'hover:shadow-sm',
        active ? 'border-primary-400 ring-1 ring-primary-300' : 'border-gray-100',
        !onClick && 'cursor-default'
      )}
    >
      <div className="flex items-center justify-between">
        <span className="text-xs text-gray-500">{label}</span>
        <span className={clsx('w-7 h-7 rounded-lg flex items-center justify-center', iconBg)}>
          <Icon className={clsx('w-4 h-4', iconColor)} />
        </span>
      </div>
      <p className="text-xl sm:text-2xl font-bold text-gray-900 mt-1.5 tabular-nums">{value}</p>
      {sub && <p className="text-[11px] text-gray-400 mt-0.5">{sub}</p>}
    </button>
  );
}

type View = 'all' | 'awaiting' | 'in_transit' | 'out_for_delivery' | 'delivered' | 'exceptions';

// ---------------------------------------------------------------- page

export default function Logistics() {
  const navigate = useNavigate();
  const [view, setView] = useState<View>('all');
  const [brandId, setBrandId] = useState<string | undefined>(undefined);
  const [search, setSearch] = useState('');
  const [selected, setSelected] = useState<Set<string>>(new Set());

  const { data, isLoading } = useShipments({ brand_id: brandId, limit: 300 });
  const { data: stats } = useShipmentStats(brandId);
  const { data: brandsData } = useBrands();
  const brands = brandsData?.brands || [];

  const refreshMut = useRefreshShipmentTracking();
  const retryMut = useRetryShipment();
  const pickupMut = useScheduleShipmentPickup();
  const batchMut = usePrintLabelsBatch();

  const openOrder = (orderId: string) => navigate(`/orders?order=${orderId}`);

  const toggle = (id: string) =>
    setSelected((prev) => {
      const next = new Set(prev);
      next.has(id) ? next.delete(id) : next.add(id);
      return next;
    });
  const printSelected = () => {
    const ids = [...selected];
    if (!ids.length) return;
    batchMut.mutate(ids, { onSuccess: () => setSelected(new Set()) });
  };

  const shipments = useMemo(() => data?.shipments ?? [], [data]);
  const attention = useMemo(() => shipments.filter(needsAttention), [shipments]);

  // KPI counts from accurate server-side stats (fallback to 0)
  const c = stats?.counts_by_status || {};
  const ex = stats?.exceptions;
  const perf = stats?.delivery_perf;
  const awaitingCount = (c.awb_assigned || 0) + (c.label_generated || 0) + (c.pickup_scheduled || 0);
  const exceptionsCount = ex ? ex.failed + ex.rto + ex.pickup_overdue + ex.in_transit_stale : attention.length;

  const viewMatch = (s: Shipment): boolean => {
    switch (view) {
      case 'awaiting':
        return ['awb_assigned', 'label_generated', 'pickup_scheduled'].includes(s.status);
      case 'in_transit':
        return s.status === 'in_transit';
      case 'out_for_delivery':
        return s.status === 'out_for_delivery';
      case 'delivered':
        return s.status === 'delivered';
      case 'exceptions':
        return needsAttention(s);
      case 'all':
      default:
        return !needsAttention(s); // calm list; attention items live in the queue above
    }
  };

  const list = useMemo(
    () => shipments.filter((s) => viewMatch(s) && matchesSearch(s, search)),
    [shipments, view, search]
  );

  const showAttention = view === 'all' && attention.length > 0;
  const pct = (v?: number | null) => (v == null ? '—' : `${v}%`);
  const days = (v?: number | null) => (v == null ? '—' : `${v}d`);

  // ---- row renderers ----

  const OrderLinks = ({ s }: { s: Shipment }) => {
    const orders = s.orders || [];
    if (orders.length === 0) return null;
    return (
      <div className="flex flex-wrap items-center gap-1.5">
        {orders.map((o) => (
          <button
            key={o.id}
            onClick={() => openOrder(o.id)}
            className="inline-flex items-center gap-1 px-2 py-0.5 rounded-md bg-primary-50 text-primary-700 text-xs font-medium hover:bg-primary-100"
            title="Open this order"
          >
            {o.order_number || 'Order'}
            <ChevronRight className="w-3 h-3" />
          </button>
        ))}
      </div>
    );
  };

  const renderActions = (s: Shipment) => (
    <div className="flex flex-wrap items-center gap-2">
      {s.label_url && (
        <a href={s.label_url} target="_blank" rel="noopener noreferrer">
          <Button variant="secondary" size="sm">
            <Download className="w-4 h-4 mr-1.5" />Label
          </Button>
        </a>
      )}
      {canPrintShipment(s) && <PrintLabelButton shipmentId={s.id} canPrint />}
      {s.awb_code && (
        <a href={`https://shiprocket.co/tracking/${s.awb_code}`} target="_blank" rel="noopener noreferrer">
          <Button variant="ghost" size="sm">
            Track <ExternalLink className="w-3.5 h-3.5 ml-1.5" />
          </Button>
        </a>
      )}
      {s.pickup_token_number && (
        <span className="inline-flex items-center gap-1 text-xs text-gray-500">
          <MapPin className="w-3.5 h-3.5" /> Pickup {s.pickup_token_number}
        </span>
      )}
      {s.awb_code && !['delivered', 'cancelled'].includes(s.status) && (
        <Button
          variant="ghost"
          size="sm"
          isLoading={refreshMut.isPending && refreshMut.variables === s.id}
          onClick={() => refreshMut.mutate(s.id)}
        >
          <RefreshCw className="w-3.5 h-3.5 mr-1.5" />Refresh
        </Button>
      )}
    </div>
  );

  const renderRow = (s: Shipment) => {
    const badge = STATUS_BADGE[s.status] || STATUS_BADGE.draft;
    return (
      <div key={s.id} className="bg-white border border-gray-100 rounded-xl p-3 sm:p-4">
        <div className="flex items-start justify-between gap-3">
          <div className="flex items-start gap-3 min-w-0">
            {canPrintShipment(s) && (
              <input
                type="checkbox"
                className="mt-1 w-4 h-4 rounded border-gray-300 text-primary-600 focus:ring-primary-500 flex-shrink-0"
                checked={selected.has(s.id)}
                onChange={() => toggle(s.id)}
                aria-label={`Select ${s.shipment_number} for printing`}
              />
            )}
            <BrandLogo
              slug={s.brand_slug || undefined}
              name={s.brand_name || undefined}
              className="w-8 h-8 flex-shrink-0"
            />
            <div className="min-w-0">
              {/* Customer is the primary line now */}
              <p className="text-sm font-semibold text-gray-900 truncate">{customerOf(s)}</p>
              <p className="text-xs text-gray-500 truncate">
                {[s.ship_to?.city, s.ship_to?.pincode].filter(Boolean).join(' ')}
                {s.orders && s.orders.length > 1 && ` · ${s.orders.length} orders`}
              </p>
              <div className="mt-1">
                <OrderLinks s={s} />
              </div>
              <p className="text-[11px] font-mono text-gray-400 mt-1 truncate">
                {s.shipment_number}
                {s.awb_code ? ` · ${s.courier_name} · ${s.awb_code}` : ''}
              </p>
            </div>
          </div>
          <div className="flex flex-col items-end gap-1 flex-shrink-0">
            <span className={clsx('inline-flex px-2.5 py-1 text-xs font-medium rounded-full', badge.cls)}>
              {s.sr_status_label || badge.label}
            </span>
            {s.edd && <span className="text-[11px] text-gray-400">EDD {s.edd}</span>}
          </div>
        </div>
        <div className="mt-3">{renderActions(s)}</div>
      </div>
    );
  };

  const renderAttention = (s: Shipment) => {
    const reason = attentionReason(s);
    const order0 = s.orders?.[0];
    return (
      <div key={s.id} className="bg-white border border-amber-200 rounded-xl p-3 sm:p-4">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <span className={clsx('inline-flex px-2 py-0.5 text-[11px] font-semibold rounded-full', reason.cls)}>
                {reason.label}
              </span>
              <span className="text-sm font-semibold text-gray-900 truncate">{customerOf(s)}</span>
            </div>
            <p className="text-[11px] font-mono text-gray-400 mt-1 truncate">
              {s.shipment_number}
              {s.awb_code ? ` · ${s.awb_code}` : ''}
              {` · ${Math.round(daysSince(s.created_at))}d old`}
            </p>
          </div>
          <div className="flex items-center gap-2 flex-shrink-0">
            {order0 && (
              <Button variant="ghost" size="sm" onClick={() => openOrder(order0.id)}>
                Open order
              </Button>
            )}
            {isFailed(s) && (
              <Button
                variant="secondary"
                size="sm"
                isLoading={retryMut.isPending && retryMut.variables === s.id}
                onClick={() => retryMut.mutate(s.id)}
              >
                <RotateCcw className="w-3.5 h-3.5 mr-1.5" />Retry
              </Button>
            )}
            {isPickupOverdue(s) && (
              <Button
                variant="secondary"
                size="sm"
                isLoading={pickupMut.isPending && pickupMut.variables === s.id}
                onClick={() => pickupMut.mutate(s.id)}
              >
                <MapPin className="w-3.5 h-3.5 mr-1.5" />Schedule pickup
              </Button>
            )}
            {isInTransitStale(s) && (
              <Button
                variant="secondary"
                size="sm"
                isLoading={refreshMut.isPending && refreshMut.variables === s.id}
                onClick={() => refreshMut.mutate(s.id)}
              >
                <RefreshCw className="w-3.5 h-3.5 mr-1.5" />Refresh
              </Button>
            )}
            {isRto(s) && s.awb_code && (
              <a href={`https://shiprocket.co/tracking/${s.awb_code}`} target="_blank" rel="noopener noreferrer">
                <Button variant="secondary" size="sm">
                  Track <ExternalLink className="w-3.5 h-3.5 ml-1.5" />
                </Button>
              </a>
            )}
          </div>
        </div>
      </div>
    );
  };

  // ---- render ----

  return (
    <div className="p-4 sm:p-6 min-h-screen bg-gray-50">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-gray-900">Logistics</h1>
          <p className="text-sm text-gray-500 mt-0.5">Track shipments — create them from the Orders page</p>
        </div>
        <div className="flex items-center gap-2 flex-wrap">
          <PrinterIndicator />
          <WalletBanner />
        </div>
      </div>

      {/* Brand chips */}
      {brands.length > 1 && (
        <div className="flex items-center gap-1.5 mb-3 overflow-x-auto scrollbar-hide">
          <button
            onClick={() => setBrandId(undefined)}
            className={clsx(
              'px-3 py-1.5 rounded-full text-xs font-medium border whitespace-nowrap',
              !brandId ? 'bg-primary-50 text-primary-700 border-primary-300' : 'bg-white text-gray-500 border-gray-200 hover:text-gray-700'
            )}
          >
            All brands
          </button>
          {brands.map((b: any) => (
            <button
              key={b.id}
              onClick={() => setBrandId(b.id)}
              className={clsx(
                'inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium border whitespace-nowrap',
                brandId === b.id ? 'bg-primary-50 text-primary-700 border-primary-300' : 'bg-white text-gray-500 border-gray-200 hover:text-gray-700'
              )}
            >
              <BrandLogo slug={b.slug} name={b.name} color={b.color} className="w-4 h-4" />
              {b.name}
            </button>
          ))}
        </div>
      )}

      {/* KPI tiles */}
      <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 mb-3">
        <KpiCard label="Awaiting pickup" value={awaitingCount} icon={Package} iconBg="bg-indigo-100" iconColor="text-indigo-600" active={view === 'awaiting'} onClick={() => setView('awaiting')} />
        <KpiCard label="In transit" value={c.in_transit || 0} icon={Truck} iconBg="bg-cyan-100" iconColor="text-cyan-600" active={view === 'in_transit'} onClick={() => setView('in_transit')} />
        <KpiCard label="Out for delivery" value={c.out_for_delivery || 0} icon={Truck} iconBg="bg-teal-100" iconColor="text-teal-600" active={view === 'out_for_delivery'} onClick={() => setView('out_for_delivery')} />
        <KpiCard label="Delivered" value={c.delivered || 0} icon={CheckCircle2} iconBg="bg-emerald-100" iconColor="text-emerald-600" active={view === 'delivered'} onClick={() => setView('delivered')} />
        <KpiCard label="Needs attention" value={exceptionsCount} icon={AlertTriangle} iconBg="bg-amber-100" iconColor="text-amber-600" active={view === 'exceptions'} onClick={() => setView('exceptions')} />
        <KpiCard label="In-flight value" value={money(stats?.in_flight_value)} icon={IndianRupee} iconBg="bg-gray-100" iconColor="text-gray-600" />
      </div>

      {/* Delivery performance (30d) */}
      <div className="grid grid-cols-3 gap-3 mb-4">
        <KpiCard label="Avg delivery" value={days(perf?.avg_delivery_days)} sub="last 30 days" icon={Clock} iconBg="bg-blue-100" iconColor="text-blue-600" />
        <KpiCard label="On-time" value={pct(perf?.on_time_pct)} sub="vs courier EDD" icon={CheckCircle2} iconBg="bg-emerald-100" iconColor="text-emerald-600" />
        <KpiCard label="RTO rate" value={pct(perf?.rto_rate_pct)} sub="last 30 days" icon={CornerUpLeft} iconBg="bg-orange-100" iconColor="text-orange-600" />
      </div>

      {/* Search + view label */}
      <div className="flex items-center gap-2 mb-3">
        <div className="relative flex-1 max-w-md">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-gray-400" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search customer, order #, AWB, pincode…"
            className="w-full pl-9 pr-3 py-2 text-sm bg-white border border-gray-200 rounded-xl focus:outline-none focus:ring-2 focus:ring-primary-500 focus:border-transparent"
          />
        </div>
        {view !== 'all' && (
          <button onClick={() => setView('all')} className="text-xs text-gray-500 hover:text-gray-700 whitespace-nowrap">
            Clear filter
          </button>
        )}
      </div>

      {/* Needs-attention queue (in the default view) */}
      {showAttention && (
        <div className="mb-4">
          <div className="flex items-center gap-2 mb-2">
            <AlertTriangle className="w-4 h-4 text-amber-600" />
            <h2 className="text-sm font-semibold text-gray-900">Needs attention ({attention.length})</h2>
          </div>
          <div className="space-y-2">{attention.filter((s) => matchesSearch(s, search)).map(renderAttention)}</div>
        </div>
      )}

      {/* Main list */}
      {isLoading ? (
        <div className="flex justify-center py-16">
          <Loader2 className="w-6 h-6 text-primary-500 animate-spin" />
        </div>
      ) : list.length === 0 ? (
        <div className="text-center py-16">
          <Truck className="w-10 h-10 text-gray-300 mx-auto mb-3" />
          <p className="text-gray-600 font-medium">
            {shipments.length === 0 ? 'No shipments yet' : 'Nothing here'}
          </p>
          <p className="text-sm text-gray-400">
            {shipments.length === 0
              ? 'Create a shipment from an order on the Orders page.'
              : 'Try a different filter or search.'}
          </p>
        </div>
      ) : (
        <div className="space-y-2">{list.map(renderRow)}</div>
      )}

      {/* Sticky bulk-print bar */}
      {selected.size > 0 && (
        <div className="fixed bottom-4 left-1/2 -translate-x-1/2 z-30 flex items-center gap-3 px-4 py-3 bg-gray-900 text-white rounded-2xl shadow-xl">
          <span className="text-sm font-medium">{selected.size} selected</span>
          <Button size="sm" isLoading={batchMut.isPending} onClick={printSelected}>
            <Printer className="w-4 h-4 mr-1.5" />Print labels
          </Button>
          <button onClick={() => setSelected(new Set())} className="text-sm text-gray-300 hover:text-white">
            Clear
          </button>
        </div>
      )}
    </div>
  );
}
