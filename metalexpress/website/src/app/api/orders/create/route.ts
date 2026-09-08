import { NextResponse } from "next/server";
import { API_BASE_URL, WEBSITE_API_KEY } from "@/lib/api-config";

export const runtime = "nodejs";

/**
 * Persist a MetalExpress order in the shared backend after payment.
 * The backend verifies the Razorpay signature + amount server-side, stores the
 * order (brand = MetalExpress), and sends WhatsApp + email confirmations.
 * The API key (server-side) identifies the brand — never sent to the browser.
 */
export async function POST(req: Request) {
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
    const res = await fetch(`${API_BASE_URL}/orders/create`, {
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
