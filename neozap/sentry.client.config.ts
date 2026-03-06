import * as Sentry from "@sentry/nextjs";

/**
 * Sentry Client-Side Configuration
 *
 * This file configures Sentry for error tracking in the browser.
 * It initializes only in production to avoid noise in development.
 */

const SENTRY_DSN = process.env.NEXT_PUBLIC_SENTRY_DSN;

Sentry.init({
  dsn: SENTRY_DSN,

  // Only initialize in production
  enabled: process.env.NODE_ENV === "production" && !!SENTRY_DSN,

  // Performance Monitoring
  tracesSampleRate: 0.1, // 10% of transactions for performance monitoring

  // Session Replay for debugging user issues
  replaysSessionSampleRate: 0.01, // 1% of sessions (reduced from 10% to lower JS load)
  replaysOnErrorSampleRate: 1.0, // 100% of sessions with errors

  // Environment tag
  environment: process.env.NODE_ENV,

  // Release tracking (set during build)
  release: process.env.NEXT_PUBLIC_SENTRY_RELEASE || "development",

  // Filter out common noise
  ignoreErrors: [
    // Browser extensions
    /^chrome-extension:\/\//,
    /^moz-extension:\/\//,
    // Network errors that are usually transient
    "NetworkError",
    "Failed to fetch",
    "Load failed",
    // User-initiated navigation
    "AbortError",
    // Known third-party issues
    "ResizeObserver loop",
    // Razorpay modal closure
    "Razorpay",
  ],

  // Don't send errors from these URLs
  denyUrls: [
    // Browser extensions
    /extensions\//i,
    /^chrome:\/\//i,
    /^chrome-extension:\/\//i,
    /^moz-extension:\/\//i,
    // Analytics and tracking
    /googletagmanager\.com/i,
    /google-analytics\.com/i,
    /facebook\.net/i,
  ],

  // Attach user context when available
  beforeSend(event) {
    // Don't send PII in error reports
    if (event.user) {
      delete event.user.ip_address;
      delete event.user.email;
    }
    return event;
  },

  // Integrations
  integrations: [
    Sentry.replayIntegration({
      // Mask all text and block all media for privacy
      maskAllText: true,
      blockAllMedia: true,
    }),
  ],
});
