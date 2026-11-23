import { useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { ArrowUpRight, BookOpenCheck, Clock3, GraduationCap } from 'lucide-react';
import { Link } from 'react-router-dom';
import { addPilotLesson, approvePilotLesson, editPilotLesson, getPilotLessons, retirePilotLesson } from '../services/agentPilotApi';
import type { PilotLearningAnalysis, PilotLearningReview, PilotLesson, PilotLessonText } from '../services/agentPilotApi';

const when = (value: string) => new Date(value).toLocaleString('en-IN', {
  day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Kolkata',
});

const analysisLabels: Record<PilotLearningAnalysis['status'], string> = {
  queued: 'Analysis queued', running: 'Review in progress', retry_wait: 'Retry scheduled',
  ready: 'Analysis ready for review', failed: 'Analysis failed', deferred: 'Analysis deferred',
  no_evidence: 'Not enough evidence',
};
const categoryLabels = { strength: 'Working well', conversation: 'Conversation', knowledge_gap: 'Knowledge gap',
  capability_gap: 'Capability gap', runtime: 'Runtime issue', uncertain: 'Uncertain' };

function AnalysisUsage({ analysis }: { analysis: PilotLearningAnalysis }) {
  if (!analysis.attempts) return null;
  const number = (value: unknown): value is number => typeof value === 'number' && Number.isFinite(value) && value >= 0;
  const measured = analysis.attempt_usage.filter(a => number(a.metrics.input_tokens) && number(a.metrics.output_tokens));
  const missing = Math.max(0, analysis.attempts - measured.length);
  const sum = (key: 'input_tokens' | 'output_tokens') => measured.reduce((n, a) => n + (a.metrics[key] || 0), 0).toLocaleString('en-IN');
  return <div className="mt-3 rounded-lg bg-gray-50 p-3 text-xs text-gray-600" aria-label="Analysis token usage">
    <p className="font-medium text-gray-700">Analysis usage · {analysis.attempts} {analysis.attempts === 1 ? 'attempt' : 'attempts'}</p>
    <p className="mt-1">{measured.length ? `${sum('input_tokens')} input / ${sum('output_tokens')} output tokens measured` : 'Token usage not measured'}{missing > 0 ? ` · ${missing} ${missing === 1 ? 'attempt has' : 'attempts have'} no complete token reading` : ''}</p>
    <p className="mt-1 text-[11px] text-gray-500">This review only, separate from customer replies. Token readings are not a weekly allowance balance.</p>
    <details className="mt-2"><summary className="cursor-pointer text-[11px]">Attempt details</summary><ul className="mt-2 space-y-1">{analysis.attempt_usage.map(a => <li key={a.attempt} className="break-words">Attempt {a.attempt} · {a.outcome.replaceAll('_', ' ')} · {a.model || 'Model not recorded'}{number(a.metrics.cached_input_tokens) ? ` · ${a.metrics.cached_input_tokens.toLocaleString('en-IN')} input tokens cached (included in input)` : ''}</li>)}</ul></details>
  </div>;
}

function AnalysisReview({ analysis }: { analysis: PilotLearningAnalysis }) {
  const result = analysis.status === 'ready' ? analysis.result : undefined;
  const sources = new Map((analysis.cases || []).map(c => [c.alias, c.conversation_id]));
  const sourceLinks = (aliases: string[]) => <div className="mt-2 flex flex-wrap gap-2">{[...new Set(aliases)].map(alias => sources.has(alias)
    ? <Link key={alias} to={`/inbox?conversation=${encodeURIComponent(sources.get(alias)!)}`} aria-label={`Review source ${alias}`} className="inline-flex items-center gap-1 rounded bg-primary-50 px-2 py-1 text-[11px] font-medium text-primary-700 hover:bg-primary-100">Case {alias}<ArrowUpRight className="h-3 w-3" aria-hidden="true" /></Link>
    : <span key={alias} className="text-[11px] text-gray-500">Case {alias}</span>)}</div>;
  const waiting = analysis.status === 'queued' || analysis.status === 'running';
  return <section aria-label="Conversation analysis" className="mt-4 border-t border-gray-100 pt-4">
    <div className="flex flex-wrap items-center justify-between gap-2"><h3 className="text-sm font-semibold text-gray-900">Conversation analysis</h3><span className={`rounded-full px-2.5 py-1 text-xs font-medium ${analysis.status === 'failed' ? 'bg-red-50 text-red-700' : waiting ? 'bg-blue-50 text-blue-700' : 'bg-amber-50 text-amber-800'}`}>{analysisLabels[analysis.status] || 'Review status unavailable'}</span></div>
    {analysis.status === 'queued' && <p className="mt-2 text-xs text-gray-500">A bounded sample is waiting for review. Customer conversations take priority.</p>}
    {analysis.status === 'running' && <p className="mt-2 text-xs text-gray-500">Comparing sampled Mira replies, staff feedback and customer context.</p>}
    {analysis.status === 'failed' && <p className="mt-2 text-xs text-red-700">The review could not finish. No lessons were published.</p>}
    {analysis.status === 'deferred' && <p className="mt-2 text-xs text-amber-800">The analysis is deferred. The saved evidence remains available for review.</p>}
    {analysis.status === 'no_evidence' && <p className="mt-2 text-xs text-gray-500">There is not enough suitable conversation evidence for a written review.</p>}
    {analysis.retry_at && <p className="mt-2 text-xs text-gray-600">Next attempt: {when(analysis.retry_at)} IST</p>}
    {analysis.coverage && <p className="mt-2 text-[11px] leading-relaxed text-gray-500">{analysis.coverage.cases_sampled} cases sampled from {analysis.coverage.eligible_case_pool.toLocaleString('en-IN')} eligible cases.{analysis.coverage.pool_capped ? ' The eligible pool reached its sampling limit.' : ''}{analysis.coverage.text_only ? ' Text only; images were not reviewed.' : ''}{analysis.cases?.some(c => c.truncated) ? ' Some chat excerpts were shortened.' : ''}</p>}
    {result && <details className="mt-3 rounded-xl border border-indigo-100 bg-indigo-50/40 p-3">
      <summary className="cursor-pointer text-sm font-medium text-primary-700">Read findings and proposed lessons</summary>
      <p className="mt-3 whitespace-pre-wrap break-words text-sm leading-relaxed text-gray-700">{result.summary}</p>
      {!!result.findings.length && <div className="mt-4"><h4 className="text-xs font-semibold text-gray-700">Findings</h4><ul className="mt-2 space-y-3">{result.findings.map((finding, i) => <li key={i} className="rounded-lg border border-gray-100 bg-white p-3"><span className="text-[11px] font-medium text-primary-700">{categoryLabels[finding.category]}</span><p className="mt-1 break-words text-sm leading-relaxed text-gray-700">{finding.diagnosis}</p><p className="mt-2 break-words text-xs leading-relaxed text-gray-500">Evidence: {finding.evidence}</p>{sourceLinks(finding.case_aliases)}</li>)}</ul></div>}
      {!!result.lesson_candidates.length && <div className="mt-4"><h4 className="text-xs font-semibold text-gray-700">Proposed lessons · not published</h4><ol className="mt-2 space-y-3">{result.lesson_candidates.map((lesson, i) => <li key={i} className="rounded-lg border border-gray-100 bg-white p-3"><p className="break-words text-sm font-medium leading-relaxed text-gray-800">{lesson.lesson}</p><dl className="mt-2 space-y-2 text-xs leading-relaxed">{([['Use when', lesson.situation ?? lesson.applies_when], ['Evidence', lesson.evidence], ['Do not apply when', lesson.counterexample], ['Test before adopting', lesson.evaluation_scenario]] as const).filter(([, value]) => !!value).map(([label, value]) => <div key={label}><dt className="font-medium text-gray-600">{label}</dt><dd className="break-words text-gray-500">{value}</dd></div>)}</dl>{sourceLinks(lesson.case_aliases)}</li>)}</ol></div>}
      {!!result.questions.length && <div className="mt-4"><h4 className="text-xs font-semibold text-gray-700">Questions for your team</h4><ul className="mt-2 space-y-2">{result.questions.map((item, i) => <li key={i} className="rounded-lg bg-white p-3"><p className="break-words text-sm leading-relaxed text-gray-700">{item.question}</p>{sourceLinks(item.case_aliases)}</li>)}</ul></div>}
      {!!result.limitations.length && <div className="mt-4"><h4 className="text-xs font-semibold text-gray-700">Review limits</h4><ul className="mt-2 list-disc space-y-1 pl-4 text-xs leading-relaxed text-gray-500">{result.limitations.map((limit, i) => <li key={i} className="break-words">{limit}</li>)}</ul></div>}
      {analysis.finished_at && <p className="mt-3 text-[11px] text-gray-400">Reviewed {when(analysis.finished_at)} IST{analysis.model ? ` · ${analysis.model}` : ''}</p>}
    </details>}
    <AnalysisUsage analysis={analysis} />
  </section>;
}

const small = 'rounded-lg border border-gray-200 bg-white px-3 py-1.5 text-xs font-medium text-gray-700 hover:bg-gray-50 disabled:opacity-40';
const field = 'w-full rounded-lg border border-gray-200 bg-white p-2 text-sm text-gray-800';
const origin = { founder: 'Owner', staff: 'Team', self_review: 'Mira’s review' } as const;
const failure = (error: unknown) => (error as { response?: { data?: { detail?: unknown } } }).response?.data?.detail;

function LessonForm({ initial, label, busy, onSave, onCancel }: { initial: PilotLessonText; label: string; busy: boolean; onSave: (value: PilotLessonText) => void; onCancel: () => void }) {
  const [situation, setSituation] = useState(initial.situation);
  const [lesson, setLesson] = useState(initial.lesson);
  return <form className="mt-2 space-y-2" onSubmit={event => { event.preventDefault(); onSave({ situation: situation.trim(), lesson: lesson.trim(), stages: initial.stages }); }}>
    <input aria-label="When this happens" placeholder="When this happens (a kind of moment, in general words)" maxLength={200} value={situation} onChange={event => setSituation(event.target.value)} className={field} />
    <textarea aria-label="What Mira should do" placeholder="What a good seller does then" rows={3} maxLength={470} value={lesson} onChange={event => setLesson(event.target.value)} className={field} />
    <p className="text-[11px] leading-relaxed text-gray-500">General guidance only: no customer details, amounts or links. Prices and facts always come from the approved facts.</p>
    <div className="flex gap-2"><button type="submit" disabled={busy || !situation.trim() || !lesson.trim()} className={small}>{label}</button><button type="button" onClick={onCancel} className={small}>Cancel</button></div>
  </form>;
}

function LessonRow({ item, busy, run }: { item: PilotLesson; busy: boolean; run: (job: () => Promise<void>) => void }) {
  const [mode, setMode] = useState<'view' | 'edit' | 'retire'>('view');
  const [reason, setReason] = useState('');
  const done = () => setMode('view');
  return <li className="rounded-lg border border-gray-100 p-3">
    <p className="break-words text-sm leading-relaxed text-gray-800"><span className="font-medium">When {item.situation}:</span> {item.lesson}</p>
    <p className="mt-1.5 text-[11px] leading-relaxed text-gray-500">
      <span className="mr-1.5 rounded bg-gray-100 px-1.5 py-0.5 font-medium text-gray-600">{origin[item.source]}</span>
      {item.created_by ? `Taught by ${item.created_by} · ` : ''}{when(item.created_at)} IST
      {item.reviewed_at && item.status !== 'candidate' ? ` · ${item.status === 'live' ? 'approved' : 'retired'} by ${item.reviewed_by || 'a teammate'} ${when(item.reviewed_at)} IST` : ''}
      {item.status === 'live' ? ` · cited ${item.uses} ${item.uses === 1 ? 'time' : 'times'}` : ''}
      {item.retired_reason ? ` · ${item.retired_reason}` : ''}
      {item.conversation_id && <> · <Link to={`/inbox?conversation=${encodeURIComponent(item.conversation_id)}`} className="font-medium text-primary-700 hover:underline">Source chat</Link></>}
    </p>
    {mode === 'edit' && <LessonForm initial={item} label="Save changes" busy={busy} onCancel={done} onSave={value => { run(() => editPilotLesson(item.id, value)); done(); }} />}
    {mode === 'retire' && <form className="mt-2 flex flex-wrap gap-2" onSubmit={event => { event.preventDefault(); run(() => retirePilotLesson(item.id, reason.trim())); done(); }}>
      <input aria-label="Why retire this lesson" placeholder="Why is this no longer right?" maxLength={200} value={reason} onChange={event => setReason(event.target.value)} className={`${field} sm:flex-1`} />
      <button type="submit" disabled={busy || !reason.trim()} className={small}>Confirm retire</button><button type="button" onClick={done} className={small}>Cancel</button></form>}
    {mode === 'view' && item.status !== 'retired' && <div className="mt-2 flex flex-wrap gap-2">
      {item.status === 'candidate' && <button type="button" disabled={busy} onClick={() => run(() => approvePilotLesson(item.id))} className={small}>Approve</button>}
      {item.status === 'candidate' && <button type="button" disabled={busy} onClick={() => setMode('edit')} className={small}>Edit</button>}
      <button type="button" disabled={busy} onClick={() => setMode('retire')} className={small}>Retire</button></div>}
  </li>;
}

function LearnedLessons() {
  const client = useQueryClient();
  const [adding, setAdding] = useState(false);
  const [message, setMessage] = useState('');
  const query = useQuery({ queryKey: ['customer-pilot', 'lessons'], queryFn: ({ signal }) => getPilotLessons(signal), staleTime: 15_000 });
  const change = useMutation({ mutationFn: (job: () => Promise<void>) => job(),
    onSuccess: () => { setMessage(''); void client.invalidateQueries({ queryKey: ['customer-pilot', 'lessons'] }); },
    onError: error => setMessage(typeof failure(error) === 'string' ? String(failure(error)) : 'The change could not be saved. Try again.') });
  const run = (job: () => Promise<void>) => change.mutate(job);
  const all = query.data?.lessons ?? [];
  // Say where live lessons actually reach: only the owner brain, unless the backend reports lessons.base_brain is on.
  const liveTitle = query.data?.live_reach === 'all_chats' ? 'Live: Mira uses these in her chats when they fit'
    : 'Live: used only in owner-brain chats';
  const groups = [['candidate', 'Waiting for your review'], ['live', liveTitle]] as const;
  const retired = all.filter(item => item.status === 'retired');
  return <section aria-labelledby="mira-learned-heading" className="rounded-2xl border border-gray-200 bg-white p-5">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><h2 id="mira-learned-heading" className="flex items-center gap-2 text-sm font-semibold text-gray-900"><GraduationCap className="h-4 w-4 text-primary-600" />What Mira has learned</h2>
        <p className="mt-1 text-xs leading-relaxed text-gray-500">Taught in any chat or proposed by Mira’s own review. Live lessons are guidance she weighs, never rules: prices, links and facts stay with the system.{query.data ? ` ${query.data.built_in_count} built-in lessons are used too.` : ''}</p></div>
      {!adding && <button type="button" onClick={() => setAdding(true)} className={small}>Add a lesson</button>}
    </div>
    {adding && <LessonForm initial={{ situation: '', lesson: '', stages: [] }} label="Add lesson" busy={change.isPending} onCancel={() => setAdding(false)} onSave={value => { run(() => addPilotLesson(value)); setAdding(false); }} />}
    {message && <p role="alert" className="mt-3 text-xs text-red-700">{message}</p>}
    {query.isPending && <p role="status" className="mt-3 text-xs text-gray-500">Loading what Mira has learned…</p>}
    {query.isError && <p role="alert" className="mt-3 text-xs text-red-700">The lessons could not be loaded. <button type="button" className="font-medium underline" onClick={() => void query.refetch()}>Retry</button></p>}
    {query.data && !all.length && <p className="mt-3 text-sm text-gray-500">Nothing has been taught yet. Tell Mira what to do differently in any chat, or add a lesson here.</p>}
    {groups.map(([status, title]) => {
      const items = all.filter(item => item.status === status);
      return !!items.length && <div key={status} className="mt-4"><h3 className="text-xs font-semibold text-gray-700">{title} ({items.length})</h3>
        <ul className="mt-2 space-y-2">{items.map(item => <LessonRow key={item.id} item={item} busy={change.isPending} run={run} />)}</ul></div>;
    })}
    {!!retired.length && <details className="mt-4 border-t border-gray-100 pt-3"><summary className="cursor-pointer text-xs font-medium text-primary-700">Retired ({retired.length})</summary>
      <ul className="mt-2 space-y-2">{retired.map(item => <LessonRow key={item.id} item={item} busy={change.isPending} run={run} />)}</ul></details>}
  </section>;
}

export default function MiraLearningReview({ review }: { review?: PilotLearningReview }) {
  return <div className="space-y-4"><LearnedLessons />{review && <ReviewReport review={review} />}</div>;
}

function ReviewReport({ review }: { review: PilotLearningReview }) {
  const report = review.last_review;
  const history = (review.analysis_history || []).filter(item => item.id !== report?.id).slice(0, 5);
  const coverage = report?.coverage;
  const capped = coverage?.session_sample_capped || Object.values(coverage?.record_caps || {}).some(Boolean);
  return <section aria-labelledby="mira-learning-heading" className="rounded-2xl border border-gray-200 bg-white p-5">
    <div className="flex flex-wrap items-start justify-between gap-3">
      <div><h2 id="mira-learning-heading" className="flex items-center gap-2 text-sm font-semibold text-gray-900"><BookOpenCheck className="h-4 w-4 text-primary-600" />Learning review</h2>
        <p className="mt-1 text-xs text-gray-500">{review.enabled ? review.cadence : 'Scheduled reviews are paused.'}</p></div>
      <span className={`rounded-full px-2.5 py-1 text-xs font-medium ${report ? 'bg-amber-50 text-amber-800' : 'bg-gray-100 text-gray-600'}`}>{report ? 'Evidence ready for review' : 'No review report yet'}</span>
    </div>
    {review.enabled && review.next_due_at && <p className="mt-3 flex items-center gap-1.5 text-xs text-gray-600"><Clock3 className="h-3.5 w-3.5 shrink-0" />Next review: {when(review.next_due_at)} IST</p>}
    {report && <details className="mt-4 border-t border-gray-100 pt-3">
      <summary className="cursor-pointer text-sm font-medium text-primary-700">Review evidence</summary>
      <p className="mt-3 text-xs text-gray-500">{when(report.window_start)} to {when(report.window_end)} IST</p>
      {coverage && <p className={`mt-2 text-xs leading-relaxed ${capped ? 'text-amber-800' : 'text-gray-500'}`}>{capped ? 'Sample capped. ' : ''}Up to {coverage.session_cap.toLocaleString('en-IN')} conversations per review.{Object.values(coverage.record_caps).some(Boolean) ? ' Some activity lists reached their sampling limit.' : ''}{coverage.older_history_omitted ? ' Older history is not included.' : ''}{coverage.founder_and_excluded_tests_omitted ? ' Founder and excluded test chats are omitted.' : ''}</p>}
      <dl className="mt-3 grid grid-cols-2 gap-3 md:grid-cols-3">{([
        ['sessions_sampled', 'Conversations sampled'], ['mira_runs', 'Mira turns sampled'],
        ['staff_entries', 'Private staff contributions'], ['human_continuations', 'Human continuations'],
        ['successful_orders', 'Successful orders observed'], ['failed_runs', 'Failed runs'],
      ] as const).map(([key, label]) => <div key={key} className="rounded-lg bg-gray-50 p-3"><dt className="text-xs text-gray-500">{label}</dt><dd className="mt-1 text-lg font-semibold text-gray-900">{report.counts[key].toLocaleString('en-IN')}</dd></div>)}</dl>
      {report.candidates.length ? <ul className="mt-4 space-y-3">{report.candidates.map(candidate => {
        const conversations = [...new Set((candidate.evidence || []).flatMap(item => item.conversation_id ? [item.conversation_id] : []))].slice(0, 5);
        return <li key={candidate.kind} className="rounded-lg border border-gray-100 p-3"><div className="flex items-start justify-between gap-3 text-sm text-gray-700"><span>{candidate.label}</span><span className="shrink-0 rounded-md bg-gray-100 px-2 py-0.5 text-xs font-medium">{candidate.count.toLocaleString('en-IN')}</span></div>
          {!!conversations.length && <div className="mt-2 flex flex-wrap gap-2">{conversations.map((id, index) => <Link key={id} to={`/inbox?conversation=${encodeURIComponent(id)}`} aria-label={`${candidate.label}: review chat ${index + 1}`} className="inline-flex items-center gap-1 rounded-md bg-primary-50 px-2 py-1 text-xs font-medium text-primary-700 hover:bg-primary-100 focus-visible:outline focus-visible:outline-2 focus-visible:outline-primary-600">Review chat {index + 1}<ArrowUpRight className="h-3 w-3" aria-hidden="true" /></Link>)}</div>}
        </li>;
      })}</ul> : <p className="mt-3 text-sm text-gray-500">No improvement candidates were recorded in this report.</p>}
      <p className="mt-3 text-[11px] leading-relaxed text-gray-500">Human continuations are observations, not a failure score. Review the evidence before deciding what to change.</p>
      <p className="mt-2 break-words text-[11px] text-gray-400">Review version: {review.runtime_version}</p>
    </details>}
    {report?.analysis && <AnalysisReview analysis={report.analysis} />}
    {!!history.length && <details className="mt-4 border-t border-gray-100 pt-3">
      <summary className="cursor-pointer text-sm font-medium text-primary-700">Previous reviews ({history.length})</summary>
      <div role="region" aria-label="Previous conversation reviews" className="mt-3 space-y-3">{history.map(item => <article key={item.id} className="rounded-xl border border-gray-200 p-3">
        <h3 className="text-xs font-medium text-gray-600">{when(item.window_start)} to {when(item.window_end)} IST</h3>
        <AnalysisReview analysis={item.analysis} />
      </article>)}</div>
    </details>}
    <p className="mt-3 text-xs leading-relaxed text-gray-500">Reports need review; they do not change Mira’s knowledge automatically.</p>
  </section>;
}
