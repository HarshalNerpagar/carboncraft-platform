import clsx from 'clsx';
import { RefreshCw } from 'lucide-react';
import type { DeskMira, DeskStuck } from '../../services/miraDeskApi';
import MiraStatePill from './MiraStatePill';
import { formatAgo } from './format';
import { focusRing } from './styles';
import { useNow } from './useNow';

function UpdatedAgo({ updatedAt, stale }: { updatedAt: number; stale: boolean }) {
  const now = useNow(1000);
  if (!updatedAt) return <span className="text-xs text-ink-faint">Loading…</span>;
  return <span className={clsx('text-xs tabular-nums', stale ? 'font-medium text-status-waiting' : 'text-ink-muted')}>
    Updated {formatAgo(now - updatedAt)}
  </span>;
}

function StuckNumber({ stuck }: { stuck?: DeskStuck }) {
  if (!stuck) return null;
  const n = stuck.intent_unowned;
  return <span data-testid="stuck-number" title="Customers who want to buy and have nobody responsible for them"
    className={clsx('rounded-full px-3 py-1 text-xs font-semibold tabular-nums ring-1',
      n > 0 ? 'bg-status-urgent-tint text-status-urgent ring-red-200' : 'bg-status-healthy-tint text-status-healthy ring-green-200')}>
    {n} stuck
  </span>;
}

export default function DeskHeader({ mira, stuck, updatedAt, stale, fetching, onRefresh }: {
  mira?: DeskMira; stuck?: DeskStuck; updatedAt: number; stale: boolean; fetching: boolean; onRefresh: () => void;
}) {
  return <header className="flex flex-wrap items-end justify-between gap-x-6 gap-y-3">
    <div className="min-w-0">
      <p className="text-[11px] font-semibold uppercase tracking-[0.16em] text-accent">CarbonCraft · Mira</p>
      <h1 className="mt-1 text-2xl font-semibold tracking-tight text-ink">Sales & Support</h1>
      <p className="mt-1 text-sm text-ink-muted">What needs a person, and what Mira already handled.</p>
    </div>
    <div className="flex items-center gap-3">
      <StuckNumber stuck={stuck} />
      <MiraStatePill state={mira?.state} detail={mira?.detail} />
      <UpdatedAgo updatedAt={updatedAt} stale={stale} />
      <button type="button" aria-label="Refresh" title="Refresh now" onClick={onRefresh} disabled={fetching}
        className={clsx('rounded-lg border border-hairline bg-surface p-2 text-ink-muted transition-colors hover:border-hairline-strong hover:text-ink disabled:cursor-wait', focusRing)}>
        <RefreshCw aria-hidden="true" className={clsx('h-4 w-4', fetching && 'motion-safe:animate-spin')} />
      </button>
    </div>
  </header>;
}
