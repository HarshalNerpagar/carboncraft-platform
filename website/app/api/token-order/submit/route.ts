import { NextRequest, NextResponse } from "next/server";
import { rateLimiters, getClientIP, checkRateLimit } from "@/lib/rate-limit";
import {
  submitTokenOrderSchema,
  validateRequest,
  validationErrorResponse,
} from "@/lib/validations";

const API_BASE_URL = process.env.API_BASE_URL || "";
const LARAVEL_API_KEY = process.env.LARAVEL_API_KEY || process.env.WEBSITE_API_KEY || "";

export async function POST(request: NextRequest) {
  // Rate limiting: 5 requests per minute
  const ip = getClientIP(request);
  const { allowed, response } = checkRateLimit(rateLimiters.order, 5, ip);
  if (!allowed) return response;

  try {
    const body = await request.json();

    // Validate input with Zod schema
    const validation = validateRequest(submitTokenOrderSchema, body);
    if (!validation.success) {
      return NextResponse.json(
        { ...validationErrorResponse(validation.errors), success: false },
        { status: 400 }
      );
    }

    const validatedData = validation.data;

    // Forward to Laravel Dashboard
    const apiResponse = await fetch(`${API_BASE_URL}/pre-order-tokens/submit`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-API-Key": LARAVEL_API_KEY,
        Accept: "application/json",
      },
      body: JSON.stringify({
        token: validatedData.token,
        customer_name: validatedData.customer_name,
        whatsapp_number: validatedData.whatsapp_number,
        service: validatedData.service,
        selected_color: validatedData.selected_color,
        name_position: validatedData.name_position,
        requirements: validatedData.requirements || "",
        needs_pickup: validatedData.needs_pickup,
        attachment_ids: validatedData.attachment_ids,
      }),
    });

    if (!apiResponse.ok) {
      const errorData = await apiResponse.json().catch(() => ({}));
      console.error("Laravel token order error:", errorData);
      return NextResponse.json(
        {
          error: "Failed to submit order",
          message: errorData.message || "Unknown error",
          success: false,
        },
        { status: apiResponse.status }
      );
    }

    const data = await apiResponse.json();

    return NextResponse.json({
      success: true,
      order_number: data.order_number,
      total_amount: data.total_amount,
      paid_amount: data.paid_amount,
      remaining_amount: data.remaining_amount,
      delivery_date: data.delivery_date,
    });
  } catch (error) {
    console.error("Token order submission error:", error);
    return NextResponse.json(
      { error: "Internal server error", success: false },
      { status: 500 }
    );
  }
}
