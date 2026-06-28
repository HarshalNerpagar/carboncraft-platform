// Shared helpers for the rebuilt Team Performance pages.

const inr = new Intl.NumberFormat('en-IN', {
  style: 'currency',
  currency: 'INR',
  maximumFractionDigits: 0,
});

/** ₹64,350 — compact rupee formatting (no paise). */
export function formatINR(n: number | null | undefined): string {
  return inr.format(Math.round(n || 0));
}

/** Date-range presets -> ISO start/end (YYYY-MM-DD), local time. */
export function getDateRange(range: string): { startDate?: string; endDate?: string } {
  const today = new Date();
  const fmt = (d: Date) => {
    const y = d.getFullYear();
    const m = String(d.getMonth() + 1).padStart(2, '0');
    const day = String(d.getDate()).padStart(2, '0');
    return `${y}-${m}-${day}`;
  };
  switch (range) {
    case 'today':
      return { startDate: fmt(today), endDate: fmt(today) };
    case '7days': {
      const d = new Date(today);
      d.setDate(d.getDate() - 6);
      return { startDate: fmt(d), endDate: fmt(today) };
    }
    case '30days': {
      const d = new Date(today);
      d.setDate(d.getDate() - 29);
      return { startDate: fmt(d), endDate: fmt(today) };
    }
    case 'month': {
      const first = new Date(today.getFullYear(), today.getMonth(), 1);
      return { startDate: fmt(first), endDate: fmt(today) };
    }
    default:
      return {};
  }
}

export const DATE_RANGES = [
  { label: 'Today', value: 'today' },
  { label: 'Last 7 Days', value: '7days' },
  { label: 'Last 30 Days', value: '30days' },
  { label: 'This Month', value: 'month' },
];

export const CHANNELS = [
  { label: 'All Channels', value: '' },
  { label: 'WhatsApp', value: 'whatsapp' },
  { label: 'Instagram', value: 'instagram' },
];

export interface TierMeta {
  label: string;
  dot: string;
  chip: string;
}

export function tierMeta(tier: string): TierMeta {
  switch (tier) {
    case 'top_performer':
      return { label: 'Top performer', dot: 'bg-emerald-500', chip: 'bg-emerald-50 text-emerald-700 border-emerald-200' };
    case 'on_track':
      return { label: 'On track', dot: 'bg-blue-500', chip: 'bg-blue-50 text-blue-700 border-blue-200' };
    case 'needs_coaching':
      return { label: 'Needs coaching', dot: 'bg-amber-500', chip: 'bg-amber-50 text-amber-700 border-amber-200' };
    default:
      return { label: tier || '—', dot: 'bg-gray-400', chip: 'bg-gray-50 text-gray-600 border-gray-200' };
  }
}

/** Color for a 0–100 score. */
export function scoreColor(score: number): string {
  if (score >= 80) return 'text-emerald-600';
  if (score >= 50) return 'text-blue-600';
  return 'text-amber-600';
}
