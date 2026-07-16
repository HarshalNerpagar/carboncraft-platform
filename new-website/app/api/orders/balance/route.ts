import { NextResponse } from "next/server";
import { API_BASE_URL, WEBSITE_API_KEY } from "@/lib/api-config";
import { rateLimiters, getClientIP, checkRateLimit } from "@/lib/checkout/rate-limit";

export const runtime = "nodejs";

/**
 * Record a BALANCE payment made from /track (the only on-site balance path, plan/06).
 * The reserve deposit is collected at /checkout; this settles the remainder before
 * dispatch. Forwards the Razorpay result to the backend, which verifies signature +
 * amount and flips the order's payment status.
 *
 * BACKEND CONTRACT (TODO — wire on the shared backend): POST {API_BASE_URL}/orders/balance
 * with { orderNumber, razorpayPaymentId, razorpayOrderId, razorpaySignature }. Not present
 * in the legacy snapshot — see report "requests". Until wired, this proxy returns the
 * backend's response verbatim so the client can surface a truthful message.
 */
export async function POST(req: Request) {
  const ip = getClientIP(req);
  const rl = checkRateLimit(rateLimiters.order, 10, ip);
  if (!rl.allowed) return rl.response;

  if (!WEBSITE_API_KEY) {
    return NextResponse.json({ success: false, message: "Backend not configured." }, { status: 500 });
  }

  let body: unknown = {};
  try {
    body = await req.json();
  } catch {
    /* ignore */
  }

  try {
    const res = await fetch(`${API_BASE_URL}/orders/balance`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-API-Key": WEBSITE_API_KEY,
        Accept: "application/json",
      },
      body: JSON.stringify(body),
    });
    const data = await res.json();
    return NextResponse.json(data, { status: res.status });
  } catch (err) {
    const message = err instanceof Error ? err.message : "Could not reach the order server.";
    return NextResponse.json({ success: false, message }, { status: 502 });
  }
}
