import clsx from 'clsx';
import type { DeskMira, DeskQuotaWindow } from '../../services/miraDeskApi';
import MiraStatePill from './MiraStatePill';
import { formatNumber, istWhen, toDate } from './format';
import { panel } from './styles';

function QuotaBar({ label, window, now }: { label: string; window: DeskQuotaWindow | null | undefined; now: number }) {
  if (!window) return <div><p className="text-xs text-ink-muted">{label}</p><p className="mt-1 text-xs text-ink-faint">No reading yet</p></div>;
  const used = Math.max(0, Math.min(100, Number(window.used_percent) || 0));
  const resets = toDate(window.resets_at);
  return <div>
    <div className="flex items-baseline justify-between gap-2 text-xs">
      <span className="text-ink-muted">{label}</span>
      <span className={clsx('font-semibold tabular-nums', used >= 90 ? 'text-status-urgent' : used >= 70 ? 'text-status-waiting' : 'text-ink')}>{used.toFixed(0)}% used</span>
    </div>
    <div role="progressbar" aria-label={`${label} usage`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={Math.round(used)} className="mt-1 h-1.5 overflow-hidden rounded-full bg-surface-inset">
      <div className={clsx('h-full rounded-full', used >= 90 ? 'bg-red-500' : used >= 70 ? 'bg-amber-500' : 'bg-accent')} style={{ width: `${used}%` }} />
    </div>
    {resets && <p className="mt-1 text-[11px] text-ink-faint">Resets {istWhen(resets, now)}</p>}
  </div>;
}

export default function MiraHealth({ mira, failures, now }: { mira: DeskMira; failures: number; now: number }) {
  const checked = toDate(mira.runtime_updated_at);
  const cooldown = toDate(mira.cooldown_until);
  return <section aria-labelledby="mira-desk-health" className={`${panel} p-4 sm:p-5`}>
    <div className="flex items-center justify-between gap-2">
      <h2 id="mira-desk-health" className="text-sm font-semibold text-ink">Mira health</h2>
      <MiraStatePill state={mira.state} detail={mira.detail} />
    </div>
    {mira.detail && <p className="mt-2 text-xs leading-relaxed text-ink-muted">{mira.detail}</p>}
    <dl className="mt-3 grid grid-cols-2 gap-x-4 gap-y-2 text-xs">
      <div className="min-w-0"><dt className="text-ink-muted">Model</dt><dd className="mt-0.5 truncate font-medium text-ink" title={mira.model || undefined}>{mira.model || 'Not reported'}</dd></div>
      <div className="min-w-0"><dt className="text-ink-muted">Failures today</dt><dd className={clsx('mt-0.5 font-semibold tabular-nums', failures > 0 ? 'text-status-urgent' : 'text-ink')}>{formatNumber(failures)}</dd></div>
      {mira.mode && <div className="min-w-0"><dt className="text-ink-muted">Mode</dt><dd className="mt-0.5 truncate font-medium capitalize text-ink">{mira.mode.replaceAll('_', ' ')}</dd></div>}
      <div className="min-w-0"><dt className="text-ink-muted">Last check-in</dt><dd className="mt-0.5 font-medium text-ink">{checked ? istWhen(checked, now) : 'Unknown'}</dd></div>
      {cooldown && cooldown.getTime() > now && <div className="col-span-2"><dt className="text-ink-muted">Paused until</dt><dd className="mt-0.5 font-medium text-status-waiting">{istWhen(cooldown, now)}</dd></div>}
    </dl>
    <div className="mt-4 space-y-3 border-t border-hairline pt-3">
      <QuotaBar label="5-hour window" window={mira.quota?.primary} now={now} />
      <QuotaBar label="Weekly window" window={mira.quota?.secondary} now={now} />
    </div>
  </section>;
}
