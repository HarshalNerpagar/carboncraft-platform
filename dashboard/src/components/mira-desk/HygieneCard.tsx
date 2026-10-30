import { useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { isAxiosError } from 'axios';
import { BadgeCheck } from 'lucide-react';
import Button from '../ui/Button';
import { resolveDeskTasks } from '../../services/miraDeskApi';
import type { DeskHygiene } from '../../services/miraDeskApi';
import { formatNumber } from './format';
import { actionButton, panel } from './styles';

export const HYGIENE_NOTE = 'Payment already verified; closing the leftover check.';
const plural = (count: number, one: string, many: string) => `${formatNumber(count)} ${count === 1 ? one : many}`;

/** Payment checks left open after the order's payment was verified. Closing them clears the queue, not any money. */
export default function HygieneCard({ hygiene, disabled, onChanged }: { hygiene: DeskHygiene; disabled: boolean; onChanged: () => Promise<unknown> }) {
  const [confirming, setConfirming] = useState(false);
  const close = useMutation({
    mutationFn: () => resolveDeskTasks(hygiene.paid_money_tasks, HYGIENE_NOTE),
    onSuccess: async () => { setConfirming(false); await onChanged(); },
  });
  const ids = hygiene.paid_money_tasks ?? [];
  const result = close.data;
  if (ids.length === 0 && !result) return null;
  const total = Math.max(hygiene.paid_money_tasks_total ?? ids.length, ids.length);

  return <section aria-labelledby="mira-desk-hygiene" className={`${panel} p-4 sm:p-5`}>
    <h2 id="mira-desk-hygiene" className="text-sm font-semibold text-ink">Already-paid payment checks</h2>
    {ids.length > 0 && <p className="mt-1 text-sm text-ink-muted">
      {plural(total, 'payment check', 'payment checks')} on {plural(hygiene.paid_money_chats, 'chat', 'chats')} where the payment was verified after the customer’s claim. They are only leftovers.
    </p>}
    {result && <p role="status" className="mt-2 text-xs font-medium text-status-healthy">Closed {plural(result.resolved, 'check', 'checks')}.</p>}
    {ids.length > 0 && !confirming && <Button type="button" variant="secondary" size="sm" className={`${actionButton} mt-3`}
      disabled={disabled} onClick={() => { close.reset(); setConfirming(true); }}>
      <BadgeCheck aria-hidden="true" className="h-4 w-4" />Close all
    </Button>}
    {confirming && <form className="mt-3 rounded-xl border border-hairline bg-surface-subtle p-3" aria-label="Confirm closing paid payment checks"
      onSubmit={(event) => { event.preventDefault(); if (!disabled && !close.isPending) close.mutate(); }}
      onKeyDown={(event) => { if (event.key === 'Escape') setConfirming(false); }}>
      <p className="text-sm font-semibold text-ink">Close {plural(ids.length, 'check', 'checks')}?</p>
      <p className="mt-1 text-xs text-ink-muted">They are closed for the team and for Mira with the note “{HYGIENE_NOTE}” Customers are not messaged and no payment changes.{total > ids.length ? ` ${formatNumber(total - ids.length)} more remain after this batch.` : ''}</p>
      <div className="mt-3 flex flex-wrap justify-end gap-2">
        <Button type="button" variant="ghost" size="sm" onClick={() => setConfirming(false)}>Cancel</Button>
        <Button type="submit" size="sm" disabled={disabled} isLoading={close.isPending}>Close {plural(ids.length, 'check', 'checks')}</Button>
      </div>
      {close.isError && <p role="alert" className="mt-2 text-xs text-status-urgent">{isAxiosError(close.error) && typeof close.error.response?.data?.detail === 'string' ? close.error.response.data.detail : 'Could not close the checks. Refresh before trying again.'}</p>}
    </form>}
  </section>;
}
