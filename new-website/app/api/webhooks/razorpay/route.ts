import { NextResponse } from "next/server";
import crypto from "node:crypto";
import { API_BASE_URL, WEBSITE_API_KEY } from "@/lib/api-config";

export const runtime = "nodejs";

/**
 * Razorpay webhook — THE source of truth for payments (plan/09 "webhook-first").
 *
 * ~90% of traffic is in IG/FB in-app WebViews on Android where a UPI intent app-switch
 * kills the WebView and the browser success handler never fires. Without this, money
 * gets captured with no order created (self-manufactured "scam" complaints). This
 * endpoint makes the order exist even when the browser dies.
 *
 * Steps:
 *   1. Verify X-Razorpay-Signature = HMAC-SHA256(rawBody, RAZORPAY_WEBHOOK_SECRET).
 *   2. On `payment.captured`: hand the verified event to the backend for an IDEMPOTENT
 *      order create/attach from the cart the backend stashed at create-razorpay-order
 *      time. The backend then fires the WhatsApp confirmation ("order #CC-XXXX, complete
 *      details here: [link]"). Idempotency key = razorpay_payment_id.
 *   3. Meta CAPI Purchase (value = amount actually captured) is fired server-side with
 *      event_id = payment id for dedup against the Pixel (plan/09). Also a backend job.
 *
 * ── BACKEND WIRING (TODO) ────────────────────────────────────────────────────────────
 * The legacy backend snapshot in this repo has NO Razorpay webhook handler (only
 * WhatsApp webhooks) and its create-razorpay-order does not yet stash the cart. The
 * deployed shared backend (per metalexpress-ref) is expected to expose
 * `POST {API_BASE_URL}/orders/webhook-complete` doing the idempotent create/attach +
 * WhatsApp + CAPI. Until that lands, this route verifies + forwards and returns 2xx;
 * a non-2xx makes Razorpay retry (safe — the create is idempotent). See report "requests".
 * ─────────────────────────────────────────────────────────────────────────────────────
 */
export async function POST(req: Request) {
  const secret = process.env.RAZORPAY_WEBHOOK_SECRET;
  const signature = req.headers.get("x-razorpay-signature");

  // Raw body is required for signature verification — read it before parsing.
  const raw = await req.text();

  if (!secret) {
    // Not configured — acknowledge so Razorpay doesn't retry-storm, but do nothing.
    return NextResponse.json({ ok: false, message: "Webhook secret not configured." }, { status: 200 });
  }
  if (!signature) {
    return NextResponse.json({ ok: false, message: "Missing signature." }, { status: 400 });
  }

  const expected = crypto.createHmac("sha256", secret).update(raw).digest("hex");
  const valid =
    expected.length === signature.length &&
    crypto.timingSafeEqual(Buffer.from(expected), Buffer.from(signature));
  if (!valid) {
    return NextResponse.json({ ok: false, message: "Invalid signature." }, { status: 400 });
  }

  let event: {
    event?: string;
    payload?: { payment?: { entity?: Record<string, unknown> } };
  };
  try {
    event = JSON.parse(raw);
  } catch {
    return NextResponse.json({ ok: false, message: "Bad JSON." }, { status: 400 });
  }

  // Only act on capture. Ack everything else (authorized/failed/refund handled elsewhere).
  if (event.event !== "payment.captured") {
    return NextResponse.json({ ok: true, ignored: event.event ?? "unknown" }, { status: 200 });
  }

  const payment = event.payload?.payment?.entity ?? {};
  const paymentId = typeof payment.id === "string" ? payment.id : undefined;
  if (!paymentId) {
    return NextResponse.json({ ok: false, message: "No payment id." }, { status: 400 });
  }

  if (!WEBSITE_API_KEY) {
    // Signature is valid but we can't reach the backend — 500 so Razorpay retries later.
    return NextResponse.json({ ok: false, message: "Backend not configured." }, { status: 500 });
  }

  try {
    // Idempotent create/attach from the stashed cart. The backend dedups on the
    // idempotency key so retries (and a racing browser handler) can't double-create.
    const res = await fetch(`${API_BASE_URL}/orders/webhook-complete`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-API-Key": WEBSITE_API_KEY,
        "X-Idempotency-Key": paymentId,
        Accept: "application/json",
      },
      body: JSON.stringify({ event: "payment.captured", payment }),
    });
    if (!res.ok) {
      // Non-2xx → Razorpay retries. Safe because the create is idempotent.
      const detail = await res.text().catch(() => "");
      return NextResponse.json(
        { ok: false, message: "Backend rejected webhook.", detail: detail.slice(0, 300) },
        { status: 502 },
      );
    }
    return NextResponse.json({ ok: true }, { status: 200 });
  } catch (err) {
    const message = err instanceof Error ? err.message : "Backend unreachable.";
    return NextResponse.json({ ok: false, message }, { status: 502 });
  }
}
