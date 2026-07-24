/**
 * CarbonCraft Inbox - Message Status Ticks
 *
 * WhatsApp-style delivery receipt indicator, rendered inline right after the
 * timestamp in the bubble metadata row. Sized (14px) and colored to match the
 * adjacent `text-xs text-ink-faint` timestamp.
 *
 * - sent:      single check, muted (ink-faint — same as timestamps)
 * - delivered: double check, muted
 * - read:      double check in the system accent (the one inbox accent)
 * - failed:    alert icon in the status-urgent (destructive) hue
 *
 * Renders nothing when delivery_status is null/undefined (customer messages,
 * Instagram conversations, legacy messages without receipts).
 */

import type { FC } from 'react';
import { Check, CheckCheck, AlertCircle } from 'lucide-react';
import type { DeliveryStatus } from '../../types';

interface Props {
  deliveryStatus?: DeliveryStatus | null;
  failureReason?: string | null;
}

const MessageStatusTicks: FC<Props> = ({ deliveryStatus, failureReason }) => {
  if (!deliveryStatus) return null;

  switch (deliveryStatus) {
    case 'sent':
      return (
        <span title="Sent" aria-label="Sent" className="inline-flex shrink-0">
          <Check className="w-3.5 h-3.5 text-ink-faint" strokeWidth={2} />
        </span>
      );
    case 'delivered':
      return (
        <span title="Delivered" aria-label="Delivered" className="inline-flex shrink-0">
          <CheckCheck className="w-3.5 h-3.5 text-ink-faint" strokeWidth={2} />
        </span>
      );
    case 'read':
      return (
        <span title="Read" aria-label="Read" className="inline-flex shrink-0">
          <CheckCheck className="w-3.5 h-3.5 text-accent" strokeWidth={2} />
        </span>
      );
    case 'failed':
      return (
        <span
          title={failureReason || 'Not delivered'}
          aria-label={failureReason || 'Not delivered'}
          className="inline-flex shrink-0"
        >
          <AlertCircle className="w-3.5 h-3.5 text-status-urgent" strokeWidth={2} />
        </span>
      );
    default:
      return null;
  }
};

export default MessageStatusTicks;
