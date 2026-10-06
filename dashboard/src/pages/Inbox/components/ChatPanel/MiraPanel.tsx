import { useId, useRef, useState } from 'react';
import { Dialog, DialogBackdrop, DialogPanel } from '@headlessui/react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowUp, Check, Clock3, LockKeyhole, Pause, Play, Sparkles, X } from 'lucide-react';
import { isAxiosError } from 'axios';
import { useMediaQuery } from '../../../../hooks/useMediaQuery';
import { miraApi } from '../../../../services/miraApi';
import type { MiraOverview } from '../../../../services/miraApi';
import { cancelPilotFollowup } from '../../../../services/agentPilotApi';
import FollowupPlan from '../../../../components/FollowupPlan';
import { followupTime, nextFollowup } from '../../../../utils/followups';
import MiraEntryCard from './MiraEntryCard';
import MiraTimeline from './MiraTimeline';
import MiraTextarea from './MiraTextarea';
import MiraHandlingNotice from './MiraHandlingNotice';

const when = (date: string | null) => date ? new Date(date).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : 'No reply yet';
function errorText(error: unknown) {
  if (isAxiosError(error)) {
    const detail = error.response?.data?.detail;
    if (typeof detail === 'string') return detail;
    if (error.response?.status === 422) return 'Some task details were not accepted. Review the required fields before trying again.';
    return 'The server could not confirm the result. Check the saved task status below before trying again.';
  }
  return 'Could not reach the server. Your instruction has not been confirmed.';
}
const smallButton = 'rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40';

function TaskCard({ task, disabled, onResolve }: { task: MiraOverview['tasks'][number]; disabled: boolean; onResolve: (id: string, text: string) => Promise<void> }) {
  const [expanded, setExpanded] = useState(false);
  const [outcome, setOutcome] = useState('');
  return <div className="rounded-xl border border-amber-200 bg-amber-50/60 p-3">
    <p className="text-sm font-medium text-slate-800">{task.title}</p><p className="mt-1 text-xs leading-relaxed text-slate-600">{task.summary}</p>
    {!expanded ? <button disabled={disabled} onClick={() => setExpanded(true)} className="mt-2 text-xs font-semibold text-amber-800 disabled:opacity-40">Record outcome</button> : <div className="mt-2 space-y-2"><textarea aria-label={`Outcome for ${task.title}`} maxLength={1000} rows={2} value={outcome} onChange={e => setOutcome(e.target.value)} placeholder="What did the team actually do or confirm?" className="w-full rounded-lg border border-amber-200 bg-white p-2 text-xs" /><p className="text-[11px] text-amber-900">Saves the outcome for Mira. No customer message is sent and the current handler is unchanged.</p><button disabled={disabled || outcome.trim().length < 5} onClick={() => onResolve(task.id, outcome)} className={smallButton}>Save outcome</button></div>}
  </div>;
}

