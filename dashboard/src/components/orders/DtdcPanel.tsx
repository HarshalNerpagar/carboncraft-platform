import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import api from '../../services/api';
import type { Order } from '../../types';
import Button from '../ui/Button';
import PrintLabelButton from './PrintControls';

interface Intent {
  id: string; state: string; awb: string | null; shipment_id: string;
  label_ready: boolean; error?: string; tracking_status?: string;
  expires_at?: string;
  evidence?: { booking_identity: string; blocked: boolean; reason_codes: string[];
    route: string; delivery_reported: boolean; delivery_otp_verified: boolean;
    mandatory_delivery_otp: string };
}

async function downloadDtdcLabel(shipmentId: string) {
  const { data } = await api.get(`/dtdc/shipments/${shipmentId}/label`, { responseType: 'blob' });
  const url = URL.createObjectURL(data);
  const a = document.createElement('a'); a.href = url; a.download = `dtdc-${shipmentId}.pdf`; a.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}

export function DtdcLabelButton({ shipmentId }: { shipmentId: string }) {
  const [error, setError] = useState('');
  return <span><Button size="sm" variant="secondary" onClick={() => {
    setError(''); void downloadDtdcLabel(shipmentId).catch(() => setError('Label is not ready yet. Please try again shortly.'));
  }}>Download DTDC label</Button>{error && <span role="alert" className="block text-xs text-amber-700">{error}</span>}</span>;
}

const labels: Record<string, string> = {
  awaiting_address: 'Waiting for address', queued: 'Booking queued', checking_carrier: 'Checking docket with DTDC',
  ready_to_submit: 'Docket checked; preparing booking', submitting: 'Booking in progress',
  uncertain: 'Checking booking with DTDC', booked: 'Booked', awaiting_stock: 'Waiting for docket stock',
  review: 'Needs staff review', revoked: 'Address link revoked',
};

