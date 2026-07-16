import { NextResponse } from "next/server";
import { API_BASE_URL, WEBSITE_API_KEY } from "@/lib/api-config";
import { rateLimiters, getClientIP, checkRateLimit } from "@/lib/checkout/rate-limit";

export const runtime = "nodejs";

/**
 * Pre-crafting self-serve refund request from /track (plan/06 policy + plan/09 refund path).
 * The deposit is refundable until engraving starts; the backend enforces that gate (rejects
 * once the order is in production) and, on success, issues the Razorpay refund + fires a
 * `refund` event for analytics/Meta CAPI.
 *
 * BACKEND CONTRACT (TODO — wire on the shared backend): POST {API_BASE_URL}/orders/refund-request
 * with { orderNumber, reason }. Not present in the legacy snapshot — see report "requests".
 * The frontend surfaces the backend's verdict verbatim so the customer sees the truth
 * (approved / already-crafting → contact us).
 */
export async function POST(req: Request) {
  const ip = getClientIP(req);
  const rl = checkRateLimit(rateLimiters.order, 5, ip);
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
    const res = await fetch(`${API_BASE_URL}/orders/refund-request`, {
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
