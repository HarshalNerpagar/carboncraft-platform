import { NextRequest, NextResponse } from "next/server";
import { rateLimiters, getClientIP, checkRateLimit } from "@/lib/rate-limit";
import { API_BASE_URL, WEBSITE_API_KEY } from "@/lib/api-config";

export async function GET(
  request: NextRequest,
  { params }: { params: Promise<{ orderNumber: string }> }
) {
  const ip = getClientIP(request);
  const { allowed, response } = checkRateLimit(rateLimiters.shipping, 10, ip);
  if (!allowed) return response;

  try {
    const { orderNumber } = await params;
    const { searchParams } = new URL(request.url);
    const phone = searchParams.get("phone");

    if (!phone) {
      return NextResponse.json(
        { error: "Phone number is required" },
        { status: 400 }
      );
    }

    if (!/^CC-\d{4}-\d{4}$/.test(orderNumber)) {
      return NextResponse.json(
        { error: "Invalid order number format" },
        { status: 400 }
      );
    }

    const backendResponse = await fetch(
      `${API_BASE_URL}/shipping/order/${orderNumber}?phone=${encodeURIComponent(phone)}`,
      {
        headers: {
          "X-API-Key": WEBSITE_API_KEY,
          Accept: "application/json",
        },
        cache: "no-store",
      }
    );

    const data = await backendResponse.json();
    return NextResponse.json(data, { status: backendResponse.status });
  } catch (error) {
    console.error("Shipping order lookup error:", error);
    return NextResponse.json(
      { error: "Failed to look up order" },
      { status: 500 }
    );
  }
}
