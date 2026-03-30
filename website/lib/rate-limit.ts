import { LRUCache } from "lru-cache";
import { NextResponse } from "next/server";

type RateLimitOptions = {
  uniqueTokenPerInterval?: number;
  interval?: number;
};

/**
 * Rate limiting utility using LRU cache
 * Tracks request counts per IP address
 */
export function rateLimit(options?: RateLimitOptions) {
  const tokenCache = new LRUCache<string, number[]>({
    max: options?.uniqueTokenPerInterval || 500,
    ttl: options?.interval || 60000, // 1 minute default
  });

  return {
    /**
     * Check if request should be rate limited
     * @param limit - Maximum requests allowed in the interval
     * @param token - Unique identifier (usually IP address)
     * @returns Object with success status and limit info
     */
    check: (limit: number, token: string) => {
      const tokenCount = tokenCache.get(token) || [0];
      const currentCount = tokenCount[0];

      if (currentCount >= limit) {
        return {
          success: false,
          limit,
          remaining: 0,
          reset: Date.now() + (options?.interval || 60000),
        };
      }

      tokenCache.set(token, [currentCount + 1]);

      return {
        success: true,
        limit,
        remaining: limit - currentCount - 1,
        reset: Date.now() + (options?.interval || 60000),
      };
    },
  };
}

// Pre-configured rate limiters for different routes
export const rateLimiters = {
  // Payment routes - 10 requests per minute
  payment: rateLimit({
    uniqueTokenPerInterval: 500,
    interval: 60000,
  }),

  // Order creation - 5 requests per minute
  order: rateLimit({
    uniqueTokenPerInterval: 500,
    interval: 60000,
  }),

  // File upload - 3 requests per minute
  upload: rateLimit({
    uniqueTokenPerInterval: 500,
    interval: 60000,
  }),

  // Shipping form - 10 requests per minute
  shipping: rateLimit({
    uniqueTokenPerInterval: 500,
    interval: 60000,
  }),
};

/**
 * Get client IP address from request headers
 */
export function getClientIP(request: Request): string {
  const forwarded = request.headers.get("x-forwarded-for");
  const realIp = request.headers.get("x-real-ip");

  if (forwarded) {
    return forwarded.split(",")[0].trim();
  }

  if (realIp) {
    return realIp;
  }

  return "unknown";
}

/**
 * Create rate limit exceeded response
 */
export function rateLimitExceeded(resetTime: number): NextResponse {
  return NextResponse.json(
    {
      error: "Too many requests",
      message:
        "You have exceeded the rate limit. Please wait a moment before trying again.",
      retryAfter: Math.ceil((resetTime - Date.now()) / 1000),
    },
    {
      status: 429,
      headers: {
        "Retry-After": String(Math.ceil((resetTime - Date.now()) / 1000)),
        "X-RateLimit-Limit": "exceeded",
      },
    }
  );
}

/**
 * Helper to apply rate limiting in API routes
 */
export function checkRateLimit(
  limiter: ReturnType<typeof rateLimit>,
  limit: number,
  ip: string
): { allowed: boolean; response?: NextResponse } {
  const result = limiter.check(limit, ip);

  if (!result.success) {
    return {
      allowed: false,
      response: rateLimitExceeded(result.reset),
    };
  }

  return { allowed: true };
}
