import { DtdcLabelButton } from '../components/orders/DtdcPanel';
/**
 * Logistics — fulfillment cockpit.
 *
 * Shipments are CREATED from the Orders page (per-order or bulk "Ship together").
 * This page is the operations cockpit, organised around CUSTOMERS/ORDERS:
 *   - KPI tiles (counts by stage + in-flight value), clickable to filter
 *   - Delivery performance (last 30 days)
 *   - "Needs attention" queue (failed / RTO / pickup overdue / stuck) with actions
 *   - Customer-first rows whose order numbers deep-link to the order drawer
 *   - Brand split, search, label/print/track/refresh + bulk print
 *
 * Visual language follows the inbox design tokens: structure is neutral
 * (surface / hairline / ink), one accent for selection/links, and the status
 * hues (healthy / waiting / urgent) are reserved for meaning only.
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

// Clean, sentence-case stage labels (we keep Shiprocket's raw label as a tooltip).
const STATUS_LABEL: Record<ShipmentStatus, string> = {
  draft: 'Draft',
  sr_order_created: 'Order created',
  awb_assigned: 'AWB assigned',
  label_generated: 'Label ready',
  pickup_scheduled: 'Pickup scheduled',
  in_transit: 'In transit',
  out_for_delivery: 'Out for delivery',
  delivered: 'Delivered',
  rto: 'Returning (RTO)',
  cancelled: 'Cancelled',
  failed: 'Failed',
};

// Tone reserves color for meaning: green = done, amber = returning, red = broken,
// everything mid-pipeline stays neutral (no rainbow).
type Tone = 'neutral' | 'healthy' | 'waiting' | 'urgent';
const STATUS_TONE: Record<ShipmentStatus, Tone> = {
  draft: 'neutral',
  sr_order_created: 'neutral',
  awb_assigned: 'neutral',
  label_generated: 'neutral',
  pickup_scheduled: 'neutral',
  in_transit: 'neutral',
  out_for_delivery: 'neutral',
  delivered: 'healthy',
  rto: 'waiting',
  cancelled: 'urgent',
  failed: 'urgent',
};
const TONE_CLS: Record<Tone, string> = {
  neutral: 'bg-surface-inset text-ink-muted',
  healthy: 'bg-status-healthy-tint text-status-healthy',
  waiting: 'bg-status-waiting-tint text-status-waiting',
  urgent: 'bg-status-urgent-tint text-status-urgent',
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

function attentionReason(s: Shipment): { label: string; tone: Tone } {
  if (isFailed(s)) return { label: 'Shipment failed', tone: 'urgent' };
  if (isRto(s)) return { label: 'Returning (RTO)', tone: 'waiting' };
  if (isPickupOverdue(s)) return { label: 'Pickup not scheduled', tone: 'waiting' };
  return { label: 'Stuck in transit', tone: 'waiting' };
}

const customerOf = (s: Shipment) => s.orders?.[0]?.customer_name || s.ship_to?.name || 'Customer';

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
  const low = data.low_balance;
  return (
    <div
      className={clsx('inline-flex items-center gap-1.5 text-sm', low ? 'text-status-waiting' : 'text-ink-muted')}
      title={low ? 'Low balance — top up to keep shipping' : 'Shiprocket wallet balance'}
    >
      {low ? <AlertTriangle className="w-4 h-4" /> : <Wallet className="w-4 h-4 text-ink-faint" />}
      <span>
        Wallet <b className="text-ink font-semibold">{money(data.balance_amount)}</b>
      </span>
    </div>
  );
}

function KpiCard({
  label,
  value,
  sub,
  icon: Icon,
  active,
  valueClass,
  onClick,
}: {
  label: string;
  value: string | number;
  sub?: string;
  icon?: any;
  active?: boolean;
  valueClass?: string;
  onClick?: () => void;
}) {
  return (
    <button
      onClick={onClick}
      disabled={!onClick}
      className={clsx(
        'text-left rounded-xl border p-3.5 transition-colors',
        active ? 'border-accent bg-accent-soft' : 'border-hairline bg-surface',
        onClick && !active && 'hover:bg-surface-subtle',
        !onClick && 'cursor-default'
      )}
    >
      <div className="flex items-center justify-between">
        <span className="text-xs text-ink-muted">{label}</span>
        {Icon && <Icon className="w-4 h-4 text-ink-faint" />}
      </div>
      <p className={clsx('text-2xl font-semibold mt-1.5 tabular-nums', valueClass || 'text-ink')}>{value}</p>
      {sub && <p className="text-[11px] text-ink-faint mt-0.5">{sub}</p>}
    </button>
  );
}

function StatusPill({ s }: { s: Shipment }) {
  const tone = STATUS_TONE[s.status] || 'neutral';
  return (
    <span
      title={s.sr_status_label || undefined}
      className={clsx('inline-flex px-2.5 py-1 text-xs font-medium rounded-full', TONE_CLS[tone])}
    >
      {STATUS_LABEL[s.status] || 'Draft'}
    </span>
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

  // ---- row pieces ----

  const OrderLinks = ({ s }: { s: Shipment }) => {
    const orders = s.orders || [];
    if (orders.length === 0) return null;
    return (
      <div className="flex flex-wrap items-center gap-1.5">
        {orders.map((o) => (
          <button
            key={o.id}
            onClick={() => openOrder(o.id)}
            className="inline-flex items-center gap-0.5 px-2 py-0.5 rounded-md bg-accent-soft text-accent text-xs font-medium hover:bg-accent-soft/70 transition-colors"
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
      {s.provider === "dtdc" && s.awb_code && <DtdcLabelButton shipmentId={s.id} />}
      {s.label_url && (
        <a href={s.label_url} target="_blank" rel="noopener noreferrer">
          <Button variant="secondary" size="sm">
            <Download className="w-4 h-4 mr-1.5" />Label
          </Button>
        </a>
      )}
      {canPrintShipment(s) && <PrintLabelButton shipmentId={s.id} canPrint />}
      {s.awb_code && s.provider !== "dtdc" && (
        <a href={`https://shiprocket.co/tracking/${s.awb_code}`} target="_blank" rel="noopener noreferrer">
          <Button variant="ghost" size="sm">
            Track <ExternalLink className="w-3.5 h-3.5 ml-1.5" />
          </Button>
        </a>
      )}
      {s.pickup_token_number && (
        <span className="inline-flex items-center gap-1 text-xs text-ink-faint">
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

  const renderRow = (s: Shipment) => (
    <div key={s.id} className="bg-surface border border-hairline rounded-xl p-3.5 sm:p-4 transition-colors hover:bg-surface-subtle">
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-start gap-3 min-w-0">
          {canPrintShipment(s) && (
            <input
              type="checkbox"
              className="mt-1 w-4 h-4 rounded border-hairline text-accent focus:ring-accent flex-shrink-0"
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
            <p className="text-sm font-semibold text-ink truncate">{customerOf(s)}</p>
            <p className="text-xs text-ink-muted truncate">
              {[s.ship_to?.city, s.ship_to?.pincode].filter(Boolean).join(' ')}
              {s.orders && s.orders.length > 1 && ` · ${s.orders.length} orders`}
            </p>
            <div className="mt-1.5">
              <OrderLinks s={s} />
            </div>
            <p className="text-[11px] font-mono text-ink-faint mt-1.5 truncate">
              {s.shipment_number}
              {s.awb_code ? ` · ${s.courier_name} · ${s.awb_code}` : ''}
            </p>
          </div>
        </div>
        <div className="flex flex-col items-end gap-1 flex-shrink-0">
          <StatusPill s={s} />
          {s.edd && <span className="text-[11px] text-ink-faint">EDD {s.edd}</span>}
        </div>
      </div>
      <div className="mt-3">{renderActions(s)}</div>
    </div>
  );

  const renderAttention = (s: Shipment) => {
    const reason = attentionReason(s);
    const order0 = s.orders?.[0];
    return (
      <div key={s.id} className="bg-surface border border-hairline rounded-xl p-3.5 sm:p-4">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <span className={clsx('inline-flex px-2 py-0.5 text-[11px] font-medium rounded-full', TONE_CLS[reason.tone])}>
                {reason.label}
              </span>
              <span className="text-sm font-semibold text-ink truncate">{customerOf(s)}</span>
            </div>
            <p className="text-[11px] font-mono text-ink-faint mt-1.5 truncate">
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
            {isRto(s) && s.awb_code && s.provider !== "dtdc" && (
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

  const KPIS: { key: View; label: string; value: number; icon: any }[] = [
    { key: 'awaiting', label: 'Awaiting pickup', value: awaitingCount, icon: Package },
    { key: 'in_transit', label: 'In transit', value: c.in_transit || 0, icon: Truck },
    { key: 'out_for_delivery', label: 'Out for delivery', value: c.out_for_delivery || 0, icon: Truck },
    { key: 'delivered', label: 'Delivered', value: c.delivered || 0, icon: CheckCircle2 },
  ];

  // ---- render ----

  return (
    <div className="p-4 sm:p-6 min-h-screen bg-surface-subtle">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-5">
        <div>
          <h1 className="text-xl sm:text-2xl font-semibold text-ink tracking-tight">Logistics</h1>
          <p className="text-sm text-ink-muted mt-0.5">Track shipments — create them from the Orders page</p>
        </div>
        <div className="flex items-center gap-4">
          <PrinterIndicator />
          <span className="w-px h-4 bg-hairline" />
          <WalletBanner />
        </div>
      </div>

      {/* Brand chips */}
      {brands.length > 1 && (
        <div className="flex items-center gap-1.5 mb-4 overflow-x-auto scrollbar-hide">
          <button
            onClick={() => setBrandId(undefined)}
            className={clsx(
              'px-3 py-1.5 rounded-full text-xs font-medium border transition-colors whitespace-nowrap',
              !brandId
                ? 'bg-accent-soft text-accent border-accent/30'
                : 'bg-surface-inset text-ink-muted border-transparent hover:text-ink'
            )}
          >
            All brands
          </button>
          {brands.map((b: any) => (
            <button
              key={b.id}
              onClick={() => setBrandId(b.id)}
              className={clsx(
                'inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-xs font-medium border transition-colors whitespace-nowrap',
                brandId === b.id
                  ? 'bg-accent-soft text-accent border-accent/30'
                  : 'bg-surface-inset text-ink-muted border-transparent hover:text-ink'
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
        {KPIS.map((k) => (
          <KpiCard
            key={k.key}
            label={k.label}
            value={k.value}
            icon={k.icon}
            active={view === k.key}
            onClick={() => setView(k.key)}
          />
        ))}
        <KpiCard
          label="Needs attention"
          value={exceptionsCount}
          icon={AlertTriangle}
          active={view === 'exceptions'}
          valueClass={exceptionsCount > 0 ? 'text-status-waiting' : 'text-ink'}
          onClick={() => setView('exceptions')}
        />
        <KpiCard label="In-flight value" value={money(stats?.in_flight_value)} icon={Wallet} />
      </div>

      {/* Delivery performance (30d) — one quiet panel, not 3 colourful cards */}
      <div className="bg-surface border border-hairline rounded-xl px-4 py-3 mb-5">
        <p className="text-[11px] font-semibold uppercase tracking-wider text-ink-faint mb-2.5">
          Delivery performance · last 30 days
        </p>
        <div className="grid grid-cols-3 divide-x divide-hairline">
          <div className="pr-4">
            <div className="flex items-center gap-1.5 text-xs text-ink-muted">
              <Clock className="w-3.5 h-3.5 text-ink-faint" /> Avg delivery
            </div>
            <p className="text-lg font-semibold text-ink tabular-nums mt-0.5">{days(perf?.avg_delivery_days)}</p>
          </div>
          <div className="px-4">
            <div className="flex items-center gap-1.5 text-xs text-ink-muted">
              <CheckCircle2 className="w-3.5 h-3.5 text-ink-faint" /> On-time
            </div>
            <p className="text-lg font-semibold text-ink tabular-nums mt-0.5">{pct(perf?.on_time_pct)}</p>
          </div>
          <div className="pl-4">
            <div className="flex items-center gap-1.5 text-xs text-ink-muted">
              <CornerUpLeft className="w-3.5 h-3.5 text-ink-faint" /> RTO rate
            </div>
            <p className="text-lg font-semibold text-ink tabular-nums mt-0.5">{pct(perf?.rto_rate_pct)}</p>
          </div>
        </div>
      </div>

      {/* Search */}
      <div className="flex items-center gap-3 mb-4">
        <div className="relative flex-1 max-w-md">
          <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-ink-faint" />
          <input
            type="text"
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            placeholder="Search customer, order #, AWB, pincode…"
            className="w-full pl-9 pr-3 py-2 text-sm bg-surface-inset border border-hairline rounded-lg text-ink placeholder:text-ink-faint focus:outline-none focus:ring-2 focus:ring-accent focus:border-transparent"
          />
        </div>
        {view !== 'all' && (
          <button onClick={() => setView('all')} className="text-xs text-ink-muted hover:text-ink whitespace-nowrap">
            Clear filter
          </button>
        )}
      </div>

      {/* Needs-attention queue (default view) */}
      {showAttention && (
        <div className="mb-5">
          <div className="flex items-center gap-2 mb-2">
            <AlertTriangle className="w-4 h-4 text-status-waiting" />
            <h2 className="text-sm font-semibold text-ink">Needs attention</h2>
            <span className="text-xs text-ink-faint">({attention.length})</span>
          </div>
          <div className="space-y-2">{attention.filter((s) => matchesSearch(s, search)).map(renderAttention)}</div>
        </div>
      )}

      {/* Main list */}
      {isLoading ? (
        <div className="flex justify-center py-16">
          <Loader2 className="w-6 h-6 text-ink-faint animate-spin" />
        </div>
      ) : list.length === 0 ? (
        <div className="text-center py-16">
          <Truck className="w-9 h-9 text-ink-faint mx-auto mb-3" />
          <p className="text-ink font-medium">{shipments.length === 0 ? 'No shipments yet' : 'Nothing here'}</p>
          <p className="text-sm text-ink-faint mt-0.5">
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
        <div className="fixed bottom-4 left-1/2 -translate-x-1/2 z-30 flex items-center gap-3 px-4 py-3 bg-ink text-white rounded-2xl shadow-card">
          <span className="text-sm font-medium">{selected.size} selected</span>
          <Button size="sm" isLoading={batchMut.isPending} onClick={printSelected}>
            <Printer className="w-4 h-4 mr-1.5" />Print labels
          </Button>
          <button onClick={() => setSelected(new Set())} className="text-sm text-white/70 hover:text-white">
            Clear
          </button>
        </div>
      )}
    </div>
  );
}
