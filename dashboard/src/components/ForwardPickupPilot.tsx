import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { createForwardPickupTrial, downloadForwardPickupLabel, getForwardPickups, recordForwardPickupReceipt, type ForwardPickupIntent } from '../services/agentPilotApi';
import { useAuth } from '../contexts/AuthContext';
import { forwardPickupLabels, pickupDate, pickupValidationMessages } from '../services/forwardPickupDisplay';

export function ForwardPickupSummary({ intent }: { intent: ForwardPickupIntent }) {
  const [labelError, setLabelError] = useState(false);
  const [downloading, setDownloading] = useState(false);
  async function download() {
    setDownloading(true); setLabelError(false);
    try { await downloadForwardPickupLabel(intent.id); } catch { setLabelError(true); } finally { setDownloading(false); }
  }
  const customerUrl = intent.customer_url || intent.trial_url;
  return <div className="mt-3 rounded-xl border border-blue-100 bg-blue-50/50 p-4">
    <p className="font-semibold text-gray-900">Shiprocket · Customer to workshop</p>
    <p className="mt-1 text-sm text-gray-700">{forwardPickupLabels[intent.state] || 'Pickup status pending'}</p>
    {intent.message && <p className="mt-2 text-sm text-gray-600">{intent.message}</p>}
    {intent.failed_step && <p className="mt-2 text-sm text-amber-800">Step needing attention: {intent.failed_step.replaceAll('_', ' ')}</p>}
    {intent.awb && <p className="mt-2 text-sm">AWB: <strong className="break-all font-mono">{intent.awb}</strong></p>}
    {intent.courier && <p className="mt-1 text-sm">{intent.courier}</p>}
    {intent.pickup_date && <p className="mt-1 text-sm">Pickup date: {intent.pickup_date}</p>}
    {intent.pickup_token && <p className="mt-1 break-all text-xs text-gray-500">Courier pickup reference: {intent.pickup_token}</p>}
    {intent.tracking_status && <p className="mt-2 text-sm text-gray-700">Carrier update: {intent.tracking_status}</p>}
    {intent.tracking_at && <p className="mt-1 text-xs text-gray-500">Tracking checked {pickupDate(intent.tracking_at)}</p>}
    {intent.workshop_received_at ? <p className="mt-2 text-sm font-semibold text-green-700">Workshop receipt confirmed · {pickupDate(intent.workshop_received_at)}{intent.workshop_receipt && ` · ${intent.workshop_receipt.card_count} cards received`}</p> : ['completed', 'workshop_delivered'].includes(intent.state) ? <p className="mt-2 text-sm text-amber-800">Physical receipt of the card has not been confirmed by the workshop.</p> : null}
    {intent.receipt_count_mismatch && <p className="mt-2 text-sm font-medium text-amber-800">Quantity needs review: {intent.workshop_receipt?.card_count} cards physically received; {intent.card_count} expected on the order.</p>}
    <div className="mt-3 flex flex-wrap gap-4 text-sm font-semibold">
      {customerUrl && <a href={customerUrl} target="_blank" rel="noopener noreferrer" className="text-primary-700 underline">Open collection form</a>}
      {intent.label_ready && <button disabled={downloading} className="text-primary-700 underline disabled:opacity-50" onClick={() => void download()}>{downloading ? 'Downloading…' : 'Download collection label'}</button>}
    </div>
    {labelError && <p role="alert" className="mt-2 text-sm text-red-700">Could not download the label. Refresh the pickup status before retrying.</p>}
    {!!intent.steps?.length && <details className="mt-4 border-t border-blue-100 pt-3"><summary className="cursor-pointer text-sm font-medium text-gray-700">Booking history</summary><ol className="mt-3 space-y-3">{intent.steps.map((step, index) => <li key={`${step.step}-${index}`} className="text-xs"><div className="flex flex-wrap justify-between gap-1"><span className="capitalize text-gray-700">{step.step.replaceAll('_', ' ')} · {step.state.replaceAll('_', ' ')}</span><span className="text-gray-500">{pickupDate(step.updated_at)}</span></div>{step.state === 'rejected' && pickupValidationMessages(step.validation?.fields).map(message => <p key={message} className="mt-1 text-amber-800">{message}</p>)}</li>)}</ol></details>}
    {!!intent.tracking_events?.length && <details className="mt-3 border-t border-blue-100 pt-3"><summary className="cursor-pointer text-sm font-medium text-gray-700">Courier tracking history</summary><ol className="mt-3 space-y-3">{intent.tracking_events.map((event, index) => <li key={`${event.status}-${event.recorded_at}-${index}`} className="text-xs"><p className="font-medium text-gray-700">{event.status}</p><p className="mt-1 text-gray-500">{event.provider_at ? 'Courier scan' : 'Update received'} · {pickupDate(event.provider_at || event.recorded_at)}</p></li>)}</ol></details>}
    {!!intent.notifications?.length && <div className="mt-3 border-t border-blue-100 pt-3"><p className="text-xs font-medium text-gray-700">Customer messages</p>{intent.notifications.map((notice, index) => <p key={`${notice.kind}-${index}`} className="mt-1 text-xs text-gray-600">{notice.kind.replaceAll('_', ' ')} · {(notice.delivery_status || notice.state).replaceAll('_', ' ')}{notice.reason && ` · ${notice.reason.replaceAll('_', ' ')}`}</p>)}</div>}
    {intent.can_record_receipt && <WorkshopReceiptForm intent={intent} />}
  </div>;
}

