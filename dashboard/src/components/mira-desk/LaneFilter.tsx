import clsx from 'clsx';
import type { DeskLane } from '../../services/miraDeskApi';
import { ALL_LANES, LANES, NEEDS_LANES } from './lanes';
import { focusRing } from './styles';

/** `needs` and `all` are the two alias views; anything else is a lane key or a comma list of them. */
export type LaneFilterValue = string;

export default function LaneFilter({ value, counts, onChange }: {
  value: LaneFilterValue; counts: Partial<Record<DeskLane, number>>; onChange: (value: LaneFilterValue) => void;
}) {
  const sum = (keys: DeskLane[]) => keys.reduce((total, key) => total + (counts[key] ?? 0), 0);
  const options: { key: string; label: string; count: number; dot: string }[] = [
    { key: 'needs', label: 'Needs a person', count: sum(NEEDS_LANES), dot: '' },
    { key: 'all', label: 'All', count: sum(ALL_LANES), dot: '' },
    ...LANES.map((lane) => ({ key: lane.key as string, label: lane.label, count: counts[lane.key] ?? 0, dot: lane.dot }))];
  return <div role="group" aria-label="Filter by lane" className="-mx-3 flex gap-1.5 overflow-x-auto px-3 pb-1 sm:mx-0 sm:flex-wrap sm:overflow-visible sm:px-0 sm:pb-0">
    {options.map((option) => {
      const active = option.key === value;
      const empty = option.count === 0;
      return <button key={option.key} type="button" aria-pressed={active} aria-label={`${option.label} ${option.count}`} onClick={() => onChange(option.key)} data-lane={option.key}
        className={clsx('inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full border px-3 py-1 text-xs font-medium transition-colors', focusRing,
          active ? 'border-ink bg-ink text-white'
            : empty ? 'border-hairline bg-surface text-ink-faint hover:border-hairline-strong'
              : 'border-hairline bg-surface text-ink hover:border-hairline-strong hover:bg-surface-subtle')}>
        {option.dot && <span aria-hidden="true" className={clsx('h-1.5 w-1.5 rounded-full', empty && !active ? 'bg-gray-300' : option.dot)} />}
        {option.label}
        <span className={clsx('tabular-nums', active ? 'text-white/70' : empty ? 'text-ink-faint' : 'font-semibold text-ink')}>{option.count}</span>
      </button>;
    })}
  </div>;
}
