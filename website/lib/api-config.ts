// API Configuration - Python Backend Integration
// The Python backend handles orders and sends WhatsApp notifications

// Environment detection
const isDevelopment = process.env.NODE_ENV === "development";

// API Base URLs - Python FastAPI Backend
// In production, API_BASE_URL env var MUST be set
export const API_BASE_URL = process.env.API_BASE_URL ||
  (isDevelopment ? "http://localhost:8000/api/v1" : "https://api-dashboard.carboncraft.in/api/v1");

// Legacy Node.js Backend URL (for backward compatibility)
export const BACKEND_API_URL = process.env.BACKEND_API_URL ||
  (isDevelopment ? "http://localhost:5001" : "https://api-dashboard.carboncraft.in");

// Website API Key (for server-side authentication)
// MUST be set via environment variable in production
export const WEBSITE_API_KEY = process.env.WEBSITE_API_KEY || process.env.LARAVEL_API_KEY || "";

// Razorpay configuration - MUST be set via environment variables
export const RAZORPAY_KEY_ID = process.env.NEXT_PUBLIC_RAZORPAY_KEY_ID || "";
export const RAZORPAY_KEY_SECRET = process.env.RAZORPAY_KEY_SECRET || "";

// Validate critical config in production
if (!isDevelopment) {
  if (!WEBSITE_API_KEY) console.error("CRITICAL: WEBSITE_API_KEY not configured");
  if (!RAZORPAY_KEY_ID) console.error("CRITICAL: NEXT_PUBLIC_RAZORPAY_KEY_ID not configured");
  if (!RAZORPAY_KEY_SECRET) console.error("CRITICAL: RAZORPAY_KEY_SECRET not configured - payment verification will fail");
}

// API endpoints
export const API_ENDPOINTS = {
  // Products
  PRODUCTS: `${API_BASE_URL}/products`,
  PRODUCT_BY_ID: (id: string) => `${API_BASE_URL}/products/${id}`,

  // Orders (Python Backend - includes WhatsApp notification)
  CREATE_ORDER: `${API_BASE_URL}/orders/create`,
  TRACK_ORDER: `${API_BASE_URL}/orders/track`,
  ORDER_STATUS: (orderNumber: string) => `${API_BASE_URL}/orders/status/${orderNumber}`,

  // Razorpay Order Creation (Python Backend)
  CREATE_RAZORPAY_ORDER: `${API_BASE_URL}/orders/create-razorpay-order`,

  // Legacy Payment endpoints (Node.js Backend - for backward compatibility)
  CREATE_PAYMENT_ORDER: `${BACKEND_API_URL}/api/payments/createOrder`,
  VERIFY_PAYMENT: `${BACKEND_API_URL}/api/payments/verifyPayment`,

  // File uploads
  UPLOAD_FILES: `${API_BASE_URL}/files/upload`,
  LINK_FILES_TO_ORDER: `${API_BASE_URL}/files/link-to-order`,

  // Notifications
  NOTIFY_WITH_FILES: `${BACKEND_API_URL}/api/payment-success/notify-with-files`,

  // Shipping (Shiprocket integration)
  SHIPPING_ORDER: (orderNumber: string) => `${API_BASE_URL}/shipping/order/${orderNumber}`,
  SHIPPING_CREATE: `${API_BASE_URL}/shipping/create`,
  SHIPPING_PINCODE: (pincode: string) => `${API_BASE_URL}/shipping/pincode/${pincode}`,
};

// WhatsApp configuration
// This is CarbonCraft's business WhatsApp number
export const WHATSAPP_NUMBER = "919876543210";

export const getWhatsAppLink = (message: string) => {
  return `https://wa.me/${WHATSAPP_NUMBER}?text=${encodeURIComponent(message)}`;
};
