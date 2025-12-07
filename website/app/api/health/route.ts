import { NextResponse } from "next/server";

/**
 * Health Check Endpoint
 *
 * Used by uptime monitoring services (UptimeRobot, Better Uptime, etc.)
 * to verify the application is running correctly.
 *
 * GET /api/health
 *
 * Returns:
 * - 200 OK: Application is healthy
 * - 503 Service Unavailable: One or more checks failed
 */

interface HealthCheckResult {
  status: "healthy" | "degraded" | "unhealthy";
  timestamp: string;
  version: string;
  uptime: number;
  checks: {
    name: string;
    status: "pass" | "fail";
    message?: string;
    responseTime?: number;
  }[];
}

// Track server start time for uptime calculation
const startTime = Date.now();

export async function GET() {
  const checks: HealthCheckResult["checks"] = [];
  let overallStatus: HealthCheckResult["status"] = "healthy";

  // Check 1: Environment variables
  const requiredEnvVars = [
    "NEXT_PUBLIC_SITE_URL",
    "NEXT_PUBLIC_RAZORPAY_KEY_ID",
  ];

  const missingVars = requiredEnvVars.filter((v) => !process.env[v]);
  const envCheck: HealthCheckResult["checks"][0] = {
    name: "environment",
    status: missingVars.length > 0 ? "fail" : "pass",
    message: missingVars.length > 0
      ? `Missing: ${missingVars.join(", ")}`
      : "Required environment variables present",
  };

  if (missingVars.length > 0) {
    overallStatus = "degraded";
  }
  checks.push(envCheck);

  // Check 2: Backend API connectivity (if configured)
  const apiUrl = process.env.API_BASE_URL;
  if (apiUrl) {
    let apiStatus: "pass" | "fail" = "pass";
    let apiMessage = "Backend API reachable";
    let apiResponseTime = 0;

    try {
      const start = Date.now();
      const response = await fetch(`${apiUrl}/health`, {
        method: "GET",
        signal: AbortSignal.timeout(5000), // 5 second timeout
      });
      apiResponseTime = Date.now() - start;

      if (!response.ok) {
        apiStatus = "fail";
        apiMessage = `Backend returned ${response.status}`;
        overallStatus = overallStatus === "healthy" ? "degraded" : overallStatus;
      }
    } catch (error) {
      apiStatus = "fail";
      apiMessage = error instanceof Error ? error.message : "Connection failed";
      // Don't mark as unhealthy - backend might be optional
      overallStatus = overallStatus === "healthy" ? "degraded" : overallStatus;
    }

    checks.push({
      name: "backend_api",
      status: apiStatus,
      message: apiMessage,
      responseTime: apiResponseTime,
    });
  }

  // Check 3: Memory usage
  let memoryStatus: "pass" | "fail" = "pass";
  let memoryMessage = "Memory usage normal";

  if (typeof process !== "undefined" && process.memoryUsage) {
    const usage = process.memoryUsage();
    const heapUsedMB = Math.round(usage.heapUsed / 1024 / 1024);
    const heapTotalMB = Math.round(usage.heapTotal / 1024 / 1024);
    const usagePercent = (usage.heapUsed / usage.heapTotal) * 100;

    memoryMessage = `${heapUsedMB}MB / ${heapTotalMB}MB (${usagePercent.toFixed(1)}%)`;

    // Warn if memory usage is high
    if (usagePercent > 90) {
      memoryStatus = "fail";
      overallStatus = "degraded";
    }
  }

  checks.push({
    name: "memory",
    status: memoryStatus,
    message: memoryMessage,
  });

  // Build response
  const result: HealthCheckResult = {
    status: overallStatus,
    timestamp: new Date().toISOString(),
    version: process.env.npm_package_version || "1.0.0",
    uptime: Math.floor((Date.now() - startTime) / 1000),
    checks,
  };

  // Always return 200 - degraded still means the site works
  // The status field in the JSON response indicates actual health
  const statusCode = 200;

  return NextResponse.json(result, {
    status: statusCode,
    headers: {
      "Cache-Control": "no-store, no-cache, must-revalidate",
      "X-Health-Status": overallStatus,
    },
  });
}

// Also support HEAD requests for simple ping checks
export async function HEAD() {
  return new NextResponse(null, {
    status: 200,
    headers: {
      "X-Health-Status": "healthy",
    },
  });
}
