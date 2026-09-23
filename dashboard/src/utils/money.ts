/** Native order money. Never converts AED into INR or merges currencies. */
export function parseMoney(value: string | number | undefined | null): number {
  if (typeof value === 'number') return Number.isFinite(value) ? value : 0;
  if (!value) return 0;
  return Number(value.replace(/^(?:AED|INR|₹)\s*/, '').replace(/,/g, '')) || 0;
}
export function formatMoney(value: number, currency = 'INR'): string {
  const amount = value.toLocaleString(currency === 'INR' ? 'en-IN' : 'en-US', {maximumFractionDigits: 2});
  return currency === 'INR' ? `₹${amount}` : `${currency} ${amount}`;
}
export function totalsByCurrency<T extends {currency?: string}>(orders: T[], amount: (order: T) => number): Record<string, number> {
  return orders.reduce<Record<string, number>>((totals, order) => {
    const currency = order.currency || 'INR';
    totals[currency] = (totals[currency] || 0) + amount(order);
    return totals;
  }, {});
}
