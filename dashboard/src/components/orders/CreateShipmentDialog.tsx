/**
 * CreateShipmentDialog
 *
 * Consolidates one or more orders into a single Shiprocket shipment:
 *   preview (server-side grouping) -> confirm parcel -> check couriers (always
 *   shown) -> create (order + AWB + label). Used from OrderDetails (single),
 *   the Orders bulk bar, and the Logistics Ready-to-Ship queue.
 */

import { useEffect, useMemo, useState } from 'react';
import { useQuery, useMutation } from '@tanstack/react-query';
import {
  X,
  Loader2,
  AlertTriangle,
  CheckCircle,
  Truck,
  Package,
  Download,
  MapPin,
} from 'lucide-react';
import Button from '../ui/Button';
import { useCreateShipment, useScheduleShipmentPickup } from '../../hooks/useApi';
import {
  previewShipment,
  checkShipmentServiceability,
} from '../../services/api';
import type { CourierOption, Shipment } from '../../types';

interface Props {
  orderIds: string[];
  onClose: () => void;
  onCreated?: (shipment: Shipment) => void;
}

const money = (v?: string | number | null) => {
  const n = typeof v === 'number' ? v : parseFloat(String(v ?? '0'));
  return `₹${(isNaN(n) ? 0 : n).toLocaleString('en-IN', { maximumFractionDigits: 0 })}`;
};

const errMsg = (e: any) =>
  e?.response?.data?.detail || e?.message || 'Something went wrong';

