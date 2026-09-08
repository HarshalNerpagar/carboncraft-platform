import { NextResponse } from "next/server";
import crypto from "node:crypto";

export const runtime = "nodejs";

type Body = {
  razorpay_order_id?: string;
  razorpay_payment_id?: string;
  razorpay_signature?: string;
};

export async function POST(req: Request) {
  const keySecret = process.env.RAZORPAY_KEY_SECRET;

  let body: Body = {};
  try {
    body = await req.json();
  } catch {
    return NextResponse.json({ ok: false, message: "Bad request." }, { status: 400 });
  }

  const { razorpay_order_id, razorpay_payment_id, razorpay_signature } = body;
  if (!razorpay_order_id || !razorpay_payment_id || !razorpay_signature) {
    return NextResponse.json(
      { ok: false, message: "Missing payment fields." },
      { status: 400 }
    );
  }

  if (!keySecret) {
    // No secret configured — cannot verify. Treat as not verified.
    return NextResponse.json(
      { ok: false, testMode: true, message: "Verification unavailable in test mode." },
      { status: 200 }
    );
  }

  // HMAC-SHA256(order_id + "|" + payment_id) must equal the signature.
  const expected = crypto
    .createHmac("sha256", keySecret)
    .update(`${razorpay_order_id}|${razorpay_payment_id}`)
    .digest("hex");

  const ok =
    expected.length === razorpay_signature.length &&
    crypto.timingSafeEqual(
      Buffer.from(expected),
      Buffer.from(razorpay_signature)
    );

  return NextResponse.json({ ok }, { status: ok ? 200 : 400 });
}