export default function DtdcPanel({ order }: { order: Order }) {
  const queryClient = useQueryClient();
  const config = useQuery({ queryKey: ['dtdc-config'], queryFn: async () => (await api.get('/dtdc/config')).data });
  const intent = useQuery<Intent | null>({ queryKey: ['dtdc-intent', order.id],
    queryFn: async () => (await api.get(`/dtdc/orders/${order.id}`)).data,
    refetchInterval: 10000 });
  const [parcel, setParcel] = useState({ weight_kg: '0.3', length_cm: '15', width_cm: '10', height_cm: '5',
    declared_value: String(order.amount || ''), cod_amount: '0' });
  const [url, setUrl] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const run = async (fn: () => Promise<void>) => {
    setBusy(true); setError('');
    try { await fn(); await intent.refetch(); await queryClient.invalidateQueries({ queryKey: ['orders'] });
      await queryClient.invalidateQueries({ queryKey: ['order', order.id] });
      await queryClient.invalidateQueries({ queryKey: ['dtdc-config'] });
    } catch (e: unknown) {
      setError((e as { response?: { data?: { detail?: string } } }).response?.data?.detail || 'Could not complete the shipping action.');
    } finally { setBusy(false); }
  };
  const i = intent.data;
  if (!config.data?.enabled && !i) return null;
  if (order.shipment && order.shipment.provider !== 'dtdc') return null;
  if (['shipped', 'delivered', 'cancelled'].includes(order.status) && !i) return null;
  const editable = !i || ['awaiting_address', 'revoked'].includes(i.state);
  const labelUsable = i?.label_ready && i.state === 'booked' &&
    i.evidence?.booking_identity === 'valid' && !i.evidence.blocked;
  return <section className="rounded-xl border border-blue-200 bg-blue-50/40 p-4 space-y-3">
    <div className="flex justify-between gap-2"><h3 className="font-semibold">DTDC · Delivery to customer</h3>
      <span className="text-xs">{config.data?.inventory?.available || 0} dockets pending carrier check</span></div>
    {i && <p className="text-sm">{labels[i.state] || i.state}{i.tracking_status ? ` · ${i.tracking_status}` : ''}
      {i.awb && <strong className="block font-mono">{i.awb}</strong>}</p>}
    {i?.error && <p role="alert" className="text-sm text-amber-800">{i.error}</p>}
    {i?.evidence?.blocked && <p className="text-sm text-amber-800">This docket needs reconciliation with DTDC. Label download and printing are blocked.</p>}
    {i?.evidence?.booking_identity === 'valid' && i.evidence.delivery_reported && <p className="text-sm">
      {i.evidence.delivery_otp_verified ? 'DTDC recorded delivery OTP verification.' : 'DTDC reported delivery; delivery OTP verification is unavailable.'}
    </p>}
    {i?.evidence?.booking_identity === 'valid' && i.evidence.route === 'unknown' &&
      <p className="text-xs text-gray-600">DTDC tracking has not confirmed the destination.</p>}
    <p className="text-xs text-gray-600">Mandatory delivery OTP has not been confirmed for this DTDC account and service.</p>
    {editable && config.data?.enabled && <>
      <p className="text-xs text-gray-600">Customer confirmation starts a carrier check before booking. An occupied docket or an inconclusive check requires review. DTDC route coverage is not checked automatically.</p>
      <div className="grid grid-cols-2 gap-2">{Object.entries(parcel).map(([key, value]) => (
        <label key={key} className="text-xs">{{ weight_kg: 'Packed weight (kg)', length_cm: 'Length (cm)', width_cm: 'Width (cm)', height_cm: 'Height (cm)', declared_value: 'Declared value (₹)', cod_amount: 'COD to collect (₹)' }[key]}
          <input className="block w-full rounded border p-2" type="number" min={key === 'cod_amount' ? 0 : 0.01} step="0.01" value={value}
            disabled={key === 'cod_amount' && !config.data.cod_enabled}
            onChange={e => setParcel(p => ({ ...p, [key]: e.target.value }))} />
        </label>))}</div>
      {!config.data.cod_enabled && <p className="text-xs text-gray-600">Prepaid only for now. Use Shiprocket for COD.</p>}
      <div className="flex flex-wrap gap-2">
        <Button size="sm" disabled={busy} onClick={() => void run(async () => {
          const { data } = await api.post(`/dtdc/orders/${order.id}/address-link`, parcel); setUrl(data.url);
        })}>{i?.state === 'awaiting_address' ? 'Replace address link' : 'Create address link'}</Button>
        <Button size="sm" variant="secondary" disabled={busy || !order.shipping_pincode} onClick={() => void run(async () => {
          // Validate the actual saved contact/address before reserving the intent.
          const address = { name: order.shipping_name || order.customer?.name || '', phone: order.shipping_phone || order.customer?.phone || '',
            address: order.shipping_address || '', landmark: order.shipping_landmark || '', pincode: order.shipping_pincode || '',
            city: order.shipping_city || '', state: order.shipping_state || '' };
          if (!address.name || !address.phone || !address.address || !address.city || !address.state) throw new Error('Incomplete address');
          const { data } = await api.post(`/dtdc/orders/${order.id}/address-link`, parcel);
          await api.post(`/dtdc/intents/${data.id}/submit`, address); setUrl('');
        })}>Book with saved address</Button>
      </div>
    </>}
    {url && editable && <div className="space-y-2"><label className="text-xs">Customer address link<input readOnly value={url} className="w-full p-2 border rounded" /></label>
      <Button size="sm" variant="secondary" onClick={() => void navigator.clipboard.writeText(url).catch(() => setError('Select and copy the link above.'))}>Copy link</Button>
      <p className="text-xs">Valid for seven days. Replacing it invalidates the earlier link.</p></div>}
    {i && <div className="flex flex-wrap gap-2">
      {labelUsable && <><DtdcLabelButton shipmentId={i.shipment_id} /><PrintLabelButton shipmentId={i.shipment_id} canPrint /></>}
      {i.state === 'booked' && !i.label_ready && <p className="text-xs">Label is being prepared. This page updates automatically.</p>}
      {['booked', 'uncertain', 'awaiting_stock'].includes(i.state) && <Button size="sm" variant="secondary" disabled={busy} onClick={() => void run(async () => {
        await api.post(`/dtdc/intents/${i.id}/refresh`);
      })}>Refresh / reconcile</Button>}
      {['awaiting_address', 'awaiting_stock'].includes(i.state) && <Button size="sm" variant="ghost" disabled={busy} onClick={() => void run(async () => {
        await api.post(`/dtdc/intents/${i.id}/revoke`); setUrl('');
      })}>Revoke link / release order</Button>}
    </div>}
    {error && <p role="alert" className="text-sm text-red-700">{error}</p>}
  </section>;
}