export default function CreateShipmentDialog({ orderIds, onClose, onCreated }: Props) {
  const idempotencyKey = useMemo(
    () => (globalThis.crypto?.randomUUID?.() ?? `ship-${orderIds.join('-')}-${performance.now()}`),
    [orderIds]
  );

  const [weight, setWeight] = useState<string>('');
  const [length, setLength] = useState<string>('');
  const [breadth, setBreadth] = useState<string>('');
  const [height, setHeight] = useState<string>('');
  const [couriers, setCouriers] = useState<CourierOption[] | null>(null);
  const [courierId, setCourierId] = useState<number | null>(null);
  const [created, setCreated] = useState<Shipment | null>(null);

  const preview = useQuery({
    queryKey: ['shipment-preview', orderIds.join(',')],
    queryFn: async () => {
      const p = await previewShipment(orderIds);
      // Seed parcel defaults from the server suggestion (once).
      setWeight((w) => w || String(p.suggested_weight_kg ?? '0.3'));
      setLength((v) => v || String(p.suggested_length_cm ?? '18'));
      setBreadth((v) => v || String(p.suggested_breadth_cm ?? '12'));
      setHeight((v) => v || String(p.suggested_height_cm ?? '2'));
      return p;
    },
  });

  const serviceability = useMutation({
    mutationFn: () =>
      checkShipmentServiceability(orderIds, {
        weight_kg: parseFloat(weight) || undefined,
        length_cm: parseFloat(length) || undefined,
        breadth_cm: parseFloat(breadth) || undefined,
        height_cm: parseFloat(height) || undefined,
      }),
    onSuccess: (res) => {
      // Couriers arrive cheapest-first; default to the cheapest to minimise cost.
      setCouriers(res.couriers);
      setCourierId(res.couriers[0]?.courier_company_id ?? null);
    },
  });

  const createMut = useCreateShipment();
  const pickupMut = useScheduleShipmentPickup();

  // Auto-load couriers as soon as the preview confirms the group can ship — no
  // separate "Check couriers" click needed (it stays as a manual retry on error).
  useEffect(() => {
    if (preview.data?.can_ship && !couriers && !serviceability.isPending && !serviceability.isError) {
      serviceability.mutate();
    }
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [preview.data?.can_ship]);

  const handleCreate = async () => {
    if (!courierId) return;
    try {
      const shipment = await createMut.mutateAsync({
        order_ids: preview.data!.orders.map((o) => o.order_id),
        weight_kg: parseFloat(weight),
        courier_id: courierId,
        length_cm: parseFloat(length) || undefined,
        breadth_cm: parseFloat(breadth) || undefined,
        height_cm: parseFloat(height) || undefined,
        idempotency_key: idempotencyKey,
      });
      setCreated(shipment);
      onCreated?.(shipment);
    } catch {
      /* error surfaced via createMut.error */
    }
  };

  const p = preview.data;
  const groupCount = p?.orders.length ?? 0;

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4" onClick={onClose}>
      <div
        className="bg-white rounded-2xl shadow-xl w-full max-w-lg max-h-[90vh] overflow-y-auto"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-5 py-4 border-b border-gray-100 sticky top-0 bg-white">
          <div className="flex items-center gap-2">
            <Truck className="w-5 h-5 text-primary-600" />
            <h2 className="text-base font-semibold text-gray-900">
              {created ? 'Shipment created' : 'Create shipment'}
            </h2>
          </div>
          <button onClick={onClose} className="p-1.5 hover:bg-gray-100 rounded-lg">
            <X className="w-5 h-5 text-gray-500" />
          </button>
        </div>

        <div className="p-5 space-y-4">
          {/* SUCCESS STATE */}
          {created ? (
            <div className="space-y-4">
              <div className="flex items-center gap-3 bg-emerald-50 rounded-xl p-4">
                <CheckCircle className="w-6 h-6 text-emerald-600 flex-shrink-0" />
                <div>
                  <p className="text-sm font-semibold text-emerald-900">
                    {created.shipment_number} · {created.courier_name || 'Courier assigned'}
                  </p>
                  <p className="text-xs text-emerald-700 font-mono">AWB {created.awb_code}</p>
                </div>
              </div>
              <div className="flex flex-wrap gap-2">
                {created.label_url && (
                  <a href={created.label_url} target="_blank" rel="noopener noreferrer">
                    <Button variant="secondary" size="sm">
                      <Download className="w-4 h-4 mr-1.5" /> Download label
                    </Button>
                  </a>
                )}
                <Button
                  variant="secondary"
                  size="sm"
                  isLoading={pickupMut.isPending}
                  disabled={!!created.pickup_token_number}
                  onClick={async () => {
                    const s = await pickupMut.mutateAsync(created.id);
                    setCreated(s as Shipment);
                  }}
                >
                  <MapPin className="w-4 h-4 mr-1.5" />
                  {created.pickup_token_number ? 'Pickup scheduled' : 'Schedule pickup'}
                </Button>
              </div>
              {created.pickup_token_number && (
                <p className="text-xs text-gray-500">Pickup token: {created.pickup_token_number}</p>
              )}
              <Button className="w-full" onClick={onClose}>Done</Button>
            </div>
          ) : preview.isLoading ? (
            <div className="flex items-center justify-center py-10">
              <Loader2 className="w-6 h-6 text-primary-500 animate-spin" />
            </div>
          ) : preview.isError ? (
            <div className="text-sm text-red-600">{errMsg(preview.error)}</div>
          ) : p && !p.can_ship ? (
            <div className="flex items-start gap-3 bg-amber-50 rounded-xl p-4">
              <AlertTriangle className="w-5 h-5 text-amber-600 flex-shrink-0 mt-0.5" />
              <div className="text-sm text-amber-800">{p.blocking_reason || 'These orders cannot be shipped together.'}</div>
            </div>
          ) : p ? (
            <>
              {/* Ship-to + brand */}
              <div className="bg-gray-50 rounded-xl p-4">
                <div className="flex items-center justify-between mb-1">
                  <span className="text-xs font-semibold uppercase tracking-wide text-gray-500">Ship to</span>
                  <span className="text-xs font-medium text-gray-500">
                    {p.brand_name} · {p.payment_method}
                  </span>
                </div>
                <p className="text-sm font-semibold text-gray-900">{p.ship_to.name}</p>
                <p className="text-sm text-gray-600">{p.ship_to.phone}</p>
                <p className="text-sm text-gray-500">
                  {[p.ship_to.address, p.ship_to.city, p.ship_to.state, p.ship_to.pincode].filter(Boolean).join(', ')}
                </p>
              </div>

              {/* Consolidation summary */}
              <div className="flex items-center gap-2 text-sm text-gray-700">
                <Package className="w-4 h-4 text-gray-400" />
                <span>
                  <b>{groupCount}</b> order{groupCount !== 1 ? 's' : ''} · {p.item_count} item
                  {p.item_count !== 1 ? 's' : ''} · {money(p.sub_total)}
                </span>
              </div>
              <div className="text-xs text-gray-500">
                {p.orders.map((o) => o.order_number).filter(Boolean).join(', ')}
              </div>

              {/* Excluded orders (hard blocks) */}
              {p.excluded.length > 0 && (
                <div className="bg-amber-50 rounded-xl p-3 space-y-1">
                  <p className="text-xs font-semibold text-amber-800">
                    {p.excluded.length} order(s) excluded:
                  </p>
                  {p.excluded.map((o) => (
                    <p key={o.order_id} className="text-xs text-amber-700">
                      {o.order_number || o.order_id.slice(0, 8)} — {o.reasons.join('; ')}
                    </p>
                  ))}
                </div>
              )}

              {/* Non-blocking warnings (e.g. balance still due) */}
              {p.warnings.length > 0 && (
                <div className="bg-amber-50/70 rounded-xl p-3 space-y-1">
                  {p.warnings.map((w, i) => (
                    <p key={i} className="text-xs text-amber-700">⚠ {w}</p>
                  ))}
                </div>
              )}

              {/* Parcel */}
              <div className="grid grid-cols-4 gap-2">
                <label className="col-span-1 text-xs text-gray-500">
                  Weight (kg){p.weight_estimated && <span className="text-amber-600"> *est</span>}
                  <input
                    type="number"
                    step="0.1"
                    value={weight}
                    onChange={(e) => { setWeight(e.target.value); setCouriers(null); }}
                    className="mt-1 w-full px-2 py-1.5 text-sm border border-gray-200 rounded-lg focus:ring-2 focus:ring-primary-500 focus:outline-none"
                  />
                </label>
                {[['L', length, setLength], ['B', breadth, setBreadth], ['H', height, setHeight]].map(
                  ([lbl, val, set]: any) => (
                    <label key={lbl} className="col-span-1 text-xs text-gray-500">
                      {lbl} (cm)
                      <input
                        type="number"
                        value={val}
                        onChange={(e) => { set(e.target.value); setCouriers(null); }}
                        className="mt-1 w-full px-2 py-1.5 text-sm border border-gray-200 rounded-lg focus:ring-2 focus:ring-primary-500 focus:outline-none"
                      />
                    </label>
                  )
                )}
              </div>

              {/* Cost guardrails: warn before a costlier weight slab / volumetric bill */}
              {(() => {
                const w = parseFloat(weight) || 0;
                const vol = ((parseFloat(length) || 0) * (parseFloat(breadth) || 0) * (parseFloat(height) || 0)) / 5000;
                const msgs: string[] = [];
                if (w > 0.5) msgs.push(`Above the 0.5 kg slab — bills at the ${Math.ceil(w * 2) / 2} kg slab. Confirm the real packed weight.`);
                if (vol > w && vol > 0) msgs.push(`Volumetric weight ${vol.toFixed(2)} kg exceeds entered weight — the courier may bill the higher one.`);
                return msgs.length ? (
                  <div className="flex items-start gap-2 bg-amber-50 rounded-lg p-2.5">
                    <AlertTriangle className="w-4 h-4 text-amber-600 flex-shrink-0 mt-0.5" />
                    <div className="text-xs text-amber-800 space-y-0.5">
                      {msgs.map((m, i) => <p key={i}>{m}</p>)}
                    </div>
                  </div>
                ) : null;
              })()}

              {/* Courier selection — auto-loaded; button is the manual retry path */}
              {!couriers ? (
                serviceability.isPending ? (
                  <div className="flex items-center justify-center gap-2 py-3 text-sm text-gray-500">
                    <Loader2 className="w-4 h-4 animate-spin" /> Loading couriers…
                  </div>
                ) : (
                  <Button
                    variant="secondary"
                    className="w-full"
                    disabled={!weight || parseFloat(weight) <= 0}
                    onClick={() => serviceability.mutate()}
                  >
                    Check couriers
                  </Button>
                )
              ) : couriers.length === 0 ? (
                <div className="text-sm text-amber-700 bg-amber-50 rounded-lg p-3">
                  No couriers serviceable for this route/weight.
                </div>
              ) : (
                <div className="space-y-2 max-h-52 overflow-y-auto">
                  {couriers.map((c, idx) => (
                    <label
                      key={c.courier_company_id}
                      className={`flex items-center justify-between gap-2 p-2.5 rounded-lg border cursor-pointer ${
                        courierId === c.courier_company_id ? 'border-primary-500 bg-primary-50' : 'border-gray-200'
                      }`}
                    >
                      <div className="flex items-center gap-2 min-w-0">
                        <input
                          type="radio"
                          checked={courierId === c.courier_company_id}
                          onChange={() => setCourierId(c.courier_company_id)}
                        />
                        <div className="min-w-0">
                          <p className="text-sm font-medium text-gray-900 truncate">
                            {c.courier_name}
                            {idx === 0 && (
                              <span className="ml-1.5 text-[10px] font-semibold text-emerald-600">CHEAPEST</span>
                            )}
                            {c.recommended && (
                              <span className="ml-1.5 text-[10px] font-semibold text-gray-400">SR pick</span>
                            )}
                          </p>
                          <p className="text-xs text-gray-500">
                            {c.estimated_delivery_days ? `${c.estimated_delivery_days} days` : c.etd || ''}
                            {c.is_surface != null ? ` · ${c.is_surface ? 'Surface' : 'Air'}` : ''}
                          </p>
                        </div>
                      </div>
                      <span className="text-sm font-semibold text-gray-900">{c.rate != null ? money(c.rate) : '—'}</span>
                    </label>
                  ))}
                  <button
                    className="text-xs text-gray-500 hover:text-gray-700"
                    onClick={() => { setCouriers(null); serviceability.mutate(); }}
                  >
                    Re-check couriers
                  </button>
                </div>
              )}

              {serviceability.isError && (
                <div className="text-sm text-red-600">{errMsg(serviceability.error)}</div>
              )}
              {createMut.isError && (
                <div className="text-sm text-red-600">{errMsg(createMut.error)}</div>
              )}

              {/* Create */}
              <Button
                className="w-full"
                isLoading={createMut.isPending}
                disabled={!courierId || !weight || parseFloat(weight) <= 0}
                onClick={handleCreate}
              >
                Create shipment &amp; label
              </Button>
            </>
          ) : null}
        </div>
      </div>
    </div>
  );
}
