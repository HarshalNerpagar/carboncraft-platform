import { NextResponse } from "next/server";
import { API_BASE_URL, WEBSITE_API_KEY } from "@/lib/api-config";
import { rateLimiters, getClientIP, checkRateLimit } from "@/lib/checkout/rate-limit";

export const runtime = "nodejs";

/**
 * Forward the customer's payment screenshot (multipart) to the shared backend,
 * which stores it on the order (token-authorised) as payment proof for the
 * supervisor to verify. The API key (server-side) identifies the brand.
 * Ported from legacy/website/app/api/orders/payment-screenshot.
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

  let form: FormData;
  try {
    form = await req.formData();
  } catch {
    return NextResponse.json(
      { success: false, message: "Invalid upload." },
      { status: 400 }
    );
  }

  try {
    // Re-send as multipart; do NOT set Content-Type (fetch sets the boundary).
    const res = await fetch(`${API_BASE_URL}/orders/payment-screenshot`, {
      method: "POST",
      headers: { "X-API-Key": WEBSITE_API_KEY, Accept: "application/json" },
      body: form,
    });
    const data = await res.json();
    return NextResponse.json(data, { status: res.status });
  } catch (err) {
    const message =
      err instanceof Error ? err.message : "Could not reach the order server.";
    return NextResponse.json({ success: false, message }, { status: 502 });
  }
}
