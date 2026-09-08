import { NextResponse } from "next/server";
import { API_BASE_URL, WEBSITE_API_KEY } from "@/lib/api-config";

export const runtime = "nodejs";

type Body = {
  amount?: number; // paise
  order?: unknown; // full checkout cart, forwarded to the backend to stash for the webhook
};

/**
 * Create a Razorpay order via the shared backend.
 * The backend validates the amount against the MetalExpress price catalog
 * (server-side, so the client can't tamper with it) and uses the shared
 * Razorpay account. Returns the razorpay order id + public key id.
 */
export async function POST(req: Request) {
  let body: Body = {};
  try {
    body = await req.json();
  } catch {
    /* ignore */
  }

  const paise = Math.round(Number(body.amount ?? 0));
  if (!paise || paise < 100) {
    return NextResponse.json(
      { ok: false, message: "Invalid amount." },
      { status: 400 }
    );
  }

  if (!WEBSITE_API_KEY) {
    return NextResponse.json(
      {
        ok: false,
        testMode: true,
        message:
          "Backend not configured (WEBSITE_API_KEY missing). Set it to take live payments.",
      },
      { status: 200 }
    );
  }

  const amountInr = paise / 100;

  try {
    const res = await fetch(
      `${API_BASE_URL}/orders/create-razorpay-order?amount=${amountInr}`,
      {
        method: "POST",
        headers: {
          "X-API-Key": WEBSITE_API_KEY,
          "Content-Type": "application/json",
          Accept: "application/json",
        },
        // Forward the cart so the backend stashes it for the webhook (complete order
        // on a browser-callback miss). `embed=True` on the backend => wrap in { order }.
        body: JSON.stringify({ order: body.order ?? null }),
      }
    );
    const data = await res.json();
    if (!res.ok || !data?.success) {
      const message =
        data?.detail?.message || data?.message || "Could not create order.";
      return NextResponse.json({ ok: false, message }, { status: 400 });
    }
    return NextResponse.json({
      ok: true,
      orderId: data.razorpay_order_id,
      keyId: data.razorpay_key_id,
      amount: data.amount, // paise
      currency: data.currency || "INR",
    });
  } catch (err) {
    const message =
      err instanceof Error ? err.message : "Could not reach the payment server.";
    return NextResponse.json({ ok: false, message }, { status: 502 });
  }
}
