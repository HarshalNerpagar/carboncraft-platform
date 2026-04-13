import { NextRequest, NextResponse } from "next/server";
import crypto from "crypto";
import { rateLimiters, getClientIP, checkRateLimit } from "@/lib/rate-limit";
import {
  verifyPaymentSchema,
  validateRequest,
  validationErrorResponse,
} from "@/lib/validations";
import { RAZORPAY_KEY_SECRET } from "@/lib/api-config";

export async function POST(request: NextRequest) {
  if (!RAZORPAY_KEY_SECRET) {
    console.error("RAZORPAY_KEY_SECRET is not configured - cannot verify payments");
    return NextResponse.json(
      { error: "Payment verification unavailable", success: false },
      { status: 500 }
    );
  }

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

    // SECURITY NOTE: Signature verification confirms the payment came from Razorpay.
    // Amount verification is done SERVER-SIDE in the Python backend when recording
    // the payment via record_website_payment() which fetches the actual amount
    // from Razorpay API. This frontend check is a first gate; the backend is
    // the authoritative verifier.

    // Payment verified successfully
    return NextResponse.json({
      success: true,
      verified: true,
      payment_id: razorpay_payment_id,
      order_id: razorpay_order_id,
      message: "Payment signature verified successfully",
    });
  } catch (error) {
    console.error("Payment verification error:", error);
    return NextResponse.json(
      { error: "Internal server error", success: false },
      { status: 500 }
    );
  }
}
