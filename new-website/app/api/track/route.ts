import { requestAdvanceOffer } from "@/lib/advance-offer-server";
import { offerEvidence } from "@/lib/advance-offer";
import { NextResponse } from "next/server";
import { API_BASE_URL, WEBSITE_API_KEY } from "@/lib/api-config";
import { rateLimiters, checkRateLimit } from "@/lib/checkout/rate-limit";

export const runtime = "nodejs";

/**
 * First-party analytics ingest proxy. The browser beacons here (sendBeacon /
 * fetch keepalive); we forward server-side to the shared backend with the
 * brand X-API-Key plus the visitor context headers Cloudflare provides
 * (cf-connecting-ip, cf-ipcountry, user-agent). The backend hashes IP+UA into
 * a daily-rotating visitor id and DISCARDS them — nothing raw is stored.
 *
 * This route must never surface an error to the page: every outcome is a 200.
 * Rate limiting is keyed on cf-connecting-ip (Caddy rewrites X-Forwarded-For
 * to the Cloudflare edge IP, so the CF header is the only real client IP).
 */

const ok = () => NextResponse.json({ success: true });

export async function POST(req: Request) {
  const ip =
    req.headers.get("cf-connecting-ip") ||
    req.headers.get("x-real-ip") ||
    "unknown";

  // Generous per-visitor cap (a human generates a handful of events/minute).
  const rl = checkRateLimit(rateLimiters.track, 120, `track:${ip}`);
  if (!rl.allowed) return ok(); // drop silently — analytics never errors

  if (!WEBSITE_API_KEY) return ok();

  let payload: unknown = null;
  try {
    payload = await req.json();
  } catch {
    return ok();
  }
  const events = Array.isArray((payload as { events?: unknown[] })?.events)
    ? (payload as { events: unknown[] }).events.slice(0, 20)
    : [];
  if (events.length === 0) return ok();

  const offer = requestAdvanceOffer(req, (payload as {advance_offer?:unknown})?.advance_offer);
  const stampedEvents = events.map(raw => {
    const event = raw as {meta?:Record<string, unknown>; [key:string]:unknown};
    const meta = {...event.meta};
    for (const key of ["advance_experiment", "advance_variant", "advance_visitor"]) delete meta[key];
    return {...event, meta:{...offerEvidence(offer), ...meta}};
  });
  try {
    await fetch(`${API_BASE_URL}/events`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-API-Key": WEBSITE_API_KEY,
        Accept: "application/json",
      },
      body: JSON.stringify({
        events: stampedEvents,
        ua: req.headers.get("user-agent") || "",
        ip,
        country: req.headers.get("cf-ipcountry") || undefined,
      }),
    });
  } catch {
    /* backend unreachable — drop the beacon, never the page */
  }
  return ok();
}
