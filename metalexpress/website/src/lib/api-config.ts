/**
 * MetalExpress → shared CarbonCraft backend configuration.
 *
 * SERVER-SIDE ONLY. These are read in Next.js API route handlers (not the
 * browser), so the API key is never exposed to the client. All backend calls
 * send the X-API-Key header; the backend resolves it to the MetalExpress brand.
 */

export const API_BASE_URL =
  process.env.API_BASE_URL || "http://carboncraft_backend:8000/api/v1";

export const WEBSITE_API_KEY = process.env.WEBSITE_API_KEY || "";
