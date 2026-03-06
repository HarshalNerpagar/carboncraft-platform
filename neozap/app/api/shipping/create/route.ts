import { NextRequest, NextResponse } from "next/server";
import { rateLimiters, getClientIP, checkRateLimit } from "@/lib/rate-limit";
import {
  shippingFormSchema,
  validateRequest,
  validationErrorResponse,
} from "@/lib/validations";
import { API_BASE_URL, WEBSITE_API_KEY } from "@/lib/api-config";

export async function POST(request: NextRequest) {
  const ip = getClientIP(request);
  const { allowed, response } = checkRateLimit(rateLimiters.shipping, 5, ip);
  if (!allowed) return response;

  try {
    const body = await request.json();

    const validation = validateRequest(shippingFormSchema, body);
    if (!validation.success) {
      return NextResponse.json(validationErrorResponse(validation.errors), {
        status: 400,
      });
    }

    const backendResponse = await fetch(`${API_BASE_URL}/shipping/create`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-API-Key": WEBSITE_API_KEY,
        Accept: "application/json",
      },
      body: JSON.stringify(validation.data),
    });

    const data = await backendResponse.json();
    return NextResponse.json(data, { status: backendResponse.status });
  } catch (error) {
    console.error("Shipping creation error:", error);
    return NextResponse.json(
      { error: "Failed to create shipment" },
      { status: 500 }
    );
  }
}
