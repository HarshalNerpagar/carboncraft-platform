import { createHmac, randomUUID, timingSafeEqual } from "node:crypto";
import { ADVANCE_COOKIE, ADVANCE_EXPERIMENT, ADVANCE_MAX_AGE, type AdvanceOffer, offerDeposit } from "./advance-offer";
import { WEBSITE_API_KEY } from "./api-config";

const prefix = "carboncraft-advance-offer-v1:";
const sign = (payload: string) => createHmac("sha256", WEBSITE_API_KEY).update(prefix + payload).digest("hex");

export function issueAdvanceOffer(now = Math.floor(Date.now() / 1000)): AdvanceOffer | null {
  if (!WEBSITE_API_KEY) return null;
  const visitor_id = randomUUID();
  const variant = parseInt(createHmac("sha256", WEBSITE_API_KEY).update(visitor_id).digest("hex").slice(0, 8), 16) % 2 ? "treatment_500" : "control_1000";
  const payload = Buffer.from(JSON.stringify({ experiment: ADVANCE_EXPERIMENT, visitor_id, variant, issued_at: now })).toString("base64url");
  return { experiment: ADVANCE_EXPERIMENT, visitor_id, variant, token: `${payload}.${sign(payload)}` };
}

export function readAdvanceOffer(token: unknown, checkAge = true, now = Math.floor(Date.now() / 1000)): AdvanceOffer | null {
  if (!WEBSITE_API_KEY || typeof token !== "string" || token.length > 600) return null;
  try {
    const [payload, signature, extra] = token.split(".");
    if (extra || !/^[a-f0-9]{64}$/.test(signature || "")) return null;
    if (!timingSafeEqual(Buffer.from(signature, "hex"), Buffer.from(sign(payload), "hex"))) return null;
    const data = JSON.parse(Buffer.from(payload, "base64url").toString());
    if (data.experiment !== ADVANCE_EXPERIMENT || !/^[a-f0-9-]{36}$/.test(data.visitor_id) ||
        !["control_1000", "treatment_500"].includes(data.variant) || !Number.isSafeInteger(data.issued_at) ||
        (checkAge && (data.issued_at > now + 300 || now - data.issued_at > ADVANCE_MAX_AGE))) return null;
    return { experiment: ADVANCE_EXPERIMENT, visitor_id: data.visitor_id, variant: data.variant, token };
  } catch { return null; }
}

export function requestAdvanceOffer(req: Request, supplied?: unknown): AdvanceOffer | null {
  const cookie = (req.headers.get("cookie") || "").split(";").map(v => v.trim()).find(v => v.startsWith(ADVANCE_COOKIE + "="));
  const fromCookie = readAdvanceOffer(cookie?.slice(ADVANCE_COOKIE.length + 1));
  const fromQuote = readAdvanceOffer((supplied as {token?:unknown})?.token);
  // A signed quote survives disabled cookies and gateway app switches. Preserve it
  // rather than silently repricing a previously displayed offer after cookie drift.
  return fromQuote || fromCookie;
}

export function applyAdvanceOffer(order: Record<string, unknown>, offer: AdvanceOffer | null): Record<string, unknown> {
  const cart = { ...order };
  delete cart.advance_offer;
  if (!offer || cart.market === "AE" || cart.kind === "balance") return cart;
  cart.advance_offer = offer;
  const details = cart.paymentDetails as Record<string, unknown> | undefined;
  if (cart.tier !== "classic" || cart.kind !== "catalog" || cart.paymentOption !== "advance" || !details) return cart;
  const base = offerDeposit(offer);
  cart.paymentDetails = { ...details, payNow: base + (cart.needsPickup === true ? 400 : 0) };
  return cart;
}
