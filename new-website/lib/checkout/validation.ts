// lib/checkout/validation.ts — dependency-free request validation for checkout
// route handlers. Ports the SHAPE of legacy/website/lib/validations.ts (Zod) without
// pulling a transitively-hoisted dependency: same intent (reject malformed / tampered
// payloads before they reach the backend), tiny surface. If zod is later added to
// package.json (see report "requests"), these can be swapped 1:1.
import { normalizeAcquisition } from "../acquisition";
import { normalizeJourneyContext } from "../journey";
import { UAE_EMIRATES } from "../market";

export type Ok<T> = { ok: true; data: T };
export type Err = { ok: false; errors: string[] };
export type Result<T> = Ok<T> | Err;

const isStr = (v: unknown): v is string => typeof v === "string";
const isNum = (v: unknown): v is number => typeof v === "number" && Number.isFinite(v);
const asObj = (v: unknown): Record<string, unknown> =>
  v && typeof v === "object" ? (v as Record<string, unknown>) : {};

/** Engraving charset: caps, digits, space and a few marks. Max 22 chars (plan 06 v2). */
export const ENGRAVE_MAX = 22;
const ENGRAVE_RE = /^[A-Z0-9 .&'\-/]{1,22}$/;

/** Normalise a name-to-engrave input to the allowed charset (used by UI + server). */
export function normalizeEngrave(raw: string): string {
  return raw
    .toUpperCase()
    .replace(/[^A-Z0-9 .&'\-/]/g, "")
    .slice(0, ENGRAVE_MAX);
}

/** 10-digit Indian mobile (last 10 digits of whatever was typed). */
export function normalizePhone(raw: string): string {
  return raw.replace(/\D/g, "").slice(-10);
}

export const isPhone = (v: string) => /^\d{10}$/.test(v);
export const isPincode = (v: string) => /^\d{6}$/.test(v);
export const isEmail = (v: string) => /^\S+@\S+\.\S+$/.test(v);

/** Reject cross-market combinations before proxying; backend prices remain authoritative. */
function validateMarket(b: Record<string, unknown>): string[] {
  if (b.market === "AE") {
    const errors: string[] = [];
    if (b.currency !== "AED" || b.shippingCountry !== "AE") errors.push("UAE orders require AED and UAE delivery.");
    if (b.kind === "balance") return errors; // Stored order determines balance/currency server-side.
    if (b.tier !== "classic" || b.service !== "diy" || b.method !== "self" || b.paymentOption !== "advance" || b.needsPickup === true) errors.push("UAE checkout supports Classic self-transfer with an advance only.");
    return errors;
  }
  return (b.market != null && b.market !== "IN") || (b.currency != null && b.currency !== "INR") || (b.shippingCountry != null && b.shippingCountry !== "IN") ? ["Unsupported checkout market or currency."] : [];
}

/* ─────────────────────────  create-order proxy  ──────────────────────────── */

export type CreateOrderPayload = {
  amount: number; // paise
  order: Record<string, unknown>; // full cart context stashed for the webhook
};

export function validateCreateRazorpayOrder(body: unknown): Result<CreateOrderPayload> {
  const b = asObj(body);
  const errors: string[] = [];
  const amount = Number(b.amount ?? 0);
  if (!isNum(amount) || !Number.isSafeInteger(amount) || amount < 100) errors.push("amount must be a valid integer in minor currency units.");
  const inputOrder = asObj(b.order);
  errors.push(...validateMarket(inputOrder));
  const order = { ...inputOrder, acquisition: normalizeAcquisition(inputOrder.acquisition), journey_context: normalizeJourneyContext(inputOrder.journey_context) };
  if (Object.keys(inputOrder).length === 0) errors.push("order context is required.");
  if (errors.length) return { ok: false, errors };
  return { ok: true, data: { amount, order } };
}

/* ─────────────────────────  orders/create (post-payment)  ─────────────────── */

const SERVICES = new Set(["diy", "full-service"]);
const PAYMENT_OPTIONS = new Set(["advance", "cod"]);
const TIERS = new Set(["classic", "tapnpay"]);
const METHODS = new Set(["self", "full"]);

export function validateOrderCreate(body: unknown): Result<Record<string, unknown>> {
  const b = asObj(body);
  const errors: string[] = [];

  errors.push(...validateMarket(b));
  if (!isStr(b.service) || !SERVICES.has(b.service)) errors.push("service is invalid.");
  if (!isStr(b.paymentOption) || !PAYMENT_OPTIONS.has(b.paymentOption))
    errors.push("paymentOption is invalid.");
  if (b.tier != null && (!isStr(b.tier) || !TIERS.has(b.tier))) errors.push("tier is invalid.");
  if (b.method != null && (!isStr(b.method) || !METHODS.has(b.method))) errors.push("method is invalid.");

  const product = asObj(b.product);
  if (!isStr(product.name) || product.name.trim().length < 1) errors.push("product.name is required.");
  if (!isNum(product.price) || product.price < 0) errors.push("product.price is invalid.");

  const pd = asObj(b.paymentDetails);
  if (!isNum(pd.price) || !isNum(pd.total) || !isNum(pd.payNow))
    errors.push("paymentDetails must include numeric price, total and payNow.");

  // whatsappNumber is OPTIONAL: the checkout page collects nothing before payment, and
  // Razorpay's modal captures the contact (the webhook uses that captured number). If a
  // client still sends one it must be a valid 10-digit mobile; omitted/null/"" is accepted.
  if (b.whatsappNumber != null && b.whatsappNumber !== "") {
    if (!isStr(b.whatsappNumber) || (b.market === "AE" ? !/^\+?[1-9]\d{7,14}$/.test(b.whatsappNumber.replace(/[ ()-]/g, "")) : !isPhone(normalizePhone(b.whatsappNumber))))
      errors.push("whatsappNumber is invalid for this market.");
  }

  // Razorpay ids are required for a real (non-test) order create.
  if (!isStr(b.razorpayPaymentId)) errors.push("razorpayPaymentId is required.");
  if (!isStr(b.razorpayOrderId)) errors.push("razorpayOrderId is required.");
  if (!isStr(b.razorpaySignature)) errors.push("razorpaySignature is required.");

  if (errors.length) return { ok: false, errors };
  return { ok: true, data: { ...b, acquisition: normalizeAcquisition(b.acquisition), journey_context: normalizeJourneyContext(b.journey_context) } };
}

/* ─────────────────────────  orders/complete-details  ──────────────────────── */

export type CompleteDetailsPayload = {
  market?: "IN" | "AE";
  shippingCountry?: "IN" | "AE";
  whatsappNumber?: string;
  orderNumber: string;
  orderToken?: string;
  customerName: string;
  nameOnCard: string;
  email?: string | null;
  shippingAddress: string;
  shippingAddress2?: string;
  shippingCity: string;
  shippingState: string;
  shippingPincode: string;
  namePosition: string;
};

export function validateCompleteDetails(body: unknown): Result<CompleteDetailsPayload> {
  const b = asObj(body);
  const errors: string[] = [];

  const orderNumber = isStr(b.orderNumber) ? b.orderNumber.trim() : "";
  if (!orderNumber) errors.push("orderNumber is required.");

  const customerName = isStr(b.customerName) ? b.customerName.trim() : "";
  if (customerName.length < 2) errors.push("customerName is too short.");

  const nameOnCard = isStr(b.nameOnCard) ? b.nameOnCard.trim() : "";
  if (!ENGRAVE_RE.test(nameOnCard)) errors.push("nameOnCard must be ≤22 chars, caps/digits/space only.");

  const shippingAddress = isStr(b.shippingAddress) ? b.shippingAddress.trim() : "";
  if (shippingAddress.length < 4) errors.push("shippingAddress is too short.");

  const shippingCity = isStr(b.shippingCity) ? b.shippingCity.trim() : "";
  if (shippingCity.length < 2) errors.push("shippingCity is required.");

  const shippingState = isStr(b.shippingState) ? b.shippingState.trim() : "";
  if (shippingState.length < 2) errors.push("shippingState is required.");

  const shippingPincode = isStr(b.shippingPincode) ? normalizePhone(b.shippingPincode) : "";
  const pin = isStr(b.shippingPincode) ? b.shippingPincode.replace(/\D/g, "").slice(0, 6) : "";
  const isAE = b.market === "AE" && b.shippingCountry === "AE";
  if (b.market != null && b.market !== "IN" && b.market !== "AE") errors.push("Unsupported market.");
  if (b.market === "AE" && !isAE) errors.push("UAE delivery country is required.");
  const whatsappNumber = isStr(b.whatsappNumber) ? b.whatsappNumber.replace(/[ ()-]/g, "") : undefined;
  if (isAE && whatsappNumber && !/^\+971[1-9]\d{7,8}$/.test(whatsappNumber)) errors.push("Enter a valid UAE phone number including +971.");
  if (isAE && !(UAE_EMIRATES as readonly string[]).includes(shippingState)) errors.push("Choose a UAE emirate.");
  if (!isAE && !isPincode(pin)) errors.push("shippingPincode must be 6 digits.");

  const email = isStr(b.email) && b.email.trim() ? b.email.trim() : null;
  if (email && !isEmail(email)) errors.push("email is invalid.");

  if (errors.length) return { ok: false, errors };
  void shippingPincode;

  return {
    ok: true,
    data: {
      market: isAE ? "AE" : "IN",
      shippingCountry: isAE ? "AE" : "IN",
      ...(isAE && whatsappNumber ? { whatsappNumber } : {}),
      orderNumber,
      orderToken: isStr(b.orderToken) ? b.orderToken : undefined,
      customerName,
      nameOnCard,
      email,
      shippingAddress,
      shippingAddress2: isStr(b.shippingAddress2) ? b.shippingAddress2.trim() : undefined,
      shippingCity,
      shippingState,
      shippingPincode: pin,
      namePosition: isStr(b.namePosition) ? b.namePosition : "front",
    },
  };
}

/* ─────────────────────────  razorpay/verify  ──────────────────────────────── */

export type VerifyPayload = {
  razorpay_order_id: string;
  razorpay_payment_id: string;
  razorpay_signature: string;
};

export function validateVerify(body: unknown): Result<VerifyPayload> {
  const b = asObj(body);
  const razorpay_order_id = isStr(b.razorpay_order_id) ? b.razorpay_order_id : "";
  const razorpay_payment_id = isStr(b.razorpay_payment_id) ? b.razorpay_payment_id : "";
  const razorpay_signature = isStr(b.razorpay_signature) ? b.razorpay_signature : "";
  if (!razorpay_order_id || !razorpay_payment_id || !razorpay_signature)
    return { ok: false, errors: ["Missing payment fields."] };
  return { ok: true, data: { razorpay_order_id, razorpay_payment_id, razorpay_signature } };
}

/** Uniform 400 body for validation failures. */
export function validationError(errors: string[]) {
  return { success: false, message: errors[0] ?? "Invalid request.", errors };
}
