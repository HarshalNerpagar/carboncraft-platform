import { NextResponse } from "next/server";
import { API_BASE_URL, WEBSITE_API_KEY } from "@/lib/api-config";
import { rateLimiters, getClientIP, checkRateLimit } from "@/lib/checkout/rate-limit";
import { isPincode, isEmail } from "@/lib/checkout/validation";

export const runtime = "nodejs";

/**
 * Book a Shiprocket shipment (delivery or reverse pickup) for the /delivery and /pickup
 * forms. Ported from legacy/website/app/api/shipping/create. Server-side key; a tight
 * rate limit because each accepted request books a real courier.
 */

interface CreateBody {
  mode: "delivery" | "pickup";
  name: string;
  phone: string;
  email: string;
  address: string;
  city: string;
  state: string;
  pincode: string;
  landmark?: string;
}

function validate(b: unknown): { ok: true; data: CreateBody } | { ok: false; error: string } {
  if (typeof b !== "object" || b === null) return { ok: false, error: "Invalid request body" };
  const o = b as Record<string, unknown>;
  const str = (v: unknown) => (typeof v === "string" ? v.trim() : "");

  const mode = str(o.mode);
  const name = str(o.name);
  const phone = str(o.phone).replace(/\D/g, "");
  const email = str(o.email);
  const address = str(o.address);
  const city = str(o.city);
  const state = str(o.state);
  const pincode = str(o.pincode);
  const landmark = str(o.landmark);

  if (mode !== "delivery" && mode !== "pickup") return { ok: false, error: "Invalid mode" };
  if (name.length < 1 || name.length > 100) return { ok: false, error: "Enter your full name" };
  if (phone.length < 10 || phone.length > 15)
    return { ok: false, error: "Enter a 10-digit phone number" };
  if (!isEmail(email) || email.length > 200) return { ok: false, error: "Enter a valid email" };
  if (address.length < 5 || address.length > 500)
    return { ok: false, error: "Enter your full address" };
  if (city.length < 2 || city.length > 100) return { ok: false, error: "Enter your city" };
  if (state.length < 2 || state.length > 100) return { ok: false, error: "Enter your state" };
  if (!isPincode(pincode)) return { ok: false, error: "Enter a 6-digit pincode" };
  if (landmark.length > 200) return { ok: false, error: "Landmark is too long" };

  return {
    ok: true,
    data: {
      mode,
      name,
      phone,
      email,
      address,
      city,
      state,
      pincode,
      ...(landmark ? { landmark } : {}),
    },
  };
}

export async function POST(req: Request) {
  const ip = getClientIP(req);
  const rl = checkRateLimit(rateLimiters.shipping, 5, ip);
  if (!rl.allowed) return rl.response;

  if (!WEBSITE_API_KEY) {
    return NextResponse.json({ error: "Backend not configured" }, { status: 500 });
  }

  let body: unknown;
  try {
    body = await req.json();
  } catch {
    return NextResponse.json({ error: "Invalid request body" }, { status: 400 });
  }

  const v = validate(body);
  if (!v.ok) return NextResponse.json({ detail: v.error }, { status: 400 });

  try {
    const res = await fetch(`${API_BASE_URL}/shipping/create`, {
      method: "POST",
      headers: {
        "Content-Type": "application/json",
        "X-API-Key": WEBSITE_API_KEY,
        Accept: "application/json",
      },
      body: JSON.stringify(v.data),
      cache: "no-store",
    });
    const data = await res.json();
    return NextResponse.json(data, { status: res.status });
  } catch {
    return NextResponse.json({ error: "Failed to create shipment" }, { status: 502 });
  }
}
