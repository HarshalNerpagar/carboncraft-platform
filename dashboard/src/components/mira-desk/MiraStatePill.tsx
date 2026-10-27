import clsx from 'clsx';
import type { MiraDeskState } from '../../services/miraDeskApi';

const STATE_LABEL: Record<MiraDeskState, string> = { live: 'Live', limited: 'Limited', offline: 'Offline', off: 'Off' };
const tone: Record<MiraDeskState, { pill: string; dot: string }> = {
  live: { pill: 'bg-status-healthy-tint text-status-healthy ring-green-200', dot: 'bg-green-500' },
  limited: { pill: 'bg-status-waiting-tint text-status-waiting ring-amber-200', dot: 'bg-amber-500' },
  offline: { pill: 'bg-status-urgent-tint text-status-urgent ring-red-200', dot: 'bg-red-500' },
  off: { pill: 'bg-surface-inset text-ink-muted ring-hairline', dot: 'bg-gray-400' },
};

export default function MiraStatePill({ state, detail }: { state: MiraDeskState | undefined; detail?: string | null }) {
  const key = state && state in tone ? state : 'off';
  return <span title={detail || undefined} data-testid="mira-state"
    className={clsx('inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-semibold ring-1 ring-inset', tone[key].pill)}>
    <span aria-hidden="true" className={clsx('h-1.5 w-1.5 rounded-full', tone[key].dot, key === 'live' && 'motion-safe:animate-pulse')} />
    <span className="sr-only">Mira is </span>{state ? STATE_LABEL[key] : 'Checking'}
  </span>;
}
