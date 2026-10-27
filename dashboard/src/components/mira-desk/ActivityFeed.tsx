import { useState } from 'react';
import { Link } from 'react-router-dom';
import clsx from 'clsx';
import { BellRing, Bot, Palette, QrCode, Receipt, ShoppingBag, TriangleAlert, UserRound } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import type { DeskActivity, DeskActivityKind } from '../../services/miraDeskApi';
import { customerName, istDay, istTime, toDate } from './format';
import { panel } from './styles';

const KIND: Record<DeskActivityKind, { label: string; icon: LucideIcon; tone: string }> = {
  payment_request: { label: 'Payment request', icon: QrCode, tone: 'bg-emerald-50 text-emerald-700' },
  order: { label: 'Order', icon: ShoppingBag, tone: 'bg-sky-50 text-sky-700' },
  quote: { label: 'Quote', icon: Receipt, tone: 'bg-surface-inset text-ink-muted' },
  design: { label: 'Design', icon: Palette, tone: 'bg-violet-50 text-violet-700' },
  followup: { label: 'Follow-up', icon: BellRing, tone: 'bg-surface-inset text-ink-muted' },
  handback: { label: 'Handed to team', icon: UserRound, tone: 'bg-amber-50 text-amber-700' },
  returned: { label: 'Back with Mira', icon: Bot, tone: 'bg-indigo-50 text-indigo-700' },
  failure: { label: 'Failure', icon: TriangleAlert, tone: 'bg-red-50 text-red-700' },
};
const INITIAL = 12;
const HOUR = 3_600_000;

export default function ActivityFeed({ activity, now }: { activity: DeskActivity[]; now: number }) {
  const [expanded, setExpanded] = useState(false);
  const today = istDay(new Date(now));
  const rows = activity
    .map((entry) => ({ entry, at: toDate(entry.at) }))
    .filter((row): row is { entry: DeskActivity; at: Date } => !!row.at && now - row.at.getTime() <= 24 * HOUR)
    .sort((a, b) => b.at.getTime() - a.at.getTime());
  const visible = expanded ? rows : rows.slice(0, INITIAL);
  const groups: { label: string; rows: typeof rows }[] = [];
  for (const row of visible) {
    const label = now - row.at.getTime() <= HOUR ? 'Last hour' : istDay(row.at) === today ? 'Earlier today' : 'Yesterday';
    const last = groups[groups.length - 1];
    if (last?.label === label) last.rows.push(row); else groups.push({ label, rows: [row] });
  }

  return <section aria-labelledby="mira-desk-activity" className={`${panel} p-4 sm:p-5`}>
    <div className="flex items-baseline justify-between gap-2">
      <h2 id="mira-desk-activity" className="text-sm font-semibold text-ink">What Mira did</h2>
      <span className="text-[11px] text-ink-faint">Last 24 hours</span>
    </div>
    {rows.length === 0 ? <p className="mt-4 rounded-lg bg-surface-subtle px-3 py-6 text-center text-sm text-ink-muted">Quiet so far today.</p>
      : <div className="mt-3 space-y-4">{groups.map((group) => <div key={group.label}>
        <h3 className="text-[11px] font-semibold uppercase tracking-[0.12em] text-ink-faint">{group.label}</h3>
        <ol className="mt-1.5 space-y-0.5">{group.rows.map(({ entry, at }, index) => {
          const kind = KIND[entry.kind] ?? KIND.quote;
          const Icon = kind.icon;
          const who = entry.customer ? customerName({ customer: entry.customer }) : null;
          return <li key={`${entry.at}-${entry.conversation_id}-${index}`}>
            <Link to={`/inbox?conversation=${encodeURIComponent(entry.conversation_id)}`}
              className="-mx-2 flex items-start gap-2.5 rounded-lg px-2 py-1.5 transition-colors hover:bg-surface-subtle focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent">
              <span className={clsx('mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-md', kind.tone)}>
                <Icon aria-hidden="true" className="h-3.5 w-3.5" /><span className="sr-only">{kind.label}:</span>
              </span>
              <span className="min-w-0 flex-1 text-sm leading-snug">
                {who && <span className="font-medium text-ink">{who} </span>}
                <span className={entry.kind === 'failure' ? 'text-status-urgent' : 'text-ink-muted'}>{entry.text}</span>
              </span>
              <time dateTime={at.toISOString()} className="mt-0.5 shrink-0 text-[11px] tabular-nums text-ink-faint">{istTime(at)}</time>
            </Link>
          </li>;
        })}</ol>
      </div>)}</div>}
    {rows.length > INITIAL && <button type="button" onClick={() => setExpanded((value) => !value)}
      className="mt-3 rounded-lg px-2 py-1 text-xs font-medium text-accent hover:bg-accent-soft focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent">
      {expanded ? 'Show fewer' : `Show all ${rows.length}`}
    </button>}
  </section>;
}
