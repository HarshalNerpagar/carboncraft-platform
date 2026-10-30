import { BadgeIndianRupee, CalendarClock, Flame, Hourglass, MessageCircleWarning, PackageCheck, Sparkles } from 'lucide-react';
import type { LucideIcon } from 'lucide-react';
import type { DeskLane } from '../../services/miraDeskApi';

export interface LaneMeta {
  key: DeskLane;
  label: string;
  /** Short name for signal chips on other lanes. */
  short: string;
  icon: LucideIcon;
  rail: string;
  dot: string;
  text: string;
  chip: string;
  empty: string;
}

/** Display order is the order of urgency a person should work through. */
export const LANES: LaneMeta[] = [
  { key: 'money', label: 'Confirm payments', short: 'Payment', icon: BadgeIndianRupee, rail: 'bg-emerald-500', dot: 'bg-emerald-500', text: 'text-emerald-700', chip: 'bg-emerald-50 text-emerald-800 ring-emerald-200', empty: 'No payments waiting. Mira is collecting them.' },
  { key: 'waiting', label: 'Waiting on team', short: 'Team', icon: Hourglass, rail: 'bg-amber-500', dot: 'bg-amber-500', text: 'text-amber-700', chip: 'bg-amber-50 text-amber-800 ring-amber-200', empty: 'Nobody is waiting on the team.' },
  { key: 'unanswered', label: 'No reply yet', short: 'No reply', icon: MessageCircleWarning, rail: 'bg-red-500', dot: 'bg-red-500', text: 'text-red-700', chip: 'bg-red-50 text-red-800 ring-red-200', empty: 'Every customer has had a reply.' },
  { key: 'fulfil', label: 'Paid orders', short: 'Paid order', icon: PackageCheck, rail: 'bg-sky-500', dot: 'bg-sky-500', text: 'text-sky-700', chip: 'bg-sky-50 text-sky-800 ring-sky-200', empty: 'No paid orders are waiting on the team.' },
  { key: 'problems', label: 'Deadlines & problems', short: 'Problem', icon: CalendarClock, rail: 'bg-orange-500', dot: 'bg-orange-500', text: 'text-orange-700', chip: 'bg-orange-50 text-orange-800 ring-orange-200', empty: 'No deadlines or problems right now.' },
  { key: 'mira_requests', label: 'Mira needs a decision', short: 'Decision', icon: Sparkles, rail: 'bg-indigo-500', dot: 'bg-indigo-500', text: 'text-indigo-700', chip: 'bg-indigo-50 text-indigo-800 ring-indigo-200', empty: 'Mira has no open questions for the team.' },
  { key: 'leads', label: 'Leads going cold', short: 'Lead', icon: Flame, rail: 'bg-violet-500', dot: 'bg-violet-500', text: 'text-violet-700', chip: 'bg-violet-50 text-violet-800 ring-violet-200', empty: 'No hot leads are going cold.' },
];

const fallback: LaneMeta = { ...LANES[1], key: 'waiting' };
export const laneMeta = (lane: string) => LANES.find((item) => item.key === lane) ?? fallback;

/** Every lane except re-engagement leads: the default "Needs a person" view. */
export const NEEDS_LANES: DeskLane[] = LANES.filter((item) => item.key !== 'leads').map((item) => item.key);
export const ALL_LANES: DeskLane[] = LANES.map((item) => item.key);
/** Lane keys behind a view's `lane` value: all, needs, one key, or a comma list. */
export function lanesOf(lane: string): DeskLane[] {
  if (lane === 'all') return ALL_LANES;
  if (lane === 'needs') return NEEDS_LANES;
  return lane.split(',').filter((key): key is DeskLane => ALL_LANES.includes(key as DeskLane));
}
