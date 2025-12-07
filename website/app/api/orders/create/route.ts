import { NextRequest, NextResponse } from "next/server";
import { rateLimiters, getClientIP, checkRateLimit } from "@/lib/rate-limit";
import {
  createOrderSchema,
  validateRequest,
  validationErrorResponse,
} from "@/lib/validations";
import { API_ENDPOINTS, WEBSITE_API_KEY } from "@/lib/api-config";

const API_BASE_URL = process.env.API_BASE_URL || "";

// Generate unique order number (fallback for local dev)
function generateOrderNumber(): string {
  const timestamp = Date.now().toString(36).toUpperCase();
  const random = Math.random().toString(36).substring(2, 6).toUpperCase();
  return `CC-${timestamp}-${random}`;
}

// Calculate delivery date (5-7 business days from now)
function calculateDeliveryDate(): string {
  const date = new Date();
  date.setDate(date.getDate() + 7); // Add 7 days
  return date.toISOString().split("T")[0];
}

export async function POST(request: NextRequest) {
  // Rate limiting: 5 requests per minute
  const ip = getClientIP(request);
  const { allowed, response } = checkRateLimit(rateLimiters.order, 5, ip);
  if (!allowed) return response;

  try {
    const body = await request.json();
    console.log("Received order request body:", JSON.stringify(body, null, 2));

    // Validate input with Zod schema
    const validation = validateRequest(createOrderSchema, body);
    if (!validation.success) {
      console.error("Validation failed:", JSON.stringify(validation.errors.issues, null, 2));
      return NextResponse.json(validationErrorResponse(validation.errors), {
        status: 400,
      });
    }

    const validatedData = validation.data;

    // Build order payload for Python backend
    // Ensure paymentDetails has the required fields for backend
    const paymentDetails = {
      price: validatedData.paymentDetails.price,
      total: validatedData.paymentDetails.total,
      payNow: validatedData.paymentDetails.payNow,
      discount: validatedData.paymentDetails.discount || 0,
    };

    const orderPayload = {
      customerName: validatedData.customerName,
      whatsappNumber: validatedData.whatsappNumber,
      email: validatedData.email || null,
      service: validatedData.service,
      selectedColor: validatedData.selectedColor,
      namePosition: validatedData.namePosition,
      nameOnCard: validatedData.nameOnCard || validatedData.customerName,
      paymentOption: validatedData.paymentOption,
      razorpayPaymentId: validatedData.razorpayPaymentId,
      razorpayOrderId: validatedData.razorpayOrderId,
      razorpaySignature: validatedData.razorpaySignature,
      product: {
        name: validatedData.product.name,
        price: validatedData.product.price,
        id: validatedData.product.id || null,
        sku: validatedData.product.sku || null,
      },
      paymentDetails: paymentDetails,
      requirements: validatedData.requirements || "",
      needsPickup: validatedData.needsPickup || false,
      // Shipping details (optional - can be collected later)
      shippingAddress: validatedData.shippingAddress || null,
      shippingCity: validatedData.shippingCity || null,
      shippingState: validatedData.shippingState || null,
      shippingPincode: validatedData.shippingPincode || null,
    };

    console.log("Order payload:", JSON.stringify(orderPayload, null, 2));

    // Try to forward to Python backend (includes WhatsApp notification)
    try {
      console.log("Creating order via Python backend:", API_BASE_URL);

      const backendResponse = await fetch(`${API_BASE_URL}/orders/create`, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          "X-API-Key": WEBSITE_API_KEY,
          Accept: "application/json",
        },
        body: JSON.stringify(orderPayload),
      });

      if (backendResponse.ok) {
        const data = await backendResponse.json();
        console.log("Order created successfully via Python backend:", {
          order_number: data.order_number,
          order_id: data.order_id,
        });

        return NextResponse.json({
          success: true,
          order_id: data.order_id,
          order_number: data.order_number,
          delivery_date: data.delivery_date,
          message: data.message || "Order created successfully",
        });
      } else {
        // Log backend error details
        const errorData = await backendResponse.json().catch(() => ({}));
        console.error("Python backend order creation failed:", {
          status: backendResponse.status,
          error: errorData,
        });

        // For production, return the error
        if (process.env.NODE_ENV === "production") {
          return NextResponse.json(
            {
              success: false,
              error: errorData.detail?.message || "Failed to create order. Please try again.",
              details: errorData.detail,
            },
            { status: backendResponse.status }
          );
        }

        // In development, fall back to local creation
        console.log("Backend error, falling back to local order creation (development mode)");
      }
    } catch (backendError) {
      // Backend not available
      console.error("Python backend not available:", backendError);

      if (process.env.NODE_ENV === "production") {
        return NextResponse.json(
          {
            success: false,
            error: "Order service temporarily unavailable. Please try again.",
          },
          { status: 503 }
        );
      }

      console.log("Falling back to local order creation (development mode)");
    }

    // Fallback: Create order locally for development/testing only
    // NOTE: WhatsApp notification will NOT be sent in this case
    const orderNumber = generateOrderNumber();
    const orderId = Date.now();
    const deliveryDate = calculateDeliveryDate();

    // Log the order for debugging
    console.log("Order created locally (NO WhatsApp notification):", {
      order_id: orderId,
      order_number: orderNumber,
      customer_name: validatedData.customerName,
      whatsapp: validatedData.whatsappNumber,
      payment_id: validatedData.razorpayPaymentId,
      product: validatedData.product?.name || "Unknown",
      amount: validatedData.paymentDetails?.payNow || 0,
    });

    return NextResponse.json({
      success: true,
      order_id: orderId,
      order_number: orderNumber,
      delivery_date: deliveryDate,
      message: "Order created successfully (development mode - WhatsApp notification skipped)",
    });
  } catch (error) {
    console.error("Order creation error:", error);
    return NextResponse.json(
      { error: "Internal server error" },
      { status: 500 }
    );
  }
}
