import { useEffect, useState } from 'react';
import { Clock3, LockKeyhole, AlertCircle } from 'lucide-react';
import type { MiraHandling } from '../../../../services/miraApi';

const reasonLabels: Record<string, string> = {
  customer_stop: 'Customer asked to stop messages',
  customer_requested_human: 'Customer requested a person',
  legacy_explicit_human_hold: 'Existing human-only hold',
  legacy_ownership_review: 'Review the previous handover before continuing',
  ownership_review: 'Review this handover before continuing',
  provider_outcome_review: 'Check whether the previous message was delivered',
  manual_send_unknown: 'Check whether the last manual reply was delivered',
  manual_send_interrupted: 'A manual send was interrupted; check delivery',
  model_timeout: 'Mira could not finish preparing a reply',
  runtime_unavailable: 'Mira is temporarily unavailable',
  subscription_usage_fallback: 'Paused after an earlier subscription limit',
  quota_fallback_staff_review: 'The team needs to handle this while Mira is unavailable',
};

function remaining(deadline: string, now: number) {
  const seconds = Math.max(0, Math.ceil((Date.parse(deadline) - now) / 1000));
  if (!Number.isFinite(seconds)) return null;
  return seconds > 0 ? `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, '0')}` : 'due';
}

/** A display clock only. It must never renew the server's human-activity lease. */
export default function MiraHandlingNotice({ handling, compact = false }: { handling?: MiraHandling; compact?: boolean }) {
  const [now, setNow] = useState(Date.now);
  const ticking = handling?.enabled && handling.mode === 'temporary';
  useEffect(() => {
    if (!ticking) return;
    const timer = window.setInterval(() => setNow(Date.now()), 1000);
    return () => window.clearInterval(timer);
  }, [ticking]);
  if (!handling?.enabled || handling.mode === 'auto') return null;

  const rescue = handling.waiting_since && handling.rescue_due_at;
  const deadline = rescue || handling.human_until;
  const time = deadline ? remaining(deadline, now) : null;
  const active = handling.activity_until && Date.parse(handling.activity_until) > now;
  const reason = handling.reason ? reasonLabels[handling.reason] || handling.reason.replaceAll('_', ' ') : null;
  const Icon = handling.mode === 'human_only' ? LockKeyhole : handling.mode === 'blocked' ? AlertCircle : Clock3;
  const text = handling.mode === 'human_only'
    ? `Human only${reason ? ` · ${reason}` : ''}`
    : handling.mode === 'blocked'
      ? `Needs team attention${reason ? ` · ${reason}` : ''}`
      : active
        ? `Human is working${time && time !== 'due' ? ` · Mira checks again in ${time}` : ''}`
        : rescue
          ? time === 'due' ? 'Customer waiting · Mira handback is due' : `Customer waiting · Mira picks up in ${time || 'a moment'}`
          : time === 'due' ? 'Return to Mira is due' : `Returns to Mira in ${time || '15 minutes'} if inactive`;
  return <div data-testid="mira-handling-notice" className={`flex min-w-0 items-start gap-1.5 text-amber-800 ${compact ? 'text-[11px]' : 'rounded-lg bg-amber-50 px-2.5 py-2 text-xs'}`}>
    <Icon className="mt-0.5 h-3 w-3 shrink-0" aria-hidden="true" />
    <span className="min-w-0 break-words">{text}</span>
  </div>;
}
