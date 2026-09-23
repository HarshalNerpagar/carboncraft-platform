import { useState } from 'react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { Link2, Loader2, Settings2 } from 'lucide-react';
import api from '../../services/api';
import { useAuth } from '../../contexts/AuthContext';

type RequestRow = { id: string; token: string; amount: string; status: string; upi_id: string; recipient_name: string; bank_reference?: string };
type Requests = { brand_id: string | null; balance: string; enabled: boolean; items: RequestRow[] };
type Profile = { upi_id: string; recipient_name: string; account_type: string; whatsapp_number: string; enabled: boolean; configured?: boolean };
const blank: Profile = { upi_id: '', recipient_name: '', account_type: 'personal', whatsapp_number: '', enabled: false };
const inputClass = 'w-full rounded-lg border border-gray-200 p-2 text-sm';
const statusLabels: Record<string, string> = { open: 'Awaiting payment', reported: 'Customer says paid — check screenshot and bank', confirmed: 'Payment confirmed', cancelled: 'Closed', expired: 'Expired', superseded: 'Balance or recipient changed', unavailable: 'Unavailable' };

export default function UpiPaymentPanel({ orderId, orderNumber }: { orderId: string; orderNumber: string }) {
  const { isAdmin, agent } = useAuth();
  const queryClient = useQueryClient();
  const [amount, setAmount] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [profile, setProfile] = useState<Profile | null>(null);
  const [verify, setVerify] = useState<RequestRow | null>(null);
  const [reference, setReference] = useState('');
  const [received, setReceived] = useState('');
  const [checked, setChecked] = useState(false);
  const [closing, setClosing] = useState<string | null>(null);
  const [share, setShare] = useState<RequestRow | null>(null);
  const query = useQuery({ queryKey: ['upi-requests', orderId], queryFn: async () => (await api.get<Requests>('/upi/requests', { params: { order_id: orderId } })).data, refetchInterval: 30000 });
  const data = query.data;
  const refresh = async () => {
    await queryClient.invalidateQueries({ queryKey: ['upi-requests', orderId] });
    await queryClient.invalidateQueries({ queryKey: ['orders'] });
    await queryClient.invalidateQueries({ queryKey: ['order'] });
    await queryClient.invalidateQueries({ queryKey: ['customer'] });
    await queryClient.invalidateQueries({ queryKey: ['payments'] });
    await queryClient.invalidateQueries({ queryKey: ['dashboard', 'orders', 'stats'] });
  };
  const run = async (action: () => Promise<void>) => {
    if (busy) return;
    setBusy(true); setError(''); setNotice('');
    try { await action(); }
    catch (e: unknown) { const detail = (e as {response?: {data?: {detail?: unknown}}}).response?.data?.detail; setError(typeof detail === 'string' ? detail : 'Could not complete this action. Check the details and retry.'); }
    finally { setBusy(false); }
  };
  const url = (row: RequestRow) => `${window.location.origin}/pay/${row.token}`;
  const text = (row: RequestRow) => `Please complete your payment of ₹${row.amount} for order ${orderNumber}.\n\n${url(row)}\n\nAfter paying, share your screenshot on WhatsApp for verification.`;
  if (query.isLoading) return <p className="text-xs text-gray-400">Loading payment links…</p>;
  if (query.isError) return <button className="text-xs text-red-600" onClick={() => void query.refetch()}>Payment links unavailable. Retry</button>;
  return <div className="mt-3 rounded-xl border border-gray-200 bg-white p-3 space-y-3" aria-label="Direct UPI payments">
    <div className="flex items-center justify-between gap-2"><h3 className="text-sm font-semibold flex gap-2 items-center"><Link2 size={15} /> UPI payment link</h3>{isAdmin && data?.brand_id && <button aria-label="Configure UPI payments" title="Configure UPI payments" disabled={busy} onClick={() => void run(async () => { const res = await api.get(`/upi/profiles/${data.brand_id}`); setProfile(res.data.configured ? res.data : { ...blank }); })}><Settings2 size={15} /></button>}</div>
    {error && <p role="alert" className="text-xs text-red-700">{error}</p>}
    {notice && <p role="status" className="text-xs text-green-700">{notice}</p>}
    {profile && <form className="space-y-2" onSubmit={e => { e.preventDefault(); void run(async () => { await api.put(`/upi/profiles/${data!.brand_id}`, profile); setProfile(null); await refresh(); setNotice('UPI payment settings saved.'); }); }}>
      <p className="text-xs text-gray-500">These receiving details apply to this brand. Existing links retain their original recipient and are disabled if it changes.</p>
      <label className="block text-xs">Receiving UPI ID<input required className={inputClass} value={profile.upi_id} onChange={e => setProfile({ ...profile, upi_id: e.target.value })} /></label>
      <label className="block text-xs">Recipient name in UPI app<input required className={inputClass} value={profile.recipient_name} onChange={e => setProfile({ ...profile, recipient_name: e.target.value })} /></label>
      <label className="block text-xs">Account type<select className={inputClass} value={profile.account_type} onChange={e => setProfile({ ...profile, account_type: e.target.value })}><option value="personal">Personal</option><option value="merchant">Merchant / business</option></select></label>
      <label className="block text-xs">WhatsApp for screenshots (country code, digits only)<input required pattern="[1-9][0-9]{7,14}" className={inputClass} value={profile.whatsapp_number} onChange={e => setProfile({ ...profile, whatsapp_number: e.target.value })} /></label>
      <label className="flex gap-2 text-xs"><input type="checkbox" checked={profile.enabled} onChange={e => setProfile({ ...profile, enabled: e.target.checked })} /> Enable payment links</label>
      <div className="flex gap-3"><button disabled={busy} className="text-sm text-blue-700">Save settings</button><button type="button" onClick={() => setProfile(null)} className="text-sm text-gray-500">Cancel</button></div>
    </form>}
    {!data?.enabled && !profile && <p className="text-xs text-gray-500">UPI links are not enabled for this brand.{isAdmin ? ' Use the settings button to configure them.' : ' Ask an admin to configure them.'}</p>}
    {data?.enabled && Number(data.balance) > 0 && agent?.role !== 'viewer' && <form className="flex gap-2" onSubmit={e => { e.preventDefault(); void run(async () => { const res = await api.post<RequestRow>('/upi/requests', { order_id: orderId, amount: amount || data.balance }); setShare(res.data); await refresh(); }); }}>
      <label className="min-w-0 flex-1 text-xs">Amount (₹)<input aria-label="UPI payment amount" type="number" min="0.01" max={data.balance} step="0.01" required className={inputClass} value={amount || data.balance} onChange={e => setAmount(e.target.value)} /></label>
      <button disabled={busy} className="self-end rounded-lg bg-blue-600 px-3 py-2 text-xs text-white">{busy ? <Loader2 size={16} className="animate-spin" /> : 'Create link'}</button>
    </form>}
    {share && <div className="space-y-2 bg-gray-50 p-2 rounded-lg"><p className="text-xs">Copy this message into the customer’s chat:</p><textarea aria-label="Payment link message" readOnly value={text(share)} className={`${inputClass} h-32`} /><div className="flex gap-3 text-xs"><button onClick={() => void run(async () => { await navigator.clipboard.writeText(text(share)); setNotice('Copied. Paste into the customer’s chat.'); })}>Copy message</button><a href={url(share)} target="_blank" rel="noreferrer">Preview checkout</a><button onClick={() => setShare(null)}>Close</button></div></div>}
    {data?.items.map(row => <div key={row.id} className="border-t pt-2 space-y-1 text-xs">
      <div className="flex justify-between gap-2"><strong>₹{row.amount}</strong><span className={row.status === 'confirmed' ? 'text-green-700' : 'text-gray-500'}>{statusLabels[row.status] || row.status}</span></div>
      <p className="text-gray-500 break-all">{row.recipient_name} · {row.upi_id}</p>
      <p className="text-gray-400">Reference {row.id.slice(0, 8)}{row.bank_reference ? ` · UTR ${row.bank_reference}` : ''}</p>
      <div className="flex flex-wrap gap-3 text-blue-700">
        {row.status === 'open' && <button onClick={() => setShare(row)}>Copy / preview link</button>}
        {isAdmin && !['confirmed', 'cancelled', 'unavailable', 'superseded'].includes(row.status) && <button onClick={() => { setVerify(row); setReference(''); setReceived(''); setChecked(false); }}>Verify receipt</button>}
        {agent?.role !== 'viewer' && !['confirmed', 'cancelled'].includes(row.status) && <button onClick={() => setClosing(row.id)}>Close link</button>}
      </div>
      {closing === row.id && <div className="bg-amber-50 p-2 rounded"><p>Close this link? Check for any payment already received first.</p><button disabled={busy} className="text-red-700 mr-4 mt-2" onClick={() => void run(async () => { await api.post(`/upi/requests/${row.id}/cancel`); setClosing(null); if (share?.id === row.id) setShare(null); await refresh(); })}>Close payment link</button><button onClick={() => setClosing(null)}>Keep link</button></div>}
    </div>)}
    {verify && <form className="space-y-2 rounded-lg bg-amber-50 p-3" onSubmit={e => { e.preventDefault(); if (!checked) return; void run(async () => { await api.post(`/upi/requests/${verify.id}/verify`, { bank_reference: reference, received_amount: received }); setVerify(null); await refresh(); setNotice('Receipt verified and order balance updated.'); }); }}>
      <p className="text-xs font-medium">Verify ₹{verify.amount} received for reference {verify.id.slice(0, 8)}</p>
      <label className="block text-xs">12-digit UPI reference (UTR)<input required pattern="[0-9]{12}" inputMode="numeric" maxLength={12} className={inputClass} value={reference} onChange={e => setReference(e.target.value)} /></label>
      <label className="block text-xs">Amount actually received (₹)<input required type="number" step="0.01" min="0.01" className={inputClass} value={received} onChange={e => setReceived(e.target.value)} /></label>
      <label className="flex gap-2 text-xs"><input required type="checkbox" checked={checked} onChange={e => setChecked(e.target.checked)} /> I checked the receiving account and matched this payment to this order.</label>
      <div className="flex gap-3 text-xs"><button disabled={busy || !checked} className="text-green-800 font-semibold disabled:opacity-40">Confirm payment received</button><button type="button" onClick={() => setVerify(null)}>Cancel</button></div>
    </form>}
  </div>;
}
