import { useMemo, useState } from 'react';
import { CircleCheck } from 'lucide-react';
import type { DeskCounts, DeskItem } from '../../services/miraDeskApi';
import LaneFilter from './LaneFilter';
import type { LaneFilterValue } from './LaneFilter';
import QueueItem from './QueueItem';
import { byPriority, laneMeta } from './lanes';
import { panel } from './styles';

const PAGE = 25;

export default function DeskQueue({ items, counts, now, disabled, onChanged }: {
  items: DeskItem[]; counts: DeskCounts; now: number; disabled: boolean; onChanged: () => Promise<unknown>;
}) {
  const [lane, setLane] = useState<LaneFilterValue>('all');
  const [limit, setLimit] = useState(PAGE);
  const sorted = useMemo(() => [...items].sort(byPriority), [items]);
  const inLane = lane === 'all' ? sorted : sorted.filter((item) => item.lane === lane);
  const shown = inLane.slice(0, limit);
  const expected = lane === 'all' ? inLane.length : Math.max(counts?.[lane] ?? 0, inLane.length);
  const choose = (value: LaneFilterValue) => { setLane(value); setLimit(PAGE); };

  return <section aria-labelledby="mira-desk-queue" className={`${panel} min-w-0 p-3 sm:p-5`}>
    <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 px-1 sm:px-0">
      <h2 id="mira-desk-queue" className="text-base font-semibold text-ink">Needs a person</h2>
      <p className="text-xs text-ink-muted">Most at stake first. Open the chat to act.</p>
    </div>
    <div className="mt-3"><LaneFilter value={lane} total={items.length} counts={counts ?? {}} onChange={choose} /></div>
    {shown.length ? <ul className="mt-4 space-y-2.5" aria-label={lane === 'all' ? 'All items' : laneMeta(lane).label}>
      {shown.map((item) => <QueueItem key={item.id} item={item} now={now} disabled={disabled} showLane={lane === 'all'} onChanged={onChanged} />)}
    </ul> : <div className="mt-4 flex flex-col items-center rounded-xl border border-dashed border-hairline px-6 py-10 text-center" data-testid="queue-empty">
      <CircleCheck aria-hidden="true" className="h-7 w-7 text-status-healthy" />
      <p className="mt-2 text-sm font-medium text-ink">{lane === 'all' ? 'Nothing needs a person right now.' : laneMeta(lane).empty}</p>
      {lane === 'all' && <p className="mt-1 text-xs text-ink-muted">Mira is handling every open chat. New items appear here as they come in.</p>}
    </div>}
    {(inLane.length > shown.length || expected > inLane.length) && <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-ink-muted">
      <span>Showing {shown.length} of {expected}{expected > inLane.length ? '. More appear as these are cleared.' : ''}</span>
      {inLane.length > shown.length && <button type="button" onClick={() => setLimit((value) => value + PAGE)}
        className="rounded-lg px-2 py-1 font-medium text-accent hover:bg-accent-soft focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent">
        Show more ({inLane.length - shown.length} left)
      </button>}
    </div>}
  </section>;
}
