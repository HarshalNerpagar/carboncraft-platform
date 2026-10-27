import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import clsx from 'clsx';
import { BookOpenCheck, ChevronDown, LoaderCircle } from 'lucide-react';
import MiraLearningReview from '../MiraLearningReview';
import { getLearningReview } from '../../services/miraDeskApi';
import { focusRing } from './styles';

/** Collapsed by default; the review is only fetched once a person opens it. */
export default function LearningReviewSection() {
  const [open, setOpen] = useState(false);
  const query = useQuery({ queryKey: ['customer-pilot', 'learning-review'], queryFn: ({ signal }) => getLearningReview(signal), enabled: open, staleTime: 60_000 });
  return <div className="space-y-3">
    <button type="button" aria-expanded={open} aria-controls="mira-desk-learning" onClick={() => setOpen((value) => !value)}
      className={clsx('flex w-full items-center justify-between gap-3 rounded-2xl border border-hairline bg-surface px-4 py-3 text-left shadow-card transition-colors hover:border-hairline-strong sm:px-5', focusRing)}>
      <span className="flex min-w-0 items-center gap-2.5">
        <BookOpenCheck aria-hidden="true" className="h-4 w-4 shrink-0 text-ink-muted" />
        <span className="min-w-0"><span className="block text-sm font-semibold text-ink">Learning review</span>
          <span className="block text-xs text-ink-muted">Mira’s scheduled review of recent chats. Read-only.</span></span>
      </span>
      <ChevronDown aria-hidden="true" className={clsx('h-4 w-4 shrink-0 text-ink-muted transition-transform', open && 'rotate-180')} />
    </button>
    {open && <div id="mira-desk-learning">
      {query.isPending ? <p role="status" className="flex items-center gap-2 px-1 text-sm text-ink-muted"><LoaderCircle aria-hidden="true" className="h-4 w-4 motion-safe:animate-spin" />Loading the learning review…</p>
        : query.isError ? <p role="alert" className="px-1 text-sm text-status-urgent">The learning review could not be loaded. <button type="button" className="font-medium underline" onClick={() => void query.refetch()}>Retry</button></p>
          : query.data ? <MiraLearningReview review={query.data} />
            : <p className="px-1 text-sm text-ink-muted">No learning review is configured.</p>}
    </div>}
  </div>;
}
