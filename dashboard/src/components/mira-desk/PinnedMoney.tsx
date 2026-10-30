import { useId } from 'react';
import clsx from 'clsx';
import { BadgeIndianRupee } from 'lucide-react';
import type { DeskItem } from '../../services/miraDeskApi';
import { formatInr } from './format';
import { focusRing } from './styles';
import QueueItem from './QueueItem';

export const PINNED_SHOWN = 5;

/** Payments to confirm stay above the list whatever their age, so fresh work never buries them and they never bury it. */
export default function PinnedMoney({ items, count, totalInr, now, disabled, onShowAll, onChanged }: {
  items: DeskItem[]; count: number; totalInr: number; now: number; disabled: boolean; onShowAll: () => void; onChanged: () => Promise<unknown>;
}) {
  const titleId = useId();
  const shown = items.slice(0, PINNED_SHOWN);
  const total = Math.max(count, items.length);
  return <section aria-labelledby={titleId} data-testid="pinned-money" className="mt-4 rounded-xl border border-emerald-200 bg-emerald-50/50 p-2.5 sm:p-3">
    <div className="flex flex-wrap items-center justify-between gap-x-3 gap-y-1 px-1">
      <p id={titleId} className="flex items-center gap-1.5 text-sm font-semibold text-emerald-900">
        <BadgeIndianRupee aria-hidden="true" className="h-4 w-4" />Payments to confirm: {total}{totalInr > 0 ? `, ${formatInr(totalInr)}` : ''}
      </p>
      {total > shown.length && <button type="button" onClick={onShowAll}
        className={clsx('rounded-lg px-2 py-1 text-xs font-medium text-emerald-900 hover:bg-emerald-100', focusRing)}>Show all {total}</button>}
    </div>
    <ul className="mt-2 space-y-2.5" aria-label="Payments to confirm">
      {shown.map((item) => <QueueItem key={item.id} item={item} now={now} disabled={disabled} showLane={false} onChanged={onChanged} />)}
    </ul>
  </section>;
}
