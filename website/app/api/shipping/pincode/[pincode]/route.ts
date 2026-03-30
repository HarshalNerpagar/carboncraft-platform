import { NextRequest, NextResponse } from "next/server";
import { rateLimiters, getClientIP, checkRateLimit } from "@/lib/rate-limit";
import { API_BASE_URL, WEBSITE_API_KEY } from "@/lib/api-config";

export async function GET(
  request: NextRequest,
  { params }: { params: Promise<{ pincode: string }> }
) {
  const ip = getClientIP(request);
  const { allowed, response } = checkRateLimit(rateLimiters.shipping, 20, ip);
  if (!allowed) return response;

  try {
    const { pincode } = await params;

    if (!/^\d{6}$/.test(pincode)) {
      return NextResponse.json(
        { error: "Pincode must be exactly 6 digits" },
        { status: 400 }
      );
    }

    const backendResponse = await fetch(
      `${API_BASE_URL}/shipping/pincode/${pincode}`,
      {
        headers: {
          "X-API-Key": WEBSITE_API_KEY,
          Accept: "application/json",
        },
      }
    );

    const data = await backendResponse.json();
    return NextResponse.json(data, { status: backendResponse.status });
  } catch (error) {
    console.error("Pincode lookup error:", error);
    return NextResponse.json(
      { error: "Failed to look up pincode" },
      { status: 500 }
    );
  }
}
