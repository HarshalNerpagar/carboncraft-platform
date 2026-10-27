import { useId, useState } from 'react';
import { useMutation } from '@tanstack/react-query';
import { isAxiosError } from 'axios';
import { ArchiveX } from 'lucide-react';
import Button from '../ui/Button';
import { STALE_TASK_DAYS, closeStaleDeskTasks } from '../../services/miraDeskApi';
import type { DeskBacklog } from '../../services/miraDeskApi';
import { formatNumber, istDate, toDate } from './format';
import { actionButton, panel } from './styles';

const DEFAULT_NOTE = `Closed tasks older than ${STALE_TASK_DAYS} days from the Sales & Support backlog.`;
const plural = (count: number, one: string, many: string) => `${formatNumber(count)} ${count === 1 ? one : many}`;

export default function BacklogCard({ backlog, disabled, onChanged }: { backlog: DeskBacklog; disabled: boolean; onChanged: () => Promise<unknown> }) {
  const [confirming, setConfirming] = useState(false);
  const [note, setNote] = useState(DEFAULT_NOTE);
  const noteId = useId();
  const close = useMutation({
    mutationFn: () => closeStaleDeskTasks(note.trim()),
    onSuccess: async () => { setConfirming(false); setNote(DEFAULT_NOTE); await onChanged(); },
  });
  const oldest = toDate(backlog.oldest_task_at);
  const result = close.data;
  if (backlog.stale_tasks <= 0 && !result) return null;
  const valid = note.trim().length >= 5 && note.trim().length <= 500;

  return <section aria-labelledby="mira-desk-backlog" className={`${panel} p-4 sm:p-5`}>
    <h2 id="mira-desk-backlog" className="text-sm font-semibold text-ink">Backlog</h2>
    {backlog.stale_tasks > 0 && <p className="mt-1 text-sm text-ink-muted">
      {plural(backlog.stale_tasks, 'old task', 'old tasks')} on {plural(backlog.stale_conversations, 'quiet chat', 'quiet chats')}{oldest ? ` (oldest ${istDate(oldest)})` : ''}. These hide real work from the queue counts.
    </p>}
    {result && <p role="status" className="mt-2 text-xs font-medium text-status-healthy">Closed {plural(result.closed, 'task', 'tasks')}.</p>}
    {backlog.stale_tasks > 0 && !confirming && <Button type="button" variant="secondary" size="sm" className={`${actionButton} mt-3 border-red-200 text-red-700 hover:bg-red-50`}
      disabled={disabled} onClick={() => { close.reset(); setConfirming(true); }}>
      <ArchiveX aria-hidden="true" className="h-4 w-4" />Close stale tasks
    </Button>}
    {confirming && <form className="mt-3 rounded-xl border border-red-200 bg-status-urgent-tint p-3" aria-label="Confirm closing stale tasks"
      onSubmit={(event) => { event.preventDefault(); if (valid && !disabled && !close.isPending) close.mutate(); }}
      onKeyDown={(event) => { if (event.key === 'Escape') setConfirming(false); }}>
      <p className="text-sm font-semibold text-red-900">Close {plural(backlog.stale_tasks, 'task', 'tasks')} older than {STALE_TASK_DAYS} days?</p>
      <p className="mt-1 text-xs text-red-900/80">They are closed for the team and for Mira. Customers are not messaged. This cannot be undone from here.</p>
      <label htmlFor={noteId} className="mt-3 block text-xs font-medium text-red-950">Note for the record</label>
      <textarea id={noteId} rows={2} maxLength={500} value={note} onChange={(event) => setNote(event.target.value)}
        className="mt-1 block w-full rounded-lg border border-red-200 bg-surface p-2 text-sm text-ink focus:border-red-400 focus:outline-none focus:ring-1 focus:ring-red-400" />
      <div className="mt-3 flex flex-wrap justify-end gap-2">
        <Button type="button" variant="ghost" size="sm" onClick={() => setConfirming(false)}>Cancel</Button>
        <Button type="submit" variant="danger" size="sm" disabled={!valid || disabled} isLoading={close.isPending}>Close {plural(backlog.stale_tasks, 'task', 'tasks')}</Button>
      </div>
      {close.isError && <p role="alert" className="mt-2 text-xs text-status-urgent">{isAxiosError(close.error) && typeof close.error.response?.data?.detail === 'string' ? close.error.response.data.detail : 'Could not close the tasks. Refresh before trying again.'}</p>}
    </form>}
  </section>;
}