function WorkshopReceiptForm({ intent }: { intent: ForwardPickupIntent }) {
  const { isAdmin } = useAuth();
  const client = useQueryClient();
  const [open, setOpen] = useState(false);
  const [cards, setCards] = useState('');
  const [note, setNote] = useState('');
  const [confirmed, setConfirmed] = useState(false);
  const mutation = useMutation({ mutationFn: () => recordForwardPickupReceipt(intent.id, { physically_received: confirmed, card_count: Number(cards), note: note.trim() || undefined }), onSuccess: () => { setOpen(false); void client.invalidateQueries({ queryKey: ['forward-pickups'] }); void client.invalidateQueries({ queryKey: ['order', intent.order_id] }); } });
  if (!isAdmin) return null;
  const noteRequired = !['collected', 'in_transit', 'completed'].includes(intent.state);
  return <div className="mt-4 border-t border-blue-100 pt-3">{!open ? <button className="text-sm font-medium text-primary-700 underline" onClick={() => setOpen(true)}>Record physical workshop receipt</button> : <form className="space-y-3" onSubmit={e => { e.preventDefault(); if (confirmed && Number(cards) >= 1) mutation.mutate(); }}>
    <p className="text-xs text-gray-600">Record only after checking the original card at the workshop. This does not change production or finished-card delivery status.</p>
    <label className="block text-xs font-medium text-gray-700">Cards actually received<input value={cards} onChange={e => setCards(e.target.value)} required type="number" min={1} max={1000} step={1} className="mt-1 block w-full rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm" /></label>
    <label className="block text-xs font-medium text-gray-700">Receipt note{noteRequired ? ' (required: courier scan pending)' : ' (optional)'}<textarea value={note} onChange={e => setNote(e.target.value)} required={noteRequired} maxLength={500} rows={2} className="mt-1 block w-full rounded-lg border border-gray-300 bg-white px-3 py-2 text-sm" /></label>
    <label className="flex items-start gap-2 text-xs text-gray-700"><input type="checkbox" checked={confirmed} onChange={e => setConfirmed(e.target.checked)} required className="mt-0.5" />I have checked and physically received these original cards at the workshop.</label>
    {mutation.isError && <p role="alert" className="text-xs text-red-700">Receipt could not be saved. Refresh the collection to check whether it was already recorded before retrying.</p>}
    <div className="flex gap-3"><button disabled={!confirmed || !Number.isInteger(Number(cards)) || Number(cards) < 1 || Number(cards) > 1000 || (noteRequired && !note.trim()) || mutation.isPending} className="rounded-lg bg-primary-600 px-3 py-2 text-xs font-semibold text-white disabled:opacity-50">{mutation.isPending ? 'Recording…' : 'Confirm workshop receipt'}</button><button type="button" disabled={mutation.isPending} onClick={() => setOpen(false)} className="text-xs underline">Cancel</button></div>
  </form>}</div>;
}

export default function ForwardPickupPilot() {
  const { isAdmin } = useAuth();
  const client = useQueryClient();
  const query = useQuery({ queryKey: ['forward-pickups'], queryFn: () => getForwardPickups(), enabled: isAdmin, refetchInterval: 10000 });
  const mutation = useMutation({ mutationFn: createForwardPickupTrial, onSuccess: () => { client.invalidateQueries({ queryKey: ['forward-pickups'] }); } });
  const [copied, setCopied] = useState(false);
  const trial = query.data?.intents.find(intent => intent.purpose === 'founder_trial' || !intent.order_number && intent.trial_url);
  const url = mutation.data?.url || trial?.trial_url || trial?.customer_url;
  if (!isAdmin) return null;
  return <section className="rounded-2xl border border-blue-200 bg-white p-4 sm:p-6" aria-label="Forward pickup trial">
    <h2 className="text-base font-semibold text-gray-900">Automated card collection · trial</h2>
    <p className="mt-1 text-sm text-gray-600">Customer address → Nashik workshop using forward couriers. The trial form can create a real collection after address and readiness confirmation.</p>
    {query.data && <p className="mt-2 text-xs text-gray-500">{query.data.enabled ? 'Automation enabled' : query.data.mode === 'order_pilot' ? 'One paid-order pilot configured · wider automatic rollout disabled' : 'Invited trial only · automatic rollout disabled'}{query.data.seller_session && ` · Seller session: ${query.data.seller_session.state.replaceAll('_', ' ')}`}</p>}
    {query.isError && <p role="alert" className="mt-3 text-sm text-red-700">Could not load the pickup trial. <button className="underline" onClick={() => void query.refetch()}>Retry</button></p>}
    {!url && query.data && <button disabled={mutation.isPending || query.isError || query.isFetching} onClick={() => mutation.mutate()} className="mt-4 rounded-lg bg-primary-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">{mutation.isPending ? 'Preparing form…' : 'Create invited test form'}</button>}
    {mutation.isError && <p role="alert" className="mt-3 text-sm text-red-700">Could not create the trial form. Refresh the list before trying again.</p>}
    {url && <div className="mt-4 rounded-lg bg-gray-50 p-3"><a href={url} target="_blank" rel="noopener noreferrer" className="break-all text-sm text-primary-700 underline">Open invited collection form</a><button className="ml-4 text-sm font-semibold underline" onClick={async () => { try { await navigator.clipboard.writeText(url); setCopied(true); } catch { setCopied(false); } }}>{copied ? 'Link copied' : 'Copy link'}</button></div>}
    {query.data?.intents.map(intent => <div key={intent.id} className="mt-4">{intent.order_number && <p className="text-sm font-semibold">{intent.order_number}</p>}<ForwardPickupSummary intent={intent} /></div>)}
  </section>;
}
