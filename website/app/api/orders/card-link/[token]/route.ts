import { NextResponse } from "next/server";
import { API_BASE_URL, WEBSITE_API_KEY } from "@/lib/api-config";

export const runtime = "nodejs";

/**
 * Bootstrap for the self-serve card-details page. Forwards the card-link token to
 * the shared backend, which returns ONLY safe order context (never stored card
 * data). The API key (server-side) identifies the brand.
 */
export async function GET(
  _req: Request,
  { params }: { params: Promise<{ token: string }> }
) {
  if (!WEBSITE_API_KEY) {
    return NextResponse.json(
      { success: false, message: "Backend not configured." },
      { status: 500 }
    );
  }

  const { token } = await params;

  try {
    const res = await fetch(
      `${API_BASE_URL}/orders/card-link/${encodeURIComponent(token)}`,
      {
        headers: { "X-API-Key": WEBSITE_API_KEY, Accept: "application/json" },
        cache: "no-store",
      }
    );
    const data = await res.json();
    return NextResponse.json(data, { status: res.status });
  } catch (err) {
    const message =
      err instanceof Error ? err.message : "Could not reach the order server.";
    return NextResponse.json({ success: false, message }, { status: 502 });
  }
}
