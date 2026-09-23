import { useCallback, useEffect, useState } from 'react';
import { ArrowUpRight, Check, CheckCircle2, Copy, Loader2, MessageCircle, QrCode, ShieldCheck } from 'lucide-react';
import { apiUrl } from '../config';
import './UpiCheckout.css';

type Checkout = {
  order_number: string; brand_name: string; brand_slug?: string; amount: string; order_total: string;
  paid: string; balance: string; recipient_name: string; upi_id: string;
  status: string; expires_at: string; verified_at: string | null;
  upi_uri: string | null; whatsapp_url: string; support_url: string;
};
const money = (v: string) => new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 2 }).format(Number(v));
const messages: Record<string, [string, string]> = {
  open: ['Payment details need refreshing', 'Please retry above before paying.'],
  refunded: ['This order has been refunded', 'Please contact our team for details about your refund. Do not pay using this link.'],
  reported: ['Awaiting payment verification', 'Please share your screenshot on WhatsApp. Our team will check the receiving account and confirm your payment here. Please do not pay again.'],
  confirmed: ['Payment confirmed', 'Our team has verified your payment. Thank you for choosing us.'],
  expired: ['This payment link has expired', 'If you have already paid, share your screenshot below. Otherwise, ask our team for a fresh payment link.'],
  cancelled: ['This payment link is closed', 'Please contact our team for help. If you have already paid, share your screenshot with them before making another payment.'],
  superseded: ['Your payment details have changed', 'Please contact our team for an updated link. If you have already paid, share your screenshot before making another payment.'],
  unavailable: ['Payments are paused on this link', 'Please contact our team for help before making a payment.'],
};

