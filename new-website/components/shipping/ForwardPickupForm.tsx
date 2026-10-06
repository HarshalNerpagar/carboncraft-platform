'use client';

import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { Input } from '@/components/ui/Input';
import { AlertTriangleIcon, ArrowRightIcon, CheckIcon, LockIcon } from '@/components/ui/icons';
import { EMPTY_PICKUP_ADDRESS, PICKUP_STAGE_LABELS, pickupDateLabel, pickupError, type ForwardPickupStatus, type PickupAddress } from '@/lib/shipping/forward-pickup';

const primary = 'inline-flex min-h-12 w-full items-center justify-center gap-2 rounded-full bg-ink px-5 py-3 text-sm font-semibold text-paper transition-colors hover:bg-black disabled:cursor-not-allowed disabled:bg-steel-light disabled:text-text-muted';
const secondary = 'inline-flex min-h-12 w-full items-center justify-center gap-2 rounded-full border border-steel-light bg-white px-4 py-3 text-sm font-semibold text-ink hover:bg-paper disabled:opacity-50';
const card = 'rounded-[24px] border border-steel-light bg-surface p-5 shadow-feather sm:p-6';
const trackingStates = new Set(['pickup_scheduled', 'collected', 'in_transit', 'pickup_exception']);
const pollingStates = new Set(['queued', 'processing', 'booking', 'awaiting_code', 'session_required', 'awaiting_otp', 'verification_queue', 'verification_unknown', 'login_required', 'review_unknown', ...trackingStates]);
const waitingStates = new Set(['queued', 'processing', 'booking', 'verification_queue', 'verification_unknown', 'review_unknown']);
const completedStates = new Set(['pickup_scheduled', 'collected', 'in_transit', 'workshop_delivered', 'completed']);

async function boundedJson(url: string, options: RequestInit, timeoutMs: number) {
  const controller = new AbortController();
  const abort = () => controller.abort();
  if (options.signal?.aborted) controller.abort();
  options.signal?.addEventListener('abort', abort, { once: true });
  const timer = setTimeout(abort, timeoutMs);
  try {
    const response = await fetch(url, { ...options, signal: controller.signal });
    return { response, data: await response.json() };
  }
  finally { clearTimeout(timer); options.signal?.removeEventListener('abort', abort); }
}

