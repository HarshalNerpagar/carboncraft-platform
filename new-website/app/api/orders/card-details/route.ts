import { NextResponse } from "next/server";
import { API_BASE_URL, WEBSITE_API_KEY } from "@/lib/api-config";
import { rateLimiters, getClientIP, checkRateLimit } from "@/lib/checkout/rate-limit";

export const runtime = "nodejs";

/**
 * Store the customer's card-engraving details (token-authorised). Forwards to the
 * shared backend, which verifies the card-link token and encrypts the sensitive
 * fields at rest. The API key (server-side) identifies the brand.
 * Ported from legacy/website/app/api/orders/card-details.
 */
export async function POST(req: Request) {
  const rl = checkRateLimit(rateLimiters.order, 10, getClientIP(req));
  if (!rl.allowed) return rl.response;

  if (!WEBSITE_API_KEY) {
    return NextResponse.json(
      { success: false, message: "Backend not configured." },
      { status: 500 }
    );
  }

  let payload: unknown = {};
  try {
    payload = await req.json();
  } catch {
    /* ignore */
  }

  try {
    const res = await fetch(`${API_BASE_URL}/orders/card-details`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-API-Key": WEBSITE_API_KEY,
        Accept: "application/json",
      },
      body: JSON.stringify(payload),
    });
    const data = await res.json();
    return NextResponse.json(data, { status: res.status });
  } catch (err) {
    const message =
      err instanceof Error ? err.message : "Could not reach the order server.";
    return NextResponse.json({ success: false, message }, { status: 502 });
  }
}
