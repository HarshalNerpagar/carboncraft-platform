import { useState } from 'react';
import { Link } from 'react-router-dom';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { Activity, AlertCircle, ArrowDownLeft, ArrowUpRight, Bot, Check, CheckCircle2, ChevronLeft, ChevronRight, Clock3, CreditCard, Flame, Image, ListChecks, Loader2, MessageSquare, Pause, Play, RefreshCw, Search, ShieldCheck, Sparkles, Users, X } from 'lucide-react';
import clsx from 'clsx';
import PickupQueue from '../components/PickupQueue';
import { cancelPilotFollowup, controlPilotSession, getAgentPilot, resolvePilotTask, reviewPilotLead } from '../services/agentPilotApi';
import type { AgentPilotOverview, PilotLead, PilotRun, PilotSession, PilotTask, PilotValue, QuotaWindow } from '../services/agentPilotApi';

const queryKey = ['customer-pilot'];
const buttonClass = 'inline-flex items-center justify-center gap-2 rounded-lg border border-gray-200 bg-white px-3 py-2 text-sm font-medium text-gray-700 transition-colors hover:bg-gray-50 focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary-600 disabled:cursor-not-allowed disabled:opacity-50';
const readable = (value: string) => value.replaceAll('_', ' ');
const when = (value?: string | null) => value ? new Date(value).toLocaleString('en-IN', {
  day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Kolkata',
}) : 'Not yet';
const number = (value: number) => new Intl.NumberFormat('en-IN').format(value);
const money = (value: string | number) => new Intl.NumberFormat('en-IN', { style: 'currency', currency: 'INR', maximumFractionDigits: 0 }).format(Number(value));
const isOpen = (task: PilotTask) => !['resolved', 'cancelled'].includes(task.status);
const isFallback = (session: PilotSession) => session.owner === 'legacy' || session.status === 'fallback';
const fallbackNotice = (session: PilotSession) => isFallback(session) && session.last_error === 'subscription_usage_fallback';
const attention = (session: PilotSession) => session.needs_attention || (!!session.last_error && !fallbackNotice(session)) || session.open_task_count > 0;
const ownerLabel = (session: PilotSession) => session.owner === 'human' ? 'Staff owns chat' : isFallback(session) ? 'Existing WhatsApp flow' : 'Mira owns chat';
const followupPending = (session: PilotSession) => session.followups?.some((f) => ['scheduled', 'queued', 'needs_review'].includes(f.status));

