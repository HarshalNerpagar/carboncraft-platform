/**
 * Logistics — dashboard cockpit for shipping.
 *
 * Two tabs:
 *  - Ready to Ship: orders auto-grouped by customer+address+brand into shippable
 *    bundles; one click consolidates a bundle into a single shipment.
 *  - Tracking: every shipment with live status, AWB, label and a refresh.
 */

import { useState } from 'react';
import {
  Truck,
  Package,
  Loader2,
  Download,
  RefreshCw,
  Wallet,
  AlertTriangle,
  MapPin,
  ExternalLink,
} from 'lucide-react';
import clsx from 'clsx';
import Button from '../components/ui/Button';
import BrandLogo from '../components/BrandLogo';
import { CreateShipmentDialog } from '../components/orders';
import {
  useReadyToShip,
  useShipments,
  useShipmentWallet,
  useRefreshShipmentTracking,
} from '../hooks/useApi';
import type { ReadyToShipGroup, Shipment, ShipmentStatus } from '../types';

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

function WalletBanner() {
  const { data } = useShipmentWallet();
  if (!data) return null;
  return (
    <div
      className={clsx(
        'flex items-center gap-2 px-4 py-2.5 rounded-xl text-sm',
        data.low_balance ? 'bg-amber-50 text-amber-800' : 'bg-gray-50 text-gray-700'
      )}
    >
      {data.low_balance ? <AlertTriangle className="w-4 h-4" /> : <Wallet className="w-4 h-4" />}
      <span>
        Shiprocket wallet: <b>{money(data.balance_amount)}</b>
        {data.low_balance && ' — top up to keep shipping'}
      </span>
    </div>
  );
}

function ReadyTab() {
  const [createdHere, setCreatedHere] = useState(true);
  const { data, isLoading } = useReadyToShip(undefined, createdHere);
  const [shipGroup, setShipGroup] = useState<ReadyToShipGroup | null>(null);

  const sourceToggle = (
    <div className="flex items-center gap-1 p-1 bg-gray-100 rounded-xl w-fit mb-3">
      {([[true, 'Created here'], [false, 'All orders']] as const).map(([v, label]) => (
        <button
          key={label}
          onClick={() => setCreatedHere(v)}
          className={clsx(
            'px-3 py-1.5 text-xs sm:text-sm font-medium rounded-lg',
            createdHere === v ? 'bg-white text-gray-900 shadow-sm' : 'text-gray-500 hover:text-gray-700'
          )}
        >
          {label}
        </button>
      ))}
    </div>
  );

  if (isLoading) {
    return <>{sourceToggle}<div className="flex justify-center py-16"><Loader2 className="w-6 h-6 text-primary-500 animate-spin" /></div></>;
  }
  const groups = data?.groups ?? [];
  if (groups.length === 0) {
    return (
      <>
        {sourceToggle}
        <div className="text-center py-16">
          <Package className="w-10 h-10 text-gray-300 mx-auto mb-3" />
          <p className="text-gray-600 font-medium">Nothing ready to ship</p>
          <p className="text-sm text-gray-400">
            {createdHere
              ? 'Orders you create here (with a complete address) will appear here.'
              : 'Orders with a complete address will appear here.'}
          </p>
        </div>
      </>
    );
  }

  return (
    <>
      {sourceToggle}
      <div className="space-y-2">
        {groups.map((g) => (
          <div
            key={g.group_key}
            className="flex items-center justify-between gap-3 bg-white border border-gray-100 rounded-xl p-3 sm:p-4"
          >
            <div className="flex items-center gap-3 min-w-0">
              <BrandLogo slug={g.brand_slug || undefined} name={g.brand_name || undefined} className="w-8 h-8 flex-shrink-0" />
              <div className="min-w-0">
                <p className="text-sm font-semibold text-gray-900 truncate">
                  {g.customer_name}
                  {g.order_count > 1 && (
                    <span className="ml-2 text-xs font-medium text-primary-600">{g.order_count} orders</span>
                  )}
                </p>
                <p className="text-xs text-gray-500 truncate">
                  {[g.ship_to.city, g.ship_to.pincode].filter(Boolean).join(' · ')} · {g.payment_method} · {money(g.total_amount)}
                </p>
                <p className="text-[11px] text-gray-400 truncate">{g.order_numbers.join(', ')}</p>
              </div>
            </div>
            <Button size="sm" onClick={() => setShipGroup(g)} className="flex-shrink-0">
              <Truck className="w-4 h-4 mr-1.5" />
              Ship{g.order_count > 1 ? ` ${g.order_count}` : ''}
            </Button>
          </div>
        ))}
      </div>
      {shipGroup && (
        <CreateShipmentDialog
          orderIds={shipGroup.order_ids}
          onClose={() => setShipGroup(null)}
          onCreated={() => setShipGroup(null)}
        />
      )}
    </>
  );
}

