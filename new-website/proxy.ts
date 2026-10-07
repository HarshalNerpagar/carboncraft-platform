import { NextRequest, NextResponse } from "next/server";
import { ADVANCE_COOKIE, ADVANCE_MAX_AGE } from "./lib/advance-offer";
import { issueAdvanceOffer, readAdvanceOffer } from "./lib/advance-offer-server";

export function proxy(req: NextRequest) {
  const prior = readAdvanceOffer(req.cookies.get(ADVANCE_COOKIE)?.value);
  const offer = prior || issueAdvanceOffer();
  const headers = new Headers(req.headers);
  headers.delete("x-cc-advance-offer");
  if (offer) headers.set("x-cc-advance-offer", offer.token);
  const response = NextResponse.next({ request: { headers } });
  // Offer HTML is specific to this visitor. Never let a shared cache swap prices.
  response.headers.set("Cache-Control", "private, no-store");
  if (!prior && offer) response.cookies.set(ADVANCE_COOKIE, offer.token, {
    httpOnly: true, sameSite: "lax", secure: req.nextUrl.protocol === "https:", path: "/", maxAge: ADVANCE_MAX_AGE,
  });
  return response;
}

// Enrol on the first document, including informational/custom entry pages.
// UAE uses its separate prices and does not count as domestic offer exposure.
export const config = { matcher: ["/((?!api|_next|.*\\.).*)"] };