function Status({ value }: { value: string }) {
  return <span className={clsx('inline-flex items-center rounded-full px-2.5 py-1 text-xs font-medium capitalize',
    ['active', 'sent', 'completed', 'resolved', 'ready', 'success', 'verified'].includes(value) ? 'bg-emerald-50 text-emerald-700' :
      ['error', 'failed', 'unknown', 'authentication', 'bridge_unavailable'].includes(value) ? 'bg-red-50 text-red-700' : value === 'fallback' ? 'bg-blue-50 text-blue-700' : 'bg-amber-50 text-amber-800')}>{value === 'fallback' ? 'Existing flow active' : value === 'usage_limit' ? 'Allowance reached' : readable(value)}</span>;
}
function Heat({ heat }: { heat?: string }) {
  const value = heat || 'unknown';
  return <span className={clsx('inline-flex items-center gap-1 rounded-md px-2 py-1 text-xs font-semibold', value === 'hot' ? 'bg-orange-50 text-orange-700' : value === 'warm' ? 'bg-amber-50 text-amber-700' : 'bg-gray-100 text-gray-600')}>{value === 'hot' && <Flame className="h-3 w-3" />}{value === 'unknown' ? 'Unassessed' : `${value[0].toUpperCase()}${value.slice(1)} lead`}</span>;
}
function DetailValue({ value, currency }: { value: PilotValue; currency?: string }) {
  if (value === null) return <span className="text-gray-400">Not recorded</span>;
  if (Array.isArray(value)) return <ul className="space-y-2">{value.map((item, index) => <li key={index} className="rounded-lg bg-gray-50 p-3"><DetailValue value={item} currency={currency} /></li>)}</ul>;
  if (typeof value === 'object') {
    const objectCurrency = typeof value.currency === 'string' ? value.currency : currency;
    return <dl className="space-y-2">{Object.entries(value).map(([key, item]) => {
      const isInr = key.endsWith('_paise') && typeof item === 'number' && objectCurrency === 'INR';
      return <div key={key} className="grid gap-1 sm:grid-cols-[9rem_1fr]"><dt className="capitalize text-gray-500">{readable(isInr ? key.replace(/_paise$/, '') : key)}</dt><dd className="min-w-0 break-words">{isInr ? money(item / 100) : <DetailValue value={item} currency={objectCurrency} />}</dd></div>;
    })}</dl>;
  }
  return <span className="whitespace-pre-wrap break-words">{typeof value === 'boolean' ? value ? 'Yes' : 'No' : String(value)}</span>;
}
function TaskCard({ task, refresh, disabled }: { task: PilotTask; refresh: () => void; disabled: boolean }) {
  const [note, setNote] = useState('');
  const mutation = useMutation({ mutationFn: () => resolvePilotTask(task.id, note.trim()), onSuccess: () => { setNote(''); refresh(); } });
  return <article className="rounded-xl border border-gray-200 bg-white p-4">
    <div className="flex items-start justify-between gap-3"><div><p className="text-[11px] font-semibold uppercase tracking-wider text-gray-500">{readable(task.kind)}</p><h4 className="mt-1 text-sm font-semibold text-gray-900">{task.title}</h4></div><Status value={task.status} /></div>
    <p className="mt-2 whitespace-pre-wrap text-sm leading-relaxed text-gray-600">{task.summary}</p>
    <p className="mt-2 text-xs text-gray-400">{when(task.created_at)}</p>
    {task.resolution_note && <p className="mt-3 rounded-lg bg-gray-50 p-3 text-sm text-gray-700">Outcome: {task.resolution_note}</p>}
    {isOpen(task) && <details className="mt-3 border-t border-gray-100 pt-3"><summary className="cursor-pointer text-sm font-medium text-primary-700">Record staff outcome</summary><form className="mt-3" onSubmit={(event) => { event.preventDefault(); if (note.trim() && !mutation.isPending && !disabled) mutation.mutate(); }}>
      <label htmlFor={`resolution-${task.id}`} className="sr-only">Outcome for {task.title}</label>
      <textarea id={`resolution-${task.id}`} value={note} onChange={(event) => setNote(event.target.value)} maxLength={1200} required rows={2} placeholder="What was checked or decided?" className="w-full rounded-lg border border-gray-300 p-3 text-sm focus:border-primary-500 focus:outline-none focus:ring-1 focus:ring-primary-500" />
      <div className="mt-2 flex flex-wrap items-center justify-between gap-2"><p className="text-xs text-gray-500">Internal note. No customer message is sent.</p><button type="submit" disabled={!note.trim() || mutation.isPending || disabled} className={buttonClass}><CheckCircle2 className="h-4 w-4" />Mark resolved</button></div>
      {mutation.isError && <p role="alert" className="mt-2 text-sm text-red-700">Could not save. Refresh to check before retrying.</p>}
    </form></details>}
  </article>;
}
function LeadReview({ session, refresh, disabled }: { session: PilotSession; refresh: () => void; disabled: boolean }) {
  const [heat, setHeat] = useState<PilotLead['heat']>(session.lead?.heat ?? 'unknown');
  const [intent, setIntent] = useState<PilotLead['intent']>(session.lead?.intent ?? 'other');
  const [reason, setReason] = useState('');
  const mutation = useMutation({ mutationFn: () => reviewPilotLead(session.id, { heat, intent, reason: reason.trim() }), onSuccess: () => { setReason(''); refresh(); } });
  return <details className="mt-3"><summary className="cursor-pointer text-xs font-semibold text-primary-700">Review lead assessment</summary>
    <form className="mt-3 space-y-3" onSubmit={(event) => { event.preventDefault(); if (reason.trim() && !disabled && !mutation.isPending) mutation.mutate(); }}>
      <div className="grid grid-cols-2 gap-3"><label className="text-xs font-medium text-gray-600">Lead heat<select aria-label="Lead heat" value={heat} onChange={(e) => setHeat(e.target.value as PilotLead['heat'])} className="mt-1 w-full rounded-lg border border-gray-300 bg-white p-2 text-sm">{['hot', 'warm', 'cold', 'unknown'].map((v) => <option key={v} value={v}>{readable(v)}</option>)}</select></label>
      <label className="text-xs font-medium text-gray-600">Customer intent<select aria-label="Customer intent" value={intent} onChange={(e) => setIntent(e.target.value as PilotLead['intent'])} className="mt-1 w-full rounded-lg border border-gray-300 bg-white p-2 text-sm">{['buying', 'browsing', 'support', 'not_interested', 'other'].map((v) => <option key={v} value={v}>{readable(v)}</option>)}</select></label></div>
      <label className="block text-xs font-medium text-gray-600">Reason for your review<textarea value={reason} onChange={(e) => setReason(e.target.value)} maxLength={400} required rows={2} className="mt-1 w-full rounded-lg border border-gray-300 p-2 text-sm" /></label>
      <button className={buttonClass} disabled={!reason.trim() || disabled || mutation.isPending}><Check className="h-4 w-4" />Save review</button>
      {mutation.isSuccess && <p role="status" className="text-xs text-emerald-700">Staff review saved.</p>}{mutation.isError && <p role="alert" className="text-xs text-red-700">Could not save the review. Refresh before retrying.</p>}
    </form>
  </details>;
}
function RunCard({ run }: { run: PilotRun }) {
  return <article className="border-l-2 border-gray-200 pl-4">
    <div className="flex flex-wrap items-center justify-between gap-2"><Status value={run.status} /><span className="text-xs text-gray-500">{when(run.created_at)}{run.latency_ms != null && ` · ${(run.latency_ms / 1000).toFixed(1)}s`}</span></div>
    {run.reply && <p className="mt-3 whitespace-pre-wrap rounded-xl rounded-tl-none bg-gray-50 p-4 text-sm leading-relaxed text-gray-800">{run.reply}</p>}
    {run.error && <p className="mt-2 text-sm text-red-700">{readable(run.error)}</p>}
    <details className="mt-2"><summary className="cursor-pointer text-xs font-medium text-gray-500">Quote, actions and recorded usage</summary><div className="mt-2 space-y-3 text-xs">{([['Quote', run.quote], ['Designs', run.designs], ['Staff actions', run.tasks], ['Model usage', run.metrics ?? null]] as const).filter(([, v]) => v != null && (!Array.isArray(v) || v.length > 0)).map(([label, value]) => <section key={label}><h5 className="mb-2 font-semibold text-gray-700">{label}</h5><DetailValue value={value} /></section>)}</div></details>
  </article>;
}
function Quota({ label, window }: { label: string; window: QuotaWindow }) {
  const used = Math.max(0, Math.min(100, window.used_percent));
  return <div><div className="mb-1 flex justify-between text-xs"><span className="text-gray-500">{label} · {window.window_minutes >= 1440 ? `${Math.round(window.window_minutes / 1440)} days` : `${Math.round(window.window_minutes / 60)} hours`}</span><span className="font-medium text-gray-700">{used.toFixed(0)}% used</span></div><div role="progressbar" aria-label={`${label} usage`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={used} className="h-1.5 overflow-hidden rounded-full bg-gray-100"><div className={clsx('h-full rounded-full', used >= 85 ? 'bg-amber-500' : 'bg-primary-500')} style={{ width: `${used}%` }} /></div><p className="mt-1 text-[11px] text-gray-400">Resets {when(new Date(window.resets_at * 1000).toISOString())}</p></div>;
}
function AttemptUsage({ data }: { data: AgentPilotOverview }) {
  const usage = data.attempt_usage_today;
  if (!usage) return null;
  const unknown = Math.max(0, usage.attempts - usage.measured_attempts);
  return <section className="mt-5 border-t border-gray-100 pt-4" aria-labelledby="attempt-usage-heading">
    <div className="flex flex-wrap items-start justify-between gap-2">
      <div><h3 id="attempt-usage-heading" className="text-sm font-semibold text-gray-900">Where service usage goes</h3>
        <p className="mt-1 text-xs text-gray-500">New attempt tracking · today · includes attempts cancelled before delivery</p></div>
      <p className="text-xs text-gray-600">{number(usage.measured_attempts)} measured of {number(usage.attempts)} attempts</p>
    </div>
    {usage.attempts === 0 ? <p className="mt-3 rounded-lg bg-gray-50 p-3 text-sm text-gray-600">Tracking is ready. New model attempts will appear here; earlier replies remain in the totals above.</p> : <>
      <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-5">{([
        ['chat', 'Customer chats'], ['founder', 'Founder tests'], ['followup', 'Follow-ups'], ['design', 'Design generation'],
        ['staff', 'Private staff requests'],
        ['staff_design', 'Private design previews'],
      ] as const).map(([key, label]) => {
        const group = usage.by_workload[key];
        const attempts = group?.attempts ?? 0;
        const measured = group?.measured_attempts ?? 0;
        return <article key={key} className="min-w-0 rounded-xl border border-gray-100 bg-gray-50/60 p-3">
          <h4 className="text-xs font-semibold text-gray-700">{label}</h4>
          <p className="mt-1 text-[11px] text-gray-500">{number(attempts)} attempts · {number(measured)} measured</p>
          <dl className="mt-3 space-y-1 text-xs">
            <div className="flex justify-between gap-2"><dt className="text-gray-500">Input tokens</dt><dd className="font-medium tabular-nums text-gray-800">{measured ? number(group?.input_tokens ?? 0) : 'Not measured'}</dd></div>
            <div className="flex justify-between gap-2"><dt className="text-gray-500">Cached input</dt><dd className="tabular-nums text-gray-600">{measured ? number(group?.cached_input_tokens ?? 0) : 'Not measured'}</dd></div>
            <div className="flex justify-between gap-2"><dt className="text-gray-500">Output tokens</dt><dd className="font-medium tabular-nums text-gray-800">{measured ? number(group?.output_tokens ?? 0) : 'Not measured'}</dd></div>
          </dl>
          {attempts > measured && <p className="mt-3 text-[11px] text-amber-800">{number(attempts - measured)} without a token reading</p>}
        </article>;
      })}</div>
      <p className="mt-3 text-xs text-gray-600">{unknown ? `${number(unknown)} attempts have unknown token usage, including ${number(usage.unreported_attempts)} awaiting a report. Unknown does not mean zero.` : 'All recorded attempts have a token reading.'}</p>
    </>}
    <p className="mt-3 text-[11px] leading-relaxed text-gray-500">These figures overlap the totals above; do not add them together. Cached input is included in input tokens. Image-generation usage and other Codex work are not fully represented here. This breakdown does not assign the account’s weekly allowance to individual tasks.{usage.sample_capped ? ' Only the latest 10,000 attempts today are shown.' : ''}</p>
  </section>;
}

