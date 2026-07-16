import { NextResponse } from "next/server";
import { API_BASE_URL, WEBSITE_API_KEY } from "@/lib/api-config";
import { rateLimiters, getClientIP, checkRateLimit } from "@/lib/checkout/rate-limit";

export const runtime = "nodejs";

/**
 * Public order status by order number. Backs:
 *   - the /checkout pending screen (poll after a UPI app-switch), and
 *   - the /track/[token] timeline.
 * Proxies backend GET /orders/status/{order_number} (minimal, no PII). Server-side key.
 *
 * NOTE (Next 16): dynamic route `params` is async and MUST be awaited.
 */
export async function GET(_req: Request, { params }: { params: Promise<{ order: string }> }) {
  const ip = getClientIP(_req);
  const rl = checkRateLimit(rateLimiters.order, 60, ip);
  if (!rl.allowed) return rl.response;

  if (!WEBSITE_API_KEY) {
    return NextResponse.json({ success: false, message: "Backend not configured." }, { status: 500 });
  }

  const { order } = await params;
  const orderNumber = (order || "").trim();
  if (!orderNumber) {
    return NextResponse.json({ success: false, message: "Missing order number." }, { status: 400 });
  }

  try {
    const res = await fetch(
      `${API_BASE_URL}/orders/status/${encodeURIComponent(orderNumber.toUpperCase())}`,
      { headers: { "X-API-Key": WEBSITE_API_KEY, Accept: "application/json" }, cache: "no-store" },
    );
    const data = await res.json();
    return NextResponse.json(data, { status: res.status });
  } catch (err) {
    const message = err instanceof Error ? err.message : "Could not reach the order server.";
    return NextResponse.json({ success: false, message }, { status: 502 });
  }
}
