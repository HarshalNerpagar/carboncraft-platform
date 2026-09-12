import { Link2 } from 'lucide-react';
import clsx from 'clsx';
import type { MessageLinkTracking } from '../../../../types';

interface MessageLinkStatusProps {
  tracking?: MessageLinkTracking | null;
}

function formatClickTime(timestamp: string): string {
  return new Date(timestamp).toLocaleString('en-IN', {
    day: 'numeric',
    month: 'short',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export default function MessageLinkStatus({ tracking }: MessageLinkStatusProps) {
  // Direct links and messages sent before tracking have no click evidence.
  if (!tracking) return null;

  const opened = tracking.status === 'clicked';
  const label = opened ? 'Link opened' : 'No click recorded';
  const details = [label];
  if (opened) {
    details.push(`${tracking.click_count} recorded link ${tracking.click_count === 1 ? 'open' : 'opens'}`);
    if (tracking.first_clicked_at) details.push(`First: ${formatClickTime(tracking.first_clicked_at)}`);
    if (tracking.last_clicked_at) details.push(`Latest: ${formatClickTime(tracking.last_clicked_at)}`);
  }
  details.push('Link opens are estimated; they do not confirm video viewing.');

  return (
    <span
      className={clsx(
        'mr-auto inline-flex items-center gap-1 text-[11px] leading-4',
        opened ? 'text-emerald-700' : 'text-ink-muted'
      )}
      title={details.join('\n')}
      aria-label={details.join('. ')}
      role="img"
    >
      <Link2 className="h-3.5 w-3.5 shrink-0" aria-hidden="true" />
      <span aria-hidden="true">{label}</span>
    </span>
  );
}
