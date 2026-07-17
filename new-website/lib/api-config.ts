/**
 * CarbonCraft → shared backend configuration.
 *
 * SERVER-SIDE ONLY. These are read inside Next.js route handlers (never the
 * browser), so the API key is never exposed to the client. Every backend call
 * sends the `X-API-Key` header; the backend resolves it to the CarbonCraft brand.
 *
 * Ported from metalexpress-ref/website/src/lib/api-config.ts (same shared backend).
 * Do NOT import this from a "use client" module — it would leak WEBSITE_API_KEY
 * into the client bundle.
 */

/** Base URL of the FastAPI backend (docker service name in prod). */
export const API_BASE_URL =
  process.env.API_BASE_URL || "http://carboncraft_backend:8000/api/v1";

/** Brand API key. Server-only — identifies CarbonCraft to the shared backend. */
export const WEBSITE_API_KEY = process.env.WEBSITE_API_KEY || "";
