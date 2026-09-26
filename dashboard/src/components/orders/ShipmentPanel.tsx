/**
 * ShipmentPanel — rendered inside OrderDetails' "Shipping & Tracking" section.
 *
 * No shipment yet + eligible  -> "Create Shipment" (opens CreateShipmentDialog)
 * Has a shipment              -> status card (AWB, courier, docs, pickup, track,
 *                               retry on failure, cancel)
 */

import { useState } from 'react';
import {
  Truck,
  Download,
  MapPin,
  RefreshCw,
  RotateCcw,
  XCircle,
  AlertTriangle,
  Package,
  ExternalLink,
} from 'lucide-react';
import Button from '../ui/Button';
import DtdcPanel from './DtdcPanel';
import CreateShipmentDialog from './CreateShipmentDialog';
import PrintLabelButton from './PrintControls';
import {
  useScheduleShipmentPickup,
  useRetryShipment,
  useCancelShipment,
  useRefreshShipmentTracking,
  useGenerateShipmentDocuments,
} from '../../hooks/useApi';
import type { Order, ShipmentStatus } from '../../types';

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

export default function ShipmentPanel({ order }: { order: Order }) {
  const [dialogOpen, setDialogOpen] = useState(false);
  const s = order.shipment;

  const pickupMut = useScheduleShipmentPickup();
  const retryMut = useRetryShipment();
  const cancelMut = useCancelShipment();
  const refreshMut = useRefreshShipmentTracking();
  const docsMut = useGenerateShipmentDocuments();

  if (s?.provider === "dtdc") return <DtdcPanel order={order} />;

  // ---- No shipment yet ----
  if (!s) {
    const blocked = ['shipped', 'delivered', 'cancelled'].includes(order.status);
    const noAddress = !order.shipping_pincode;
    if (blocked) return null; // legacy manual tracking handled by the parent card
    return (
      <>
        <DtdcPanel order={order} />
        <div className="bg-gray-50 rounded-xl p-4 flex items-center justify-between gap-3">
          <div className="flex items-center gap-3">
            <div className="w-9 h-9 bg-primary-100 rounded-lg flex items-center justify-center">
              <Truck className="w-4.5 h-4.5 text-primary-600" />
            </div>
            <div>
              <p className="text-sm font-medium text-gray-900">Create shipping label</p>
              <p className="text-xs text-gray-500">
                {noAddress ? 'Add a shipping pincode first' : 'Uses the address on this order'}
              </p>
            </div>
          </div>
          <Button size="sm" disabled={noAddress} onClick={() => setDialogOpen(true)}>
            Create Shipment
          </Button>
        </div>
        {dialogOpen && (
          <CreateShipmentDialog orderIds={[order.id]} onClose={() => setDialogOpen(false)} />
        )}
      </>
    );
  }

  // ---- Has a shipment ----
  const badge = STATUS_BADGE[s.status] || STATUS_BADGE.draft;
  const busy =
    pickupMut.isPending || retryMut.isPending || cancelMut.isPending || refreshMut.isPending || docsMut.isPending;

  return (
    <div className="border border-gray-200 rounded-xl p-4 space-y-3">
      {/* Header row */}
      <div className="flex items-center justify-between gap-2">
        <div className="flex items-center gap-2 min-w-0">
          <Package className="w-4 h-4 text-gray-400 flex-shrink-0" />
          <span className="text-sm font-semibold text-gray-900">{s.shipment_number}</span>
          {s.order_count > 1 && (
            <span className="text-xs text-gray-500">· with {s.order_count} orders</span>
          )}
        </div>
        <span className={`inline-flex px-2.5 py-1 text-xs font-medium rounded-full ${badge.cls}`}>
          {s.sr_status_label || badge.label}
        </span>
      </div>

      {/* AWB / courier */}
      {s.awb_code && (
        <div className="bg-gradient-to-br from-blue-500 to-blue-600 rounded-xl p-3 text-white">
          <div className="flex items-center justify-between">
            <div>
              <p className="text-[11px] uppercase tracking-wide text-blue-100">AWB</p>
              <p className="font-mono font-bold">{s.awb_code}</p>
            </div>
            <a
              href={`https://shiprocket.co/tracking/${s.awb_code}`}
              target="_blank"
              rel="noopener noreferrer"
              className="flex items-center gap-1.5 px-3 py-1.5 bg-white text-blue-600 text-sm font-semibold rounded-lg hover:bg-blue-50"
            >
              Track <ExternalLink className="w-4 h-4" />
            </a>
          </div>
          <p className="text-xs text-blue-100 mt-1">
            {s.courier_name || 'Courier'}
            {s.edd ? ` · EDD ${s.edd}` : ''}
          </p>
        </div>
      )}

      {/* Failure */}
      {s.status === 'failed' && s.last_error && (
        <div className="flex items-start gap-2 bg-red-50 rounded-lg p-3">
          <AlertTriangle className="w-4 h-4 text-red-600 flex-shrink-0 mt-0.5" />
          <p className="text-xs text-red-700">{s.last_error}</p>
        </div>
      )}

      {/* Actions */}
      <div className="flex flex-wrap gap-2">
        {s.label_url && (
          <a href={s.label_url} target="_blank" rel="noopener noreferrer">
            <Button variant="secondary" size="sm"><Download className="w-4 h-4 mr-1.5" />Label</Button>
          </a>
        )}
        {s.status !== 'cancelled' && (
          <PrintLabelButton shipmentId={s.id} canPrint={!!(s.label_url || s.awb_code)} />
        )}
        {s.invoice_url ? (
          <a href={s.invoice_url} target="_blank" rel="noopener noreferrer">
            <Button variant="secondary" size="sm"><Download className="w-4 h-4 mr-1.5" />Invoice</Button>
          </a>
        ) : s.awb_code && (
          <Button variant="ghost" size="sm" isLoading={docsMut.isPending}
            onClick={() => docsMut.mutate({ id: s.id, opts: { invoice: true, manifest: true } })}>
            Generate docs
          </Button>
        )}
        {s.awb_code && s.status !== 'cancelled' && (
          <Button variant="secondary" size="sm" isLoading={pickupMut.isPending}
            disabled={!!s.pickup_token_number || busy}
            onClick={() => pickupMut.mutate(s.id)}>
            <MapPin className="w-4 h-4 mr-1.5" />
            {s.pickup_token_number ? 'Pickup set' : 'Schedule pickup'}
          </Button>
        )}
        {s.status === 'failed' && (
          <Button variant="secondary" size="sm" isLoading={retryMut.isPending}
            onClick={() => retryMut.mutate(s.id)}>
            <RotateCcw className="w-4 h-4 mr-1.5" />Retry
          </Button>
        )}
        {s.awb_code && !['delivered', 'cancelled'].includes(s.status) && (
          <Button variant="ghost" size="sm" isLoading={refreshMut.isPending}
            onClick={() => refreshMut.mutate(s.id)}>
            <RefreshCw className="w-4 h-4 mr-1.5" />Refresh
          </Button>
        )}
        {s.status !== 'cancelled' && s.status !== 'delivered' && (
          <Button variant="ghost" size="sm" isLoading={cancelMut.isPending}
            onClick={() => {
              if (window.confirm('Cancel this shipment in Shiprocket and unlink its orders?')) {
                cancelMut.mutate(s.id);
              }
            }}>
            <XCircle className="w-4 h-4 mr-1.5 text-red-500" />Cancel
          </Button>
        )}
      </div>

      {(cancelMut.isError || retryMut.isError || pickupMut.isError || refreshMut.isError || docsMut.isError) && (
        <p className="text-xs text-red-600">
          {((cancelMut.error || retryMut.error || pickupMut.error || refreshMut.error || docsMut.error) as any)?.response?.data?.detail || 'Action failed'}
        </p>
      )}
    </div>
  );
}
