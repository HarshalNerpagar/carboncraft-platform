/**
 * CarbonCraft API Configuration
 * Connects to Laravel Dashboard (Laravel/Livewire + MySQL/SQLite)
 */

// Environment detection
const isDevelopment = process.env.NODE_ENV === "development";
const isProduction = process.env.NODE_ENV === "production";

// API Configuration
export const API_CONFIG = {
  development: {
    baseURL: "http://localhost:8000/api/v1",
  },
  production: {
    baseURL: "https://dashboard.carboncraft.in/api/v1",
  },
} as const;

// Get API base URL based on environment
export const API_BASE_URL = isProduction
  ? API_CONFIG.production.baseURL
  : (process.env.NEXT_PUBLIC_API_URL ?? API_CONFIG.development.baseURL);

// Razorpay configuration (client-side only)
export const RAZORPAY_KEY_ID =
  process.env.NEXT_PUBLIC_RAZORPAY_KEY_ID ?? "";

// API endpoints
export const API_ENDPOINTS = {
  // Products
  PRODUCTS: `${API_BASE_URL}/products`,
  PRODUCT_BY_ID: (id: string) => `${API_BASE_URL}/products/${id}`,

  // Orders (Laravel Dashboard)
  CREATE_ORDER: `${API_BASE_URL}/orders/create`,
  TRACK_ORDER: `${API_BASE_URL}/orders/track`,

  // Payments
  CREATE_PAYMENT: `${API_BASE_URL}/payments/createOrder`,
  VERIFY_PAYMENT: `${API_BASE_URL}/payments/verifyPayment`,

  // Telegram notifications
  TELEGRAM_NOTIFY: `${API_BASE_URL}/telegram/notify`,
} as const;

// Site configuration
export const SITE_CONFIG = {
  name: "CarbonCraft",
  url: process.env.NEXT_PUBLIC_SITE_URL ?? "https://carboncraft.in",
  description:
    "Transform your credit cards into premium metal masterpieces with custom laser engraving and luxury finishes.",
  email: "support@carboncraft.in",
  phone: "+91-XXXXXXXXXX",
  social: {
    instagram: "https://www.instagram.com/carboncraft_in/",
    facebook: "https://www.facebook.com/carboncraft.in",
    twitter: "https://twitter.com/CarbonCraft",
  },
} as const;

// Analytics configuration
export const ANALYTICS_CONFIG = {
  gaId: process.env.NEXT_PUBLIC_GA_MEASUREMENT_ID ?? "G-LLXMY0GFRC",
  metaPixelId: process.env.NEXT_PUBLIC_META_PIXEL_ID ?? "957103396186636",
} as const;

// Product pricing
export const PRICING = {
  metal: {
    original: 4599,
    final: 2999,
    discount: 37,
  },
  plastic: {
    original: 2599,
    final: 999,
    discount: 62,
  },
  tapPay: {
    original: 11599,
    final: 7999,
    discount: 31,
  },
} as const;

// Debug logging (development only)
if (isDevelopment) {
  console.log("🔧 API Configuration:", {
    NODE_ENV: process.env.NODE_ENV,
    API_BASE_URL,
    RAZORPAY_KEY_ID: RAZORPAY_KEY_ID ? "***configured***" : "not set",
  });
}

export default {
  API_BASE_URL,
  API_ENDPOINTS,
  RAZORPAY_KEY_ID,
  SITE_CONFIG,
  ANALYTICS_CONFIG,
  PRICING,
};