function TrackingTab() {
  const [statusFilter, setStatusFilter] = useState<string>('');
  const { data, isLoading } = useShipments({ shipment_status: statusFilter || undefined, limit: 200 });
  const refreshMut = useRefreshShipmentTracking();

  const filters: { value: string; label: string }[] = [
    { value: '', label: 'All' },
    { value: 'awb_assigned', label: 'Awaiting pickup' },
    { value: 'in_transit', label: 'In transit' },
    { value: 'out_for_delivery', label: 'Out for delivery' },
    { value: 'delivered', label: 'Delivered' },
    { value: 'rto', label: 'RTO' },
    { value: 'failed', label: 'Failed' },
  ];

  return (
    <div className="space-y-3">
      <div className="flex items-center gap-1 p-1 bg-gray-100 rounded-xl overflow-x-auto scrollbar-hide">
        {filters.map((f) => (
          <button
            key={f.value}
            onClick={() => setStatusFilter(f.value)}
            className={clsx(
              'px-3 py-1.5 text-xs sm:text-sm font-medium rounded-lg whitespace-nowrap flex-shrink-0',
              statusFilter === f.value ? 'bg-white text-gray-900 shadow-sm' : 'text-gray-500 hover:text-gray-700'
            )}
          >
            {f.label}
          </button>
        ))}
      </div>

      {isLoading ? (
        <div className="flex justify-center py-16"><Loader2 className="w-6 h-6 text-primary-500 animate-spin" /></div>
      ) : (data?.shipments?.length ?? 0) === 0 ? (
        <div className="text-center py-16">
          <Truck className="w-10 h-10 text-gray-300 mx-auto mb-3" />
          <p className="text-gray-600 font-medium">No shipments</p>
        </div>
      ) : (
        <div className="space-y-2">
          {data!.shipments.map((s: Shipment) => {
            const badge = STATUS_BADGE[s.status] || STATUS_BADGE.draft;
            return (
              <div key={s.id} className="bg-white border border-gray-100 rounded-xl p-3 sm:p-4">
                <div className="flex items-start justify-between gap-3">
                  <div className="flex items-center gap-3 min-w-0">
                    <BrandLogo slug={s.brand_slug || undefined} name={s.brand_name || undefined} className="w-8 h-8 flex-shrink-0" />
                    <div className="min-w-0">
                      <p className="text-sm font-semibold text-gray-900 truncate">
                        {s.shipment_number}
                        {s.item_count > 0 && <span className="ml-2 text-xs text-gray-400">{s.orders?.length || 1} order(s)</span>}
                      </p>
                      <p className="text-xs text-gray-500 truncate">
                        {s.ship_to?.name} · {[s.ship_to?.city, s.ship_to?.pincode].filter(Boolean).join(' ')}
                      </p>
                      {s.awb_code && (
                        <p className="text-[11px] font-mono text-gray-400">{s.courier_name} · {s.awb_code}</p>
                      )}
                    </div>
                  </div>
                  <span className={clsx('inline-flex px-2.5 py-1 text-xs font-medium rounded-full flex-shrink-0', badge.cls)}>
                    {s.sr_status_label || badge.label}
                  </span>
                </div>
                <div className="flex flex-wrap items-center gap-2 mt-3">
                  {s.label_url && (
                    <a href={s.label_url} target="_blank" rel="noopener noreferrer">
                      <Button variant="secondary" size="sm"><Download className="w-4 h-4 mr-1.5" />Label</Button>
                    </a>
                  )}
                  {s.awb_code && (
                    <a href={`https://shiprocket.co/tracking/${s.awb_code}`} target="_blank" rel="noopener noreferrer">
                      <Button variant="ghost" size="sm">Track <ExternalLink className="w-3.5 h-3.5 ml-1.5" /></Button>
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
                  {s.edd && <span className="text-xs text-gray-400">EDD {s.edd}</span>}
                </div>
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}

export default function Logistics() {
  const [tab, setTab] = useState<'ready' | 'tracking'>('ready');

  return (
    <div className="p-4 sm:p-6 min-h-screen bg-gray-50">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-3 mb-4 sm:mb-6">
        <div>
          <h1 className="text-xl sm:text-2xl font-bold text-gray-900">Logistics</h1>
          <p className="text-sm text-gray-500 mt-0.5">Create shipments and track deliveries</p>
        </div>
        <WalletBanner />
      </div>

      <div className="flex items-center gap-1 p-1 bg-gray-100 rounded-xl w-full sm:w-auto sm:inline-flex mb-4">
        {([['ready', 'Ready to Ship'], ['tracking', 'Tracking']] as const).map(([v, label]) => (
          <button
            key={v}
            onClick={() => setTab(v)}
            className={clsx(
              'flex-1 sm:flex-initial px-4 py-2 text-sm font-medium rounded-lg',
              tab === v ? 'bg-white text-gray-900 shadow-sm' : 'text-gray-500 hover:text-gray-700'
            )}
          >
            {label}
          </button>
        ))}
      </div>

      {tab === 'ready' ? <ReadyTab /> : <TrackingTab />}
    </div>
  );
}
