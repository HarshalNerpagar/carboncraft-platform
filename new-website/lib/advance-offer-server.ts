import { createHmac, timingSafeEqual } from "node:crypto";
import { ADVANCE_EXPERIMENT, ADVANCE_MAX_AGE, type AdvanceOffer, offerDeposit } from "./advance-offer";
import { WEBSITE_API_KEY } from "./api-config";

const prefix = "carboncraft-advance-offer-v1:";
const sign = (payload: string) => createHmac("sha256", WEBSITE_API_KEY).update(prefix + payload).digest("hex");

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

export function applyAdvanceOffer(order: Record<string, unknown>, offer: AdvanceOffer | null): Record<string, unknown> {
  const cart = { ...order };
  delete cart.advance_offer;
  if (cart.market === "AE" || cart.kind === "balance") return cart;
  if (offer) cart.advance_offer = offer;
  const details = cart.paymentDetails as Record<string, unknown> | undefined;
  if (cart.tier !== "classic" || cart.kind !== "catalog" || cart.paymentOption !== "advance" || !details) return cart;
  const base = offerDeposit(offer);
  cart.paymentDetails = { ...details, payNow: base + (cart.needsPickup === true ? 400 : 0) };
  return cart;
}
