import clsx from 'clsx';
import { ArrowDownWideNarrow } from 'lucide-react';
import type { DeskSort, DeskView, DeskWithin } from '../../services/miraDeskApi';
import { focusRing } from './styles';
import { SORT_LABELS } from './useDeskView';

const CHIPS: { key: DeskWithin; label: string }[] = [
  { key: '1h', label: 'Last hour' }, { key: '6h', label: '6 h' }, { key: '24h', label: '24 h' },
  { key: '3d', label: '3 days' }, { key: '7d', label: '7 days' }, { key: 'all', label: 'All' },
];

export default function SortTimeBar({ view, olderHidden, onChange }: {
  view: DeskView; olderHidden: number; onChange: (patch: Partial<DeskView>) => void;
}) {
  return <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center sm:gap-x-4">
    <label className="inline-flex items-center gap-1.5 text-xs text-ink-muted">
      <ArrowDownWideNarrow aria-hidden="true" className="h-3.5 w-3.5" />Sort by
      <select aria-label="Sort by" value={view.sort} onChange={(event) => onChange({ sort: event.target.value as DeskSort })}
        className={clsx('rounded-lg border border-hairline-strong bg-surface py-1 pl-2 pr-7 text-xs font-medium text-ink', focusRing)}>
        {(Object.keys(SORT_LABELS) as DeskSort[]).map((key) => <option key={key} value={key}>{SORT_LABELS[key]}</option>)}
      </select>
    </label>
    <div role="group" aria-label="Customer last wrote" className="-mx-3 flex items-center gap-1 overflow-x-auto px-3 sm:mx-0 sm:flex-wrap sm:overflow-visible sm:px-0">
      <span className="shrink-0 text-xs text-ink-muted">Customer wrote</span>
      {CHIPS.map((chip) => {
        const active = chip.key === view.within;
        return <button key={chip.key} type="button" aria-pressed={active} data-within={chip.key} onClick={() => onChange({ within: chip.key })}
          className={clsx('shrink-0 whitespace-nowrap rounded-full border px-2.5 py-0.5 text-xs font-medium transition-colors', focusRing,
            active ? 'border-ink bg-ink text-white' : 'border-hairline bg-surface text-ink hover:border-hairline-strong hover:bg-surface-subtle')}>
          {chip.label}
        </button>;
      })}
    </div>
    {olderHidden > 0 && <button type="button" data-testid="older-hidden" onClick={() => onChange({ within: 'all' })}
      className={clsx('self-start rounded-lg px-2 py-0.5 text-xs font-medium text-accent hover:bg-accent-soft', focusRing)}>
      {olderHidden} older hidden. Show them
    </button>}
  </div>;
}
