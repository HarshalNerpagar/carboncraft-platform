import { useState } from 'react';
import { Wrench } from 'lucide-react';
import type { MiraEntry } from '../../../../services/miraApi';

export default function MiraEngineering({ entry, disabled, isAdmin, onDecision }: {
  entry: MiraEntry; disabled: boolean; isAdmin: boolean;
  onDecision: (action: 'release' | 'cancel', packageId?: string) => Promise<void>;
}) {
  const [reviewed, setReviewed] = useState(false);
  const work = entry.result?.engineering;
  if (!work) return null;
  const labels: Record<string, string> = {
    queued: 'Engineering queued', investigating: 'Investigating the capability', building: 'Building a repair',
    testing: 'Testing with disposable data', reviewing: 'Independent code review', release_review: 'Tested change · release review needed',
    release_queued: 'Release queued', deploying: 'Publishing and checking health', deployed: 'Repair deployed',
    no_change: 'Existing capability found', failed: 'Engineering needs attention', needs_information: 'A business decision is needed', cancelled: 'Engineering cancelled',
  };
  const review = entry.status === 'eng_review';
  const canCancel = ['eng_queued', 'eng_working', 'eng_release', 'eng_review', 'eng_failed'].includes(entry.status);
  return <section aria-label="Mira engineering progress" className="space-y-2 rounded-xl border border-indigo-100 bg-indigo-50/40 p-3">
    <p className="flex items-center gap-2 text-xs font-semibold text-indigo-800"><Wrench size={14} /><span role="status">{labels[work.phase] || 'Engineering in progress'}</span></p>
    <p className="whitespace-pre-wrap break-words text-sm leading-relaxed text-slate-700">{work.summary}</p>
    {work.phase === 'deployed' && <p className="text-xs text-slate-500">The original request is being prepared again with current context. Customer actions still use their normal review.</p>}
    {work.review_reason && <p className="break-words text-xs text-amber-900">{work.review_reason}</p>}
    {!!work.changed_files?.length && <details className="text-xs text-slate-600"><summary className="cursor-pointer">Changed files and test results</summary><ul className="mt-2 space-y-1 break-all">{work.changed_files.map(path => <li key={path}>{path}</li>)}</ul><pre className="mt-2 max-h-48 overflow-auto whitespace-pre-wrap break-words">{work.tests}</pre></details>}
    {review && isAdmin && entry.result?.engineering_patch && <>
      <details className="text-xs text-slate-600"><summary className="cursor-pointer">Review exact code changes</summary><pre className="mt-2 max-h-80 overflow-auto whitespace-pre-wrap break-words rounded bg-white p-2">{entry.result.engineering_patch}</pre></details>
      <label className="flex items-start gap-2 text-xs text-slate-600"><input type="checkbox" checked={reviewed} onChange={e => setReviewed(e.target.checked)} className="mt-0.5" />I reviewed this change and its effect on the live system.</label>
      <button disabled={disabled || !reviewed || !work.package_id} onClick={() => onDecision('release', work.package_id)} className="rounded-lg bg-indigo-600 px-3 py-2 text-xs font-medium text-white disabled:opacity-40">Release reviewed fix</button>
    </>}
    {isAdmin && canCancel && <button disabled={disabled} onClick={() => onDecision('cancel')} className="block rounded px-1 py-1 text-xs text-slate-500 underline disabled:opacity-40">Cancel engineering work</button>}
  </section>;
}
