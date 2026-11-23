import { createContext, useContext } from 'react';
import type { MeResponse, OrderItem, StageMeta } from './types';

export interface OpsCtx {
  me: MeResponse;
  stage: (key: string | null | undefined) => StageMeta;
  inTelegram: boolean;
}

export const OpsContext = createContext<OpsCtx | null>(null);

export function useOps(): OpsCtx {
  const v = useContext(OpsContext);
  if (!v) throw new Error('OpsContext missing');
  return v;
}

export function stageLookup(stages: StageMeta[]): (key: string | null | undefined) => StageMeta {
  const map = new Map(stages.map((s) => [s.key, s]));
  return (key) => map.get(key || '') ?? { key: key || '', emoji: '', word: (key || 'NOT ON BOARD').toUpperCase(),
    title: key ? key.replace(/_/g, ' ') : 'Not on board', phase: 'closed', side: true, owners: [] };
}

export const PIPELINE = ['awaiting_payment', 'awaiting_details', 'awaiting_card', 'design', 'ready_for_production',
  'in_production', 'made', 'awaiting_balance', 'ready_to_ship', 'label_ready', 'packed', 'shipped', 'delivered'];
export const SIDE = ['on_hold', 'refund_requested', 'returned', 'cancelled'];

export function money(n: number | null | undefined, currency = 'INR'): string {
  const v = Math.round(Number(n || 0));
  if (currency === 'INR') return '₹' + v.toLocaleString('en-IN');
  return `${currency} ${v.toLocaleString('en-US')}`;
}

const MIN = 60_000;
const HOUR = 60 * MIN;
const DAY = 24 * HOUR;

export function ago(iso: string | null | undefined, now = Date.now()): string {
  if (!iso) return '';
  const d = now - new Date(iso).getTime();
  if (d < MIN) return 'now';
  if (d < HOUR) return `${Math.floor(d / MIN)}m`;
  if (d < DAY) return `${Math.floor(d / HOUR)}h`;
  return `${Math.floor(d / DAY)}d`;
}

export function clock(iso: string | null | undefined): string {
  if (!iso) return '';
  const d = new Date(iso);
  const sameDay = new Date().toDateString() === d.toDateString();
  const time = d.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' });
  return sameDay ? time : `${d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short' })}, ${time}`;
}

/** Due/age badge for a tile: due date if set, else time in the current stage (warm after 2 days, hot after 4). */
export function timing(item: Pick<OrderItem, 'due_at' | 'stage_since' | 'stage'>, now = Date.now()):
  { text: string; tone: '' | 'warm' | 'hot' } {
  if (item.due_at) {
    const due = new Date(item.due_at);
    const days = Math.floor((due.setHours(23, 59, 59, 999) - now) / DAY);
    if (days < 0) return { text: `overdue ${-days}d`, tone: 'hot' };
    if (days === 0) return { text: 'due today', tone: 'warm' };
    return { text: `due in ${days}d`, tone: '' };
  }
  if (!item.stage_since || item.stage === 'delivered') return { text: '', tone: '' };
  const age = now - new Date(item.stage_since).getTime();
  const tone = age > 4 * DAY ? 'hot' : age > 2 * DAY ? 'warm' : '';
  return { text: ago(item.stage_since, now), tone };
}

export function greeting(name: string, date = new Date()): string {
  // Team is in India: greet by IST hour whatever the device clock zone says.
  const h = Number(date.toLocaleString('en-US', { hour: 'numeric', hour12: false, timeZone: 'Asia/Kolkata' })) % 24;
  const part = h < 12 ? 'Good morning' : h < 17 ? 'Good afternoon' : 'Good evening';
  return `${part}, ${name}`;
}

export function todayLabel(date = new Date()): string {
  return date.toLocaleDateString('en-IN', { weekday: 'long', day: 'numeric', month: 'long', timeZone: 'Asia/Kolkata' });
}

export function initials(name: string): string {
  return name.split(/\s+/).map((p) => p[0] || '').join('').slice(0, 2).toUpperCase() || '·';
}

export function prefersReducedMotion(): boolean {
  try { return window.matchMedia('(prefers-reduced-motion: reduce)').matches; } catch { return false; }
}

export function cx(...parts: (string | false | null | undefined)[]): string {
  return parts.filter(Boolean).join(' ');
}

export function lsGet(key: string): string | null {
  try { return localStorage.getItem(key); } catch { return null; }
}

export function lsSet(key: string, value: string): void {
  try { localStorage.setItem(key, value); } catch { /* blocked storage */ }
}
