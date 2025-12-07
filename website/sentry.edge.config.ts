import * as Sentry from "@sentry/nextjs";

/**
 * Sentry Edge Runtime Configuration
 *
 * This file configures Sentry for edge functions and middleware.
 */

const SENTRY_DSN = process.env.SENTRY_DSN || process.env.NEXT_PUBLIC_SENTRY_DSN;

Sentry.init({
  dsn: SENTRY_DSN,

  // Only initialize in production
  enabled: process.env.NODE_ENV === "production" && !!SENTRY_DSN,

  // Lower sample rate for edge - high volume
  tracesSampleRate: 0.01, // 1% of transactions

  // Environment tag
  environment: process.env.NODE_ENV,
});
