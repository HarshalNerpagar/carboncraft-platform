import { CircleCheck } from 'lucide-react';
import type { DeskView, MiraDesk } from '../../services/miraDeskApi';
import { DESK_MAX, DESK_PAGE } from '../../services/miraDeskApi';
import LaneFilter from './LaneFilter';
import PinnedMoney from './PinnedMoney';
import QueueItem from './QueueItem';
import SortTimeBar from './SortTimeBar';
import { laneMeta, lanesOf } from './lanes';
import { panel } from './styles';
import { SORT_NOTES } from './useDeskView';

const toNumber = (value: number | string | undefined) => Number(value) || 0;

/** Renders what the server already filtered, sorted and counted; the browser only chooses the view. */
export default function DeskQueue({ desk, view, onView, now, disabled, loading, onChanged }: {
  desk: MiraDesk; view: DeskView; onView: (patch: Partial<DeskView>) => void; now: number; disabled: boolean; loading: boolean;
  onChanged: () => Promise<unknown>;
}) {
  const items = desk.items ?? [];
  const pinned = desk.pinned ?? [];
  const counts = desk.counts;
  const keys = lanesOf(view.lane);
  const single = keys.length === 1 && view.lane === keys[0] ? keys[0] : null;
  const total = desk.total ?? items.length;
  const olderHidden = desk.counts_all ? keys.reduce((sum, key) => sum + Math.max(0, (desk.counts_all?.[key] ?? 0) - (counts?.[key] ?? 0)), 0) : 0;
  const stripped = pinned.length > 0 && (view.lane === 'needs' || view.lane === 'all');
  const more = items.length < total;
  const showLane = single === null;

  return <section aria-labelledby="mira-desk-queue" aria-busy={loading} className={`${panel} min-w-0 p-3 sm:p-5`}>
    <div className="flex flex-wrap items-baseline justify-between gap-x-4 gap-y-1 px-1 sm:px-0">
      <h2 id="mira-desk-queue" className="text-base font-semibold text-ink">Needs a person</h2>
      <p className="text-xs text-ink-muted">{SORT_NOTES[view.sort]} Open the chat to act.</p>
    </div>
    <div className="mt-3"><LaneFilter value={view.lane} counts={counts ?? {}} onChange={(lane) => onView({ lane })} /></div>
    <div className="mt-2.5"><SortTimeBar view={view} olderHidden={olderHidden} onChange={onView} /></div>
    <div className={loading ? 'opacity-60 transition-opacity' : 'transition-opacity'}>
      {stripped && <PinnedMoney items={pinned} count={desk.pinned_count ?? pinned.length} totalInr={toNumber(desk.pinned_total_inr)} now={now}
        disabled={disabled} onShowAll={() => onView({ lane: 'money' })} onChanged={onChanged} />}
      {items.length ? <ul className="mt-4 space-y-2.5" aria-label={view.lane === 'all' ? 'All items' : single ? laneMeta(single).label : 'Needs a person'}>
        {items.map((item) => <QueueItem key={item.id} item={item} now={now} disabled={disabled} showLane={showLane} onChanged={onChanged} />)}
      </ul> : !stripped && <div className="mt-4 flex flex-col items-center rounded-xl border border-dashed border-hairline px-6 py-10 text-center" data-testid="queue-empty">
        <CircleCheck aria-hidden="true" className="h-7 w-7 text-status-healthy" />
        <p className="mt-2 text-sm font-medium text-ink">{view.within !== 'all' ? 'Nothing in this time window.'
          : single ? laneMeta(single).empty : 'Nothing needs a person right now.'}</p>
        {view.within === 'all' && !single && <p className="mt-1 text-xs text-ink-muted">Mira is handling every open chat. New items appear here as they come in.</p>}
      </div>}
    </div>
    {(more || stripped) && <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-xs text-ink-muted">
      <span data-testid="queue-footer">Showing {items.length} of {total}{stripped ? `. Payments to confirm are listed above.` : ''}{more && view.limit >= DESK_MAX ? ' Narrow the filters to see the rest.' : ''}</span>
      {more && view.limit < DESK_MAX && <button type="button" onClick={() => onView({ limit: Math.min(DESK_MAX, view.limit + DESK_PAGE) })}
        className="rounded-lg px-2 py-1 font-medium text-accent hover:bg-accent-soft focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent">
        Show more ({total - items.length} left)
      </button>}
    </div>}
  </section>;
}