function Usage({ data }: { data: AgentPilotOverview }) {
  const usage = data.usage_today;
  const health = data.runtime_health;
  const stale = !health?.updated_at || Date.now() - new Date(health.updated_at).getTime() > 15 * 60 * 1000;
  return <section className="rounded-2xl border border-gray-200 bg-white p-5" aria-labelledby="usage-heading"><div className="flex flex-wrap items-center justify-between gap-2"><h2 id="usage-heading" className="flex flex-wrap items-center gap-2 text-sm font-semibold text-gray-900"><Activity className="h-4 w-4 text-primary-600" />Capacity & usage today{data.subscription_tier === 'pro_20x' && <span className="rounded-md bg-primary-50 px-2 py-1 text-[11px] font-medium text-primary-700">Pro · 20× confirmed</span>}</h2><span className="text-xs text-gray-500">Since midnight IST</span></div>
    <div className="mt-4 grid gap-5 md:grid-cols-2 xl:grid-cols-4"><div><p className="text-xs text-gray-500">Text input / output tokens</p><p className="mt-1 font-semibold text-gray-900">{number(usage.input_tokens)} <span className="font-normal text-gray-300">/</span> {number(usage.output_tokens)}</p><p className="mt-1 text-xs text-gray-400">{number(usage.cached_input_tokens)} input tokens cached</p></div>
      <div><p className="text-xs text-gray-500">Measured replies</p><p className="mt-1 font-semibold text-gray-900">{number(usage.measured_runs)} <span className="text-xs font-normal text-gray-500">of {number(usage.runs)} runs</span></p><p className="mt-1 text-xs text-gray-400">{usage.average_latency_ms != null ? `${(usage.average_latency_ms / 1000).toFixed(1)}s average generation · ` : ''}{usage.failed_runs} failed runs</p></div>
      <div className="space-y-3">{health?.quota?.primary ? <Quota label="Primary allowance" window={health.quota.primary} /> : <><p className="text-xs text-gray-500">Subscription allowance</p><p className="mt-1 text-sm text-gray-600">No current quota reading</p></>}{health?.quota?.secondary && <Quota label="Secondary allowance" window={health.quota.secondary} />}</div>
      <div><p className="mb-2 text-xs text-gray-500">Worker status</p><Status value={stale ? 'unknown' : health?.state || 'unknown'} />{health?.state === 'usage_limit' && <p className="mt-2 text-xs leading-relaxed text-gray-600">The existing flow covers eligible chats. Payment and sensitive cases stay with staff.</p>}<p className="mt-2 text-xs text-gray-400">{stale ? 'Health reading missing or older than 15 minutes.' : `Checked ${when(health?.updated_at)}`}</p>{health?.cooldown_until && <p className="mt-1 text-xs text-amber-700">Retry after {when(new Date(health.cooldown_until * 1000).toISOString())}</p>}</div></div>
    <p className="mt-4 border-t border-gray-100 pt-3 text-[11px] leading-relaxed text-gray-500">Recorded text usage is not a remaining subscription balance. Image generation uses the same subscription but is not included in these token totals. {usage.sample_capped ? 'Usage is limited to the latest 10,000 runs today.' : 'Allowance readings are shown only when reported by Codex.'}</p>
    <AttemptUsage data={data} />
  </section>;
}

