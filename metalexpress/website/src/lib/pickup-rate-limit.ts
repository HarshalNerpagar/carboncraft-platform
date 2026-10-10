// lib/checkout/rate-limit.ts — dependency-free IP rate limiter for route handlers.
// Ports legacy/website/lib/rate-limit.ts (which used lru-cache) to a zero-dependency
// sliding-window Map so we never rely on a transitively-hoisted package. Same public
// surface: rateLimiters, getClientIP, checkRateLimit.
//
// NOTE: this is per-instance in-memory. Good enough as a first line against bursts /
// scripted abuse on a single Node process. Distributed rate limiting (Redis) is a
// backend concern — see report "requests".

import { NextResponse } from "next/server";

type Bucket = { count: number; reset: number };

/** A single named limiter with a fixed window (ms). */
class Limiter {
  private readonly interval: number;
  private readonly max: number;
  private readonly store = new Map<string, Bucket>();

  constructor(interval: number, max: number) {
    this.interval = interval;
    this.max = max;
  }

  check(limit: number, token: string) {
    const now = Date.now();
    // Opportunistic sweep so the Map can't grow unbounded on a long-lived process.
    if (this.store.size > this.max) {
      for (const [k, v] of this.store) if (v.reset <= now) this.store.delete(k);
    }
    const effectiveLimit = limit || Number.POSITIVE_INFINITY;
    const existing = this.store.get(token);
    if (!existing || existing.reset <= now) {
      this.store.set(token, { count: 1, reset: now + this.interval });
      return { success: true, limit: effectiveLimit, remaining: effectiveLimit - 1, reset: now + this.interval };
    }
    if (existing.count >= effectiveLimit) {
      return { success: false, limit: effectiveLimit, remaining: 0, reset: existing.reset };
    }
    existing.count += 1;
    return { success: true, limit: effectiveLimit, remaining: effectiveLimit - existing.count, reset: existing.reset };
  }
}

const MINUTE = 60_000;
const MAX_TOKENS = 500;

/** Pre-configured limiters per route family (mirrors the legacy set). */
export const rateLimiters = {
  payment: new Limiter(MINUTE, MAX_TOKENS),
  order: new Limiter(MINUTE, MAX_TOKENS),
  shipping: new Limiter(MINUTE, MAX_TOKENS),
  webhook: new Limiter(MINUTE, MAX_TOKENS),
  track: new Limiter(MINUTE, MAX_TOKENS),
} as const;

/** Best-effort client IP from proxy headers. */
export function getClientIP(request: Request): string {
  const forwarded = request.headers.get("x-forwarded-for");
  if (forwarded) return forwarded.split(",")[0].trim();
  const realIp = request.headers.get("x-real-ip");
  if (realIp) return realIp;
  return "unknown";
}

/** 429 response with Retry-After (mirrors legacy rateLimitExceeded). */
export function rateLimitExceeded(resetTime: number): NextResponse {
  const retryAfter = Math.max(1, Math.ceil((resetTime - Date.now()) / 1000));
  return NextResponse.json(
    {
      error: "Too many requests",
      message: "You've sent too many requests. Please wait a moment and try again.",
      retryAfter,
    },
    {
      status: 429,
      headers: { "Retry-After": String(retryAfter), "X-RateLimit-Limit": "exceeded" },
    },
  );
}

/**
 * Apply a limiter in a route handler.
 * Returns { allowed:false, response } to short-circuit, or { allowed:true }.
 */
export function checkRateLimit(
  limiter: Limiter,
  limit: number,
  token: string,
): { allowed: true } | { allowed: false; response: NextResponse } {
  const result = limiter.check(limit, token);
  if (!result.success) return { allowed: false, response: rateLimitExceeded(result.reset) };
  return { allowed: true };
}
