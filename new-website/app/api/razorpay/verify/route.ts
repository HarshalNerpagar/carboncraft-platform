import { NextResponse } from "next/server";
import crypto from "node:crypto";
import { rateLimiters, getClientIP, checkRateLimit } from "@/lib/checkout/rate-limit";
import { validateVerify } from "@/lib/checkout/validation";

export const runtime = "nodejs";

/**
 * Verify a Razorpay payment signature (HMAC-SHA256 of `order_id|payment_id`).
 * The AUTHORITATIVE amount check lives in the backend (orders/create); this is the
 * client-return integrity check. Server-side only — the key secret never leaves here.
 */
export async function POST(req: Request) {
  const ip = getClientIP(req);
  const rl = checkRateLimit(rateLimiters.payment, 20, ip);
  if (!rl.allowed) return rl.response;

  const keySecret = process.env.RAZORPAY_KEY_SECRET;

  let body: unknown = {};
  try {
    body = await req.json();
  } catch {
    return NextResponse.json({ ok: false, message: "Bad request." }, { status: 400 });
  }

  const parsed = validateVerify(body);
  if (!parsed.ok) {
    return NextResponse.json({ ok: false, message: parsed.errors[0] }, { status: 400 });
  }

  if (!keySecret) {
    return NextResponse.json(
      { ok: false, testMode: true, message: "Verification unavailable in test mode." },
      { status: 200 },
    );
  }

  const { razorpay_order_id, razorpay_payment_id, razorpay_signature } = parsed.data;
  const expected = crypto
    .createHmac("sha256", keySecret)
    .update(`${razorpay_order_id}|${razorpay_payment_id}`)
    .digest("hex");

  const ok =
    expected.length === razorpay_signature.length &&
    crypto.timingSafeEqual(Buffer.from(expected), Buffer.from(razorpay_signature));

  return NextResponse.json({ ok }, { status: ok ? 200 : 400 });
}
