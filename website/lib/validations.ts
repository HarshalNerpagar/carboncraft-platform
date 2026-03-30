import { z } from "zod";

/**
 * Input Validation Schemas
 *
 * Centralized validation schemas for all API inputs using Zod.
 * Provides type-safe validation with helpful error messages.
 */

// Common field validators
const phoneNumberSchema = z
  .string()
  .min(10, "Phone number must be at least 10 digits")
  .max(15, "Phone number must be at most 15 digits")
  .regex(/^(?:\+?91[\s-]?)?[6-9]\d{9}$/, "Invalid Indian mobile number format");

const nameSchema = z
  .string()
  .min(1, "Name is required")
  .max(100, "Name must be at most 100 characters")
  .regex(/^[a-zA-Z\s'-]+$/, "Name can only contain letters, spaces, hyphens, and apostrophes");

const emailSchema = z.string().email("Invalid email address").optional();

// Payment order creation schema
export const createPaymentOrderSchema = z.object({
  amount: z
    .number()
    .positive("Amount must be greater than 0")
    .max(1000000, "Amount cannot exceed 10,00,000"),
  currency: z.enum(["INR", "USD"]).default("INR"),
  receipt: z.string().max(40, "Receipt ID too long").optional(),
  notes: z.record(z.string(), z.unknown()).optional(),
});

// Payment verification schema
export const verifyPaymentSchema = z.object({
  razorpay_order_id: z
    .string()
    .min(1, "Order ID is required")
    .regex(/^order_/, "Invalid Razorpay order ID format"),
  razorpay_payment_id: z
    .string()
    .min(1, "Payment ID is required")
    .regex(/^pay_/, "Invalid Razorpay payment ID format"),
  razorpay_signature: z
    .string()
    .min(1, "Signature is required")
    .length(64, "Invalid signature length"),
});

// Order creation schema - flexible to match frontend StreamlinedOrderForm payload
export const createOrderSchema = z.object({
  // Customer info
  customerName: nameSchema,
  whatsappNumber: phoneNumberSchema,
  email: emailSchema,

  // Payment details (Razorpay)
  razorpayPaymentId: z.string().regex(/^pay_/, "Invalid payment ID"),
  razorpayOrderId: z.string().regex(/^order_/, "Invalid order ID"),
  razorpaySignature: z.string().optional(),

  // Service and card options
  service: z.enum(["diy", "full-service", "premium"]).default("diy"),
  selectedColor: z.string().default("black"),
  namePosition: z.enum(["front", "back", "both", "none"]).default("front"),
  nameOnCard: z.string().max(100).optional(),
  paymentOption: z.enum(["full-payment", "installments", "cod", "advance"]).default("full-payment"),

  // Product details - accepts full Product object from frontend
  product: z.object({
    _id: z.string().optional(),
    id: z.number().optional(),
    name: z.string(),
    price: z.number(),
    final_price: z.number().optional(),
    discount_p: z.number().optional(),
    images: z.any().optional(),
    slug: z.string().optional(),
    sku: z.string().optional(),
    __v: z.number().optional(),
  }).passthrough(), // Allow additional fields

  // Payment breakdown - accepts PaymentOption from frontend
  paymentDetails: z.object({
    id: z.string().optional(),
    name: z.string().optional(),
    description: z.string().optional(),
    timeline: z.any().optional(),
    price: z.number(),
    payNow: z.number(),
    payLater: z.number().optional(),
    total: z.number(),
    savings: z.number().optional(),
    discount: z.number().optional(),
    popular: z.boolean().optional(),
    icon: z.string().optional(),
    benefits: z.array(z.string()).optional(),
  }).passthrough(), // Allow additional fields

  // Customization
  requirements: z.string().max(2000, "Requirements too long").optional(),
  needsPickup: z.boolean().default(false),

  // Shipping (optional)
  shippingAddress: z.string().max(500).optional(),
  shippingCity: z.string().max(100).optional(),
  shippingState: z.string().max(100).optional(),
  shippingPincode: z.string().max(10).optional(),
});

// Token order submission schema
export const submitTokenOrderSchema = z.object({
  token: z
    .string()
    .min(1, "Token is required")
    .uuid("Invalid token format"),
  customer_name: nameSchema,
  whatsapp_number: phoneNumberSchema,
  service: z.enum(["diy", "full-service", "premium"]).default("diy"),
  selected_color: z.enum(["black", "gold", "silver", "rose-gold"]).default("black"),
  name_position: z.enum(["front", "back", "both", "none"]).default("front"),
  requirements: z.string().max(1000, "Requirements too long").optional(),
  needs_pickup: z.boolean().default(false),
  attachment_ids: z.array(z.number().int().positive()).default([]),
});

// File upload validation (for metadata, actual file handled by FormData)
export const fileUploadMetaSchema = z.object({
  type: z.enum(["image", "document", "audio"]).optional(),
  order_id: z.number().int().positive().optional(),
  token: z.string().uuid().optional(),
});

// Contact form schema (if needed)
export const contactFormSchema = z.object({
  name: nameSchema,
  email: z.string().email("Invalid email address"),
  phone: phoneNumberSchema.optional(),
  subject: z.string().min(5, "Subject too short").max(200, "Subject too long"),
  message: z.string().min(10, "Message too short").max(2000, "Message too long"),
});

/**
 * Validate request body against a schema
 * Returns parsed data or throws validation error
 */
export function validateRequest<T>(
  schema: z.ZodSchema<T>,
  data: unknown
): { success: true; data: T } | { success: false; errors: z.ZodError } {
  const result = schema.safeParse(data);

  if (result.success) {
    return { success: true, data: result.data };
  }

  return { success: false, errors: result.error };
}

/**
 * Format Zod errors into user-friendly messages
 */
export function formatValidationErrors(error: z.ZodError<unknown>): string[] {
  return error.issues.map((issue) => {
    const path = issue.path.join(".");
    return path ? `${path}: ${issue.message}` : issue.message;
  });
}

/**
 * Create validation error response
 */
export function validationErrorResponse(error: z.ZodError) {
  const errors = formatValidationErrors(error);
  return {
    error: "Validation failed",
    message: "Please check your input and try again",
    details: errors,
  };
}

// Shipping form schema
export const shippingFormSchema = z.object({
  mode: z.enum(["pickup", "delivery"]),
  name: nameSchema,
  phone: z.string().min(10, "Phone number must be at least 10 digits").max(15),
  address: z.string().min(5, "Address must be at least 5 characters").max(500, "Address is too long"),
  city: z.string().min(2, "City is required").max(100),
  state: z.string().min(2, "State is required").max(100),
  pincode: z.string().regex(/^\d{6}$/, "Must be a valid 6-digit pincode"),
  email: z.string().email("Invalid email address"),
  landmark: z.string().max(200).optional(),
});

// Type exports for use in API routes
export type CreatePaymentOrderInput = z.infer<typeof createPaymentOrderSchema>;
export type VerifyPaymentInput = z.infer<typeof verifyPaymentSchema>;
export type CreateOrderInput = z.infer<typeof createOrderSchema>;
export type SubmitTokenOrderInput = z.infer<typeof submitTokenOrderSchema>;
export type ContactFormInput = z.infer<typeof contactFormSchema>;
export type ShippingFormInput = z.infer<typeof shippingFormSchema>;
