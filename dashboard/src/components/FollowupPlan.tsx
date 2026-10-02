import { useId } from 'react';
import { Clock3, X } from 'lucide-react';
import type { PilotFollowup } from '../services/agentPilotApi';
import { followupTime, followupPending, orderedFollowups } from '../utils/followups';

const readable = (value: string) => value.replaceAll('_', ' ');
const cancellable = (item: PilotFollowup) => followupPending(item) && !item.attempted_at && !item.accepted_at && !item.delivered_at && !item.read_at;
const purposeLabels: Record<string, string> = {
  silent_welcome: 'Reconnect after greeting', consideration: 'Help with their decision',
  payment_help: 'Help complete payment',
};
const purpose = (item: PilotFollowup) => item.purpose ? purposeLabels[item.purpose] || readable(item.purpose) : 'Customer follow-up';

function state(item: PilotFollowup) {
  if (item.read_at) return { label: 'Read', tone: 'bg-emerald-50 text-emerald-700', at: item.read_at };
  if (item.delivered_at) return { label: 'Delivered', tone: 'bg-emerald-50 text-emerald-700', at: item.delivered_at };
  if (item.terminal_reason === 'provider_delivery_failed') return { label: 'Not delivered', tone: 'bg-amber-50 text-amber-800', at: null };
  if (['failed', 'unknown'].includes(item.status)) return { label: item.status === 'unknown' ? 'Delivery uncertain' : 'Not delivered', tone: 'bg-amber-50 text-amber-800', at: null };
  if (item.accepted_at || item.status === 'sent') return { label: item.accepted_at ? 'Accepted · delivery unconfirmed' : 'Sent · delivery unconfirmed', tone: 'bg-slate-100 text-slate-600', at: item.accepted_at };
  const labels: Record<string, string> = { scheduled: 'Planned', queued: item.attempted_at ? 'Sending · awaiting result' : 'Preparing', needs_review: 'Needs review', skipped: 'Skipped', cancelled: 'Cancelled', expired: 'Window expired' };
  return { label: labels[item.status] || readable(item.status), tone: followupPending(item) ? 'bg-blue-50 text-blue-700' : 'bg-slate-100 text-slate-600', at: null };
}

function FollowupItem({ item, disabled, onCancel }: { item: PilotFollowup; disabled: boolean; onCancel?: (id: string) => void }) {
  const result = state(item);
  return <article data-followup-id={item.id} className="min-w-0 space-y-1.5">
    <div className="flex flex-wrap items-start justify-between gap-2">
      <p className="text-xs font-semibold text-slate-800">{purpose(item)}{item.step && item.step > 1 ? ` · step ${item.step}` : ''}</p>
      <span className={`rounded-full px-2 py-0.5 text-[11px] font-medium ${result.tone}`}>{result.label}</span>
    </div>
    <p className="text-[11px] text-slate-500">{result.at ? `${item.read_at ? 'Read' : item.delivered_at ? 'Delivered' : 'Accepted'} ${followupTime(result.at)}` : `${followupPending(item) ? 'Due' : 'Was due'} ${followupTime(item.due_at)}`} IST</p>
    {item.one_time && <p className="text-[10px] font-medium text-slate-500">One-time outreach · chat ownership stays unchanged</p>}
    {item.reason && <p className="whitespace-pre-wrap break-words text-xs leading-relaxed text-slate-600">{item.reason}</p>}
    {item.terminal_reason && <p className="break-words text-xs text-slate-500">Reason: {readable(item.terminal_reason)}</p>}
    {item.expires_at && followupPending(item) && <p className="text-[10px] text-slate-400">Send window ends {followupTime(item.expires_at)} IST</p>}
    {onCancel && cancellable(item) && <button type="button" disabled={disabled} onClick={() => onCancel(item.id)} className="inline-flex items-center gap-1 rounded text-xs font-medium text-slate-500 hover:text-red-700 focus-visible:outline focus-visible:outline-2 focus-visible:outline-indigo-500 disabled:cursor-not-allowed disabled:opacity-40"><X size={12} />Cancel follow-up</button>}
  </article>;
}

export default function FollowupPlan({ items, disabled = false, onCancel }: { items?: PilotFollowup[]; disabled?: boolean; onCancel?: (id: string) => void }) {
  const titleId = useId();
  if (!items?.length) return null;
  const [first, ...rest] = orderedFollowups(items);
  return <section aria-labelledby={titleId} className="rounded-xl border border-blue-100 bg-blue-50/30 p-3">
    <h3 id={titleId} className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-slate-800"><Clock3 size={14} className="text-blue-600" />Follow-up plan</h3>
    <FollowupItem item={first} disabled={disabled} onCancel={onCancel} />
    {rest.length > 0 && <details className="mt-3 border-t border-blue-100 pt-2"><summary className="cursor-pointer text-[11px] font-medium text-slate-500">Other follow-ups ({rest.length})</summary><div className="mt-3 space-y-3 divide-y divide-blue-100 [&>article+article]:pt-3">{rest.map(item => <FollowupItem key={item.id} item={item} disabled={disabled} onCancel={onCancel} />)}</div></details>}
  </section>;
}