export default function UpiCheckout() {
  const token = window.location.pathname.split('/')[2] || '';
  const endpoint = new URL(`/api/v1/upi/${encodeURIComponent(token)}`, apiUrl).toString();
  const [data, setData] = useState<Checkout | null>(null);
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);
  const [showQr, setShowQr] = useState(false);
  const [qrError, setQrError] = useState(false);
  const [copied, setCopied] = useState(false);
  const [launched, setLaunched] = useState(false);
  const load = useCallback(async () => {
    try {
      const res = await fetch(endpoint, { credentials: 'omit', cache: 'no-store' });
      if (!res.ok) throw Error(res.status === 404 ? 'This payment link could not be found. Please ask our team for a new link.' : 'Unable to check this payment right now. Please retry.');
      setData(await res.json()); setError('');
    } catch (e) { setError(e instanceof Error ? e.message : 'Unable to connect. Please retry.'); }
  }, [endpoint]);
  useEffect(() => {
    document.title = 'Complete your payment';
    let meta = document.querySelector('meta[name="referrer"]');
    if (!meta) { meta = document.createElement('meta'); meta.setAttribute('name', 'referrer'); document.head.appendChild(meta); }
    meta.setAttribute('content', 'no-referrer');
    void load();
    const refresh = () => { if (!document.hidden) void load(); };
    const timer = window.setInterval(refresh, 30000);
    window.addEventListener('focus', refresh); document.addEventListener('visibilitychange', refresh);
    return () => { clearInterval(timer); window.removeEventListener('focus', refresh); document.removeEventListener('visibilitychange', refresh); };
  }, [load]);
  useEffect(() => { if (data) document.title = `${data.brand_name} · Payment ${data.order_number}`; }, [data]);
  const report = async () => {
    if (busy) return;
    setBusy(true); setError('');
    try {
      const res = await fetch(`${endpoint}/reported`, { method: 'POST', credentials: 'omit' });
      if (!res.ok) throw Error('Unable to update this request. Refresh the page or contact our team.');
      await load();
    } catch (e) { setError(e instanceof Error ? e.message : 'Please retry.'); }
    finally { setBusy(false); }
  };
  const copy = async () => {
    try { await navigator.clipboard.writeText(data!.upi_id); setCopied(true); setTimeout(() => setCopied(false), 2000); }
    catch { setError('Copy is unavailable in this browser. Select and copy the UPI ID shown below.'); }
  };
  const open = data?.status === 'open' && !error;
  const confirmed = data?.status === 'confirmed';
  return <main className="upi-checkout">
    <header className="upi-brand"><span className="upi-monogram">{data?.brand_slug === 'carboncraft' ? <img src="/brands/carboncraft.png" alt="" width="43" height="46" /> : data?.brand_name?.slice(0, 1) || 'C'}</span><span>{data?.brand_name || 'Payment'}<small>ORDER PAYMENTS</small></span></header>
    <div className="upi-layout">
      <section className="upi-intro">
        <span className="upi-eyebrow">A LITTLE CLOSER TO YOUR ORDER</span>
        <h1>{confirmed ? <>All set.<br /><em>Thank you.</em></> : <>One simple step.<br /><em>Beautifully done.</em></>}</h1>
        <p>Complete your payment with your preferred UPI app. Our team takes care of the rest.</p>
        <ol className="upi-steps">
          <li><span>01</span><div><strong>Pay your way</strong><p>Open your UPI app or scan the QR code.</p></div></li>
          <li><span>02</span><div><strong>Share your screenshot</strong><p>Send your payment screenshot on WhatsApp.</p></div></li>
          <li><span>03</span><div><strong>We confirm it</strong><p>Our team verifies the payment against your order.</p></div></li>
        </ol>
        <div className="upi-trust"><ShieldCheck size={18} /> Your UPI PIN stays in your payment app.</div>
      </section>
      <section className="upi-card" aria-label="Payment details">
        {!data && !error && <div className="upi-empty"><Loader2 className="animate-spin" /> Loading your payment details…</div>}
        {error && <div role="alert" className="upi-error">{error} <button onClick={() => void load()}>Retry</button></div>}
        {data && <>
          <div className="upi-card-top"><span>ORDER #{data.order_number}</span><span className={`upi-pill ${confirmed ? 'is-confirmed' : ''}`}>{confirmed ? 'Verified' : 'Direct UPI'}</span></div>
          <p className="upi-amount-label">{confirmed ? 'Payment received' : 'Requested payment'}</p>
          <div className="upi-amount">{money(data.amount)}</div>
          <div className="upi-totals"><span>Order total <b>{money(data.order_total)}</b></span><span>Confirmed payments <b>{money(data.paid)}</b></span><span>Remaining balance <b>{money(data.balance)}</b></span></div>
          {open ? <>
            <div className="upi-recipient"><span>PAYING TO</span><strong>{data.recipient_name}</strong><small>Check this name in your UPI app before paying.</small></div>
            <a className="upi-primary" href={data.upi_uri!} onClick={e => { if (error) { e.preventDefault(); return; } setLaunched(true); }}>Pay with UPI <ArrowUpRight size={19} /></a>
            <p className="upi-hint">Opens a supported UPI app on your phone.</p>
            {launched && <p className="upi-note">After paying, return to this page and choose “I’ve paid”. If your app did not open, use the QR code or copy the UPI ID below.</p>}
            <div className="upi-alternatives"><button onClick={() => { setQrError(false); setShowQr(!showQr); }}><QrCode size={17} />{showQr ? 'Hide QR code' : 'Show QR code'}</button><button onClick={() => void copy()}>{copied ? <Check size={17} /> : <Copy size={17} />}{copied ? 'Copied' : 'Copy UPI ID'}</button></div>
            {showQr && <div className="upi-qr">{qrError ? <p>QR unavailable. Refresh this page or copy the UPI ID.</p> : <img src={`${endpoint}/qr`} alt={`UPI QR for ${money(data.amount)} to ${data.recipient_name}`} width="224" height="224" onError={() => setQrError(true)} />}<p>Scan with a UPI app on another device.</p></div>}
            <p className="upi-id">{data.upi_id}</p>
            <div className="upi-divider" />
            <button className="upi-secondary" disabled={busy || !!error} onClick={() => void report()}>{busy ? <Loader2 size={17} className="animate-spin" /> : <MessageCircle size={18} />} I’ve paid — share screenshot</button>
            <p className="upi-hint">Payment will be confirmed after our team checks it.</p>
          </> : <div className={`upi-status ${confirmed ? 'is-confirmed' : ''}`} role="status">
            {confirmed && <CheckCircle2 size={34} />}
            <h2>{messages[data.status]?.[0] || 'Please contact our team'}</h2><p>{messages[data.status]?.[1]}</p>
            {data.status === 'reported' && <><a className="upi-primary" href={data.whatsapp_url} rel="noreferrer"><MessageCircle size={18} /> Share screenshot on WhatsApp</a><p className="upi-hint">WhatsApp opens with your order details. Attach your screenshot and tap Send.</p></>}
            {data.status === 'expired' && <button className="upi-secondary" disabled={busy} onClick={() => void report()}>I already paid — share screenshot</button>}
            {confirmed && data.verified_at && <p className="upi-hint">Verified {new Date(data.verified_at).toLocaleString('en-IN', { timeZone: 'Asia/Kolkata' })} IST</p>}
          </div>}
          <footer className="upi-card-footer">Need a hand? <a href={data.support_url} rel="noreferrer">Chat with us <ArrowUpRight size={12} /></a></footer>
        </>}
      </section>
    </div>
    <footer className="upi-page-footer">{data?.brand_name || 'Order payments'} · Thoughtfully made. Personally supported.</footer>
  </main>;
}
