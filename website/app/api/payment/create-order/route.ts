import { NextRequest, NextResponse } from "next/server";
import Razorpay from "razorpay";
import { rateLimiters, getClientIP, checkRateLimit } from "@/lib/rate-limit";
import {
  createPaymentOrderSchema,
  validateRequest,
  validationErrorResponse,
} from "@/lib/validations";
import { API_BASE_URL, WEBSITE_API_KEY } from "@/lib/api-config";

// Lazy-initialize Razorpay to avoid build-time errors when env vars are not available
let razorpayInstance: Razorpay | null = null;

function getRazorpay(): Razorpay {
  if (!razorpayInstance) {
    const key_id = process.env.NEXT_PUBLIC_RAZORPAY_KEY_ID;
    const key_secret = process.env.RAZORPAY_KEY_SECRET;

    if (!key_id || !key_secret) {
      throw new Error("Razorpay credentials not configured. Set NEXT_PUBLIC_RAZORPAY_KEY_ID and RAZORPAY_KEY_SECRET");
    }

    razorpayInstance = new Razorpay({ key_id, key_secret });
  }
  return razorpayInstance;
}

/**
 * Best-effort: stash the full cart on the shared backend, keyed by the Razorpay order
 * id, so the Razorpay webhook can rebuild a COMPLETE order if the browser success
 * callback never fires (the UPI silent-leak case). Never blocks or fails checkout.
 */
async function stashCart(razorpayOrderId: string, order: unknown): Promise<void> {
  if (!order || !WEBSITE_API_KEY) return;
  try {
    await fetch(`${API_BASE_URL}/orders/stash-cart`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-API-Key": WEBSITE_API_KEY,
        Accept: "application/json",
      },
      body: JSON.stringify({ razorpay_order_id: razorpayOrderId, order }),
    });
  } catch (err) {
    console.error("stash-cart failed:", err);
  }
}

export async function POST(request: NextRequest) {
  // Rate limiting: 10 requests per minute
  const ip = getClientIP(request);
  const { allowed, response } = checkRateLimit(rateLimiters.payment, 10, ip);
  if (!allowed) return response;

  try {
    const body = await request.json();

    // Validate input
    const validation = validateRequest(createPaymentOrderSchema, body);
    if (!validation.success) {
      return NextResponse.json(validationErrorResponse(validation.errors), {
        status: 400,
      });
    }

    const { amount, currency, receipt, notes } = validation.data;
    // Full checkout cart (not part of the payment schema) — stashed for the webhook.
    const orderPayload = (body as { order?: unknown })?.order;

    // Get Razorpay instance (will throw if not configured)
    const razorpay = getRazorpay();

    // Create Razorpay order directly
    const options = {
      amount: Math.round(amount * 100), // Razorpay expects amount in paise
      currency: currency as "INR" | "USD",
      receipt: receipt || `order_${Date.now()}`,
      // Tag the order so the shared backend's Razorpay webhook can attribute the brand
      // AND tell a website checkout apart from an agent razorpay.me link — enabling
      // server-side capture if the browser callback never fires (UPI silent-leak fix).
      notes: {
        brand: "carboncraft",
        kind: "website_order",
        ...((notes || {}) as Record<string, string>),
      },
    };

    // eslint-disable-next-line @typescript-eslint/no-explicit-any
    const order = await razorpay.orders.create(options as any);

    // Best-effort: stash the cart so a captured-but-abandoned order comes through complete.
    await stashCart(order.id, orderPayload);

    // Return Razorpay order details
    return NextResponse.json({
      id: order.id,
      amount: order.amount,
      currency: order.currency,
      key_id: process.env.NEXT_PUBLIC_RAZORPAY_KEY_ID || "",
    });
  } catch (error) {
    console.error("Payment order creation error:", error);
    return NextResponse.json(
      { error: "Failed to create payment order", details: error instanceof Error ? error.message : "Unknown error" },
      { status: 500 }
    );
  }
}
