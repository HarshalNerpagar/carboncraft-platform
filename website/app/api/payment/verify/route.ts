import { NextRequest, NextResponse } from "next/server";
import crypto from "crypto";
import { rateLimiters, getClientIP, checkRateLimit } from "@/lib/rate-limit";
import {
  verifyPaymentSchema,
  validateRequest,
  validationErrorResponse,
} from "@/lib/validations";

const RAZORPAY_KEY_SECRET = process.env.RAZORPAY_KEY_SECRET || "";

export async function POST(request: NextRequest) {
  // Rate limiting: 10 requests per minute
  const ip = getClientIP(request);
  const { allowed, response } = checkRateLimit(rateLimiters.payment, 10, ip);
  if (!allowed) return response;

  try {
    const body = await request.json();

    // Validate input
    const validation = validateRequest(verifyPaymentSchema, body);
    if (!validation.success) {
      return NextResponse.json(
        { ...validationErrorResponse(validation.errors), success: false },
        { status: 400 }
      );
    }

    const { razorpay_order_id, razorpay_payment_id, razorpay_signature } =
      validation.data;

    // Verify the signature using HMAC SHA256
    const generatedSignature = crypto
      .createHmac("sha256", RAZORPAY_KEY_SECRET)
      .update(`${razorpay_order_id}|${razorpay_payment_id}`)
      .digest("hex");

    const isValid = generatedSignature === razorpay_signature;

    if (!isValid) {
      console.error("Payment signature verification failed");
      return NextResponse.json(
        { error: "Payment verification failed - Invalid signature", success: false },
        { status: 400 }
      );
    }

    // Payment verified successfully
    return NextResponse.json({
      success: true,
      verified: true,
      payment_id: razorpay_payment_id,
      order_id: razorpay_order_id,
      message: "Payment verified successfully",
    });
  } catch (error) {
    console.error("Payment verification error:", error);
    return NextResponse.json(
      { error: "Internal server error", success: false },
      { status: 500 }
    );
  }
}
