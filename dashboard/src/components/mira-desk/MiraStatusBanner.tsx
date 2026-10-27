import clsx from 'clsx';
import { PauseCircle, TriangleAlert, WifiOff } from 'lucide-react';
import type { DeskMira } from '../../services/miraDeskApi';
import { istWhen, toDate } from './format';

/** One strong line about customer impact. Rendered only while Mira is not live. */
export default function MiraStatusBanner({ mira, now }: { mira: DeskMira; now: number }) {
  if (mira.state === 'live') return null;
  const until = toDate(mira.cooldown_until);
  const resumes = until && until.getTime() > now ? istWhen(until, now) : null;
  const headline = mira.state === 'limited'
    ? resumes ? `Mira is paused by the usage limit until ${resumes}. Customers are not being answered automatically.`
      : 'Mira is running with limits. Some customers may not be answered automatically.'
    : mira.state === 'offline' ? 'Mira is offline. Customers are not being answered automatically.'
      : 'Mira is switched off. Every customer reply needs a person.';
  const Icon = mira.state === 'limited' ? TriangleAlert : mira.state === 'offline' ? WifiOff : PauseCircle;
  return <div role="status" data-testid="mira-banner" className={clsx('flex items-start gap-3 rounded-xl border px-4 py-3',
    mira.state === 'limited' ? 'border-amber-200 bg-status-waiting-tint text-amber-950'
      : mira.state === 'offline' ? 'border-red-200 bg-status-urgent-tint text-red-950' : 'border-hairline bg-surface-inset text-ink')}>
    <Icon aria-hidden="true" className={clsx('mt-0.5 h-5 w-5 shrink-0', mira.state === 'limited' ? 'text-status-waiting' : mira.state === 'offline' ? 'text-status-urgent' : 'text-ink-muted')} />
    <div className="min-w-0">
      <p className="text-sm font-semibold">{headline}</p>
      <p className="mt-0.5 text-xs opacity-80">{mira.detail ? `${mira.detail} ` : ''}Reply from the Inbox until Mira is back.</p>
    </div>
  </div>;
}
