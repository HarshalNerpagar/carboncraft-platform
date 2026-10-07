import { applyAdvanceOffer, requestAdvanceOffer } from "@/lib/advance-offer-server";
import { NextResponse } from "next/server";
import { API_BASE_URL, WEBSITE_API_KEY } from "@/lib/api-config";
import { rateLimiters, getClientIP, checkRateLimit } from "@/lib/checkout/rate-limit";
import { validateCreateRazorpayOrder, validationError } from "@/lib/checkout/validation";
import { withCatalogImage } from "@/lib/checkout/designs";

export const runtime = "nodejs";

/**
 * Create a Razorpay order via the shared backend.
 * The backend validates the amount against the CarbonCraft price catalog (server-side,
 * so the client can't tamper with it), uses the shared Razorpay account, and STASHES the
 * forwarded cart so the payment.captured webhook can complete orphaned payments.
 * Returns the razorpay order id + public key id.
 */
export async function POST(req: Request) {
  const ip = getClientIP(req);
  const rl = checkRateLimit(rateLimiters.payment, 10, ip);
  if (!rl.allowed) return rl.response;

  let body: unknown = {};
  try {
    body = await req.json();
  } catch {
    /* ignore — validated below */
  }

  const parsed = validateCreateRazorpayOrder(body);
  if (!parsed.ok) {
    return NextResponse.json({ ok: false, ...validationError(parsed.errors) }, { status: 400 });
  }

  if (parsed.data.order.market === "AE" && parsed.data.order.kind !== "balance" && process.env.UAE_CHECKOUT_ENABLED !== "true") {
    return NextResponse.json({ ok: false, message: "UAE reservations are not open yet." }, { status: 503 });
  }

  if (!WEBSITE_API_KEY) {
    // Technical detail stays in the logs; customers see a calm, actionable line.
    console.error("[razorpay/order] WEBSITE_API_KEY missing — backend not configured for live payments.");
    return NextResponse.json(
      {
        ok: false,
        testMode: true,
        message: "Payments are not live on this preview yet. Message us on WhatsApp to order.",
      },
      { status: 200 },
    );
  }

  const offer = requestAdvanceOffer(req, parsed.data.order.advance_offer);
  const canonicalOrder = applyAdvanceOffer(withCatalogImage(parsed.data.order), offer);
  const details = canonicalOrder.paymentDetails as {payNow?:number} | undefined;
  // New collection totals are derived server-side, including the exact tier deposit.
  if (canonicalOrder.selectedColor !== parsed.data.order.selectedColor ||
      (typeof (canonicalOrder.product as {id?:string})?.id === 'string' &&
       (canonicalOrder.product as {id:string}).id.startsWith('cc-n'))) {
    if (typeof details?.payNow === 'number' && parsed.data.amount !== details.payNow * 100) {
      return NextResponse.json({ok:false,message:'The payment amount does not match this selection.'},{status:400});
    }
  }
  if (offer && typeof details?.payNow === "number" && parsed.data.amount !== details.payNow * 100) {
    return NextResponse.json({ok:false,message:"Your booking amount changed. Please refresh before paying."},{status:400});
  }
  const amountMajor = parsed.data.amount / 100;

  try {
    const res = await fetch(
      `${API_BASE_URL}/orders/create-razorpay-order?amount=${amountMajor}`,
      {
        method: "POST",
        headers: {
          "X-API-Key": WEBSITE_API_KEY,
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        // Forward the cart so the backend stashes it for the webhook (completes the order
        // if the browser callback never fires). `embed=True` on the backend → wrap in { order }.
        // withCatalogImage stamps the selected design's image URL server-side (and strips
        // any client-sent one) so webhook-built orders get the card image too.
        body: JSON.stringify({ order: canonicalOrder }),
      },
    );
    const data = await res.json();
    if (!res.ok || !data?.success) {
      const message = data?.detail?.message || data?.message || "Could not create order.";
      return NextResponse.json({ ok: false, message }, { status: 400 });
    }
    return NextResponse.json({
      ok: true,
      orderId: data.razorpay_order_id,
      keyId: data.razorpay_key_id,
      amount: data.amount, // minor currency units
      currency: data.currency || "INR",
      advance_offer: canonicalOrder.advance_offer,
    });
  } catch (err) {
    const message = err instanceof Error ? err.message : "Could not reach the payment server.";
    return NextResponse.json({ ok: false, message }, { status: 502 });
  }
}
