'use client';
import { useEffect, useState, type FormEvent } from 'react';

type Address = { name: string; phone: string; address: string; landmark: string; pincode: string; city: string; state: string };
type Status = { state: string; awb: string | null; cod_amount: string; tracking_status: string | null; address_received: boolean };
const labels: Record<keyof Address, string> = { name: 'Full name', phone: 'Mobile number', address: 'Flat / house, building and street',
  landmark: 'Landmark (optional)', pincode: 'PIN code', city: 'City', state: 'State' };
const empty: Address = { name: '', phone: '', address: '', landmark: '', pincode: '', city: '', state: '' };
function message(data: { detail?: unknown }) { return typeof data.detail === 'string' ? data.detail : 'Please check your address and mobile number.'; }

export default function DeliveryAddressForm({ token }: { token: string }) {
  const [address, setAddress] = useState<Address>(empty);
  const [status, setStatus] = useState<Status | null>(null);
  const [error, setError] = useState('');
  const [submissionError, setSubmissionError] = useState('');
  const [review, setReview] = useState(false);
  const [busy, setBusy] = useState(false);
  const [loading, setLoading] = useState(true);
  const [reload, setReload] = useState(0);
  const endpoint = `/api/delivery/address/${encodeURIComponent(token)}`;
  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const r = await fetch(endpoint, { cache: 'no-store' }); const data = await r.json();
        if (!active) return;
        if (r.ok) { setStatus(data); setError(''); } else { setError(message(data)); if (r.status === 410 || r.status === 404) setStatus(null); }
      } catch { if (active) setError('Could not load your delivery request. Please check your connection.'); }
      finally { if (active) setLoading(false); }
    };
    void load();
    const timer = setInterval(() => void load(), 10000);
    return () => { active = false; clearInterval(timer); };
  }, [endpoint, reload]);
  async function submit() {
    setBusy(true); setSubmissionError('');
    try {
      const r = await fetch(endpoint, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(address) });
      const data = await r.json();
      if (r.ok) setStatus(data); else setSubmissionError(message(data));
    } catch { setSubmissionError('Connection interrupted. We are checking your booking status; you do not need to submit again.'); setReload(n => n + 1); }
    finally { setBusy(false); }
  }
  const entered = status?.address_received || (status && status.state !== 'awaiting_address');
  return <main className="mx-auto w-full max-w-xl px-5 py-12">
    <p className="text-xs uppercase tracking-widest text-gray-500">CarbonCraft · Delivery</p>
    <h1 className="mt-3 text-3xl font-semibold">Where should we send your card?</h1>
    <p className="mt-3 text-gray-600">Your finished card will travel from our workshop to this address.</p>
    {loading && <p className="mt-6" role="status">Loading your delivery request…</p>}
    {error && <div className="mt-5 rounded-lg bg-amber-50 p-4 text-amber-900" role="alert">{error}
      {!status && <button className="block underline mt-2" onClick={() => setReload(n => n + 1)}>Try loading again</button>}</div>}
    {submissionError && <p className="mt-5 rounded-lg bg-amber-50 p-4 text-amber-900" role="alert">{submissionError}</p>}
    {!loading && status && entered && <section className="mt-6 rounded-xl border border-gray-200 p-6" aria-live="polite">
      <h2 className="text-xl font-semibold">{status.state === 'booked' ? 'Your delivery is booked' : 'Your address is saved'}</h2>
      <p className="mt-3 text-gray-600">{['queued', 'submitting', 'uncertain'].includes(status.state)
        ? 'We are arranging your shipment. You can leave this page and return to check its status.'
        : status.state === 'booked' ? 'Collection and delivery updates will appear here. Booking does not mean the parcel has left our workshop.'
        : 'Our team is arranging your delivery. You do not need to submit your address again.'}</p>
      {status.awb && status.state === 'booked' && <p className="mt-4">Tracking number: <strong className="font-mono">{status.awb}</strong></p>}
      {status.tracking_status && <p className="mt-2">{status.tracking_status}</p>}
    </section>}
    {!loading && status && !entered && <>
      <p className="mt-5 rounded-lg bg-gray-50 p-3 text-sm">{Number(status.cod_amount) > 0 ? `Pay ₹${status.cod_amount} to the courier on delivery.` : 'No payment will be collected by the courier.'}</p>
      {review ? <section className="mt-5 space-y-4 rounded-xl border p-5">
        <h2 className="text-lg font-semibold">Check your delivery address</h2>
        <p>{address.name}<br />{address.phone}<br />{address.address}<br />{address.landmark}<br />{address.city}, {address.state} — {address.pincode}</p>
        <p className="text-sm text-gray-600">Confirming this address starts your courier booking.</p>
        <div className="flex gap-3"><button disabled={busy} className="rounded-lg bg-gray-900 px-5 py-3 text-white disabled:opacity-50" onClick={() => void submit()}>{busy ? 'Saving…' : 'Confirm delivery'}</button>
          <button disabled={busy} className="px-4 underline" onClick={() => setReview(false)}>Edit address</button></div>
      </section> : <form className="mt-6 space-y-4" onSubmit={(e: FormEvent) => { e.preventDefault(); setReview(true); setSubmissionError(''); }}>
        {(Object.keys(labels) as (keyof Address)[]).map(key => <label key={key} className="block text-sm font-medium">{labels[key]}
          <input className="mt-1 w-full rounded-lg border border-gray-300 p-3" value={address[key]} required={key !== 'landmark'}
            type={key === 'phone' ? 'tel' : 'text'} inputMode={key === 'phone' || key === 'pincode' ? 'numeric' : 'text'}
            minLength={key === 'address' ? 8 : key === 'name' ? 2 : undefined}
            maxLength={key === 'address' ? 400 : key === 'phone' ? 15 : key === 'pincode' ? 6 : 100}
            pattern={key === 'pincode' ? '[1-9][0-9]{5}' : key === 'phone' ? '(\\+?91)?[6-9][0-9]{9}' : undefined}
            autoComplete={({ name: 'name', phone: 'tel', address: 'street-address', pincode: 'postal-code', city: 'address-level2', state: 'address-level1', landmark: 'off' })[key]}
            onChange={e => setAddress(a => ({ ...a, [key]: e.target.value }))} />
        </label>)}
        <button className="w-full rounded-lg bg-gray-900 p-3 text-white" type="submit">Review address</button>
      </form>}
    </>}
  </main>;
}
