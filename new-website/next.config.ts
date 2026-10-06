import type { NextConfig } from "next";
import redirectMap from "./lib/data/redirects.json";

// Legacy → new URL map (plan/05 · plan/09). redirects.json is { source: destination }
// covering the 216 legacy /product/<snake_case> → /design/<slug> moves. Plus the
// section folds killed from legacy (05): /products, /security, /sample-catalog.
const legacyProductRedirects = Object.entries(
  redirectMap as Record<string, string>,
).map(([source, destination]) => ({ source, destination, permanent: true }));

const nextConfig: NextConfig = {
  // Standalone server output for the Docker runner (minimal server.js + traced
  // node_modules; public/ and .next/static are copied in by the Dockerfile).
  output: "standalone",
  // Dedicated static namespace for the isolated review deployment. Normal builds
  // retain their existing URLs; the preview uses the same app and shared chrome.
  ...(process.env.CATALOGUE_PREVIEW_BUILD === "1" ? {
    assetPrefix: "/catalogue-preview/_build",
    deploymentId: "catalogue-preview-v3",
  } : {}),
  images: {
    // Card renders + customer product images are served from the Shopify CDN.
    remotePatterns: [
      {
        protocol: "https",
        hostname: "cdn.shopify.com",
        pathname: "/**",
      },
    ],
  },
  async redirects() {
    return [
      ...legacyProductRedirects,
      ...(process.env.CATALOGUE_PREVIEW_BUILD === '1' ? [] : [
        {source:'/catalogue-preview/design/:id',destination:'/design/:id',permanent:false},
        {source:'/catalogue-preview/:path*',destination:'/designs/:path*',permanent:false},
      ]),
      { source: "/products", destination: "/designs", permanent: true },
      // Stopgap: /trust does not exist yet, so /security lands on /faq (the closest live
      // trust/safety surface). Retarget to /trust once app/trust ships.
      { source: "/security", destination: "/faq", permanent: true },
      { source: "/sample-catalog", destination: "/designs", permanent: true },
    ];
  },
  // Baseline security headers on every response (verified against the Next 16 headers()
  // shape: async fn → array of { source, headers: [{ key, value }] }). HSTS deliberately
  // omits includeSubDomains: other subdomains exist (e.g. neozap + api hosts) whose TLS
  // posture is unverified, and includeSubDomains would force HTTPS on all of them.
  async headers() {
    return [
      {
        source: "/:path*",
        headers: [
          { key: "X-Content-Type-Options", value: "nosniff" },
          { key: "Referrer-Policy", value: "strict-origin-when-cross-origin" },
          { key: "X-Frame-Options", value: "SAMEORIGIN" },
          { key: "Strict-Transport-Security", value: "max-age=31536000" },
          { key: "Permissions-Policy", value: "camera=(), microphone=(), geolocation=()" },
        ],
      },
      { source: '/delivery/address/:path*', headers: [
        { key: 'Referrer-Policy', value: 'no-referrer' },
        { key: 'X-Robots-Tag', value: 'noindex, nofollow' },
        { key: 'Cache-Control', value: 'private, no-store' },
      ] },
      { source: '/pickup/forward/:path*', headers: [
        { key: 'Referrer-Policy', value: 'no-referrer' },
        { key: 'X-Robots-Tag', value: 'noindex, nofollow' },
        { key: 'Cache-Control', value: 'private, no-store' },
      ] },
      { source: '/card-details/:path*', headers: [
        { key: 'Referrer-Policy', value: 'no-referrer' },
        { key: 'X-Robots-Tag', value: 'noindex, nofollow' },
        { key: 'Cache-Control', value: 'private, no-store' },
      ] },
    ];
  },
};

export default nextConfig;
