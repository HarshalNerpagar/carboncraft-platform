/**
 * CarbonCraft Inbox - Customer Info
 *
 * Contact details + lead status/score + lifetime value. Enriched with the full
 * customer record (city / lifetime) which isn't in the conversation list payload.
 */

import { memo } from 'react';
import clsx from 'clsx';
import { useCustomer } from '../../../../hooks/useApi';
import type { Customer } from '../../types';

interface CustomerInfoProps {
  customer?: Customer;
}

const LEAD_TONE: Record<string, string> = {
  hot_lead: 'bg-status-urgent-tint text-status-urgent',
  qualified: 'bg-status-healthy-tint text-status-healthy',
  converted: 'bg-status-healthy-tint text-status-healthy',
  customer: 'bg-status-healthy-tint text-status-healthy',
  closed_won: 'bg-status-healthy-tint text-status-healthy',
  engaged: 'bg-status-waiting-tint text-status-waiting',
  warm_lead: 'bg-status-waiting-tint text-status-waiting',
};

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-baseline gap-2">
      <dt className="w-16 flex-shrink-0 text-[11px] text-ink-faint uppercase tracking-wide">{label}</dt>
      <dd className="flex-1 min-w-0 text-sm text-ink truncate">{value}</dd>
    </div>
  );
}

function CustomerInfo({ customer }: CustomerInfoProps) {
  const { data: full } = useCustomer(customer?.id || '');

  const leadStatus = (customer?.lead_status || full?.lead_status || 'new') as string;
  const leadScore = customer?.lead_score ?? full?.lead_score ?? 0;
  const city = full?.city || customer?.city || null;
  const totalOrders = full?.total_orders ?? 0;
  const totalSpent = full?.total_spent ? Number(full.total_spent) : 0;
  const tone = LEAD_TONE[leadStatus] || 'bg-surface-inset text-ink-muted';

  return (
    <div className="space-y-3">
      <dl className="space-y-2">
        {customer?.phone && <Row label="Phone" value={customer.phone} />}
        {customer?.instagram_username && <Row label="Instagram" value={`@${customer.instagram_username}`} />}
        {customer?.email && <Row label="Email" value={customer.email} />}
        {city && <Row label="City" value={city} />}
      </dl>

      {/* Lead status + score */}
      <div className="flex items-center justify-between gap-2">
        <span className={clsx('inline-flex items-center px-2 py-1 rounded-md text-xs font-medium capitalize', tone)}>
          {leadStatus.replace(/_/g, ' ')}
        </span>
        <div className="flex items-center gap-2">
          <div className="w-16 h-1.5 bg-surface-inset rounded-full overflow-hidden">
            <div className="h-full bg-accent rounded-full" style={{ width: `${Math.min(leadScore, 100)}%` }} />
          </div>
          <span className="text-xs font-medium text-ink-muted tabular-nums w-6 text-right">{leadScore}</span>
        </div>
      </div>

      {/* Lifetime value */}
      {(totalOrders > 0 || totalSpent > 0) && (
        <div className="flex items-center gap-4 text-xs text-ink-muted">
          <span><span className="font-semibold text-ink tabular-nums">{totalOrders}</span> orders</span>
          {totalSpent > 0 && (
            <span><span className="font-semibold text-ink tabular-nums">₹{totalSpent.toLocaleString('en-IN')}</span> lifetime</span>
          )}
        </div>
      )}
    </div>
  );
}

export default memo(CustomerInfo);
