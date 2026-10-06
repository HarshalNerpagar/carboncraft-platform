'use client';

import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { EMPTY_PICKUP_ADDRESS, PICKUP_STAGE_LABELS, pickupError, type ForwardPickupStatus, type PickupAddress } from '@/lib/shipping/forward-pickup';

const labels: Record<keyof PickupAddress, string> = {
  name: 'Full name', phone: 'Mobile number', email: 'Email address', address: 'Flat / house, building and street',
  landmark: 'Landmark (optional)', pincode: 'PIN code', city: 'City', state: 'State',
};
const fieldOrder: (keyof PickupAddress)[] = ['name', 'phone', 'email', 'address', 'landmark', 'pincode', 'city', 'state'];
const button = 'rounded-xl bg-neutral-900 px-5 py-3 text-sm font-semibold text-white disabled:opacity-50';
const pollingStates = new Set(['queued', 'processing', 'booking', 'awaiting_code', 'session_required',
  'awaiting_otp', 'verification_queue', 'verification_unknown', 'login_required', 'review_unknown']);

export default function ForwardPickupForm({ token }: { token: string }) {
  const endpoint = `/api/pickups/${encodeURIComponent(token)}`;
  const [status, setStatus] = useState<ForwardPickupStatus | null>(null);
  const [address, setAddress] = useState<PickupAddress>(EMPTY_PICKUP_ADDRESS);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [actionError, setActionError] = useState('');
  const [busy, setBusy] = useState(false);
  const [review, setReview] = useState(false);
  const [ready, setReady] = useState(false);
  const [code, setCode] = useState('');
  const [retryAt, setRetryAt] = useState(0);
  const [now, setNow] = useState(() => Date.now());
  const hydrated = useRef(false);
  const running = useRef(false);
  const requestVersion = useRef(0);

  const accept = useCallback((data: ForwardPickupStatus) => {
    setStatus(data);
    if (!hydrated.current && data.address) {
      setAddress({ ...EMPTY_PICKUP_ADDRESS, ...data.address });
      hydrated.current = true;
    }
    if (data.retry_after) setRetryAt(Date.now() + data.retry_after * 1000);
  }, []);
  const refresh = useCallback(async (signal?: AbortSignal) => {
    const version = ++requestVersion.current;
    try {
      const response = await fetch(endpoint, { cache: 'no-store', signal });
      const data = await response.json();
      if (signal?.aborted || version !== requestVersion.current) return;
      if (response.ok) { accept(data); setError(''); }
      else { setError(pickupError(data)); if ([404, 410].includes(response.status)) setStatus(null); }
    } catch { if (!signal?.aborted && version === requestVersion.current) setError('Could not load your pickup status. Please check your connection.'); }
    finally { if (!signal?.aborted) setLoading(false); }
  }, [endpoint, accept]);

  useEffect(() => {
    hydrated.current = false;
    const controller = new AbortController();
    const timer = setTimeout(() => void refresh(controller.signal), 0);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [refresh]);
  const currentState = status?.state;
  useEffect(() => {
    if (!currentState || !pollingStates.has(currentState)) return;
    const controller = new AbortController();
    const timer = setInterval(() => { if (!running.current) void refresh(controller.signal); }, 5000);
    return () => { clearInterval(timer); controller.abort(); };
  }, [currentState, refresh]);
  useEffect(() => {
    if (!retryAt) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [retryAt]);

  async function act(action: string, payload: object) {
    if (running.current) return;
    running.current = true; requestVersion.current += 1; setBusy(true); setActionError('');
    try {
      const response = await fetch(`${endpoint}/${action}`, {
        method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload),
      });
      const data = await response.json();
      if (response.ok) { accept(data); setReview(false); }
      else {
        setActionError(pickupError(data));
        const retry = Number(response.headers.get('Retry-After') || data.retry_after || 0);
        if (retry > 0) setRetryAt(Date.now() + retry * 1000);
      }
    } catch { setActionError('Connection interrupted. Your request may already be saved. Check its status before trying again.'); }
    finally { setCode(''); running.current = false; setBusy(false); }
  }

  const canConfirm = status?.can_confirm ?? status?.state === 'awaiting_confirmation';
  const canRequest = status?.can_request_otp ?? ['awaiting_verification', 'awaiting_code'].includes(status?.state || '');
  const canVerify = status?.can_verify_otp ?? status?.state === 'awaiting_code';
  const wait = Math.max(0, Math.ceil((retryAt - now) / 1000));
  const progress = ['pickup_scheduled', 'collected', 'in_transit', 'workshop_delivered', 'completed'].includes(status?.state || '');

  return <section aria-label="Card collection" className="text-neutral-900">
    <p className="text-xs font-semibold uppercase tracking-widest text-neutral-500">CarbonCraft · Card collection</p>
    <h1 className="mt-3 text-3xl font-semibold tracking-tight">Arrange your card collection</h1>
    <p className="mt-3 leading-relaxed text-neutral-600">The courier collects your packed card from this address and delivers it to our Nashik workshop.</p>
    {status?.order_number && <p className="mt-2 text-sm text-neutral-500">Order {status.order_number}</p>}
    {loading && <p className="mt-6" role="status">Loading your collection request…</p>}
    {error && <div className="mt-5 rounded-xl bg-amber-50 p-4 text-sm text-amber-900" role="alert">{error}<button disabled={busy} onClick={() => void refresh()} className="mt-2 block font-semibold underline">Check pickup status</button></div>}
    {actionError && <div className="mt-5 rounded-xl bg-amber-50 p-4 text-sm text-amber-900" role="alert">{actionError}<button disabled={busy} onClick={() => void refresh()} className="mt-2 block font-semibold underline">Check pickup status</button></div>}
    {!loading && status && <>
      {!canConfirm && <div className="mt-6 rounded-2xl border border-neutral-200 bg-white p-5" aria-live="polite">
        <h2 className="text-xl font-semibold">{PICKUP_STAGE_LABELS[status.state] || 'Your pickup status'}</h2>
        <p className="mt-2 text-sm leading-relaxed text-neutral-600">{status.message || (progress ? 'Collection updates appear here. A scheduled pickup becomes collected only after the courier confirms collection.' : 'Your request is saved. You can return to this page to check its progress.')}</p>
        {status.awb && <p className="mt-4 text-sm">Tracking number: <strong className="font-mono">{status.awb}</strong></p>}
        {status.courier && <p className="mt-2 text-sm">Courier: {status.courier}</p>}
        {status.pickup_date && <p className="mt-2 text-sm">Pickup date: {status.pickup_date}</p>}
        {status.tracking_status && <p className="mt-2 text-sm">{status.tracking_status}</p>}
        {status.label_ready && <a href={`${endpoint}/label`} className="mt-4 inline-block font-semibold underline" referrerPolicy="no-referrer">Download collection label</a>}
        {status.state === 'pickup_scheduled' && <p className="mt-3 text-sm text-neutral-600">Attach the collection label to the envelope and keep it ready for the courier.</p>}
      </div>}
      {canConfirm && (review ? <div className="mt-6 space-y-4 rounded-2xl border border-neutral-200 p-5">
        <h2 className="text-xl font-semibold">Check your collection address</h2>
        <p className="whitespace-pre-line leading-relaxed">{address.name}<br />{address.phone} · {address.email}<br />{address.address}<br />{address.landmark}{address.landmark && <br />}{address.city}, {address.state} — {address.pincode}</p>
        <label className="flex items-start gap-3 text-sm"><input type="checkbox" checked={ready} onChange={e => setReady(e.target.checked)} className="mt-1 h-4 w-4" />My card is packed and ready for collection at this address.</label>
        <p className="text-sm text-neutral-600">Confirming starts courier verification and booking. If needed, Shiprocket sends a courier address verification code to the mobile number above.</p>
        <div className="flex flex-wrap gap-3"><button disabled={busy || !ready} className={button} onClick={() => void act('confirm', { ...address, ready: true, expected_digest: status.address_digest || undefined })}>{busy ? 'Saving…' : 'Confirm collection address'}</button><button disabled={busy} className="px-3 text-sm underline" onClick={() => { setReview(false); setReady(false); }}>Edit address</button></div>
      </div> : <form className="mt-6 space-y-4" onSubmit={(e: FormEvent) => { e.preventDefault(); setReview(true); setReady(false); setError(''); }}>
        <p className="rounded-xl bg-neutral-100 p-3 text-sm text-neutral-600">This is the address where the courier will collect your card. It can differ from your finished-card delivery address.</p>
        {fieldOrder.map(key => <label key={key} className="block text-sm font-medium">{labels[key]}<input
          className="mt-1 w-full rounded-xl border border-neutral-300 bg-white p-3 font-normal" value={address[key]} required={key !== 'landmark'}
          type={key === 'email' ? 'email' : key === 'phone' ? 'tel' : 'text'} inputMode={['phone', 'pincode'].includes(key) ? 'numeric' : undefined}
          minLength={key === 'address' ? 8 : key === 'name' ? 2 : undefined} maxLength={key === 'address' ? 500 : key === 'phone' ? 15 : key === 'pincode' ? 6 : key === 'email' ? 200 : 100}
          pattern={key === 'phone' ? '(\\+?91)?[6-9][0-9]{9}' : key === 'pincode' ? '[1-9][0-9]{5}' : undefined}
          autoComplete={({ name: 'name', phone: 'tel', email: 'email', address: 'street-address', landmark: 'off', pincode: 'postal-code', city: 'address-level2', state: 'address-level1' })[key]}
          onChange={e => setAddress(previous => ({ ...previous, [key]: e.target.value }))} /></label>)}
        <button type="submit" className={`${button} w-full`}>Review collection address</button>
      </form>)}
      {(canRequest || canVerify) && <div className="mt-6 rounded-2xl border border-neutral-200 p-5">
        <h2 className="text-xl font-semibold">Shiprocket courier address verification</h2>
        <p className="mt-2 text-sm leading-relaxed text-neutral-600">Enter only the courier verification code sent by Shiprocket to your mobile{status.address?.phone ? ` ending ${status.address.phone.slice(-4)}` : ''}. Never enter a bank, card or payment OTP here.</p>
        {canVerify && <form className="mt-4 space-y-3" onSubmit={(e: FormEvent) => { e.preventDefault(); if (/^\d{6}$/.test(code)) void act('otp/verify', { code }); }}>
          <label className="block text-sm font-medium">Six-digit courier code<input className="mt-1 w-full rounded-xl border border-neutral-300 p-3 text-xl tracking-widest" value={code} onChange={e => setCode(e.target.value.replace(/\D/g, '').slice(0, 6))} type="text" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required /></label>
          <button className={button} disabled={busy || code.length !== 6} type="submit">{busy ? 'Checking…' : 'Verify courier code'}</button>
        </form>}
        {(canRequest || canVerify && wait > 0) && <button disabled={busy || wait > 0 || !canRequest} className="mt-4 text-sm font-semibold underline disabled:opacity-50" onClick={() => void act('otp/request', {})}>{wait > 0 ? `Request another code in ${wait}s` : canVerify ? 'Request another courier code' : 'Send courier verification code'}</button>}
      </div>}
    </>}
  </section>;
}
