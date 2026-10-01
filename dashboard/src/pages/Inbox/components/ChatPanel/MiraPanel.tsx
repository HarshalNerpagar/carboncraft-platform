import { useId, useRef, useState } from 'react';
import { Dialog, DialogBackdrop, DialogPanel } from '@headlessui/react';
import { useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertCircle, ArrowUp, Check, ChevronDown, LockKeyhole, Pause, Play, Sparkles, X } from 'lucide-react';
import { isAxiosError } from 'axios';
import { useMediaQuery } from '../../../../hooks/useMediaQuery';
import { miraApi } from '../../../../services/miraApi';
import type { MiraEntry, MiraOverview } from '../../../../services/miraApi';
import MiraTaskReview from './MiraTaskReview';

const when = (date: string | null) => date ? new Date(date).toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit' }) : 'No reply yet';
function errorText(error: unknown) {
  if (isAxiosError(error)) {
    const detail = error.response?.data?.detail;
    return typeof detail === 'string' ? detail : 'Could not complete this action. Refresh and try again.';
  }
  return 'Could not reach the server. Your instruction has not been confirmed.';
}
const smallButton = 'rounded-lg border border-slate-200 bg-white px-3 py-2 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-40';

function Draft({ entry, conversationId, disabled, canVerifyPayment, onExecute, onSend, onReview }: { entry: MiraEntry; conversationId: string; disabled: boolean; canVerifyPayment: boolean; onExecute: (id: string, confirmed: boolean, reference: string) => Promise<void>; onSend: (id: string, text: string) => Promise<void>; onReview: (id: string) => Promise<void> }) {
  const [text, setText] = useState(entry.result?.draft || '');
  const [confirm, setConfirm] = useState(false);
  const [imageLoaded, setImageLoaded] = useState(false);
  const [imageFailed, setImageFailed] = useState(false);
  const isDesign = entry.kind === 'design';
  const resource = entry.result?.resource;
  const hasMedia = isDesign || !!resource;
  const mediaLabel = resource?.type === 'video' ? 'video' : 'image';
  const cannotSend = disabled || !text.trim() || (hasMedia && !imageLoaded);
  const ready = entry.status === 'ready';
  const labels: Record<string, string> = { executing: 'Executing reviewed task', completed: 'Task completed', action_review_needed: 'Review notification results before taking another action.', queued: 'Waiting for Mira', running: 'Mira is preparing a reply', ready: 'Ready for review', stale: 'Context changed. Ask for a fresh draft.', sent: 'Sent by your team', sending: 'Send in progress. Do not resend.', unknown: 'Delivery uncertain. Check the customer chat before taking another action.', failed: 'Mira could not finish. You can ask again.' };
  if (isDesign) Object.assign(labels, { queued: 'Image queued', running: 'Creating your private preview', stale: 'Review this preview against the latest chat.' });
  return <article className="space-y-3 rounded-2xl border border-slate-200 bg-white p-4">
    <div className="flex justify-between gap-3 text-[11px] text-slate-500"><span>{entry.author} · Private request</span><time>{when(entry.created_at)}</time></div>
    <p className="whitespace-pre-wrap break-words text-sm text-slate-800">{entry.content}</p>
    <div className="border-t border-slate-100 pt-3">
      <p className="mb-2 flex items-center gap-1.5 text-xs font-semibold text-indigo-700"><Sparkles size={13} /> Mira <span className="ml-auto font-normal text-slate-500" role="status">{labels[entry.status] || entry.status}</span></p>
      {entry.result?.answer && <p className="whitespace-pre-wrap break-words text-sm leading-relaxed text-slate-700">{entry.result.answer}</p>}
      {!!entry.result?.next_actions?.length && <ul className="mt-3 list-disc space-y-1 pl-4 text-xs leading-relaxed text-slate-500">{entry.result.next_actions.map((action, i) => <li key={i}>{action}</li>)}</ul>}
    </div>
    {entry.result?.action_preview && <MiraTaskReview entry={entry} disabled={disabled} canVerifyPayment={canVerifyPayment} onExecute={onExecute} />}
    {isDesign && entry.result?.has_preview && <div className="space-y-2">
      <img src={miraApi.previewUrl(conversationId, entry.id)} alt="Mira’s private customised card concept" onLoad={() => setImageLoaded(true)} onError={() => { setImageLoaded(false); setImageFailed(true); }} className="max-h-[480px] w-full rounded-xl border border-slate-200 bg-white object-contain" />
      {imageFailed && <p role="alert" className="text-xs text-red-700">Preview could not load. Refresh the panel before sending.</p>}
      <p className="text-xs text-slate-500">Private concept · the existing order design is unchanged.</p>
      <details className="text-xs text-slate-500"><summary className="cursor-pointer">Design brief</summary><p className="mt-2 whitespace-pre-wrap">{entry.result.design_request?.brief}</p></details>
      {entry.status === 'stale' && <div className="rounded-lg bg-amber-50 p-3 text-xs text-amber-900"><p>The chat or order changed, or the review period expired. Check the latest conversation. You can keep this image without generating it again.</p><button disabled={disabled || !imageLoaded} onClick={() => onReview(entry.id)} className={`${smallButton} mt-2`}>Keep preview for current chat</button></div>}
      {entry.result.error === 'media_upload_failed' && <p role="alert" className="text-xs text-amber-900">Image upload failed before a message was sent. You can review and try sending again.</p>}
    </div>}
    {resource && <div className="space-y-2 rounded-xl border border-slate-200 bg-slate-50 p-3">
      <p className="text-xs font-semibold text-slate-800">{resource.title}</p>
      {resource.type === 'video'
        ? <video controls preload="metadata" playsInline aria-label={resource.title} src={resource.url} onLoadedMetadata={() => { setImageLoaded(true); setImageFailed(false); }} onError={() => { setImageLoaded(false); setImageFailed(true); }} className="max-h-[300px] w-full rounded-lg bg-slate-900" />
        : <img src={resource.url} alt={resource.title} onLoad={() => { setImageLoaded(true); setImageFailed(false); }} onError={() => { setImageLoaded(false); setImageFailed(true); }} className="max-h-[300px] w-full rounded-lg object-contain" />}
      <p className="text-xs text-slate-500">{resource.type === 'video' ? 'The actual video and caption will be sent together.' : 'The thumbnail and guide link will be sent together.'}</p>
      {imageFailed && <p role="alert" className="text-xs text-red-700">Guide preview could not load. Refresh the panel before sending.</p>}
    </div>}
    {!!entry.result?.draft && <div className="rounded-xl border border-indigo-100 bg-indigo-50/50 p-3">
      <label htmlFor={`draft-${entry.id}`} className="mb-2 block text-[11px] font-semibold uppercase tracking-wide text-indigo-700">Customer reply · review before sending</label>
      <textarea id={`draft-${entry.id}`} rows={hasMedia ? 3 : 5} maxLength={hasMedia ? 1024 : 1600} value={entry.status === 'sent' ? entry.result.approved_text || text : text} readOnly={!ready} onChange={e => { setText(e.target.value); setConfirm(false); }} className="w-full resize-y rounded-lg border border-indigo-100 bg-white p-3 text-sm leading-relaxed text-slate-800 focus:outline-none focus:ring-2 focus:ring-indigo-300" />
      {ready && <div className="mt-2">
        {confirm ? <div className="space-y-2"><p className="text-xs text-slate-600">{hasMedia ? `Send this ${mediaLabel} and caption to the customer?` : 'Send this exact text to the customer?'} Your team stays in control.</p><div className="flex gap-2"><button disabled={cannotSend} onClick={() => onSend(entry.id, text)} className="rounded-lg bg-indigo-600 px-3 py-2 text-xs font-medium text-white disabled:opacity-40">Confirm send</button><button disabled={disabled} onClick={() => setConfirm(false)} className={smallButton}>Keep reviewing</button></div></div>
          : <button disabled={cannotSend} onClick={() => setConfirm(true)} className="rounded-lg bg-indigo-600 px-3 py-2 text-xs font-medium text-white hover:bg-indigo-700 disabled:opacity-40">{hasMedia ? `Review & send ${mediaLabel}` : 'Review & send'}</button>}
      </div>}
    </div>}
  </article>;
}

