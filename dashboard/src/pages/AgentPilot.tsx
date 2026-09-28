import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { AlertCircle, ArrowUpRight, Bot, CheckCircle2, Loader2, Pause, Play, RefreshCw } from 'lucide-react';
import clsx from 'clsx';
import { controlPilotSession, getAgentPilot, resolvePilotTask } from '../services/agentPilotApi';
import type { PilotTask, PilotValue } from '../services/agentPilotApi';

const queryKey = ['customer-pilot'];
const buttonClass = 'inline-flex items-center justify-center gap-2 rounded-lg border border-gray-200 bg-white px-3 py-2 text-sm font-medium text-gray-700 hover:bg-gray-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary-600 disabled:cursor-not-allowed disabled:opacity-50';
const readable = (value: string) => value.replaceAll('_', ' ');
const when = (value?: string | null) => value ? new Date(value).toLocaleString('en-IN', {
  day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Kolkata',
}) : 'No activity yet';

function Status({ value }: { value: string }) {
  return <span className={clsx('inline-flex rounded-full px-2.5 py-1 text-xs font-medium capitalize',
    ['active', 'sent', 'completed', 'resolved'].includes(value) ? 'bg-emerald-50 text-emerald-700' :
      ['error', 'failed', 'unknown'].includes(value) ? 'bg-red-50 text-red-700' : 'bg-amber-50 text-amber-800')}>{readable(value)}</span>;
}

function hasValue(value: PilotValue | undefined): boolean {
  return value != null && (Array.isArray(value) ? value.length > 0 : typeof value === 'object' ? Object.keys(value).length > 0 : value !== '');
}

function DetailValue({ value, currency }: { value: PilotValue; currency?: string }) {
  if (value === null) return <span className="text-gray-400">—</span>;
  if (Array.isArray(value)) return <ul className="space-y-2">{value.map((item, index) => <li key={index} className="rounded-lg bg-gray-50 p-3"><DetailValue value={item} currency={currency} /></li>)}</ul>;
  if (typeof value === 'object') {
    const objectCurrency = typeof value.currency === 'string' ? value.currency : currency;
    return <dl className="space-y-2">{Object.entries(value).map(([key, item]) => {
      const isInrAmount = key.endsWith('_paise') && typeof item === 'number' && objectCurrency === 'INR';
      return <div key={key} className="grid gap-1 sm:grid-cols-[10rem_1fr]"><dt className="text-gray-500 capitalize">{readable(isInrAmount ? key.replace(/_paise$/, '') : key)}</dt><dd className="min-w-0 break-words">{isInrAmount ? new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 2 }).format(item / 100) : <DetailValue value={item} currency={objectCurrency} />}</dd></div>;
    })}</dl>;
  }
  return <span className="whitespace-pre-wrap break-words">{typeof value === 'boolean' ? value ? 'Yes' : 'No' : String(value)}</span>;
}

function TaskCard({ task, conversationId, onResolved }: { task: PilotTask; conversationId?: string; onResolved: () => void }) {
  const [note, setNote] = useState('');
  const mutation = useMutation({
    mutationFn: () => resolvePilotTask(task.id, note.trim()),
    onSuccess: () => { setNote(''); onResolved(); },
  });
  const resolved = task.status === 'resolved' || task.status === 'cancelled';
  return <article className="rounded-xl border border-gray-200 bg-white p-5">
    <div className="flex flex-wrap items-start justify-between gap-3"><div><p className="text-xs font-medium uppercase tracking-wide text-gray-500">{readable(task.kind)}</p><h3 className="mt-1 font-semibold text-gray-900">{task.title}</h3></div><Status value={task.status} /></div>
    <p className="mt-3 whitespace-pre-wrap text-sm text-gray-700">{task.summary}</p>
    <div className="mt-3 flex flex-wrap justify-between gap-2 text-xs text-gray-500"><span>{when(task.created_at)} IST</span>{conversationId && <Link className="font-medium text-primary-600 hover:underline" to={`/inbox?conversation=${encodeURIComponent(conversationId)}`}>Open conversation</Link>}</div>
    {task.resolution_note && <p className="mt-3 rounded-lg bg-gray-50 p-3 text-sm text-gray-700">Outcome: {task.resolution_note}</p>}
    {!resolved && <form className="mt-4 border-t border-gray-100 pt-4" onSubmit={(event) => { event.preventDefault(); if (note.trim() && !mutation.isPending) mutation.mutate(); }}>
      <label htmlFor={`resolution-${task.id}`} className="block text-sm font-medium text-gray-700">Record the outcome</label>
      <textarea id={`resolution-${task.id}`} value={note} onChange={(event) => setNote(event.target.value)} maxLength={2000} required rows={2} placeholder="What was checked or decided?" className="mt-2 w-full rounded-lg border border-gray-300 p-3 text-sm focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500" />
      <p className="mt-1 text-xs text-gray-500">Internal task update. This does not send a customer message.</p>
      <button type="submit" disabled={!note.trim() || mutation.isPending} className={`${buttonClass} mt-3`}>{mutation.isPending ? <Loader2 className="h-4 w-4 animate-spin" /> : <CheckCircle2 className="h-4 w-4" />}Mark resolved</button>
      {mutation.isError && <p role="alert" className="mt-2 text-sm text-red-700">Could not save the outcome. Refresh to check its status before trying again.</p>}
    </form>}
  </article>;
}

