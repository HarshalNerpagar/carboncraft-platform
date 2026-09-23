export type VerifiedFirstPayment = {
  success: true;
  payment_verified: true;
  verified_amount: number;
  verified_currency?: "INR" | "AED";
  first_paid_event_id: string;
};

export function isVerifiedFirstPayment(value: unknown): value is VerifiedFirstPayment {
  if (!value || typeof value !== "object") return false;
  const v = value as Record<string, unknown>;
  return v.success === true && v.payment_verified === true &&
    (v.verified_currency === undefined || v.verified_currency === "INR" || v.verified_currency === "AED") &&
    typeof v.verified_amount === "number" && Number.isFinite(v.verified_amount) && v.verified_amount > 0 &&
    typeof v.first_paid_event_id === "string" && /^cc-first-paid-[a-f0-9-]{36}$/i.test(v.first_paid_event_id);
}

const KEY = "cc_first_paid_pixel_v1";
const MAX_RECORDS = 200;
const seenInMemory = new Set<string>();

/** Browser duplicate suppression supplements the stable Meta event ID; the CRM
 * remains authoritative. With blocked storage, reload suppression is best effort. */
export function sendFirstPaidPixelOnce(
  eventId: string,
  send: () => void,
  storage?: Pick<Storage, "getItem" | "setItem">,
): boolean {
  if (!/^cc-first-paid-[a-f0-9-]{36}$/i.test(eventId) || seenInMemory.has(eventId)) return false;
  let seen: string[] = [];
  try {
    const raw = JSON.parse(storage?.getItem(KEY) ?? "[]");
    if (Array.isArray(raw)) seen = raw.filter((id): id is string => typeof id === "string" && /^cc-first-paid-[a-f0-9-]{36}$/i.test(id)).slice(-MAX_RECORDS);
  } catch { /* corrupted/blocked storage */ }
  if (seen.includes(eventId)) { seenInMemory.add(eventId); return false; }
  send(); // If the Pixel stub is unavailable/throws, do not mark an event as sent.
  seenInMemory.add(eventId);
  if (seenInMemory.size > MAX_RECORDS) seenInMemory.delete(seenInMemory.values().next().value!);
  try { storage?.setItem(KEY, JSON.stringify([...seen, eventId].slice(-MAX_RECORDS))); } catch { /* memory fallback */ }
  return true;
}