export default function AgentPilot() {
  const queryClient = useQueryClient();
  const [offset, setOffset] = useState(0);
  const [filter, setFilter] = useState('all');
  const [search, setSearch] = useState('');
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [tab, setTab] = useState('overview');
  const query = useQuery({ queryKey: [...queryKey, offset], queryFn: ({ signal }) => getAgentPilot(signal, offset), refetchInterval: 15000 });
  const refresh = () => { void queryClient.invalidateQueries({ queryKey }); };
  const control = useMutation({ mutationFn: ({ id, action }: { id: string; action: 'pause' | 'resume' }) => controlPilotSession(id, action), onSuccess: refresh });
  const cancelFollowup = useMutation({ mutationFn: cancelPilotFollowup, onSuccess: refresh });
  const data = query.data;
  const sessions = data?.sessions ?? [];
  const counts = { all: sessions.length, attention: sessions.filter(attention).length, hot: sessions.filter((s) => s.lead?.heat === 'hot').length, followups: sessions.filter(followupPending).length };
  const filtered = sessions.filter((s) => (filter === 'all' || (filter === 'attention' && attention(s)) || (filter === 'hot' && s.lead?.heat === 'hot') || (filter === 'followups' && followupPending(s))) && `${s.customer_name} ${s.phone_masked} ${s.lead?.goal || ''} ${s.summary || ''}`.toLowerCase().includes(search.toLowerCase()));
  const selected = filtered.find((s) => s.id === selectedId) ?? filtered[0];
  const selectedTasks = data?.tasks.filter((t) => t.session_id === selected?.id) ?? [];
  const selectedRuns = data?.recent_runs.filter((r) => r.session_id === selected?.id) ?? [];
  const paused = selected?.status === 'paused' || selected?.owner === 'human';
  const fallback = !!selected && isFallback(selected);
  const capacityBlocked = ['usage_limit', 'authentication'].includes(data?.runtime_health?.state || '');
  const disabled = query.isError || query.isFetching && !data;
  const changePage = (next: number) => { setOffset(next); setSelectedId(null); };

  return <div className="mx-auto max-w-[1600px] space-y-5 p-4 sm:p-6 lg:p-8">
    <header className="flex flex-wrap items-center justify-between gap-4"><div><div className="mb-1 flex items-center gap-2 text-xs font-semibold uppercase tracking-[0.16em] text-primary-600"><span className="h-1.5 w-1.5 rounded-full bg-primary-600" />CarbonCraft · Mira</div><h1 className="text-2xl font-semibold tracking-tight text-gray-900 sm:text-3xl">Sales & Support</h1><p className="mt-1 text-sm text-gray-500">Understand every conversation. Keep the next step clear.</p></div><div className="flex items-center gap-3">{data && <Status value={!data.configured ? 'not_configured' : data.enabled ? 'active' : 'paused'} />}<button aria-label="Refresh" className={buttonClass} onClick={() => void query.refetch()} disabled={query.isFetching}><RefreshCw className={clsx('h-4 w-4', query.isFetching && 'animate-spin')} /><span className="hidden sm:inline">Refresh</span></button></div></header>
    {query.isPending && <div role="status" className="flex items-center gap-2 rounded-2xl border border-gray-200 bg-white p-10 text-gray-500"><Loader2 className="h-5 w-5 animate-spin" />Loading the agent desk…</div>}
    {query.isError && <div role="alert" className="flex items-center gap-3 rounded-xl border border-red-200 bg-red-50 p-4 text-sm text-red-800"><AlertCircle className="h-5 w-5 shrink-0" /><p>{data ? 'Updates are unavailable. Displayed information may be stale. Controls are paused until refresh succeeds.' : 'The desk could not be loaded. Check the connection and refresh.'}</p></div>}
    {data && <>
      <div className="flex flex-wrap items-center justify-between gap-3 rounded-xl border border-gray-200 bg-white px-4 py-3 text-xs"><div className="flex flex-wrap items-center gap-x-5 gap-y-2"><span className="flex items-center gap-2 font-medium text-gray-700"><ShieldCheck className="h-4 w-4 text-primary-600" />{data.mode === 'production' ? 'Production · CarbonCraft WhatsApp' : `Founder pilot · ${data.recipient_masked || 'No recipient configured'}`}</span><span className="text-gray-500">{data.model || 'No model configured'}</span><span className={data.real_payments && data.payment_ready ? 'text-emerald-700' : 'text-amber-700'}>{data.real_payments ? data.payment_ready ? `Real payments · ${data.payment_mechanism === 'hosted_link' ? 'payment links ready' : 'native requests ready'}` : 'Payment setup incomplete' : 'Payments simulated'}</span></div><Link to="/orders" className="inline-flex items-center gap-1 font-medium text-primary-700">Orders<ArrowUpRight className="h-3.5 w-3.5" /></Link></div>
      <section aria-label="Conversation queues" className="grid grid-cols-2 gap-3 xl:grid-cols-4">{([
        ['all', 'Conversations', MessageSquare, 'bg-primary-50 text-primary-600', 'In this page of the desk'],
        ['attention', 'Needs attention', AlertCircle, 'bg-rose-50 text-rose-600', 'Open tasks or agent issues'],
        ['hot', 'Hot leads', Flame, 'bg-orange-50 text-orange-600', 'Assessment, not a conversion'],
        ['followups', 'Follow-ups', Clock3, 'bg-blue-50 text-blue-600', 'Scheduled or awaiting review'],
      ] as const).map(([key, label, Icon, color, caption]) => <button key={key} onClick={() => setFilter(key)} aria-pressed={filter === key} className={clsx('rounded-xl border bg-white p-4 text-left transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary-600 sm:p-5', filter === key ? 'border-primary-400 ring-1 ring-primary-100' : 'border-gray-200 hover:border-gray-300')}><div className="flex items-center justify-between gap-2"><span className="text-xs font-medium text-gray-600 sm:text-sm">{label}</span><span className={`rounded-lg p-2 ${color}`}><Icon className="h-4 w-4" /></span></div><p className="mt-2 text-2xl font-semibold tracking-tight text-gray-900">{counts[key]}</p><p className="mt-1 hidden text-xs text-gray-400 sm:block">{caption}</p></button>)}</section>
      <section className="grid min-h-[540px] gap-4 xl:grid-cols-[minmax(280px,0.8fr)_minmax(0,1.65fr)]" aria-label="Conversation workspace">
        <div className="flex min-w-0 flex-col overflow-hidden rounded-2xl border border-gray-200 bg-white"><div className="border-b border-gray-100 p-4"><div className="mb-3 flex items-center justify-between"><h2 className="text-sm font-semibold text-gray-900">{filter === 'all' ? 'All conversations' : filter === 'attention' ? 'Needs attention' : filter === 'hot' ? 'Hot leads' : 'Follow-ups'}</h2><span className="text-xs text-gray-400">{filtered.length}</span></div><label className="relative block"><Search className="absolute left-3 top-2.5 h-4 w-4 text-gray-400" /><input aria-label="Search conversations" value={search} onChange={(e) => setSearch(e.target.value)} placeholder="Search name, goal or last 4 digits" className="w-full rounded-lg border border-gray-200 bg-gray-50 py-2 pl-9 pr-3 text-sm outline-none focus:border-primary-400 focus:ring-1 focus:ring-primary-400" /></label></div>
          <div className="max-h-[680px] flex-1 overflow-y-auto">{filtered.length === 0 ? <div className="p-8 text-center"><MessageSquare className="mx-auto mb-3 h-7 w-7 text-gray-300" /><p className="text-sm font-medium text-gray-600">{sessions.length ? 'No matching conversations' : 'No conversations yet'}</p><p className="mt-2 text-xs leading-relaxed text-gray-400">{sessions.length ? 'Try another queue or search.' : 'New eligible WhatsApp chats will appear here.'}</p></div> : filtered.map((session) => <button key={session.id} onClick={() => { setSelectedId(session.id); setTab('overview'); }} aria-pressed={selected?.id === session.id} className={clsx('block w-full border-b border-gray-100 p-4 text-left transition-colors focus-visible:outline focus-visible:outline-2 focus-visible:outline-inset focus-visible:outline-primary-500', selected?.id === session.id ? 'bg-primary-50/60 shadow-[inset_3px_0_0_0] shadow-primary-500' : 'hover:bg-gray-50')}><div className="flex items-start justify-between gap-2"><div className="min-w-0"><p className="truncate text-sm font-semibold text-gray-900">{session.customer_name}</p><p className="mt-0.5 text-[11px] text-gray-400">{session.phone_masked} · {when(session.last_inbound_at)}</p></div>{attention(session) && <AlertCircle aria-label="Needs attention" className="mt-0.5 h-4 w-4 shrink-0 text-rose-500" />}</div><p className="mt-2 line-clamp-2 text-xs leading-relaxed text-gray-600">{session.lead?.goal || session.summary || 'Waiting for the first conversation summary.'}</p><div className="mt-3 flex flex-wrap items-center gap-2"><Heat heat={session.lead?.heat} /><span className="flex items-center gap-1 text-[11px] text-gray-500">{session.owner === 'human' ? <Users className="h-3 w-3" /> : <Bot className="h-3 w-3" />}{ownerLabel(session)}</span>{session.orders.some((o) => o.payment_verified) && <span className="text-[11px] font-medium text-emerald-700">Payment verified</span>}</div></button>)}</div>
          <div className="flex items-center justify-between border-t border-gray-100 p-3 text-xs text-gray-500"><span>{data.total_sessions ? `${offset + 1}–${Math.min(offset + data.limit, data.total_sessions)} of ${data.total_sessions}` : '0 conversations'}</span><div className="flex gap-1"><button aria-label="Previous conversations" className={buttonClass} disabled={offset === 0 || query.isFetching} onClick={() => changePage(Math.max(0, offset - data.limit))}><ChevronLeft className="h-4 w-4" /></button><button aria-label="Next conversations" className={buttonClass} disabled={offset + data.limit >= data.total_sessions || query.isFetching} onClick={() => changePage(offset + data.limit)}><ChevronRight className="h-4 w-4" /></button></div></div>
        </div>
        <div className="min-w-0 overflow-hidden rounded-2xl border border-gray-200 bg-white">{selected ? <>
          <div className="border-b border-gray-100 p-5"><div className="flex flex-wrap items-start justify-between gap-3"><div><div className="flex flex-wrap items-center gap-2"><h2 className="text-lg font-semibold text-gray-900">{selected.customer_name}</h2><Heat heat={selected.lead?.heat} /></div><p className="mt-1 text-xs text-gray-500">{selected.phone_masked} · {fallback ? 'Existing WhatsApp flow owns this conversation' : paused ? 'Staff owns this conversation' : 'Mira owns this conversation'}</p></div><div className="flex flex-wrap gap-2"><Link to={`/inbox?conversation=${encodeURIComponent(selected.conversation_id)}`} className={buttonClass}>Open chat<ArrowUpRight className="h-4 w-4" /></Link><button className={buttonClass} disabled={control.isPending || disabled || !data.configured || (paused && (!data.enabled || capacityBlocked))} onClick={() => control.mutate({ id: selected.id, action: paused ? 'resume' : 'pause' })}>{paused ? <Play className="h-4 w-4" /> : <Pause className="h-4 w-4" />}{paused ? 'Resume Mira' : 'Take over'}</button></div></div>
          {control.isError && control.variables?.id === selected.id && <p role="alert" className="mt-3 text-xs text-red-700">Could not change ownership. Refresh to check before retrying.</p>}{control.isSuccess && control.variables?.id === selected.id && <p role="status" className="mt-3 text-xs text-emerald-700">Ownership updated. Resume applies to the next customer message.</p>}
          <nav aria-label="Conversation details" className="-mb-5 mt-5 flex gap-5 overflow-x-auto">{[['overview', 'Overview', Sparkles], ['tasks', `Staff tasks (${selectedTasks.filter(isOpen).length})`, ListChecks], ['activity', 'Reply history', Activity]].map(([key, label, Icon]) => <button key={String(key)} onClick={() => setTab(String(key))} aria-current={tab === key ? 'page' : undefined} className={clsx('flex shrink-0 items-center gap-2 border-b-2 pb-3 text-xs font-semibold', tab === key ? 'border-primary-600 text-primary-700' : 'border-transparent text-gray-500 hover:text-gray-800')}><Icon className="h-4 w-4" />{String(label)}</button>)}</nav></div>
          <div className="space-y-5 p-5">
            {selected.last_error && !fallbackNotice(selected) && <div role="alert" className="flex gap-2 rounded-lg bg-red-50 p-3 text-sm text-red-700"><AlertCircle className="h-4 w-4 shrink-0" />{selected.last_error === 'quota_fallback_staff_review' ? 'Codex capacity is paused. This payment or sensitive case needs staff assistance.' : readable(selected.last_error)}</div>}
            {fallback && <section className="rounded-xl border border-blue-100 bg-blue-50 p-4"><div className="flex items-center gap-2"><Status value="fallback" /></div><p className="mt-2 text-sm leading-relaxed text-blue-900">The existing WhatsApp flow is handling this conversation while Codex capacity recovers. Mira returns on the customer's next message after a fresh capacity check confirms availability.</p><p className="mt-2 text-xs text-blue-700">You can take over at any time. Earlier replies are not replayed.</p></section>}
            {tab === 'overview' && <>
              <section className="rounded-xl border border-primary-100 bg-primary-50/40 p-4"><div className="flex flex-wrap items-center justify-between gap-2"><h3 className="text-xs font-semibold uppercase tracking-wider text-primary-700">Customer intent</h3><span className="text-[11px] text-gray-500">{selected.lead?.source === 'staff_review' ? 'Reviewed by staff' : 'Agent assessment · reviewable'}</span></div><p className="mt-2 text-sm font-semibold text-gray-900">{selected.lead?.goal || 'Goal not established yet'}</p><p className="mt-2 text-sm leading-relaxed text-gray-600">{selected.lead?.reason || 'Mira will assess intent from the conversation. No buying intent has been assumed.'}</p><div className="mt-3 flex flex-wrap items-center gap-2 text-xs text-gray-500"><span className="capitalize">{readable(selected.lead?.intent || 'not assessed')}</span>{selected.lead?.updated_at && <span>· {when(selected.lead.updated_at)}</span>}</div><LeadReview key={selected.id} session={selected} refresh={refresh} disabled={disabled} /></section>
              <section><h3 className="flex items-center gap-2 text-sm font-semibold text-gray-900"><ArrowUpRight className="h-4 w-4 text-primary-600" />Next step</h3><p className="mt-2 text-sm leading-relaxed text-gray-700">{fallback ? 'Continue through the existing WhatsApp flow, or take over for personal assistance.' : selected.lead?.next_action || (paused ? 'Staff reviews the conversation before handing it back to Mira.' : 'Wait for the customer’s next message.')}</p><p className="mt-1 text-[11px] text-gray-400">{fallback ? 'Routing changes never replay old replies or start a new payment.' : 'Suggested by the conversation assessment. Payment and order facts are checked below.'}</p></section>
              {!!selected.followups?.length && <section className="rounded-xl border border-blue-100 bg-blue-50/40 p-4"><h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-gray-900"><Clock3 className="h-4 w-4 text-blue-600" />Follow-up plan</h3><div className="space-y-3">{selected.followups.slice(0, 3).map((followup) => <div key={followup.id}><div className="flex flex-wrap items-center justify-between gap-2"><span className="text-xs font-medium text-gray-700">{when(followup.due_at)} IST</span><Status value={followup.status} /></div><p className="mt-1 text-sm text-gray-600">{followup.reason}</p>{['scheduled', 'queued', 'needs_review'].includes(followup.status) && <button className="mt-2 inline-flex items-center gap-1 text-xs font-medium text-gray-600 hover:text-red-700 disabled:opacity-50" disabled={disabled || cancelFollowup.isPending} onClick={() => cancelFollowup.mutate(followup.id)}><X className="h-3 w-3" />Cancel follow-up</button>}</div>)}</div>{cancelFollowup.isError && <p role="alert" className="mt-2 text-xs text-red-700">Could not cancel. Refresh to check its state.</p>}</section>}
              <section><h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-gray-900"><CreditCard className="h-4 w-4 text-primary-600" />Orders & payment</h3>{selected.orders.length ? <div className="space-y-3">{selected.orders.map((order) => <div key={order.id} className="rounded-xl border border-gray-200 p-4"><div className="flex flex-wrap items-center justify-between gap-2"><Link className="inline-flex items-center gap-1 text-sm font-semibold text-primary-700" to={`/orders?order=${encodeURIComponent(order.id)}`}>{order.order_number}<ArrowUpRight className="h-3.5 w-3.5" /></Link><Status value={order.payment_verified ? 'verified' : order.payment_status} /></div><div className="mt-3 grid grid-cols-3 gap-2 text-xs"><div><p className="text-gray-500">Total</p><p className="mt-1 font-semibold text-gray-900">{money(order.amount_inr)}</p></div><div><p className="text-gray-500">Advance credited</p><p className="mt-1 font-semibold text-gray-900">{money(order.advance_paid_inr)}</p></div><div><p className="text-gray-500">Order stage</p><p className="mt-1 font-medium capitalize text-gray-700">{readable(order.status)}</p></div></div><div className="mt-3 flex flex-wrap gap-x-4 gap-y-1 border-t border-gray-100 pt-3 text-[11px] text-gray-500"><span>{order.address_received ? '✓ Address received' : 'Address pending'}</span><span>{order.details_received ? '✓ Card details received' : 'Card details pending'}</span>{order.needs_review && <span className="font-medium text-amber-700">Staff review required</span>}</div></div>)}</div> : <p className="rounded-xl border border-dashed border-gray-200 p-4 text-sm text-gray-500">No order linked to this conversation yet.</p>}</section>
              {!!selected.design_jobs.length && <section><h3 className="mb-3 flex items-center gap-2 text-sm font-semibold text-gray-900"><Image className="h-4 w-4 text-primary-600" />Design previews</h3><div className="space-y-2">{selected.design_jobs.slice(0, 3).map((design) => <div key={design.id} className="rounded-xl border border-gray-200 p-3"><div className="flex items-center justify-between gap-2"><span className="text-xs text-gray-500">{when(design.created_at)}</span><Status value={design.status} /></div><p className="mt-2 text-sm text-gray-700">{design.brief}</p>{design.error && <p className="mt-1 text-xs text-red-700">{readable(design.error)}</p>}</div>)}</div><p className="mt-2 text-[11px] text-gray-400">Open chat to inspect the shared preview. A preview is not a production approval.</p></section>}
              <details className="rounded-xl border border-gray-200 p-4"><summary className="cursor-pointer text-sm font-semibold text-gray-700">Conversation memory & last action</summary><p className="mt-3 whitespace-pre-wrap text-sm leading-relaxed text-gray-600">{selected.summary || 'No saved summary yet.'}</p>{selected.last_action && <div className="mt-4 border-t border-gray-100 pt-3"><div className="flex flex-wrap items-center justify-between gap-2"><h4 className="flex items-center gap-1 text-xs font-semibold text-gray-600"><ArrowDownLeft className="h-3.5 w-3.5" />Last recorded action</h4><Status value={selected.last_action.status} /></div><p className="mt-2 whitespace-pre-wrap text-sm leading-relaxed text-gray-600">{selected.last_action.reply || 'No reply text recorded for this action.'}</p></div>}<div className="mt-3 flex flex-wrap gap-3 text-[11px] text-gray-400"><span>Customer: {when(selected.last_inbound_at)}</span><span>Agent: {when(selected.last_reply_at)}</span></div></details>
            </>}
            {tab === 'tasks' && (selectedTasks.length ? <div className="space-y-3">{[...selectedTasks].sort((a, b) => Number(isOpen(b)) - Number(isOpen(a))).map((task) => <TaskCard key={task.id} task={task} refresh={refresh} disabled={disabled} />)}</div> : <div className="py-12 text-center"><CheckCircle2 className="mx-auto h-8 w-8 text-emerald-400" /><p className="mt-3 text-sm font-medium text-gray-700">No staff tasks for this conversation</p></div>)}
            {tab === 'activity' && <><p className="text-xs leading-relaxed text-gray-500">Recorded proposals and send attempts. Check the Inbox for delivered/read receipts.</p>{selectedRuns.length ? <div className="space-y-6">{selectedRuns.map((run) => <RunCard key={run.id} run={run} />)}</div> : <p className="py-8 text-center text-sm text-gray-500">No recent runs on this page.</p>}</>}
          </div>
        </> : <div className="flex h-full min-h-[300px] flex-col items-center justify-center p-8 text-center"><Bot className="h-10 w-10 text-gray-200" /><h2 className="mt-4 font-semibold text-gray-600">Your conversation workspace</h2><p className="mt-2 max-w-xs text-sm text-gray-400">Select a conversation to review intent, payment, previews and the next action.</p></div>}</div>
      </section>
      <PickupQueue />
      <Usage data={data} />
      <p className="text-center text-[11px] text-gray-400">Times in IST · Updates every 15 seconds · Last fetched {when(new Date(query.dataUpdatedAt).toISOString())} · Queue counts cover the current page</p>
    </>}
  </div>;
}