export default function AgentPilot() {
  const queryClient = useQueryClient();
  const query = useQuery({ queryKey, queryFn: ({ signal }) => getAgentPilot(signal), refetchInterval: 15000 });
  const refresh = () => { void queryClient.invalidateQueries({ queryKey }); };
  const control = useMutation({ mutationFn: ({ id, action }: { id: string; action: 'pause' | 'resume' }) => controlPilotSession(id, action), onSuccess: refresh });
  const data = query.data;
  const sessionsById = new Map(data?.sessions.map((session) => [session.id, session]));
  const openTasks = data?.tasks.filter((task) => !['resolved', 'cancelled'].includes(task.status)).length ?? 0;

  return <div className="mx-auto max-w-7xl space-y-6 p-4 sm:p-6 lg:p-8">
    <header className="flex flex-wrap items-start justify-between gap-4"><div><div className="flex items-center gap-2"><Bot className="h-6 w-6 text-primary-600" /><h1 className="text-2xl font-semibold text-gray-900">Agent Pilot</h1></div><p className="mt-2 text-sm text-gray-600">Founder-only conversation testing and staff tasks.</p></div><button className={buttonClass} onClick={() => void query.refetch()} disabled={query.isFetching}><RefreshCw className={clsx('h-4 w-4', query.isFetching && 'animate-spin')} />Refresh</button></header>
    <div className="rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">{data?.real_payments ? <><strong>Real payments authorized for the founder only.</strong> {data.native_payment_ready ? 'Confirming the quote in WhatsApp creates a real order and payable request. Fulfilment remains on hold for staff review.' : 'Native payment setup is incomplete; no payable request can be sent yet.'}</> : <><strong>Commercial actions are simulated.</strong> The pilot can reply to the configured test recipient. Quotes and proposed orders, payments or pickups shown here do not create real transactions.</>}</div>
    {query.isPending && <div role="status" className="flex items-center gap-2 py-10 text-gray-500"><Loader2 className="h-5 w-5 animate-spin" />Loading the pilot…</div>}
    {query.isError && <div role="alert" className="flex items-center gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800"><AlertCircle className="h-5 w-5 shrink-0" /><p>{data ? 'Updates are unavailable. The information below may be stale; refresh before changing controls.' : 'The pilot could not be loaded. Check the service connection and refresh.'}</p></div>}
    {data && <>
      <section aria-label="Pilot overview" className="grid gap-4 sm:grid-cols-2 xl:grid-cols-4">
        <div className="rounded-xl border border-gray-200 bg-white p-5"><p className="text-sm text-gray-500">Pilot state</p><div className="mt-2"><Status value={!data.configured ? 'not_configured' : data.enabled ? 'active' : 'paused'} /></div><p className="mt-2 text-xs text-gray-500">Founder test recipient only</p></div>
        <div className="rounded-xl border border-gray-200 bg-white p-5"><p className="text-sm text-gray-500">Test recipient</p><p className="mt-2 font-semibold text-gray-900">{data.recipient_masked || 'Not configured'}</p></div>
        <div className="rounded-xl border border-gray-200 bg-white p-5"><p className="text-sm text-gray-500">Conversation model</p><p className="mt-2 break-words font-semibold text-gray-900">{data.model || 'Not configured'}</p></div>
        <div className="rounded-xl border border-gray-200 bg-white p-5"><p className="text-sm text-gray-500">Open staff tasks</p><p className="mt-2 text-2xl font-semibold text-gray-900">{openTasks}</p></div>
      </section>
      <section aria-labelledby="pilot-sessions"><h2 id="pilot-sessions" className="mb-3 text-lg font-semibold text-gray-900">Conversations and memory</h2>
        {data.sessions.length === 0 ? <div className="rounded-xl border border-dashed border-gray-300 p-8 text-sm text-gray-500">No pilot conversation yet. When the pilot is enabled, message the CarbonCraft business number from the configured test recipient.</div> : <div className="space-y-4">{data.sessions.map((session) => {
          const paused = session.status === 'paused' || session.owner === 'human';
          return <article key={session.id} className="rounded-xl border border-gray-200 bg-white p-5">
            <div className="flex flex-wrap items-start justify-between gap-3"><div className="flex flex-wrap items-center gap-2"><Status value={session.status} /><span className="text-sm text-gray-500">Owner: {readable(session.owner)}</span></div><div className="flex flex-wrap gap-2"><Link to={`/inbox?conversation=${encodeURIComponent(session.conversation_id)}`} className={buttonClass}>Open chat<ArrowUpRight className="h-4 w-4" /></Link><button className={buttonClass} disabled={control.isPending || query.isError || !data.configured || (!paused && !data.enabled)} onClick={() => control.mutate({ id: session.id, action: paused ? 'resume' : 'pause' })}>{paused ? <Play className="h-4 w-4" /> : <Pause className="h-4 w-4" />}{paused ? 'Resume agent' : 'Pause agent'}</button></div></div>
            <p className="mt-4 whitespace-pre-wrap text-sm leading-relaxed text-gray-700">{session.summary || 'No saved conversation summary yet.'}</p>
            {session.last_error && <p role="alert" className="mt-3 rounded-lg bg-red-50 p-3 text-sm text-red-700">{session.last_error}</p>}
            <dl className="mt-4 grid gap-3 border-t border-gray-100 pt-4 text-xs text-gray-500 sm:grid-cols-3"><div><dt>Last customer message</dt><dd className="mt-1 text-gray-700">{when(session.last_inbound_at)}</dd></div><div><dt>Last agent reply</dt><dd className="mt-1 text-gray-700">{when(session.last_reply_at)}</dd></div><div><dt>Memory updated</dt><dd className="mt-1 text-gray-700">{when(session.updated_at)}</dd></div></dl>
          </article>;
        })}</div>}
        <p className="mt-2 text-xs text-gray-500">Pause stops autonomous replies for this session. Resume lets the pilot answer the next incoming message; it does not resend earlier replies.</p>
        {control.isError && <p role="alert" className="mt-2 text-sm text-red-700">Could not update the session. Refresh to check its current state before retrying.</p>}
        {control.isSuccess && <p role="status" className="mt-2 text-sm text-emerald-700">Session control updated.</p>}
      </section>
      <section aria-labelledby="pilot-tasks"><h2 id="pilot-tasks" className="mb-3 text-lg font-semibold text-gray-900">Staff tasks</h2>{data.tasks.length === 0 ? <p className="rounded-xl border border-gray-200 bg-white p-6 text-sm text-gray-500">No staff action requested yet.</p> : <div className="grid gap-4 lg:grid-cols-2">{data.tasks.map((task) => <TaskCard key={task.id} task={task} conversationId={sessionsById.get(task.session_id)?.conversation_id} onResolved={refresh} />)}</div>}</section>
      <section aria-labelledby="pilot-runs"><h2 id="pilot-runs" className="mb-3 text-lg font-semibold text-gray-900">Recent replies and proposals</h2><p className="mb-3 text-sm text-gray-500">A recorded proposal is not proof that a message was delivered. Check the conversation for delivery status.</p>{data.recent_runs.length === 0 ? <p className="rounded-xl border border-gray-200 bg-white p-6 text-sm text-gray-500">No agent runs recorded yet.</p> : <div className="space-y-4">{data.recent_runs.map((run) => <article key={run.id} className="rounded-xl border border-gray-200 bg-white p-5"><div className="flex flex-wrap items-center justify-between gap-2"><Status value={run.status} /><p className="text-xs text-gray-500">{when(run.created_at)} IST{run.latency_ms != null && ` · ${(run.latency_ms / 1000).toFixed(1)}s`}</p></div>{run.reply && <p className="mt-4 whitespace-pre-wrap rounded-lg bg-primary-50 p-4 text-sm leading-relaxed text-gray-800">{run.reply}</p>}{run.error && <p className="mt-3 text-sm text-red-700">{run.error}</p>}{([['Calculated quote', run.quote], ['Design suggestions', run.designs], ['Proposed staff actions', run.tasks], ['Model usage', run.metrics ?? null]] as const).filter(([, value]) => hasValue(value)).map(([label, value]) => <details key={label} className="mt-3 rounded-lg border border-gray-200 p-3"><summary className="cursor-pointer text-sm font-medium text-gray-700">{label}</summary><div className="mt-3 text-sm text-gray-700"><DetailValue value={value} /></div></details>)}</article>)}</div>}</section>
      <p className="text-xs text-gray-400">Times shown in IST. Refreshes every 15 seconds while this page is open. Last fetched {when(new Date(query.dataUpdatedAt).toISOString())}.</p>
    </>}
  </div>;
}
