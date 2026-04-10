import { NextRequest, NextResponse } from "next/server";
import Razorpay from "razorpay";
import { rateLimiters, getClientIP, checkRateLimit } from "@/lib/rate-limit";
import {
  createPaymentOrderSchema,
  validateRequest,
  validationErrorResponse,
} from "@/lib/validations";

const NEOFINITY_STAGE_API_URL =
  process.env.NEOFINITY_STAGE_API_URL ||
  "https://stage-api.neofinity.in/zap/api/v1/payment/create-order";

const NEOFINITY_STAGE_API_TOKEN = process.env.NEOFINITY_STAGE_API_TOKEN || "";

const RAZORPAY_KEY_ID =
  process.env.NEXT_PUBLIC_RAZORPAY_KEY_ID || "rzp_test_S0Bpaz0gPkv3Wu";

const RAZORPAY_KEY_SECRET =
  process.env.RAZORPAY_KEY_SECRET || "p03uVczhIsyWZTWanpGGRO3E";

// Lazy-initialize Razorpay SDK for direct order creation (fallback mode)
let razorpayInstance: Razorpay | null = null;

function getRazorpay(): Razorpay {
  if (!razorpayInstance) {
    razorpayInstance = new Razorpay({
      key_id: RAZORPAY_KEY_ID,
      key_secret: RAZORPAY_KEY_SECRET,
    });
  }
  return razorpayInstance;
}

export async function POST(request: NextRequest) {
  // Rate limiting: 10 requests per minute
  const ip = getClientIP(request);
  const { allowed, response } = checkRateLimit(rateLimiters.payment, 10, ip);
  if (!allowed) return response;

  try {
    const body = await request.json();

    // If stage API token is configured, use the Neofinity stage API
    if (NEOFINITY_STAGE_API_TOKEN) {
      return await createOrderViaStageAPI();
    }

    // Fallback: create Razorpay order directly using SDK (for testing)
    return await createOrderDirectly(body);
  } catch (error) {
    console.error("Payment order creation error:", error);
    return NextResponse.json(
      {
        error: "Failed to create payment order",
        details: error instanceof Error ? error.message : "Unknown error",
      },
      { status: 500 }
    );
  }
}

/**
 * Create order via Neofinity Stage API (production mode)
 */
async function createOrderViaStageAPI() {
  const stageRes = await fetch(NEOFINITY_STAGE_API_URL, {
    method: "POST",
    headers: {
      Authorization: `Bearer ${NEOFINITY_STAGE_API_TOKEN}`,
      "Content-Type": "application/json",
    },
    body: JSON.stringify({
      pg_type: "RAZORPAY",
      order_type: "CARD_ORDER",
    }),
  });

  if (!stageRes.ok) {
    const errorText = await stageRes.text();
    console.error("Neofinity stage API error:", stageRes.status, errorText);
    return NextResponse.json(
      {
        error: "Failed to create payment order",
        details: `Stage API returned ${stageRes.status}`,
      },
      { status: 502 }
    );
  }

  const stageData = await stageRes.json();
  console.log("Neofinity stage API response:", JSON.stringify(stageData));

  // Extract Razorpay order details - handle nested and flat response formats
  const data = stageData.data || stageData;
  const orderId =
    data.order_id || data.razorpay_order_id || data.id || data.orderId;
  const amount = data.amount;
  const currency = data.currency || "INR";

  if (!orderId) {
    console.error(
      "No order ID in stage API response:",
      JSON.stringify(stageData)
    );
    return NextResponse.json(
      { error: "Invalid response from payment service - missing order ID" },
      { status: 502 }
    );
  }

  return NextResponse.json({
    id: orderId,
    amount: amount,
    currency: currency,
    key_id: RAZORPAY_KEY_ID,
  });
}

/**
 * Create order directly via Razorpay SDK (test/fallback mode)
 */
async function createOrderDirectly(body: Record<string, unknown>) {
  // Validate input
  const validation = validateRequest(createPaymentOrderSchema, body);
  if (!validation.success) {
    return NextResponse.json(validationErrorResponse(validation.errors), {
      status: 400,
    });
  }

  const { amount, currency, receipt, notes } = validation.data;

  console.log("Creating Razorpay order directly (no stage API token configured)");

  const razorpay = getRazorpay();

  const options = {
    amount: Math.round(amount * 100), // Razorpay expects paise
    currency: currency as "INR" | "USD",
    receipt: receipt || `order_${Date.now()}`,
    notes: (notes || {}) as Record<string, string>,
  };

  // eslint-disable-next-line @typescript-eslint/no-explicit-any
  const order = await razorpay.orders.create(options as any);

  return NextResponse.json({
    id: order.id,
    amount: order.amount,
    currency: order.currency,
    key_id: RAZORPAY_KEY_ID,
  });
}