function Spinner({ small = false }: { small?: boolean }) {
  return <span aria-hidden="true" className={`${small ? 'h-4 w-4 border-2' : 'h-7 w-7 border-[3px]'} inline-block shrink-0 rounded-full border-current border-r-transparent motion-safe:animate-spin motion-reduce:animate-none`} />;
}
function ParcelIcon() {
  return <svg aria-hidden="true" width="24" height="24" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.7" strokeLinecap="round" strokeLinejoin="round">
      <path d="m3 7 9-4 9 4v10l-9 4-9-4V7Z" />
      <path d="m3 7 9 4 9-4M12 11v10M7.5 5l9 4" />
      </svg>;
}
function Progress({ step, complete }: { step: number; complete: boolean }) {
  return <ol aria-label="Collection progress" className="grid grid-cols-3 gap-1 rounded-2xl border border-steel-light bg-white p-3 sm:p-4">
    {['Address', 'Verify mobile', 'Pickup booked'].map((label, index) => {
      const done = complete || index < step; const active = !complete && index === step;
      return <li key={label} aria-current={active ? 'step' : undefined} className="relative flex min-w-0 flex-col items-center gap-2 text-center">
        {index < 2 && <span aria-hidden="true" className={`absolute left-[calc(50%+18px)] right-[calc(-50%+18px)] top-4 h-px ${done ? 'bg-verify/35' : 'bg-steel-light'}`} />}
        <span className={`relative grid h-8 w-8 place-items-center rounded-full text-xs font-semibold ${done ? 'bg-verify text-white' : active ? 'bg-ink text-paper ring-4 ring-ink/5' : 'bg-paper text-text-muted ring-1 ring-steel-light'}`}>{done ? <CheckIcon size={15} /> : index + 1}
      </span>
        <span className={`text-[11px] leading-tight sm:text-xs ${active || done ? 'font-semibold text-ink' : 'text-text-muted'}`}>{label}<span className="sr-only">{done ? ', complete' : active ? ', current step' : ', upcoming'}
      </span>
      </span>
      </li>;
    })}
  </ol>;
}
function AddressSummary({ address }: { address: Partial<PickupAddress> }) {
  return <div className="rounded-2xl bg-paper p-4 text-sm">
      <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-text-muted">Collecting from</p>
      <p className="mt-2 text-base font-semibold">{address.name}
      </p>
      <p className="mt-1 whitespace-pre-line leading-relaxed text-text-muted">{address.address}{address.landmark ? `\n${address.landmark}` : ''}
      </p>
      <p className="mt-1 text-text-muted">{address.city}, {address.state} <span className="font-mono text-ink">{address.pincode}
      </span>
      </p>
      <p className="mt-3 border-t border-steel-light pt-3 text-text-muted">{address.phone}
      </p>{address.email && <p className="mt-1 break-all text-xs text-text-muted">{address.email}
      </p>}
      </div>;
}
function stateGuidance(state: string, phoneVerified: boolean) {
  if (state === 'queued') return phoneVerified ? 'Your mobile is verified. We are finding a courier for your collection.' : 'Your address is saved. We are checking your collection details. You may need to verify your mobile by SMS next.';
  if (state === 'booking' || state === 'processing') return 'We are preparing the courier booking, collection label and pickup request.';
  if (state === 'verification_queue') return 'Your courier verification is queued. This page checks automatically.';
  if (state === 'verification_unknown') return 'Shiprocket has not confirmed the verification result yet. We are checking its status before taking another step.';
  if (state === 'review_unknown') return 'The courier response needs checking. Your request is saved; please do not start another booking.';
  if (state === 'login_required' || state === 'session_required') return 'Courier verification is paused while our team reconnects the account. Your collection address is saved.';
  if (state === 'review_required' || state === 'needs_review') return 'Your request is saved, but our team needs to check it before collection can be arranged.';
  if (state === 'pickup_exception') return 'The courier reported a collection or delivery issue. Your booking is saved and our team needs to check the latest update.';
  if (state === 'cancelled') return 'This collection request is closed. A pickup cannot be arranged through this form.';
  return 'Your request is saved. You can return to this page to check its status.';
}

