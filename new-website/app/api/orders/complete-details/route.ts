import { NextResponse } from "next/server";
import { API_BASE_URL, WEBSITE_API_KEY } from "@/lib/api-config";
import { rateLimiters, getClientIP, checkRateLimit } from "@/lib/checkout/rate-limit";
import { validateCompleteDetails, validationError } from "@/lib/checkout/validation";

export const runtime = "nodejs";

/**
 * Save the shipping + engraving details the customer provides AFTER payment
 * (pay-first checkout, plan/06 Step 2). Forwards to the shared backend, which verifies
 * the order token and updates the order. Card-layout photos / chip checks are NOT
 * collected here — they move to the order's WhatsApp thread at crafting time (plan/06).
 *
 * BACKEND CONTRACT: expects POST {API_BASE_URL}/orders/complete-details. This endpoint is
 * present on the deployed shared backend (per metalexpress-ref, current). The legacy
 * snapshot in this repo does not yet expose it — see report "requests".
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
    /* ignore — validated below */
  }

  const parsed = validateCompleteDetails(body);
  if (!parsed.ok) {
    return NextResponse.json(validationError(parsed.errors), { status: 400 });
  }

  try {
    const res = await fetch(`${API_BASE_URL}/orders/complete-details`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-API-Key": WEBSITE_API_KEY,
        Accept: "application/json",
      },
      body: JSON.stringify(parsed.data),
    });
    const data = await res.json();
    return NextResponse.json(data, { status: res.status });
  } catch (err) {
    const message = err instanceof Error ? err.message : "Could not reach the order server.";
    return NextResponse.json({ success: false, message }, { status: 502 });
  }
}
