import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { createForwardPickupTrial, downloadForwardPickupLabel, getForwardPickups, type ForwardPickupIntent } from '../services/agentPilotApi';
import { useAuth } from '../contexts/AuthContext';

const forwardPickupLabels: Record<string, string> = {
  awaiting_confirmation: 'Customer confirmation needed', awaiting_code: 'Customer courier OTP needed',
  queued: 'Queued', processing: 'Booking in progress', booking: 'Booking in progress',
  session_required: 'Reconnect seller account', needs_review: 'Staff review needed',
  awaiting_otp: 'Customer courier OTP needed', verification_rejected: 'Customer courier code rejected',
  verification_queue: 'Courier verification queued', verification_unknown: 'Checking verification outcome',
  login_required: 'Reconnect seller account', review_unknown: 'Reconciling courier response',
  review_required: 'Staff review needed', completed: 'Delivered to workshop', cancelled: 'Collection request closed',
  pickup_scheduled: 'Pickup scheduled', collected: 'Collected', in_transit: 'Travelling to workshop', workshop_delivered: 'Delivered to workshop',
};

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
    {intent.awb && <p className="mt-2 text-sm">AWB: <strong className="font-mono">{intent.awb}</strong></p>}
    {intent.courier && <p className="mt-1 text-sm">{intent.courier}</p>}
    {intent.pickup_date && <p className="mt-1 text-sm">Pickup date: {intent.pickup_date}</p>}
    <div className="mt-3 flex flex-wrap gap-4 text-sm font-semibold">
      {customerUrl && <a href={customerUrl} target="_blank" rel="noopener noreferrer" className="text-primary-700 underline">Open collection form</a>}
      {intent.label_ready && <button disabled={downloading} className="text-primary-700 underline disabled:opacity-50" onClick={() => void download()}>{downloading ? 'Downloading…' : 'Download collection label'}</button>}
    </div>
    {labelError && <p role="alert" className="mt-2 text-sm text-red-700">Could not download the label. Refresh the pickup status before retrying.</p>}
  </div>;
}

export default function ForwardPickupPilot() {
  const { isAdmin } = useAuth();
  const client = useQueryClient();
  const query = useQuery({ queryKey: ['forward-pickups'], queryFn: getForwardPickups, enabled: isAdmin, refetchInterval: 10000 });
  const mutation = useMutation({ mutationFn: createForwardPickupTrial, onSuccess: () => { client.invalidateQueries({ queryKey: ['forward-pickups'] }); } });
  const [copied, setCopied] = useState(false);
  const trial = query.data?.intents.find(intent => intent.purpose === 'founder_trial' || !intent.order_number && intent.trial_url);
  const url = mutation.data?.url || trial?.trial_url || trial?.customer_url;
  if (!isAdmin) return null;
  return <section className="rounded-2xl border border-blue-200 bg-white p-4 sm:p-6" aria-label="Forward pickup trial">
    <h2 className="text-base font-semibold text-gray-900">Automated card collection · trial</h2>
    <p className="mt-1 text-sm text-gray-600">Customer address → Nashik workshop using forward couriers. The trial form can create a real collection after address and readiness confirmation.</p>
    {query.data && <p className="mt-2 text-xs text-gray-500">{query.data.enabled ? 'Automation enabled' : 'Invited trial only · automatic rollout disabled'}{query.data.seller_session && ` · Seller session: ${query.data.seller_session.state.replaceAll('_', ' ')}`}</p>}
    {query.isError && <p role="alert" className="mt-3 text-sm text-red-700">Could not load the pickup trial. <button className="underline" onClick={() => void query.refetch()}>Retry</button></p>}
    {!url && query.data && <button disabled={mutation.isPending || query.isError || query.isFetching} onClick={() => mutation.mutate()} className="mt-4 rounded-lg bg-primary-600 px-4 py-2 text-sm font-semibold text-white disabled:opacity-50">{mutation.isPending ? 'Preparing form…' : 'Create invited test form'}</button>}
    {mutation.isError && <p role="alert" className="mt-3 text-sm text-red-700">Could not create the trial form. Refresh the list before trying again.</p>}
    {url && <div className="mt-4 rounded-lg bg-gray-50 p-3"><a href={url} target="_blank" rel="noopener noreferrer" className="break-all text-sm text-primary-700 underline">Open invited collection form</a><button className="ml-4 text-sm font-semibold underline" onClick={async () => { try { await navigator.clipboard.writeText(url); setCopied(true); } catch { setCopied(false); } }}>{copied ? 'Link copied' : 'Copy link'}</button></div>}
    {query.data?.intents.map(intent => <div key={intent.id} className="mt-4">{intent.order_number && <p className="text-sm font-semibold">{intent.order_number}</p>}<ForwardPickupSummary intent={intent} /></div>)}
  </section>;
}