function TaskCard({ task, disabled, onResolve }: { task: MiraOverview['tasks'][number]; disabled: boolean; onResolve: (id: string, text: string) => Promise<void> }) {
  const [expanded, setExpanded] = useState(false);
  const [outcome, setOutcome] = useState('');
  return <div className="rounded-xl border border-amber-200 bg-amber-50/60 p-3">
    <p className="text-sm font-medium text-slate-800">{task.title}</p><p className="mt-1 text-xs leading-relaxed text-slate-600">{task.summary}</p>
    {!expanded ? <button disabled={disabled} onClick={() => setExpanded(true)} className="mt-2 text-xs font-semibold text-amber-800 disabled:opacity-40">Record outcome</button> : <div className="mt-2 space-y-2"><textarea aria-label={`Outcome for ${task.title}`} maxLength={1000} rows={2} value={outcome} onChange={e => setOutcome(e.target.value)} placeholder="What did the team actually do or confirm?" className="w-full rounded-lg border border-amber-200 bg-white p-2 text-xs" /><p className="text-[11px] text-amber-900">Saves the outcome and pauses Mira for review. No customer message is sent.</p><button disabled={disabled || outcome.trim().length < 5} onClick={() => onResolve(task.id, outcome)} className={smallButton}>Save outcome</button></div>}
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
  const [busy, setBusy] = useState(false);
  const inFlight = useRef(false);
  const [error, setError] = useState('');
  const [notice, setNotice] = useState('');
  const [showContinue, setShowContinue] = useState(false);
  const requestKey = useRef<{ kind: string; text: string; key: string } | null>(null);
  const query = useQuery({ queryKey: ['mira', conversationId], queryFn: () => miraApi.overview(conversationId), retry: false, refetchInterval: q => q.state.data?.entries.some(e => ['queued', 'running', 'sending', 'executing'].includes(e.status)) ? 3000 : 15000 });
  const data = query.data;
  const tasks = data?.tasks.filter(t => ['open', 'in_progress'].includes(t.status)) || [];
  const drafts = data?.entries.filter(e => ['draft', 'design'].includes(e.kind)) || [];
  const disabled = busy || !data?.can_edit;
  const active = data?.owner === 'pilot' && data?.status === 'active';
  async function refresh() {
    await Promise.all([queryClient.invalidateQueries({ queryKey: ['mira', conversationId] }), queryClient.invalidateQueries({ queryKey: ['conversation', conversationId] }), queryClient.invalidateQueries({ queryKey: ['infinite-conversations'] }), queryClient.invalidateQueries({ queryKey: ['conversation-counts'] })]);
  }
  async function act(action: () => Promise<unknown>, success?: string) {
    if (inFlight.current) return;
    inFlight.current = true; setBusy(true); setError(''); setNotice('');
    try { await action(); if (success) setNotice(success); }
    catch (e) { setError(errorText(e)); }
    finally { await refresh(); inFlight.current = false; setBusy(false); }
  }
  const create = () => act(async () => {
    const previous = requestKey.current;
    const key = previous?.kind === mode && previous.text === instruction ? previous.key : crypto.randomUUID();
    requestKey.current = { kind: mode, text: instruction, key };
    await miraApi.create(conversationId, mode === 'task' ? 'draft' : mode, instruction, key);
    setInstruction(''); requestKey.current = null;
  }, mode === 'guidance' ? 'Guidance saved for this chat. Mira is paused until you continue.' : 'Private request saved. Mira is paused while you review.');
  const control = (action: 'pause' | 'continue') => act(async () => { await miraApi.control(conversationId, action, crypto.randomUUID()); setShowContinue(false); }, action === 'continue' ? 'Mira will handle the next customer message using this chat’s saved guidance.' : 'Mira is paused. Your team is in control.');
  const send = (id: string, text: string) => act(async () => {
    const result = await miraApi.send(conversationId, id, text);
    setNotice(result.status === 'sent' ? 'Reply sent. Your team remains in control.' : result.status === 'upload_failed' ? 'Image upload failed. Nothing was sent; review the preview and retry.' : result.status === 'stale' ? 'The chat changed before sending. Review again before sending.' : 'Send result is not confirmed. Check the chat before trying another reply.');
  });
  const execute = (id: string, confirmed: boolean, reference: string) => act(async () => {
    const result = await miraApi.execute(conversationId, id, confirmed, reference);
    await Promise.all([
      queryClient.invalidateQueries({ queryKey: ['order'] }),
      queryClient.invalidateQueries({ queryKey: ['orders'] }),
      queryClient.invalidateQueries({ predicate: query => query.queryKey[0] === 'customer' && query.queryKey[2] === 'orders' }),
      queryClient.invalidateQueries({ queryKey: ['dashboard', 'orders', 'stats'] }),
    ]);
    setNotice(result.status === 'completed' ? 'Task completed. Check the recorded change and message results below.' : 'Task is recorded. Check its status before taking another action.');
  });
  const content = <>
        <header className="flex shrink-0 items-center gap-3 border-b border-slate-200 bg-white px-5 py-4">
          <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-indigo-100 text-indigo-600"><Sparkles size={20} /></div>
          <div className="min-w-0 flex-1"><h2 id={titleId} className="font-semibold text-slate-900">Work with Mira</h2><p className="truncate text-xs text-slate-500">{customerName}</p></div>
          <button onClick={onClose} aria-label="Close Mira panel" className="rounded-lg p-2 text-slate-500 hover:bg-slate-100"><X size={20} /></button>
        </header>
        <div className="shrink-0 border-b border-slate-200 bg-white px-5 pb-3 pt-3">
          <div className="flex items-center gap-1.5 text-[11px] font-medium text-slate-500"><LockKeyhole size={12} /> Private workspace · only your team can see this</div>
          {data && <><div className="mt-3 flex items-center justify-between gap-2"><span className={`inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium ${active ? 'bg-emerald-50 text-emerald-700' : 'bg-amber-50 text-amber-800'}`}><span className={`h-1.5 w-1.5 rounded-full ${active ? 'bg-emerald-500' : 'bg-amber-500'}`} />{active ? 'Mira is handling this chat' : data.status === 'stopped' ? 'Customer opted out' : data.owner === 'legacy' ? 'Legacy flow is handling this chat' : 'Team is in control'}</span>
            <button disabled={disabled} onClick={() => active ? control('pause') : setShowContinue(!showContinue)} className={smallButton}>{active ? <span className="flex items-center gap-1"><Pause size={12} /> Take over</span> : <span className="flex items-center gap-1"><Play size={12} /> Continue</span>}</button></div>
            {showContinue && <div className="mt-3 rounded-xl border border-indigo-100 bg-indigo-50 p-3 text-xs text-indigo-900"><p>Mira will handle future customer messages with the saved guidance. This releases the chat’s human assignment. No draft or old request is sent.</p><button disabled={disabled || !data.runtime_ready || data.status === 'stopped'} onClick={() => control('continue')} className="mt-2 rounded-lg bg-indigo-600 px-3 py-2 font-medium text-white disabled:opacity-40">Continue with Mira</button></div>}
            <div className="mt-3 flex gap-5 text-sm"><button onClick={() => setTab('work')} className={`pb-1 ${tab === 'work' ? 'border-b-2 border-indigo-600 font-semibold text-indigo-700' : 'text-slate-500'}`}>Private conversation</button><button onClick={() => setTab('overview')} className={`flex items-center gap-2 pb-1 ${tab === 'overview' ? 'border-b-2 border-indigo-600 font-semibold text-indigo-700' : 'text-slate-500'}`}>Context & tasks {tasks.length > 0 && <span className="rounded-full bg-amber-100 px-1.5 text-xs text-amber-800">{tasks.length}</span>}</button></div>
          </>}
        </div>
        <div className="min-h-0 flex-1 space-y-4 overflow-y-auto overscroll-contain p-5">
          {query.isPending && <p role="status" className="text-sm text-slate-500">Loading Mira’s context…</p>}
          {query.error && <div role="alert" className="rounded-xl bg-amber-50 p-3 text-sm text-amber-900">{errorText(query.error)} <button onClick={() => query.refetch()} className="underline">Refresh</button></div>}
          {error && <div role="alert" className="rounded-xl bg-red-50 p-3 text-sm text-red-700">{error}</div>}
          {notice && <div role="status" className="flex items-start gap-2 rounded-xl bg-indigo-50 p-3 text-xs leading-relaxed text-indigo-800"><Check size={15} className="shrink-0" />{notice}</div>}
          {data && !data.can_edit && <p className="text-xs text-amber-900">Assigned to another teammate. You can review context; reassign the chat to make changes.</p>}
          {data && !data.window_open && <p className="text-xs text-amber-900">The free-form messaging window is closed or near expiry. Private review remains available.</p>}
          {data && !data.runtime_ready && <p className="text-xs text-amber-900">Mira’s subscription worker is unavailable. Your team can continue manually.</p>}
          {tab === 'work' && data && <>
            {tasks.length > 0 && <button onClick={() => setTab('overview')} className="flex w-full items-center gap-2 rounded-xl border border-amber-200 bg-amber-50 px-3 py-2 text-left text-xs text-amber-900"><AlertCircle size={15} /><span className="flex-1">{tasks.length} task{tasks.length === 1 ? ' needs' : 's need'} team attention</span><ChevronDown size={14} /></button>}
            {drafts.length === 0 ? <div className="rounded-2xl border border-dashed border-slate-300 bg-white p-5"><h3 className="text-sm font-semibold text-slate-800">A second pair of eyes on this chat</h3><p className="mt-2 text-sm leading-relaxed text-slate-500">Ask Mira what the customer needs, correct a misunderstanding, or prepare the next reply.</p><button disabled={disabled} onClick={() => setInstruction('Summarise what this customer needs, what is still pending, and draft a helpful next reply if one is needed.')} className="mt-4 rounded-lg bg-slate-100 px-3 py-2 text-left text-xs text-slate-600">What does this customer need next?</button><p className="mt-3 text-[11px] text-slate-400">Drafts stay here until your team explicitly sends them.</p></div> : drafts.map(entry => <Draft key={`${entry.id}-${entry.status}`} entry={entry} conversationId={conversationId} disabled={disabled || !data.window_open} canVerifyPayment={!!data.can_verify_payment} onExecute={execute} onSend={send} onReview={id => act(() => miraApi.review(conversationId, id), 'Preview kept for the current chat. Review the image and caption before sending.')} />)}
          </>}
          {tab === 'overview' && data && <>
            <section className="rounded-xl border border-indigo-200 bg-indigo-50 p-3"><h3 className="text-sm font-semibold text-indigo-900">Give Mira an order task</h3><p className="mt-1 text-xs leading-relaxed text-slate-600">Record a received QR advance, confirm the order, or send the details form. You review the exact change before it runs.</p><button disabled={disabled} onClick={() => { setTab('work'); setMode('task'); }} className={`${smallButton} mt-3`}>Assign a task to Mira</button></section>
            <section><h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Conversation memory</h3><p className="whitespace-pre-wrap break-words rounded-xl border border-slate-200 bg-white p-3 text-sm leading-relaxed text-slate-700">{data.summary || 'No saved summary yet. Ask Mira to review the conversation.'}</p><p className="mt-1 text-[11px] text-slate-400">Last Mira reply: {when(data.summary_at)}. Later messages may add new context.</p></section>
            {data.orders.map(order => <section key={order.order_number} className="rounded-xl border border-slate-200 bg-white p-3"><h3 className="text-sm font-semibold text-slate-800">{order.order_number}</h3><p className="mt-1 text-xs text-slate-500">Recorded status: {order.status.replaceAll('_', ' ')}</p><p className="mt-2 text-sm text-slate-700">₹{order.paid_inr} received · ₹{order.balance_inr} balance</p>{order.payment_needs_review && <p className="mt-1 text-xs text-amber-800">Payment needs verification</p>}{order.pickup_status && <p className="mt-1 text-xs text-slate-500">Pickup: {order.pickup_status.replaceAll('_', ' ')}</p>}</section>)}
            <section className="space-y-2"><h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Team tasks · {tasks.length} open</h3>{tasks.length ? tasks.map(task => <TaskCard key={task.id} task={task} disabled={disabled} onResolve={(id, text) => act(() => miraApi.resolve(conversationId, id, text, crypto.randomUUID()), 'Outcome recorded. Request a draft if the customer needs an update.')} />) : <p className="text-sm text-slate-500">No outstanding Mira tasks.</p>}</section>
            <section className="space-y-2"><h3 className="text-xs font-semibold uppercase tracking-wide text-slate-500">Guidance for this chat</h3>{data.guidance.length ? data.guidance.map(note => <div key={note.id} className="rounded-xl border border-indigo-100 bg-white p-3"><p className="whitespace-pre-wrap break-words text-sm text-slate-700">{note.guidance}</p><div className="mt-2 flex justify-between text-[11px] text-slate-400"><span>{when(note.recorded_at)}</span><button disabled={disabled} onClick={() => act(() => miraApi.revoke(conversationId, note.id, crypto.randomUUID()), 'Guidance removed. Mira is paused for review.')} className="text-slate-500 underline disabled:opacity-40">Remove guidance</button></div></div>) : <p className="text-sm text-slate-500">No extra guidance saved.</p>}<button disabled={disabled} onClick={() => { setTab('work'); setMode('guidance'); }} className={smallButton}>Add chat guidance</button></section>
            <section><h3 className="mb-2 text-xs font-semibold uppercase tracking-wide text-slate-500">Recent Mira activity</h3><div className="space-y-2">{data.actions.map(action => <details key={action.id} className="rounded-xl border border-slate-200 bg-white p-3"><summary className="cursor-pointer text-xs text-slate-600">{when(action.created_at)} · {action.status.replaceAll('_', ' ')}</summary><p className="mt-2 whitespace-pre-wrap break-words text-xs text-slate-500">{action.error || action.reply || 'No customer reply was needed.'}</p></details>)}</div></section>
            <details><summary className="cursor-pointer text-xs font-semibold text-slate-500">Team activity log</summary><div className="mt-2 space-y-2">{data.entries.filter(e => !['draft', 'design'].includes(e.kind)).map(e => <div key={e.id} className="border-l-2 border-slate-200 pl-3 text-xs"><p className="text-slate-600">{e.author} · {e.kind.replaceAll('_', ' ')} · {e.status}</p><p className="mt-1 break-words text-slate-500">{e.content}</p><time className="text-[10px] text-slate-400">{when(e.created_at)}</time></div>)}</div></details>
          </>}
        </div>
        {data && tab === 'work' && <form onSubmit={e => { e.preventDefault(); if (instruction.trim() && !disabled) void create(); }} className="shrink-0 border-t border-slate-200 bg-white p-4 pb-[max(1rem,env(safe-area-inset-bottom))]">
          <div className="mb-2 flex flex-wrap gap-2"><button type="button" onClick={() => setMode('draft')} className={`rounded-lg px-2.5 py-1.5 text-xs ${mode === 'draft' ? 'bg-indigo-100 font-semibold text-indigo-700' : 'text-slate-500'}`}>Ask / draft a reply</button><button type="button" onClick={() => setMode('guidance')} className={`rounded-lg px-2.5 py-1.5 text-xs ${mode === 'guidance' ? 'bg-indigo-100 font-semibold text-indigo-700' : 'text-slate-500'}`}>Remember for this chat</button><button type="button" onClick={() => setMode('task')} className={`rounded-lg px-2.5 py-1.5 text-xs ${mode === 'task' ? 'bg-indigo-100 font-semibold text-indigo-700' : 'text-slate-500'}`}>Assign a task</button></div>
          <div className="rounded-xl border border-slate-200 p-2 focus-within:border-indigo-300 focus-within:ring-2 focus-within:ring-indigo-100"><textarea aria-label={mode === 'task' ? 'Task instruction to Mira' : mode === 'draft' ? 'Private instruction to Mira' : 'Guidance for this chat'} disabled={disabled} value={instruction} onChange={e => setInstruction(e.target.value)} maxLength={mode === 'guidance' ? 1000 : 2000} rows={3} placeholder={mode === 'task' ? 'Example: I received ₹1,000 via QR for order CC-…. Record it, confirm the order and send the details form.' : mode === 'draft' ? 'Ask Mira to review, draft a reply, or create a card preview…' : 'Customer preference or correction to remember…'} className="w-full resize-none bg-transparent p-1 text-sm text-slate-800 placeholder:text-slate-400 focus:outline-none disabled:opacity-50" /><div className="flex items-center justify-between gap-2"><span className="pl-1 text-[10px] text-slate-400">Private · pauses Mira for your review</span><button type="submit" disabled={disabled || !instruction.trim() || (mode !== 'guidance' && !data.runtime_ready)} className="flex items-center gap-1.5 rounded-lg bg-indigo-600 px-3 py-2 text-xs font-medium text-white disabled:opacity-40">{busy ? 'Saving…' : mode === 'task' ? 'Prepare task' : mode === 'draft' ? 'Ask Mira' : 'Save guidance'}<ArrowUp size={14} /></button></div></div>
        </form>}
  </>;
  if (!mobile) return <aside aria-labelledby={titleId} onKeyDown={e => { if (e.key === 'Escape') { e.stopPropagation(); onClose(); } }} className={`flex h-full w-[420px] shrink-0 flex-col overflow-hidden border-l border-slate-200 bg-slate-50 ${docked ? '' : 'fixed inset-y-0 right-0 z-[80] shadow-2xl'}`}>{content}</aside>;
  return <Dialog open onClose={onClose} aria-labelledby={titleId} className="relative z-[80]">
    <DialogBackdrop className="fixed inset-0 bg-slate-900/20" />
    <div className="fixed inset-y-0 right-0 flex max-w-full">
      <DialogPanel className="flex h-[100dvh] w-screen max-w-[460px] flex-col overflow-hidden border-l border-slate-200 bg-slate-50 shadow-2xl">{content}</DialogPanel>
    </div>
  </Dialog>;
}