export default function MiraPanel({ conversationId, customerName, onClose }: { conversationId: string; customerName: string; onClose: () => void }) {
  const queryClient = useQueryClient();
  const docked = useMediaQuery('(min-width: 1280px)');
  const mobile = useMediaQuery('(max-width: 767px)');
  const titleId = useId();
  const [tab, setTab] = useState<'work' | 'overview'>('work');
  const [mode, setMode] = useState<'draft' | 'guidance' | 'task'>('draft');
  const [instruction, setInstruction] = useState('');
  const [followVersion, setFollowVersion] = useState(0);
  const [busy, setBusy] = useState(false);
  const inFlight = useRef(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [holdEditing, setHoldEditing] = useState(false);
  const [holdReason, setHoldReason] = useState('');
  const requestKey = useRef<{ kind: string; text: string; key: string } | null>(null);
  const query = useQuery({ queryKey: ['mira', conversationId], queryFn: () => miraApi.overview(conversationId), retry: false, refetchInterval: q => q.state.data?.entries.some(e => ['queued', 'running', 'sending', 'executing', 'eng_queued', 'eng_working', 'eng_release', 'eng_deploying'].includes(e.status)) ? 3000 : 15000 });
  const data = query.data;
  const tasks = data?.tasks.filter(t => ['open', 'in_progress'].includes(t.status)) || [];
  const drafts = [...(data?.entries || [])].filter(e => ['draft', 'design'].includes(e.kind)).sort((a, b) => a.created_at.localeCompare(b.created_at) || a.id.localeCompare(b.id));
  // Only the latest attempt for an instruction needs action; older attempts remain in the timeline.
  const latestRequests = new Map(drafts.map(e => [e.content.trim(), e]));
  const pendingInputs = [...latestRequests.values()].filter(e => ['needs_information', 'capability_missing'].includes(e.status));
  const updateRequired = data?.review_contract?.compatible === false;
  const disabled = busy || !data?.can_edit || query.isError || updateRequired;
  const plannedFollowup = nextFollowup(data?.followups);
  const active = data?.owner === 'pilot' && data?.status === 'active';
  const operationHeld = !!data?.operation_pending;
  const continueAvailable = data?.continue_available ?? (!!data?.runtime_ready && data.status !== 'stopped' && !operationHeld && (data.handling?.mode !== 'blocked' || !!data.reply_recovery_available));
  const continueBlockedReason = data?.continue_blocked_reason
    || (data?.status === 'stopped' ? 'This customer has opted out.'
      : !data?.runtime_ready ? 'Mira’s subscription worker is unavailable. Your team can continue manually.'
      : operationHeld ? data?.operation_blocked_reason || 'A reviewed customer action is in progress. Wait for its result before continuing.'
      : data?.handling?.mode === 'blocked' ? 'Review the handling issue shown above before continuing with Mira.'
      : 'Mira cannot continue in this chat yet. Refresh to check the current reason.');
  async function refresh() {
    await Promise.all([queryClient.invalidateQueries({ queryKey: ['mira', conversationId] }), queryClient.invalidateQueries({ queryKey: ['customer-pilot'] }), queryClient.invalidateQueries({ queryKey: ['conversation', conversationId] }), queryClient.invalidateQueries({ queryKey: ['infinite-conversations'] }), queryClient.invalidateQueries({ queryKey: ['conversation-counts'] })]);
  }
  async function act(action: () => Promise<unknown>, success?: string) {
    if (inFlight.current) return;
    inFlight.current = true; setBusy(true); setError(''); setNotice('');
    try { await action(); if (success) setNotice(success); }
    catch (e) { setError(errorText(e)); }
    finally { try { await refresh(); } finally { inFlight.current = false; setBusy(false); } }
  }
  const createRequest = (text: string, requestMode: typeof mode, clearComposer = false) => act(async () => {
    const previous = requestKey.current;
    const key = previous?.kind === requestMode && previous.text === text ? previous.key : crypto.randomUUID();
    requestKey.current = { kind: requestMode, text, key };
    await miraApi.create(conversationId, requestMode === 'task' ? 'draft' : requestMode, text, key);
    setTab('work');
    if (clearComposer) setInstruction('');
    requestKey.current = null; setFollowVersion(v => v + 1);
  }, requestMode === 'guidance' ? 'Guidance saved for this chat. The current handler is unchanged.' : 'Private request saved. Review the result here before sending or executing.');
  const create = () => createRequest(instruction, mode, true);
  const editRequest = (text: string, requestMode: typeof mode = 'task') => {
    setTab('work');
    if (instruction.trim() && instruction !== text) {
      setNotice('Your unsent instruction is still below. Submit or clear it before loading another request.');
    } else {
      setMode(requestMode); setInstruction(text);
      setNotice('Request loaded below. Add the missing information and press Enter to prepare it.');
    }
    requestAnimationFrame(() => document.getElementById(`${titleId}-instruction`)?.focus());
  };
  const control = (action: 'pause' | 'continue' | 'hold') => act(async () => {
    await miraApi.control(conversationId, action, crypto.randomUUID(), action === 'hold' ? holdReason.trim() : undefined);
    setHoldEditing(false); setHoldReason('');
  }, action === 'hold' ? 'Kept with your team until you Continue with Mira. The reason is visible in this chat.'
    : action === 'continue' ? data?.handling?.enabled ? 'Mira is in charge. She will review any waiting customer message using this chat’s context.' : 'Mira will handle the next customer message using this chat’s saved guidance.'
    : data?.handling?.enabled ? 'You have temporary control. Mira returns after 15 minutes of inactivity or rescues a waiting customer after 2 minutes.' : 'Mira is paused. Your team is in control.');
  const send = (id: string, text: string) => act(async () => {
    const result = await miraApi.send(conversationId, id, text);
    setNotice(result.status === 'sent' ? 'Reply sent. The current handler is unchanged.' : result.status === 'upload_failed' ? 'Image upload failed. Nothing was sent; review the preview and retry.' : result.status === 'stale' ? 'The chat changed before sending. Review again before sending.' : 'Send result is not confirmed. Check the chat before trying another reply.');
  });
  const execute = (id: string, confirmed: boolean, reference: string, token: string) => act(async () => {
    const result = await miraApi.execute(conversationId, id, confirmed, reference, token);
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['order'] }),
      queryClient.invalidateQueries({ queryKey: ['orders'] }),
      queryClient.invalidateQueries({ predicate: query => query.queryKey[0] === 'customer' && query.queryKey[2] === 'orders' }),
      queryClient.invalidateQueries({ queryKey: ['dashboard', 'orders', 'stats'] }),
    ]);
    setNotice(result.status === 'completed' ? 'Task completed. Check the recorded change and message results below.' : 'Task is recorded. Check its status before taking another action.');
  });
  const content = <>
        <header className="flex shrink-0 items-center gap-3 border-b border-slate-200 bg-white px-4 py-3">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-indigo-100 text-indigo-600"><Sparkles size={20} /></div>
          <div className="min-w-0 flex-1"><h2 id={titleId} className="font-semibold text-slate-900">Work with Mira</h2><p className="truncate text-xs text-slate-500">{customerName}</p></div>
          <button onClick={onClose} aria-label="Close Mira panel" className="rounded-lg p-2 text-slate-500 hover:bg-slate-100"><X size={20} /></button>
        </header>
        <div className="max-h-[45dvh] shrink-0 overflow-y-auto overscroll-contain border-b border-slate-200 bg-white px-4 pb-2 pt-2">
          <div className="flex items-center gap-1.5 text-[11px] font-medium text-slate-500"><LockKeyhole size={12} /> Private · visible only to your team</div>
          {data && <><div className="mt-2 flex items-center justify-between gap-2"><span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ${active && !operationHeld ? 'bg-emerald-50 text-emerald-700' : 'bg-amber-50 text-amber-800'}`}><span className={`h-1.5 w-1.5 rounded-full ${active && !operationHeld ? 'bg-emerald-500' : 'bg-amber-500'}`} />{active ? operationHeld ? 'Mira · action review' : 'Mira is handling this chat' : data.status === 'stopped' ? 'Customer opted out' : data.owner === 'legacy' ? 'Legacy flow is handling this chat' : 'Team is in control'}</span>
            <button disabled={disabled || (!active && !continueAvailable)} aria-describedby={!active && !continueAvailable ? `${titleId}-continue-blocked` : undefined} title={active ? data.handling?.enabled ? 'Take temporary control of customer replies' : 'Pause Mira and take over this conversation' : 'Let Mira handle customer messages using saved context. Saved drafts are not sent.'} onClick={() => control(active ? 'pause' : 'continue')} className={smallButton}>{active ? <span className="flex items-center gap-1"><Pause size={12} /> Take over</span> : <span className="flex items-center gap-1"><Play size={12} /> Continue</span>}</button></div>
            <div className="mt-1.5"><MiraHandlingNotice handling={data.handling} /></div>
            {!active && !continueAvailable && <p id={`${titleId}-continue-blocked`} data-testid="mira-continue-blocked" className="mt-1.5 text-xs leading-relaxed text-amber-900">Cannot continue: {continueBlockedReason}</p>}
            <p className="mt-1.5 text-[11px] leading-relaxed text-slate-500">{operationHeld ? data.operation_blocked_reason || 'A reviewed customer action is in progress. The current handler is unchanged.' : active ? 'Private work keeps Mira active. Take over when you want to handle the customer.' : data.status === 'stopped' ? 'This customer has opted out. Private review remains available.' : data.handling?.enabled ? 'Private coaching keeps the current handler. Continue puts Mira back in charge.' : 'Private work keeps the current handler. Continue lets Mira handle future messages.'}</p>
            {data.handling?.enabled && data.status !== 'stopped' && data.handling.mode !== 'blocked' && <div className="mt-1.5">
              {holdEditing ? <form onSubmit={e => { e.preventDefault(); if (!disabled && holdReason.trim().length >= 5) void control('hold'); }} className="space-y-2 rounded-lg border border-amber-200 bg-amber-50 p-2.5">
                <label className="block text-xs font-medium text-amber-900">Reason to keep with human<textarea autoFocus aria-label="Reason to keep with human" value={holdReason} onChange={e => setHoldReason(e.target.value)} rows={2} maxLength={200} placeholder="For example: Customer requested a call with Sayali" className="mt-1 w-full resize-none rounded-lg border border-amber-200 bg-white px-2 py-1.5 text-xs font-normal text-slate-800" /></label>
                <p className="text-[11px] text-amber-900">Mira will not take over automatically. Your team remains responsible until you Continue.</p>
                <div className="flex gap-2"><button type="submit" disabled={disabled || holdReason.trim().length < 5} className={smallButton}>Save human hold</button><button type="button" disabled={busy} onClick={() => { setHoldEditing(false); setHoldReason(''); }} className="px-2 text-xs text-slate-600">Cancel</button></div>
              </form> : <button disabled={disabled} onClick={() => { setHoldReason(data.handling?.mode === 'human_only' ? data.handling.reason || '' : ''); setHoldEditing(true); }} className="inline-flex items-center gap-1.5 text-[11px] font-medium text-slate-600 underline decoration-slate-300 underline-offset-2 disabled:opacity-40"><LockKeyhole size={11} />{data.handling.mode === 'human_only' ? 'Edit human hold reason' : 'Keep with human'}</button>}
            </div>}
            <div className="mt-2 flex gap-5 text-xs"><button aria-pressed={tab === 'work'} onClick={() => setTab('work')} className={`pb-1 ${tab === 'work' ? 'border-b-2 border-indigo-600 font-semibold text-indigo-700' : 'text-slate-500'}`}>Private conversation</button><button aria-pressed={tab === 'overview'} onClick={() => setTab('overview')} className={`flex items-center gap-2 pb-1 ${tab === 'overview' ? 'border-b-2 border-indigo-600 font-semibold text-indigo-700' : 'text-slate-500'}`}>Context & tasks {tasks.length > 0 && <span className="rounded-full bg-amber-100 px-1.5 text-xs text-amber-800">{tasks.length}</span>}</button></div>
            {plannedFollowup && tab === 'work' && <button type="button" onClick={() => setTab('overview')} className="mt-1 flex w-full items-center gap-1.5 rounded py-1 text-left text-[11px] text-blue-700 hover:text-blue-900"><Clock3 size={12} className="shrink-0" /><span className="truncate">Follow-up {plannedFollowup.status === 'needs_review' ? 'needs review' : 'planned'} · {followupTime(plannedFollowup.due_at)} IST</span></button>}
          </>}
        </div>
        <div className="shrink-0 space-y-2 bg-white px-4 [&:has(>*)]:py-2">
          {query.isPending && <p role="status" className="text-sm text-slate-500">Loading Mira’s context…</p>}
          {query.error && <div role="alert" className="rounded-xl bg-amber-50 p-3 text-sm text-amber-900">{errorText(query.error)} <button onClick={() => query.refetch()} className="underline">Refresh</button></div>}
          {error && <div role="alert" className="rounded-xl bg-red-50 p-3 text-sm text-red-700">{error}</div>}
          {updateRequired && <div role="alert" className="rounded-xl bg-amber-50 p-3 text-sm text-amber-900">A dashboard update is available. Copy any unsaved instruction, then reload to review tasks.<button onClick={() => window.location.reload()} className="ml-2 underline">Reload dashboard</button></div>}
          {notice && <div role="status" className="flex items-start gap-2 rounded-xl bg-indigo-50 p-3 text-xs leading-relaxed text-indigo-800"><Check size={15} className="shrink-0" /><span className="flex-1">{notice}</span><button aria-label="Dismiss update" onClick={() => setNotice('')} className="shrink-0 rounded hover:bg-indigo-100"><X size={14} /></button></div>}
          {data && !data.can_edit && <p className="text-xs text-amber-900">Assigned to another teammate. You can review context; reassign the chat to make changes.</p>}
          {data && !data.window_open && <p className="text-xs text-amber-900">The free-form messaging window is closed or near expiry. Private review remains available.</p>}
          {data && !data.runtime_ready && <p className="text-xs text-amber-900">Mira’s subscription worker is unavailable. Your team can continue manually.</p>}
        </div>
        {tab === 'work' && data && <MiraTimeline signature={drafts.map(e => `${e.id}:${e.status}:${e.result?.answer || ''}:${e.result?.draft || ''}`).join('|')} followVersion={followVersion}>
          {drafts.length === 0 ? <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-5"><h3 className="text-sm font-semibold text-slate-800">Work through this chat together</h3><p className="mt-2 text-sm leading-relaxed text-slate-500">Ask a question, prepare a customer reply, or assign an order task. Review the result here before anything is sent.</p><button disabled={disabled} onClick={() => setInstruction('Summarise what this customer needs, what is still pending, and draft a helpful next reply if one is needed.')} className="mt-4 rounded-lg bg-slate-100 px-3 py-2 text-left text-xs text-slate-600">What does this customer need next?</button></div> : <><p className="text-center text-[10px] text-slate-400">Recent private conversation · oldest to newest</p>{drafts.map(entry => <MiraEntryCard key={entry.id} entry={entry} conversationId={conversationId} windowOpen={data.window_open} disabled={disabled || (operationHeld && entry.status !== 'action_review_needed')} canVerifyPayment={!!data.can_verify_payment} onEngineering={(id, action, packageId) => act(() => miraApi.engineering(conversationId, id, action, packageId))} onExecute={execute} onReadReceipt={id => act(() => miraApi.readReceipt(conversationId, id))} onRetry={id => act(() => miraApi.retryNotifications(conversationId, id), 'Notification recovery finished. Check the step results below.')} onSend={send} onReuse={text => editRequest(text, 'draft')} onReview={(id, token) => act(() => miraApi.review(conversationId, id, token), 'Draft kept for the current chat. Review it before sending.')} />)}</>}
        </MiraTimeline>}
        {tab === 'overview' && data && <div className="min-h-0 flex-1 space-y-4 overflow-y-auto overscroll-contain p-4">
            <FollowupPlan items={data.followups} disabled={disabled} onCancel={data.can_cancel_followups ? id => { void act(() => cancelPilotFollowup(id), 'Follow-up cancelled. Chat ownership is unchanged.'); } : undefined} />
            {data.orders.map(order => <section key={order.order_number} className="rounded-xl border border-slate-200 bg-white p-3"><h3 className="text-sm font-semibold text-slate-800">{order.order_number}</h3><p className="mt-1 text-xs text-slate-500">Recorded status: {order.status.replaceAll('_', ' ')}</p><p className="mt-2 text-sm text-slate-700">₹{order.paid_inr} received · ₹{order.balance_inr} balance</p>{order.payment_needs_review && <p className="mt-1 text-xs text-amber-800">Payment needs verification</p>}{order.pickup_status && <p className="mt-1 text-xs text-slate-500">Pickup: {order.pickup_status.replaceAll('_', ' ')}</p>}</section>)}
            <section className="space-y-2"><h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Team tasks · {tasks.length} open</h3>{tasks.length ? tasks.map(task => <TaskCard key={task.id} task={task} disabled={disabled} onResolve={(id, text) => act(() => miraApi.resolve(conversationId, id, text, crypto.randomUUID()), 'Outcome recorded. Request a draft if the customer needs an update.')} />) : <p className="text-sm text-slate-500">No outstanding Mira tasks.</p>}</section>
            <section className="rounded-xl border border-indigo-200 bg-indigo-50 p-3"><h3 className="text-sm font-semibold text-indigo-900">Give Mira an order task</h3><p className="mt-1 text-xs leading-relaxed text-slate-600">Create an order, record its advance, update agreed terms, request payment, or arrange pickup intake. Review the exact changes before they run.</p><button disabled={disabled} onClick={() => { setTab('work'); setMode('task'); }} className={`${smallButton} mt-3`}>Assign a task to Mira</button></section>
            {pendingInputs.length > 0 && <section aria-label="Operations needing input" className="space-y-2"><h3 className="text-xs font-semibold text-amber-800">Requests needing attention</h3>{pendingInputs.map(e => <div key={e.id} className="rounded-xl border border-amber-200 bg-amber-50 p-3"><p className="text-xs font-semibold text-amber-900">{e.result?.preparation_failure ? 'Payment preparation needs review' : e.status === 'capability_missing' ? 'Capability requested' : 'Information needed'}</p><p className="mt-1 text-xs font-medium text-slate-800">{e.content}</p><p className="mt-1 text-xs text-slate-700">{e.result?.answer}</p><div className="mt-2 flex flex-wrap gap-2"><button disabled={disabled || operationHeld || !data.runtime_ready} onClick={() => createRequest(e.content, 'task')} className={smallButton}>Retry preparation</button><button disabled={disabled} onClick={() => editRequest(e.content)} className={smallButton}>Add information</button></div><p className="mt-2 text-[11px] text-slate-500">Retry checks the latest chat and prepares a review. It does not send or execute anything.</p></div>)}</section>}
            {data.capabilities && <details><summary className="cursor-pointer text-xs font-semibold text-slate-500">Available order operations</summary><ul className="mt-2 space-y-2 text-xs text-slate-600">{Object.entries(data.capabilities).map(([key, description]) => <li key={key}>{description}</li>)}</ul></details>}
            <details><summary className="mb-2 cursor-pointer text-xs font-semibold text-slate-500">Conversation memory</summary><p className="whitespace-pre-wrap break-words rounded-xl border border-slate-200 bg-white p-3 text-sm leading-relaxed text-slate-700">{data.summary || 'No saved summary yet. Ask Mira to review the conversation.'}</p><p className="mt-1 text-[11px] text-slate-400">Last Mira reply: {when(data.summary_at)}. Later messages may add new context.</p></details>
            <section className="space-y-2"><h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Guidance for this chat</h3>{data.guidance.length ? data.guidance.map(note => <div key={note.id} className="rounded-xl border border-indigo-100 bg-white p-3"><p className="whitespace-pre-wrap break-words text-sm text-slate-700">{note.guidance}</p><div className="mt-2 flex justify-between text-[11px] text-slate-400"><span>{when(note.recorded_at)}</span><button disabled={disabled} onClick={() => act(() => miraApi.revoke(conversationId, note.id, crypto.randomUUID()), 'Guidance removed. The current handler is unchanged.')} className="text-slate-500 underline disabled:opacity-40">Remove guidance</button></div></div>) : <p className="text-sm text-slate-500">No extra guidance saved.</p>}<button disabled={disabled} onClick={() => { setTab('work'); setMode('guidance'); }} className={smallButton}>Add chat guidance</button></section>
            <section><h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Recent Mira activity</h3><div className="space-y-2">{data.actions.map(action => <details key={action.id} className="rounded-xl border border-slate-200 bg-white p-3"><summary className="cursor-pointer text-xs text-slate-600">{when(action.created_at)} · {action.status.replaceAll('_', ' ')}</summary><p className="mt-2 whitespace-pre-wrap break-words text-xs text-slate-500">{action.error || action.reply || 'No customer reply was needed.'}</p></details>)}</div></section>
            <details><summary className="cursor-pointer text-xs font-semibold text-slate-500">Team activity log</summary><div className="mt-2 space-y-2">{data.entries.filter(e => !['draft', 'design'].includes(e.kind)).map(e => <div key={e.id} className="border-l-2 border-slate-200 pl-3 text-xs"><p className="text-slate-600">{e.author} · {e.kind.replaceAll('_', ' ')} · {e.status}</p><p className="mt-1 break-words text-slate-500">{e.content}</p><time className="text-[10px] text-slate-400">{when(e.created_at)}</time></div>)}</div></details>
        </div>}
        {data && tab === 'work' && <form onSubmit={e => { e.preventDefault(); if (instruction.trim() && !disabled && (mode === 'guidance' || data.runtime_ready)) void create(); }} className="shrink-0 border-t border-slate-200 bg-white p-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
          <div className="mb-2 flex items-center justify-between gap-2"><label className="flex items-center gap-2 text-xs text-slate-500"><LockKeyhole size={12} /><select aria-label="Mira request type" value={mode} onChange={e => setMode(e.target.value as typeof mode)} className="max-w-[230px] rounded-lg border-0 bg-slate-100 px-2 py-1.5 text-xs font-medium text-slate-700 focus:ring-2 focus:ring-indigo-300"><option value="draft">Ask / draft a reply</option><option value="task">Assign a task</option><option value="guidance">Remember for this chat</option></select></label><span className="text-right text-[10px] text-slate-400">Enter to submit<br />Shift+Enter for a new line</span></div>
          <div className="rounded-xl border border-slate-200 p-2 focus-within:border-indigo-300 focus-within:ring-2 focus-within:ring-indigo-100"><MiraTextarea id={`${titleId}-instruction`} aria-label={mode === 'task' ? 'Task instruction to Mira' : mode === 'draft' ? 'Private instruction to Mira' : 'Guidance for this chat'} disabled={disabled} value={instruction} onChange={e => setInstruction(e.target.value)} maxLength={mode === 'guidance' ? 1000 : 2000} onKeyDown={e => { if (e.key === 'Enter' && !e.shiftKey && !e.nativeEvent.isComposing) { e.preventDefault(); if (instruction.trim() && !disabled && (mode === 'guidance' || data.runtime_ready)) void create(); } }} placeholder={mode === 'task' ? 'Tell Mira which order to update and what needs doing…' : mode === 'draft' ? 'Ask Mira to review, draft a reply, or create a card preview…' : 'Customer preference or correction to remember…'} className="w-full resize-none bg-transparent p-1 text-sm text-slate-800 placeholder:text-slate-400 focus:outline-none disabled:opacity-50" /><div className="flex items-center justify-between gap-2"><span className="pl-1 text-[10px] text-slate-400">{mode === 'guidance' ? 'Saved for this chat only' : 'Review here before sending or executing'}</span><button type="submit" disabled={disabled || !instruction.trim() || (mode !== 'guidance' && !data.runtime_ready)} className="flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-2 text-xs font-medium text-white disabled:opacity-40">{busy ? 'Saving…' : mode === 'task' ? 'Prepare task' : mode === 'draft' ? 'Ask Mira' : 'Save guidance'}<ArrowUp size={14} /></button></div></div>
        </form>}
  </>;
  if (!mobile) return <aside aria-labelledby={titleId} onKeyDown={e => { if (e.key === 'Escape') { e.stopPropagation(); onClose(); } }} className={`flex h-full w-[420px] shrink-0 flex-col overflow-hidden border-l border-slate-200 bg-slate-50 ${docked ? '' : 'fixed inset-y-0 right-0 z-[80] shadow-2xl'}`}>{content}</aside>;
  return <Dialog open onClose={onClose} aria-label="Work with Mira" className="relative z-[80]">
    <DialogBackdrop className="fixed inset-0 bg-slate-900/20" />
    <div className="fixed inset-y-0 right-0 flex max-w-full">
      <DialogPanel className="flex h-[100dvh] min-h-0 w-screen max-w-[460px] flex-col overflow-hidden border-l border-slate-200 bg-slate-50 shadow-2xl">{content}</DialogPanel>
    </div>
  </Dialog>;
}
