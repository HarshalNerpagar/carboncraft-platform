import { NextRequest, NextResponse } from "next/server";
import { ADVANCE_COOKIE } from "./lib/advance-offer";

export function proxy(req: NextRequest) {
  const headers = new Headers(req.headers);
  headers.delete("x-cc-advance-offer");
  const response = NextResponse.next({ request: { headers } });
  response.headers.set("Cache-Control", "private, no-store");
  if (req.cookies.has(ADVANCE_COOKIE)) response.cookies.delete(ADVANCE_COOKIE);
  return response;
}

export const config = { matcher: ["/((?!api|_next|.*\\.).*)"] };
