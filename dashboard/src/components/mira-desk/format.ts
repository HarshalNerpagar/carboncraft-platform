import type { DeskCustomer, DeskTimestamp } from '../../services/miraDeskApi';

const IST = 'Asia/Kolkata';
const MINUTE = 60_000;
const HOUR = 60 * MINUTE;
const DAY = 24 * HOUR;

export function toDate(value: DeskTimestamp | null | undefined): Date | null {
  if (value === null || value === undefined || value === '') return null;
  const date = typeof value === 'number' ? new Date(value < 1e12 ? value * 1000 : value) : new Date(value);
  return Number.isNaN(date.getTime()) ? null : date;
}

export const istTime = (date: Date) => date.toLocaleString('en-IN', { hour: 'numeric', minute: '2-digit', timeZone: IST });
export const istDate = (date: Date) => date.toLocaleString('en-IN', { day: 'numeric', month: 'short', timeZone: IST });
export const istDateTime = (date: Date) => date.toLocaleString('en-IN', { day: 'numeric', month: 'short', hour: 'numeric', minute: '2-digit', timeZone: IST });
/** YYYY-MM-DD in IST, for grouping by calendar day. */
export const istDay = (date: Date) => date.toLocaleDateString('en-CA', { timeZone: IST });
/** Time only when the date is today in IST, otherwise date and time. */
export const istWhen = (date: Date, now: number) => istDay(date) === istDay(new Date(now)) ? istTime(date) : istDateTime(date);

export const formatNumber = (value: number) => new Intl.NumberFormat('en-IN').format(value);
export const formatInr = (value: number | string) => new Intl.NumberFormat('en-IN', {
  style: 'currency', currency: 'INR', maximumFractionDigits: 0,
}).format(Number(value) || 0);

/** "25 min", "5 h 10 min", "2 d 4 h". */
export function formatDuration(ms: number) {
  const value = Math.max(0, ms);
  if (value < MINUTE) return '<1 min';
  if (value < HOUR) return `${Math.floor(value / MINUTE)} min`;
  if (value < DAY) {
    const minutes = Math.floor((value % HOUR) / MINUTE);
    return `${Math.floor(value / HOUR)} h${minutes ? ` ${minutes} min` : ''}`;
  }
  const hours = Math.floor((value % DAY) / HOUR);
  return `${Math.floor(value / DAY)} d${hours ? ` ${hours} h` : ''}`;
}

/** Median response: "18s", "3 min", "1 h 5 min". */
export function formatSeconds(seconds: number) {
  if (seconds < 60) return `${Math.round(seconds)}s`;
  return formatDuration(seconds * 1000);
}

export function formatAgo(ms: number) {
  const value = Math.max(0, ms);
  if (value < MINUTE) return `${Math.floor(value / 1000)}s ago`;
  if (value < HOUR) return `${Math.floor(value / MINUTE)} min ago`;
  return `${Math.floor(value / HOUR)} h ago`;
}

export type WaitTone = 'calm' | 'warn' | 'urgent';
export const waitTone = (ms: number): WaitTone => ms > DAY ? 'urgent' : ms > 2 * HOUR ? 'warn' : 'calm';

export function customerName(item: { customer?: DeskCustomer | string | null }) {
  const customer = item.customer;
  if (typeof customer === 'string') return customer || 'Customer';
  return customer?.name || customer?.phone_masked || 'Customer';
}
