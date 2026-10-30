import clsx from 'clsx';
import type { DeskToday } from '../../services/miraDeskApi';
import { formatInr, formatNumber, formatSeconds } from './format';

interface Metric { label: string; value: string; note?: string; alert?: boolean; span?: string; onClick?: () => void; hint?: string }

export default function TodayStrip({ today, onShowUnanswered }: { today: DeskToday; onShowUnanswered?: () => void }) {
  const metrics: Metric[] = [
    { label: 'Customers talked to', value: formatNumber(today.conversations), note: `${formatNumber(today.customer_messages)} messages` },
    { label: 'Mira replied', value: formatNumber(today.mira_replies), note: today.mira_median_response_seconds == null ? undefined : `in ${formatSeconds(today.mira_median_response_seconds)}` },
    { label: 'Human replies', value: formatNumber(today.human_replies) },
    { label: 'No reply now', value: formatNumber(today.unanswered_now), alert: today.unanswered_now > 0,
      onClick: onShowUnanswered, hint: 'Show customers with no reply in the last 24 hours' },
    { label: 'Orders', value: formatNumber(today.orders) },
    { label: 'Advance collected', value: formatInr(today.advance_collected_inr), span: 'sm:col-span-2 xl:col-span-1' },
    { label: 'Payment requests sent', value: formatNumber(today.payment_requests_sent), span: 'col-span-2 sm:col-span-1' },
  ];
  return <section aria-label="Today" className="rounded-2xl border border-hairline bg-surface shadow-card">
    <div className="flex items-baseline justify-between gap-2 px-4 pt-3">
      <h2 className="text-[11px] font-semibold uppercase tracking-[0.14em] text-ink-muted">Today</h2>
      <span className="text-[11px] text-ink-faint">Since midnight IST</span>
    </div>
    <dl className="grid grid-cols-2 sm:grid-cols-4 xl:grid-cols-7">
      {metrics.map((metric) => <div key={metric.label} data-metric={metric.label}
        className={clsx('min-w-0 border-hairline px-4 py-3 xl:border-l xl:first:border-l-0', metric.span)}>
        <dt className="truncate text-xs text-ink-muted">{metric.label}</dt>
        <dd className="mt-0.5 flex flex-wrap items-baseline gap-x-1.5">
          {metric.onClick
            ? <button type="button" onClick={metric.onClick} title={metric.hint} className="-mx-1 rounded-md px-1 text-left underline-offset-2 hover:bg-surface-subtle hover:underline focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent">
              <span className={clsx('text-lg font-semibold tabular-nums tracking-tight', metric.alert ? 'text-status-urgent' : 'text-ink')}>{metric.value}</span>
            </button>
            : <span className={clsx('text-lg font-semibold tabular-nums tracking-tight', metric.alert ? 'text-status-urgent' : 'text-ink')}>{metric.value}</span>}
          {metric.note && <span className="text-xs text-ink-faint">{metric.note}</span>}
        </dd>
      </div>)}
    </dl>
  </section>;
}
