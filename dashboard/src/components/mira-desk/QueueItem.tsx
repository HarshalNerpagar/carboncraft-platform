import { useId, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { useMutation } from '@tanstack/react-query';
import clsx from 'clsx';
import { isAxiosError } from 'axios';
import { ArrowUpRight, BadgeIndianRupee, Bot, Check, Clock3, Info, Sparkles, UserRound } from 'lucide-react';
import Button from '../ui/Button';
import { useAuth } from '../../contexts/AuthContext';
import { verifyOrderPayment } from '../../services/api';
import { resolveDeskTasks, returnToMira } from '../../services/miraDeskApi';
import type { DeskItem } from '../../services/miraDeskApi';
import { customerName, formatDuration, formatInr, istDateTime, toDate, waitTone } from './format';
import { laneMeta } from './lanes';
import { actionButton, primaryLink } from './styles';

const NOTE_MIN = 5;
const NOTE_MAX = 500;
const ANSWERED_NOTE = 'Answered in the chat by the team; closing the open request.';

/** The advance is recorded; only closing the payment checks failed, so a retry must not verify twice. */
class PaymentRecordedError extends Error {}

const taskCountOf = (item: DeskItem) => item.task_ids?.length ?? 0;

function errorText(error: unknown, fallback: string) {
  if (isAxiosError(error)) {
    const detail = error.response?.data?.detail;
    if (typeof detail === 'string') return detail;
  }
  return fallback;
}

export default function QueueItem({ item, now, disabled, showLane, onChanged }: {
  item: DeskItem; now: number; disabled: boolean; showLane: boolean; onChanged: () => Promise<unknown>;
}) {
  const lane = laneMeta(item.lane);
  const titleId = useId();
  const noteId = useId();
  const [noteOpen, setNoteOpen] = useState(false);
  const [note, setNote] = useState('');
  const [paying, setPaying] = useState(false);
  const [sawBank, setSawBank] = useState(false);
  const requestKey = useRef<string | null>(null);
  const recorded = useRef(false);
  const { agent } = useAuth();
  const bankId = useId();
  const resolve = useMutation({
    mutationFn: () => resolveDeskTasks(item.task_ids, note.trim()),
    onSuccess: async () => { setNoteOpen(false); setNote(''); await onChanged(); },
  });
  const handBack = useMutation({
    mutationFn: () => {
      // Reuse the key while retrying the same request so the server can deduplicate it.
      requestKey.current ??= crypto.randomUUID();
      return returnToMira(item.conversation_id, requestKey.current);
    },
    onSuccess: async () => { requestKey.current = null; await onChanged(); },
  });

  // "Money received": verify the advance through the order endpoint, then close the open payment checks on this chat.
  const confirmPayment = useMutation({
    mutationFn: async () => {
      if (!recorded.current) { await verifyOrderPayment(item.order_id as string); recorded.current = true; }
      if (item.payment_task_ids?.length) {
        try { await resolveDeskTasks(item.payment_task_ids, `Advance confirmed by ${agent?.name ?? 'an admin'}`); }
        catch { throw new PaymentRecordedError(); }
      }
    },
    onSuccess: async () => { recorded.current = false; setPaying(false); setSawBank(false); await onChanged(); },
  });

  const who = customerName(item);
  const since = toDate(item.waiting_since);
  const waited = since ? now - since.getTime() : null;
  const wrote = toDate(item.last_customer_at);
  const wroteAgo = wrote ? now - wrote.getTime() : null;
  // The customer's last message is the freshness that matters; the wait (which can start earlier) is the second line.
  const tone = wroteAgo !== null ? waitTone(wroteAgo) : waited === null ? 'calm' : waitTone(waited);
  const showWait = waited !== null && since && (wroteAgo === null || Math.abs(waited - wroteAgo) > 2 * 60_000);
  const otherSignals = [...new Set(item.signals ?? [])].filter((signal) => signal !== item.lane);
  const canReturn = item.actions?.includes('return_to_mira');
  const blocked = item.handler?.continue_blocked_reason;
  const closeAnswered = item.actions?.includes('close_answered') && taskCountOf(item) > 0;
  const canPay = item.actions?.includes('verify_payment') && !!item.order_id;
  const windowClosed = !canReturn && item.handler?.state === 'flow' && item.window_open === false;
  const trimmed = note.trim();
  const noteValid = trimmed.length >= NOTE_MIN && trimmed.length <= NOTE_MAX;
  const busy = resolve.isPending || handBack.isPending || confirmPayment.isPending;
  const taskCount = item.task_ids?.length ?? 0;
  const cancelNote = () => { setNoteOpen(false); setNote(''); resolve.reset(); };
  const cancelPayment = () => { setPaying(false); setSawBank(false); confirmPayment.reset(); };

  return <li data-item-id={item.id}>
    <article aria-labelledby={titleId} className="relative flex overflow-hidden rounded-xl border border-hairline bg-surface transition-colors hover:border-hairline-strong">
      <span aria-hidden="true" className={clsx('w-1 shrink-0', lane.rail)} />
      <div className="min-w-0 flex-1">
        <div className="flex flex-col gap-3 p-3.5 sm:flex-row sm:items-start sm:gap-5 sm:p-4">
          <div className="min-w-0 flex-1">
            <p className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-0.5 text-xs">
              {showLane && <span className={clsx('font-semibold', lane.text)}>{lane.label}</span>}
              {showLane && <span aria-hidden="true" className="text-ink-faint">·</span>}
              <span className="min-w-0 break-words font-medium text-ink">{who}</span>
              {item.customer?.name && item.customer.phone_masked && <span className="text-ink-faint">{item.customer.phone_masked}</span>}
            </p>
            <h3 id={titleId} className="mt-1 break-words text-[15px] font-semibold leading-snug text-ink">{item.title}</h3>
            {item.why && <p className="mt-1 break-words text-sm leading-relaxed text-ink-muted">{item.why}</p>}
            {item.mira_says && <figure className="mt-3 rounded-lg border-l-2 border-indigo-400 bg-indigo-50/70 px-3 py-2" data-testid="mira-says">
              <figcaption className="flex items-center gap-1 text-[11px] font-semibold uppercase tracking-wide text-indigo-700">
                <Sparkles aria-hidden="true" className="h-3 w-3" />Mira
              </figcaption>
              <blockquote className="mt-0.5 whitespace-pre-line break-words text-sm leading-relaxed text-indigo-950">{item.mira_says}</blockquote>
            </figure>}
            <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1.5 text-xs text-ink-muted">
              {wrote && wroteAgo !== null ? <span title={`Customer's last message ${istDateTime(wrote)} IST`} data-tone={tone}
                className={clsx('inline-flex items-center gap-1 font-medium tabular-nums', tone === 'urgent' ? 'text-status-urgent' : tone === 'warn' ? 'text-status-waiting' : 'text-ink-muted')}>
                <Clock3 aria-hidden="true" className="h-3.5 w-3.5" />customer wrote {formatDuration(wroteAgo)} ago
              </span> : waited !== null && since && <span title={`Since ${istDateTime(since)} IST`} data-tone={tone}
                className={clsx('inline-flex items-center gap-1 font-medium tabular-nums', tone === 'urgent' ? 'text-status-urgent' : tone === 'warn' ? 'text-status-waiting' : 'text-ink-muted')}>
                <Clock3 aria-hidden="true" className="h-3.5 w-3.5" />waiting {formatDuration(waited)}
              </span>}
              {wrote && showWait && waited !== null && since && <span title={`Since ${istDateTime(since)} IST`} data-testid="waiting-since" className="tabular-nums">waiting {formatDuration(waited)}</span>}
              {item.value_inr != null && Number(item.value_inr) > 0 && <span className="rounded-md bg-surface-inset px-1.5 py-0.5 font-semibold tabular-nums text-ink">{formatInr(item.value_inr)}</span>}
              {item.order_number && <span className="font-mono text-[11px] text-ink">{item.order_number}</span>}
              {item.handler?.label && <span className="inline-flex min-w-0 items-center gap-1">
                {item.handler.state === 'mira' ? <Bot aria-hidden="true" className="h-3.5 w-3.5 shrink-0" /> : <UserRound aria-hidden="true" className="h-3.5 w-3.5 shrink-0" />}
                <span className="break-words">{item.handler.label}{item.handler.assigned_to ? ` · ${item.handler.assigned_to}` : ''}</span>
              </span>}
              {otherSignals.map((signal) => {
                const meta = laneMeta(signal);
                return <span key={signal} title={meta.label} className={clsx('rounded px-1.5 py-px text-[10px] font-semibold uppercase tracking-wide ring-1 ring-inset', meta.chip)}>{meta.short}</span>;
              })}
            </div>
          </div>
          <div className="flex flex-wrap items-center gap-2 sm:w-44 sm:shrink-0 sm:flex-col sm:items-stretch">
            <Link to={`/inbox?conversation=${encodeURIComponent(item.conversation_id)}`} aria-label={`Open chat with ${who}`} className={primaryLink}>
              Open chat<ArrowUpRight aria-hidden="true" className="h-4 w-4" />
            </Link>
            {canReturn && !blocked && <Button type="button" variant="secondary" size="sm" className={actionButton}
              disabled={disabled || busy} isLoading={handBack.isPending} onClick={() => handBack.mutate()}>
              {!handBack.isPending && <Bot aria-hidden="true" className="h-4 w-4" />}Return to Mira
            </Button>}
            {canPay && !paying && <Button type="button" variant="secondary" size="sm" className={actionButton}
              disabled={disabled || busy} onClick={() => { confirmPayment.reset(); setPaying(true); }}>
              <BadgeIndianRupee aria-hidden="true" className="h-4 w-4" />Money received
            </Button>}
            {taskCount > 0 && !noteOpen && <Button type="button" variant="secondary" size="sm" className={clsx(actionButton, closeAnswered && '!whitespace-normal text-center leading-tight')}
              disabled={disabled || busy} onClick={() => { setNote(closeAnswered ? ANSWERED_NOTE : ''); setNoteOpen(true); }}>
              <Check aria-hidden="true" className="h-4 w-4" />{closeAnswered ? 'Answered in chat, close' : 'Mark done'}
            </Button>}
          </div>
        </div>
        {canReturn && blocked && <p data-testid="continue-blocked" className="flex items-start gap-1.5 border-t border-hairline bg-surface-subtle px-4 py-2 text-xs text-ink-muted">
          <Info aria-hidden="true" className="mt-px h-3.5 w-3.5 shrink-0" /><span><span className="font-medium text-ink">Mira can’t take this back yet.</span> {blocked}</span>
        </p>}
        {windowClosed && <p data-testid="window-closed" className="flex items-start gap-1.5 border-t border-hairline bg-surface-subtle px-4 py-2 text-xs text-ink-muted">
          <Info aria-hidden="true" className="mt-px h-3.5 w-3.5 shrink-0" /><span><span className="font-medium text-ink">Window closed.</span> The customer wrote too long ago for Mira to reply freely. Open the chat to send a template.</span>
        </p>}
        {handBack.isError && <p role="alert" className="border-t border-red-100 bg-status-urgent-tint px-4 py-2 text-xs text-status-urgent">
          {errorText(handBack.error, 'Mira could not take this chat back. Open the chat to check who is handling it.')}
        </p>}
        {paying && <form aria-label={`Confirm payment for ${who}`} className="border-t border-emerald-200 bg-emerald-50/60 px-4 py-3"
          onSubmit={(event) => { event.preventDefault(); if (sawBank && !disabled && !busy) confirmPayment.mutate(); }}
          onKeyDown={(event) => { if (event.key === 'Escape') cancelPayment(); }}>
          <p className="text-sm font-semibold text-emerald-950">
            Record {item.value_inr != null && Number(item.value_inr) > 0 ? formatInr(item.value_inr) : 'this advance'}{item.order_number ? ` for ${item.order_number}` : ''} as received?
          </p>
          <p className="mt-0.5 text-xs text-emerald-950/80">This marks the advance as paid. Mira then carries on with the order, so the customer may be messaged. It cannot be undone from here.</p>
          <label htmlFor={bankId} className="mt-2 flex items-center gap-2 text-sm text-ink">
            <input id={bankId} type="checkbox" checked={sawBank} onChange={(event) => setSawBank(event.target.checked)} className="h-4 w-4 rounded border-hairline-strong text-accent focus:ring-accent" />
            I saw this in the bank
          </label>
          <div className="mt-2 flex flex-wrap justify-end gap-2">
            <Button type="button" variant="ghost" size="sm" onClick={cancelPayment}>Cancel</Button>
            <Button type="submit" size="sm" disabled={!sawBank || disabled || busy} isLoading={confirmPayment.isPending}>Confirm payment received</Button>
          </div>
          {confirmPayment.isError && <p role="alert" className="mt-2 text-xs text-status-urgent">
            {confirmPayment.error instanceof PaymentRecordedError
              ? 'The payment was recorded, but the payment check could not be closed. Try again, or use Mark done.'
              : errorText(confirmPayment.error, 'Could not record the payment. Open the order to check it before trying again.')}
          </p>}
        </form>}
        {noteOpen && <form className="border-t border-hairline bg-surface-subtle px-4 py-3"
          onSubmit={(event) => { event.preventDefault(); if (noteValid && !disabled && !busy) resolve.mutate(); }}
          onKeyDown={(event) => { if (event.key === 'Escape') cancelNote(); }}>
          <label htmlFor={noteId} className="text-xs font-medium text-ink">What did you do?</label>
          <textarea id={noteId} autoFocus rows={2} value={note} maxLength={NOTE_MAX} onChange={(event) => setNote(event.target.value)}
            placeholder="e.g. Confirmed the ₹1,000 advance in the bank app"
            className="mt-1 block w-full resize-y rounded-lg border border-hairline-strong bg-surface p-2 text-sm text-ink placeholder:text-ink-faint focus:border-accent focus:outline-none focus:ring-1 focus:ring-accent" />
          <div className="mt-2 flex flex-wrap items-center justify-between gap-2">
            <p className="text-[11px] text-ink-muted">Closes {taskCount === 1 ? 'the task' : `${taskCount} tasks`} for the team and Mira. The customer is not messaged. <span className="tabular-nums text-ink-faint">{trimmed.length}/{NOTE_MAX}</span></p>
            <div className="flex gap-2">
              <Button type="button" variant="ghost" size="sm" onClick={cancelNote}>Cancel</Button>
              <Button type="submit" size="sm" disabled={!noteValid || disabled || busy} isLoading={resolve.isPending}>Save</Button>
            </div>
          </div>
          {resolve.isError && <p role="alert" className="mt-2 text-xs text-status-urgent">{errorText(resolve.error, 'Could not save. Refresh before trying again.')}</p>}
        </form>}
      </div>
    </article>
  </li>;
}

