import { NextResponse } from "next/server";
import { API_BASE_URL, WEBSITE_API_KEY } from "@/lib/api-config";
import { rateLimiters, getClientIP, checkRateLimit } from "@/lib/checkout/rate-limit";

export const runtime = "nodejs";

/**
 * Serviceability / COD check for a pincode (Shiprocket via the shared backend).
 * Ported from legacy/website/app/api/shipping/pincode/[pincode]. Used by the details
 * step to confirm we deliver there (and whether COD is available). Server-side key.
 *
 * NOTE (Next 16): dynamic route `params` is async and MUST be awaited.
 */
export async function GET(req: Request, { params }: { params: Promise<{ pincode: string }> }) {
  const ip = getClientIP(req);
  const rl = checkRateLimit(rateLimiters.shipping, 20, ip);
  if (!rl.allowed) return rl.response;

  const { pincode } = await params;
  if (!/^\d{6}$/.test(pincode)) {
    return NextResponse.json({ error: "Pincode must be exactly 6 digits" }, { status: 400 });
  }

  if (!WEBSITE_API_KEY) {
    return NextResponse.json({ error: "Backend not configured" }, { status: 500 });
  }

  try {
    const res = await fetch(`${API_BASE_URL}/shipping/pincode/${pincode}`, {
      headers: { "X-API-Key": WEBSITE_API_KEY, Accept: "application/json" },
      cache: "no-store",
    });
    const data = await res.json();
    return NextResponse.json(data, { status: res.status });
  } catch {
    return NextResponse.json({ error: "Failed to look up pincode" }, { status: 502 });
  }
}
