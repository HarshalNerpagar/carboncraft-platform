/**
 * CarbonCraft Inbox - Acquisition (where this conversation came from)
 *
 * First-touch ad attribution for the open conversation: which creative brought
 * them in, the campaign / ad set behind it once the ads engine has pushed those
 * labels, when the click happened, and how certain the match is.
 *
 * Renders nothing for organic conversations — most threads are organic and an
 * empty "Acquisition" heading would be noise in every one of them.
 */

import { memo } from 'react';
import { Megaphone } from 'lucide-react';
import { formatAdSlug } from '../../types';
import type { ConversationAd } from '../../types';

interface AcquisitionCardProps {
  /** First-touch ad attribution; null/undefined when the conversation is organic. */
  ad?: ConversationAd | null;
}

// How the ad was identified. Keyed loosely so an attribution source we don't
// know about yet degrades to its raw value instead of rendering blank.
const SOURCE_LABEL: Record<string, string> = {
  ctwa: 'Click to WhatsApp',
  prefill: 'Prefill text only',
  website_ref: 'Website referral',
};

const SOURCE_NOTE: Record<string, string> = {
  ctwa: 'Meta named the exact ad, so the ad set and campaign below are certain.',
  prefill:
    'Matched from the [ad:…] text in the first message. The creative is certain, but two ad sets running the same creative cannot be told apart.',
  website_ref: 'Attributed from the website referrer, not from a WhatsApp referral.',
};

function Row({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-baseline gap-2">
      <dt className="w-20 flex-shrink-0 text-[11px] text-ink-faint uppercase tracking-wide">{label}</dt>
      <dd className="flex-1 min-w-0 text-sm text-ink truncate" title={value}>{value}</dd>
    </div>
  );
}

// "8 Sep, 9:12 am" — the year only when it isn't the current one.
function formatClickedAt(at: string): string {
  const date = new Date(at);
  if (Number.isNaN(date.getTime())) return at;
  const options: Intl.DateTimeFormatOptions = {
    day: 'numeric',
    month: 'short',
    hour: 'numeric',
    minute: '2-digit',
  };
  if (date.getFullYear() !== new Date().getFullYear()) options.year = 'numeric';
  return date.toLocaleString('en-IN', options);
}

function AcquisitionCard({ ad }: AcquisitionCardProps) {
  if (!ad) return null;

  const creative = ad.ad_name || (ad.slug ? formatAdSlug(ad.slug) : 'Unnamed creative');
  const note = ad.source ? SOURCE_NOTE[ad.source] : null;

  return (
    <div className="space-y-3">
      <p className="text-[11px] font-semibold text-ink-faint uppercase tracking-wider">Acquisition</p>

      <div className="flex items-center gap-2.5">
        <span className="w-8 h-8 flex-shrink-0 rounded-full bg-surface-inset flex items-center justify-center">
          <Megaphone className="w-4 h-4 text-ink-muted" />
        </span>
        <div className="min-w-0">
          <p className="text-sm font-medium text-ink truncate" title={creative}>{creative}</p>
          {/* The slug is the key this thread joins on in the growth dashboard. */}
          {ad.slug && <p className="text-[11px] text-ink-faint truncate">{ad.slug}</p>}
        </div>
      </div>

      <dl className="space-y-2">
        {ad.campaign_name && <Row label="Campaign" value={ad.campaign_name} />}
        {ad.adset_name && <Row label="Ad set" value={ad.adset_name} />}
        {ad.at && <Row label="Clicked" value={formatClickedAt(ad.at)} />}
      </dl>

      {ad.source && (
        <div className="space-y-1">
          <span className="inline-flex items-center px-2 py-0.5 rounded-md text-xs font-medium bg-surface-inset text-ink-muted">
            {SOURCE_LABEL[ad.source] || ad.source}
          </span>
          {note && <p className="text-[11px] leading-relaxed text-ink-faint">{note}</p>}
        </div>
      )}
    </div>
  );
}

export default memo(AcquisitionCard);