export default function ForwardPickupForm({ token }: { token: string }) {
  const endpoint = `/api/pickups/${encodeURIComponent(token)}`;
  const [status, setStatus] = useState<ForwardPickupStatus | null>(null);
  const [address, setAddress] = useState<PickupAddress>(EMPTY_PICKUP_ADDRESS);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState(''); const [actionError, setActionError] = useState('');
  const [busy, setBusy] = useState(false); const [busyAction, setBusyAction] = useState('');
  const [needsStatusCheck, setNeedsStatusCheck] = useState(false);
  const [review, setReview] = useState(false); const [ready, setReady] = useState(false);
  const [code, setCode] = useState(''); const [retryAt, setRetryAt] = useState(0);
  const [now, setNow] = useState(() => Date.now());
  const [waitingStartedAt, setWaitingStartedAt] = useState(() => Date.now());
  const [pinChecking, setPinChecking] = useState(false); const [pinVerified, setPinVerified] = useState('');
  const [pinError, setPinError] = useState(''); const [pinRetry, setPinRetry] = useState(0);
  const hydrated = useRef(false); const running = useRef(false); const requestVersion = useRef(0);
  const previousState = useRef<string | null>(null); const pinRequestVersion = useRef(0);
  const pinController = useRef<AbortController | null>(null);
  const actionController = useRef<AbortController | null>(null);
  const mounted = useRef(true);
  const uncertainAction = useRef(false);
  const statusController = useRef<AbortController | null>(null);

  const accept = useCallback((data: ForwardPickupStatus) => {
    setStatus(data);
    if (previousState.current !== data.state) { setWaitingStartedAt(Date.now()); previousState.current = data.state; }
    if (!hydrated.current && data.address) { setAddress({ ...EMPTY_PICKUP_ADDRESS, ...data.address }); hydrated.current = true; }
    if (data.retry_after) setRetryAt(Date.now() + data.retry_after * 1000);
  }, []);
  const refresh = useCallback(async (signal?: AbortSignal, force = false) => {
    if (!mounted.current) return false;
    if (statusController.current) {
      if (!force) return false;
      statusController.current.abort();
    }
    const controller = new AbortController(); statusController.current = controller;
    const abort = () => controller.abort();
    if (signal?.aborted) controller.abort();
    signal?.addEventListener('abort', abort, { once: true });
    const version = ++requestVersion.current;
    try {
      const { response, data } = await boundedJson(endpoint, { cache: 'no-store', signal: controller.signal }, 15000);
      if (!mounted.current || controller.signal.aborted || version !== requestVersion.current) return false;
      if (response.ok && typeof data.state === 'string') {
        accept(data); setError(''); setNeedsStatusCheck(false);
        if (uncertainAction.current) { uncertainAction.current = false; setActionError(''); }
        return true;
      }
      setError(pickupError(data)); if ([404, 410].includes(response.status)) setStatus(null);
      return false;
    } catch { if (mounted.current && !controller.signal.aborted && version === requestVersion.current) setError('Could not load your pickup status. Please check your connection.'); return false; }
    finally {
      signal?.removeEventListener('abort', abort);
      if (statusController.current === controller) statusController.current = null;
      if (mounted.current && !controller.signal.aborted) setLoading(false);
    }
  }, [endpoint, accept]);
  useEffect(() => {
    mounted.current = true;
    return () => { mounted.current = false; actionController.current?.abort(); pinController.current?.abort(); statusController.current?.abort(); };
  }, []);
  useEffect(() => {
    hydrated.current = false; const controller = new AbortController();
    const timer = setTimeout(() => void refresh(controller.signal), 0);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [refresh]);
  const currentState = status?.state;
  const canConfirm = status?.can_confirm ?? currentState === 'awaiting_confirmation';
  const canRequest = status?.can_request_otp ?? ['awaiting_verification', 'awaiting_code'].includes(currentState || '');
  const canVerify = status?.can_verify_otp ?? currentState === 'awaiting_code';
  const isWaiting = waitingStates.has(currentState || '');
  useEffect(() => {
    if (!currentState || !pollingStates.has(currentState)) return;
    const controller = new AbortController();
    const timer = setInterval(() => { if (!running.current && !statusController.current) void refresh(controller.signal); }, trackingStates.has(currentState) ? 30000 : 5000);
    return () => { clearInterval(timer); controller.abort(); };
  }, [currentState, refresh]);
  useEffect(() => {
    if (!retryAt && !isWaiting && !loading && !busy) return;
    const timer = setInterval(() => setNow(Date.now()), 1000);
    return () => clearInterval(timer);
  }, [retryAt, isWaiting, loading, busy]);

  useEffect(() => {
    if (!canConfirm || !/^[1-9][0-9]{5}$/.test(address.pincode)) return;
    const controller = new AbortController(); pinController.current = controller;
    const version = ++pinRequestVersion.current;
    const timer = setTimeout(async () => {
      setPinChecking(true); setPinError('');
      try {
        const { response, data } = await boundedJson(`/api/shipping/pincode/${address.pincode}`, { cache: 'no-store', signal: controller.signal }, 15000);
        if (controller.signal.aborted || version !== pinRequestVersion.current) return;
        if (!response.ok || data.success !== true || typeof data.city !== 'string' || typeof data.state !== 'string' || !data.city.trim() || !data.state.trim()) throw new Error('PIN lookup failed');
        setAddress(previous => ({ ...previous, city: data.city.trim(), state: data.state.trim() })); setPinVerified(address.pincode);
      } catch {
        if (!controller.signal.aborted && version === pinRequestVersion.current) {
          setAddress(previous => ({ ...previous, city: '', state: '' })); setPinVerified('');
          setPinError('We could not verify this PIN code. Check the six digits, then retry.');
        }
      } finally { if (!controller.signal.aborted && version === pinRequestVersion.current) setPinChecking(false); }
    }, 400);
    return () => { clearTimeout(timer); controller.abort(); };
  }, [address.pincode, canConfirm, pinRetry]);
  function changePincode(value: string) {
    pinController.current?.abort(); pinRequestVersion.current += 1;
    const pincode = value.replace(/\D/g, '').slice(0, 6);
    setAddress(previous => ({ ...previous, pincode, city: '', state: '' }));
    setPinVerified(''); setPinError(''); setPinChecking(/^[1-9][0-9]{5}$/.test(pincode)); setReview(false); setReady(false);
  }
  async function act(action: string, payload: object) {
    if (running.current || needsStatusCheck || action === 'confirm' && (pinVerified !== address.pincode || pinChecking || pinError)) return;
    const controller = new AbortController(); actionController.current = controller;
    statusController.current?.abort();
    running.current = true; requestVersion.current += 1; setBusy(true); setBusyAction(action); setActionError(''); setWaitingStartedAt(Date.now());
    try {
      const { response, data } = await boundedJson(`${endpoint}/${action}`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(payload), signal: controller.signal }, 30000);
      if (!mounted.current) return;
      if (response.status >= 500 || response.status === 408) throw new Error('Pickup result unavailable');
      if (response.ok && typeof data.state !== 'string') throw new Error('Pickup result unavailable');
      if (response.ok) { accept(data); setReview(false); }
      else { setActionError(pickupError(data)); const retry = Number(response.headers.get('Retry-After') || data.retry_after || 0); if (retry > 0) setRetryAt(Date.now() + retry * 1000); }
    } catch {
      if (mounted.current) {
        setNeedsStatusCheck(true);
        uncertainAction.current = true;
        setActionError('Connection interrupted. Your request may already be saved. We are checking its status; use Check pickup status before trying again.');
        await refresh(undefined, true);
      }
    } finally {
      running.current = false; if (actionController.current === controller) actionController.current = null;
      if (mounted.current) { setCode(''); setBusy(false); setBusyAction(''); }
    }
  }

  const wait = Math.max(0, Math.ceil((retryAt - now) / 1000));
  const complete = completedStates.has(currentState || '');
  const phoneVerified = status?.phone_verified === true || Boolean(status?.courier || status?.awb) || complete;
  const step = canConfirm || !status ? 0 : phoneVerified ? 2 : 1;
  const pinReady = pinVerified === address.pincode && !!pinVerified && !pinChecking && !pinError;
  const displayedError = actionError || error;
  const actionBlocked = busy || needsStatusCheck;
  const slow = (loading || busy || isWaiting) && now - waitingStartedAt >= 45000;
  const pickupDate = pickupDateLabel(status?.pickup_date);
  const showOtp = canRequest || canVerify || (!phoneVerified && ['awaiting_otp', 'awaiting_code', 'verification_rejected'].includes(currentState || ''));
  const busyCopy = busyAction === 'confirm' ? 'Saving your collection address…' : busyAction === 'otp/verify' ? 'Checking your courier code…' : 'Requesting your courier code…';

  return <section aria-label="Card collection" className="space-y-5 text-ink">
    <header>
      <div className="flex items-center gap-3">
      <span className="grid h-11 w-11 shrink-0 place-items-center rounded-2xl bg-ink text-paper">
      <ParcelIcon />
      </span>
      <div>
      <p className="text-[10px] font-semibold uppercase tracking-[0.18em] text-text-muted">CarbonCraft</p>
      <p className="mt-0.5 text-sm font-semibold">Doorstep card collection</p>
      </div>{status?.order_number && <span className="ml-auto rounded-full border border-steel-light px-2.5 py-1 text-[10px] font-medium">{status.order_number}
      </span>}
      </div>
      <h1 className="display mt-5 text-[28px] leading-[1.15] tracking-tight sm:text-[34px]">Arrange your card collection</h1>
      <p className="mt-2 text-sm leading-relaxed text-text-muted">From your doorstep to our Nashik workshop. Confirm your address and verify your courier mobile here.</p>
      </header>
    <Progress step={step} complete={complete} />
    {displayedError && <div role="alert" className="rounded-2xl border border-error/20 bg-[#fff8f4] p-4">
      <div className="flex items-start gap-2 text-sm leading-relaxed text-error">
      <AlertTriangleIcon size={19} />
      <p>{displayedError}
      </p>
      </div>
      <button disabled={busy} onClick={() => void refresh()} className={`${secondary} mt-3`}>Check pickup status</button>
      </div>}
    {(loading || busy) && <div role="status" aria-live="polite" className={`${card} flex items-center gap-4`}>
      <span className="grid h-12 w-12 shrink-0 place-items-center rounded-full bg-paper">
      <Spinner />
      </span>
      <div>
      <p className="font-semibold">{loading ? 'Loading your collection request…' : busyCopy}
      </p>
      <p className="mt-1 text-xs leading-relaxed text-text-muted">Please wait. You do not need to tap again.</p>{slow && <p className="mt-2 text-xs text-text-muted">This is taking longer than usual. Check this same link before trying again.</p>}
      </div>
      </div>}
    {!loading && status && <>
      {!canConfirm && !complete && (!showOtp || ['login_required', 'session_required', 'review_required', 'needs_review'].includes(status.state)) && <div aria-live="polite" className={card}>
      <div className="flex items-start gap-3">
      <span className={`grid h-11 w-11 shrink-0 place-items-center rounded-full ${isWaiting ? 'bg-paper' : 'bg-warning-bg text-laser-ink'}`}>{isWaiting ? <Spinner /> : <AlertTriangleIcon size={21} />}
      </span>
      <div className="min-w-0">
      <p className="mb-1 text-[10px] font-semibold uppercase tracking-[0.14em] text-text-muted">{isWaiting ? 'In progress' : 'Request saved'}
      </p>
      <h2 className="text-lg font-semibold leading-snug">{PICKUP_STAGE_LABELS[status.state] || 'Your pickup status'}
      </h2>
      </div>
      </div>
      <p className="mt-4 text-sm leading-relaxed text-text-muted">{stateGuidance(status.state, phoneVerified)}
      </p>{isWaiting ? <div className="mt-4 rounded-xl bg-paper p-3 text-sm">
      <p className="font-semibold">{slow ? 'Taking longer than usual' : 'Please wait for the next step'}
      </p>
      <p className="mt-1 text-xs leading-relaxed text-text-muted">{slow ? 'The courier has not confirmed this step yet. Your request is saved. You can leave and return to this same link; please do not submit another pickup.' : 'This page checks automatically. You can also return to this same link later. No need to repeat your address.'}
      </p>
      </div> : <p className="mt-3 text-xs leading-relaxed text-text-muted">You can close this page and return to the same link. Waiting here will not speed up the team check.</p>}<button disabled={busy} onClick={() => void refresh()} className={`${secondary} mt-4`}>Check pickup status</button>
      </div>}
      {!complete && status.awb && <section className={card} aria-label="Courier record">
      <h2 className="text-lg font-semibold">Your courier record</h2>
      <p className="mt-2 text-xs leading-relaxed text-text-muted">Keep this tracking number. Our team is checking the request; please do not arrange another collection.</p>
      <p className="mt-4 text-sm font-medium">{status.courier}</p>
      <p className="mt-1 break-all font-mono text-base font-semibold">{status.awb}</p>
      {status.tracking_status && <p className="mt-3 text-xs text-text-muted">Latest courier update: {status.tracking_status}</p>}
      {status.label_ready && <a href={`${endpoint}/label`} className={`${secondary} mt-4`} referrerPolicy="no-referrer">Download collection label</a>}
      </section>}
      {complete && <div className={`${card} border-verify/20`} aria-live="polite">
      <div className="flex items-center gap-3">
      <span className="grid h-12 w-12 shrink-0 place-items-center rounded-full bg-[#eaf6ed] text-verify">
      <CheckIcon size={25} />
      </span>
      <div>
      <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-verify">{status.state === 'pickup_scheduled' ? 'Courier confirmed' : 'Collection update'}
      </p>
      <h2 className="mt-1 text-xl font-semibold leading-snug">{PICKUP_STAGE_LABELS[status.state]}
      </h2>
      </div>
      </div>
      <p className="mt-4 text-sm leading-relaxed text-text-muted">{status.state === 'pickup_scheduled' ? 'Your collection request is confirmed. Pack your card before the courier arrives.' : status.state === 'completed' || status.state === 'workshop_delivered' ? 'The courier reports that your card has arrived at our workshop.' : 'Your card is travelling to our workshop. The latest courier update appears below.'}
      </p>
      <dl className="mt-4 divide-y divide-steel-light rounded-2xl border border-steel-light bg-paper px-4">{pickupDate && <div className="py-3">
      <dt className="text-[10px] font-semibold uppercase tracking-wider text-text-muted">Pickup date</dt>
      <dd className="mt-1 font-semibold">{pickupDate}
      </dd>
      </div>}{status.courier && <div className="py-3">
      <dt className="text-[10px] font-semibold uppercase tracking-wider text-text-muted">Courier</dt>
      <dd className="mt-1 text-sm font-medium">{status.courier}
      </dd>
      </div>}{status.awb && <div className="py-3">
      <dt className="text-[10px] font-semibold uppercase tracking-wider text-text-muted">Tracking number</dt>
      <dd className="mt-1 break-all font-mono text-base font-semibold">{status.awb}
      </dd>
      </div>}
      </dl>{status.tracking_status && <p className="mt-3 text-xs text-text-muted">Latest update: {status.tracking_status}
      </p>}{status.tracking_checked_at && <p className="mt-2 text-xs text-text-muted">Status last checked: {new Date(status.tracking_checked_at).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata', dateStyle: 'medium', timeStyle: 'short' })} IST</p>}{status.label_ready && <a href={`${endpoint}/label`} className={`${primary} mt-4`} referrerPolicy="no-referrer">Download collection label <ArrowRightIcon size={16} />
      </a>}{status.state === 'pickup_scheduled' && <div className="mt-4 rounded-2xl bg-[#eef6ef] p-4">
      <h3 className="text-sm font-semibold">Before the courier arrives</h3>
      <ol className="mt-2 list-decimal space-y-1.5 pl-4 text-xs leading-relaxed text-text-muted">
      <li>Pack your card inside a sealed envelope.</li>
      <li>Print and attach the collection label to the envelope.</li>
      <li>Hand over the labelled envelope when the courier collects it.</li>
      </ol>
      <p className="mt-3 text-xs text-text-muted">The card is marked collected only after the courier records collection.</p>
      </div>}<p className="mt-4 text-center text-xs text-text-muted">You can close this page and return to check collection updates.</p>
      </div>}
      {canConfirm && (review ? <div className={card}>
      <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-text-muted">One quick check</p>
      <h2 className="mt-1 text-xl font-semibold">Check your collection address</h2>
      <p className="mt-2 text-sm text-text-muted">The courier will come exactly here.</p>
      <div className="mt-4">
      <AddressSummary address={address} />
      </div>
      <div className="mt-4 flex items-center justify-between gap-3 rounded-xl border border-steel-light px-3 py-2.5 text-xs">
      <span className="text-text-muted">Delivering to</span>
      <span className="font-semibold">CarbonCraft · Nashik 422003</span>
      </div>
      <label className="mt-5 flex cursor-pointer items-start gap-3 rounded-2xl border border-steel-light p-4 text-sm leading-relaxed">
      <input type="checkbox" checked={ready} onChange={e => setReady(e.target.checked)} className="mt-0.5 h-5 w-5 shrink-0 accent-ink" />This is the correct collection address. I’ll pack my card before the courier arrives.</label>
      <p className="mt-3 text-xs leading-relaxed text-text-muted">If verification is needed, enter Shiprocket&apos;s courier code on this page next.</p>
      <button disabled={actionBlocked || !ready || !pinReady} className={`${primary} mt-5`} onClick={() => void act('confirm', { ...address, ready: true, expected_digest: status.address_digest || undefined })}>{busy ? <>
      <Spinner small /> Saving…</> : <>Confirm collection address <ArrowRightIcon size={16} />
      </>}
      </button>
      <button disabled={actionBlocked} className={`${secondary} mt-2`} onClick={() => { setReview(false); setReady(false); }}>Edit address</button>
      </div> : <form className={card} onSubmit={(e: FormEvent) => { e.preventDefault(); if (!pinReady) return; setReview(true); setReady(false); setError(''); }}>
      <h2 className="text-lg font-semibold">Where should the courier come?</h2>
      <p className="mt-1 text-xs leading-relaxed text-text-muted">Use your collection address. Your finished-card delivery address stays separate.</p>
      <fieldset disabled={actionBlocked} className="mt-5 space-y-4">
      <Input label="Full name" value={address.name} required minLength={2} maxLength={100} autoComplete="name" placeholder="Name for courier collection" onChange={e => setAddress(previous => ({ ...previous, name: e.target.value }))} />
      <Input label="Mobile number" value={address.phone} required type="tel" inputMode="numeric" maxLength={15} pattern="(\+?91)?[6-9][0-9]{9}" autoComplete="tel" placeholder="10-digit mobile number" hint="Shiprocket may send a courier verification code here." onChange={e => setAddress(previous => ({ ...previous, phone: e.target.value }))} />
      <Input label="Email address" value={address.email} required type="email" maxLength={200} autoComplete="email" placeholder="you@example.com" onChange={e => setAddress(previous => ({ ...previous, email: e.target.value }))} />
      <label className="block text-sm font-medium">Flat / house, building and street<textarea value={address.address} required minLength={8} maxLength={500} rows={3} autoComplete="street-address" placeholder="House or flat number, building, road and area" className="mt-1.5 w-full resize-y rounded-lg border border-steel-light bg-white px-3.5 py-3 text-base font-normal" onChange={e => setAddress(previous => ({ ...previous, address: e.target.value }))} />
      </label>
      <Input label="Landmark (optional)" value={address.landmark} maxLength={200} autoComplete="off" placeholder="A nearby landmark" onChange={e => setAddress(previous => ({ ...previous, landmark: e.target.value }))} />
      <Input label="PIN code" value={address.pincode} required inputMode="numeric" pattern="[1-9][0-9]{5}" maxLength={6} autoComplete="postal-code" placeholder="6-digit PIN code" onChange={e => changePincode(e.target.value)} />
      <div className="min-h-5 text-xs" aria-live="polite">{pinChecking ? <span className="flex items-center gap-2 text-text-muted">
      <Spinner small /> Checking PIN code…</span> : pinError ? <div role="alert" className="rounded-xl bg-[#fff8f4] p-3 text-error">
      <p>{pinError}
      </p>
      <button type="button" className="mt-2 min-h-8 font-semibold underline" onClick={() => { setPinChecking(true); setPinRetry(value => value + 1); }}>Retry PIN code lookup</button>
      </div> : pinReady ? <span className="flex items-center gap-1.5 text-verify">
      <CheckIcon size={14} /> City and state verified from your PIN code</span> : <span className="text-text-muted">City and state appear after your PIN code is verified.</span>}
      </div>
      <div className="grid gap-4 sm:grid-cols-2">
      <Input label="City" value={address.city} required readOnly aria-readonly="true" className="bg-paper text-text-muted" placeholder="From your PIN code" autoComplete="address-level2" />
      <Input label="State" value={address.state} required readOnly aria-readonly="true" className="bg-paper text-text-muted" placeholder="From your PIN code" autoComplete="address-level1" />
      </div>
      </fieldset>
      <button type="submit" disabled={actionBlocked || !pinReady} className={`${primary} mt-6`}>Review collection address <ArrowRightIcon size={16} />
      </button>
      </form>)}
      {showOtp && <div className={card} aria-live="polite">
      <div className="flex items-center gap-3">
      <span className="grid h-11 w-11 shrink-0 place-items-center rounded-full bg-paper">
      <LockIcon size={21} />
      </span>
      <div>
      <p className="text-[10px] font-semibold uppercase tracking-[0.14em] text-text-muted">Verify collection mobile</p>
      <h2 className="mt-0.5 text-lg font-semibold">Shiprocket courier address verification</h2>
      </div>
      </div>{status.address?.phone && <p className="mt-4 text-sm">Collection mobile <span className="font-mono font-semibold">•••••• {status.address.phone.slice(-4)}
      </span>
      </p>}<p className="mt-2 text-sm leading-relaxed text-text-muted">{canVerify ? 'Enter the six-digit courier verification code from the Shiprocket SMS.' : wait > 0 ? 'Please wait until another courier code can be requested.' : 'Tap below to ask Shiprocket to send a courier verification code to this mobile.'}
      </p>
      <div className="mt-3 rounded-xl border border-steel-light bg-paper p-3 text-xs leading-relaxed text-text-muted">This is only for courier address verification. Never enter a bank, card or payment OTP here.</div>{status.state === 'verification_rejected' && <p role="alert" className="mt-3 text-sm text-error">{status.message || 'That courier code was not accepted. Check the latest SMS and try again.'}
      </p>}{canVerify && <form className="mt-5 space-y-4" onSubmit={(e: FormEvent) => { e.preventDefault(); if (/^\d{6}$/.test(code)) void act('otp/verify', { code }); }}>
      <label className="block text-sm font-medium">Six-digit courier code<input className="mt-2 min-h-14 w-full rounded-xl border border-steel-light bg-white px-4 py-3 text-center font-mono text-2xl tracking-[0.45em] placeholder:text-base placeholder:tracking-normal" value={code} onChange={e => setCode(e.target.value.replace(/\D/g, '').slice(0, 6))} type="text" inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} required placeholder="6-digit code" />
      </label>
      <button className={primary} disabled={actionBlocked || code.length !== 6} type="submit">{busy ? <>
      <Spinner small /> Checking…</> : <>Verify courier code <ArrowRightIcon size={16} />
      </>}
      </button>
      </form>}{(canRequest || wait > 0) && <button disabled={actionBlocked || wait > 0 || !canRequest} className={`${canVerify ? secondary : primary} mt-4`} onClick={() => void act('otp/request', {})}>{busy && busyAction === 'otp/request' ? <>
      <Spinner small /> Requesting code…</> : wait > 0 ? `Request another code in ${wait}s` : canVerify ? 'Request another courier code' : 'Send courier verification code'}
      </button>}<p className="mt-4 text-xs leading-relaxed text-text-muted">Keep this page open while you enter the code. After verification, we arrange the courier here automatically.</p>
      </div>}
    </>}
    <p className="flex items-center justify-center gap-1.5 text-center text-[11px] text-text-muted">
      <LockIcon size={12} /> Private collection link · secure courier verification</p>
  </section>;
}
