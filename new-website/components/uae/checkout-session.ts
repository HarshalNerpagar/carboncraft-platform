/** Same-tab handoff only; never place the order authorization token in a URL. */
export type UaeCheckoutSession = {
  orderNumber: string;
  orderToken?: string;
  designName: string;
  designSlug: string;
  amount: number;
  total?: number;
  currency: "AED";
  phone?: string;
  email?: string;
  detailsComplete?: boolean;
};
const key = (order: string) => `cc_ae_receipt_${order}`;
export function saveUaeSession(session: UaeCheckoutSession): void {
  try {
    sessionStorage.setItem(key(session.orderNumber), JSON.stringify(session));
  } catch {
    /* neutral recovery state guides the customer to support */
  }
}
export function loadUaeSession(order: string): UaeCheckoutSession | null {
  try {
    const r = JSON.parse(sessionStorage.getItem(key(order)) || "null");
    return r?.orderNumber === order &&
      r.currency === "AED" &&
      Number.isFinite(r.amount) &&
      r.amount > 0
      ? r
      : null;
  } catch {
    return null;
  }
}
