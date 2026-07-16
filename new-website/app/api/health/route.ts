import { NextResponse } from "next/server";

export const runtime = "nodejs";

/**
 * Container/uptime health endpoint. The Docker HEALTHCHECK (and the infra
 * watchdog) grep for `"status":"healthy"` — keep that contract stable.
 * Always 200: this reports THIS service's liveness, not the backend's.
 */
export async function GET() {
  return NextResponse.json(
    { status: "healthy", service: "carboncraft-website", time: new Date().toISOString() },
    { headers: { "Cache-Control": "no-store" } },
  );
}

export async function HEAD() {
  return new Response(null, { status: 200 });
}
