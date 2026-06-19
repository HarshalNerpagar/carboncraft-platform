import { NextResponse } from "next/server";
import type { NextRequest } from "next/server";

/**
 * Content Security Policy Configuration
 *
 * This middleware adds CSP headers to all responses to protect against XSS,
 * clickjacking, and other code injection attacks.
 */

// CSP Directives
const cspDirectives = {
  // Default fallback for all resource types
  "default-src": ["'self'"],

  // JavaScript sources
  "script-src": [
    "'self'",
    "'unsafe-inline'", // Required for Next.js inline scripts
    // 'unsafe-eval' is only needed by Next.js/React Refresh in dev. Dropping it
    // in production materially strengthens XSS protection. (Empty string is
    // filtered out by the CSP builder below.)
    process.env.NODE_ENV === "development" ? "'unsafe-eval'" : "",
    "https://checkout.razorpay.com",
    "https://api.razorpay.com",
    "https://www.googletagmanager.com",
    "https://www.google-analytics.com",
    "https://connect.facebook.net",
    "https://www.facebook.com",
    "https://widget.trustpilot.com",
    "https://assets.calendly.com",
  ],

  // CSS sources
  "style-src": [
    "'self'",
    "'unsafe-inline'", // Required for styled-jsx and inline styles
    "https://fonts.googleapis.com",
    "https://assets.calendly.com",
  ],

  // Image sources
  "img-src": [
    "'self'",
    "data:",
    "blob:",
    "https:",
    "https://carboncraft.in",
    "https://dashboard.carboncraft.in",
    "https://www.google-analytics.com",
    "https://www.googletagmanager.com",
    "https://www.facebook.com",
    "https://www.trustpilot.com",
  ],

  // Font sources
  "font-src": ["'self'", "https://fonts.gstatic.com", "data:"],

  // API/XHR/WebSocket connections
  "connect-src": [
    "'self'",
    "https://carboncraft.in",
    "https://dashboard.carboncraft.in",
    "https://api.razorpay.com",
    "https://lumberjack.razorpay.com",
    "https://www.google-analytics.com",
    "https://analytics.google.com",
    "https://www.facebook.com",
    "https://connect.facebook.net",
    "https://widget.trustpilot.com",
    "https://calendly.com",
    // WebSocket for development hot reload
    process.env.NODE_ENV === "development" ? "ws://localhost:*" : "",
  ].filter(Boolean),

  // Frame sources (iframes)
  "frame-src": [
    "'self'",
    "https://checkout.razorpay.com",
    "https://api.razorpay.com",
    "https://www.youtube.com",
    "https://www.youtube-nocookie.com",
    "https://calendly.com",
    "https://widget.trustpilot.com",
  ],

  // Child/worker sources
  "child-src": ["'self'", "blob:"],

  // Worker sources
  "worker-src": ["'self'", "blob:"],

  // Media sources
  "media-src": ["'self'", "blob:", "data:"],

  // Object sources (plugins like Flash - restrict)
  "object-src": ["'none'"],

  // Base URI restriction
  "base-uri": ["'self'"],

  // Form action destinations
  "form-action": ["'self'", "https://checkout.razorpay.com"],

  // Frame ancestors (who can embed this site)
  "frame-ancestors": ["'self'"],

  // Manifest sources
  "manifest-src": ["'self'"],
};

// Pre-compute CSP string once at module scope (directives are static)
const CSP_STRING = Object.entries(cspDirectives)
  .map(([directive, sources]) => {
    const sourcesStr = sources.filter(Boolean).join(" ");
    return `${directive} ${sourcesStr}`;
  })
  .join("; ");

const CSP_HEADER_NAME =
  process.env.NODE_ENV === "development"
    ? "Content-Security-Policy-Report-Only"
    : "Content-Security-Policy";

export function middleware(request: NextRequest) {
  const response = NextResponse.next();
  response.headers.set(CSP_HEADER_NAME, CSP_STRING);
  return response;
}

// Configure which paths the middleware runs on
export const config = {
  matcher: [
    /*
     * Match all request paths except:
     * - api routes (they have their own handling)
     * - _next/static (static files)
     * - _next/image (image optimization files)
     * - favicon.ico (favicon file)
     * - public folder
     */
    "/((?!api|_next/static|_next/image|favicon.ico|robots.txt|sitemap.xml).*)",
  ],
};
