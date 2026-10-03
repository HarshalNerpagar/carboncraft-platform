import { ArrowUpRight, BookOpenCheck, Clock3 } from 'lucide-react';
import { Link } from 'react-router-dom';
import type { PilotLearningReview } from '../services/agentPilotApi';

const when = (value: string) => new Date(value).toLocaleString('en-IN', {
  day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', timeZone: 'Asia/Kolkata',
});

export default function MiraLearningReview({ review }: { review?: PilotLearningReview }) {
  if (!review) return null;
  const report = review.last_review;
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
    <p className="mt-3 text-xs leading-relaxed text-gray-500">Reports need review; they do not change Mira’s knowledge automatically.</p>
  </section>;
}
