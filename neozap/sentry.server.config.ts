import * as Sentry from "@sentry/nextjs";

/**
 * Sentry Server-Side Configuration
 *
 * This file configures Sentry for error tracking on the server.
 * Captures errors in API routes, server components, and middleware.
 */

const SENTRY_DSN = process.env.SENTRY_DSN || process.env.NEXT_PUBLIC_SENTRY_DSN;

Sentry.init({
  dsn: SENTRY_DSN,

  // Only initialize in production
  enabled: process.env.NODE_ENV === "production" && !!SENTRY_DSN,

  // Performance Monitoring - lower rate for server
  tracesSampleRate: 0.05, // 5% of transactions

  // Environment tag
  environment: process.env.NODE_ENV,

  // Release tracking
  release: process.env.SENTRY_RELEASE || process.env.NEXT_PUBLIC_SENTRY_RELEASE || "development",

  // Filter out common noise
  ignoreErrors: [
    // Network timeouts
    "ECONNRESET",
    "ETIMEDOUT",
    "ENOTFOUND",
    // Rate limiting responses (expected behavior)
    "Too Many Requests",
  ],

  // Sanitize sensitive data
  beforeSend(event) {
    // Remove sensitive headers
    if (event.request?.headers) {
      delete event.request.headers["authorization"];
      delete event.request.headers["cookie"];
      delete event.request.headers["x-api-key"];
    }

    // Remove sensitive data from breadcrumbs
    if (event.breadcrumbs) {
      event.breadcrumbs = event.breadcrumbs.map((breadcrumb) => {
        if (breadcrumb.data) {
          // Remove payment-related data
          delete breadcrumb.data.razorpay_payment_id;
          delete breadcrumb.data.razorpay_order_id;
          delete breadcrumb.data.razorpay_signature;
        }
        return breadcrumb;
      });
    }

    return event;
  },
});
