import { applyAdvanceOffer, readAdvanceOffer } from "@/lib/advance-offer-server";
import { NextResponse } from "next/server";
import { API_BASE_URL, WEBSITE_API_KEY } from "@/lib/api-config";
import { rateLimiters, getClientIP, checkRateLimit } from "@/lib/checkout/rate-limit";
import { validateOrderCreate, validationError } from "@/lib/checkout/validation";
import { withCatalogImage } from "@/lib/checkout/designs";

export const runtime = "nodejs";

/**
 * Persist a CarbonCraft order after payment. The backend verifies the Razorpay
 * signature + amount server-side, stores the order (brand = CarbonCraft via X-API-Key),
 * and fires WhatsApp + email confirmations. The API key is server-side only.
 *
 * The response is passed through as-is so the client gets order_number and (from the
 * newer shared backend) order_token / customer_phone / customer_email for the details step.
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
    /* ignore — validated below */
  }

  const parsed = validateOrderCreate(body);
  if (!parsed.ok) {
    return NextResponse.json(validationError(parsed.errors), { status: 400 });
  }

  try {
    const res = await fetch(`${API_BASE_URL}/orders/create`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-API-Key": WEBSITE_API_KEY,
        Accept: "application/json",
      },
      // withCatalogImage stamps the selected design's image URL server-side (and
      // strips any client-sent one) so the backend can attach it to the order.
      body: JSON.stringify(applyAdvanceOffer(withCatalogImage(parsed.data), readAdvanceOffer((parsed.data.advance_offer as {token?:unknown})?.token, false))),
    });
    const data = await res.json();
    return NextResponse.json(data, { status: res.status });
  } catch (err) {
    const message = err instanceof Error ? err.message : "Could not reach the order server.";
    return NextResponse.json({ success: false, message }, { status: 502 });
  }
}
