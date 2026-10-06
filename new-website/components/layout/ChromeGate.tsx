"use client";
// Hides the global site chrome on routes that ship their own minimal chrome.
// /go/* ad landing pages are single-decision surfaces (plan/05): no site nav,
// no exit routes — they render their own slim header/footer instead.
// /checkout/* is the money path: it ships its own minimal "Secure checkout"
// chrome and stays distraction-free (no site nav, no extra WhatsApp entry).
import { usePathname } from "next/navigation";

export function ChromeGate({ children }: { children: React.ReactNode }) {
  const pathname = usePathname();
  if (pathname === "/ae" || pathname?.startsWith("/ae/")) return null;
  if (pathname?.startsWith("/go/") || pathname === "/go") return null;
  if (pathname?.startsWith("/checkout")) return null;
  if (pathname?.startsWith("/card-details/")) return null;
  if (pathname?.startsWith("/delivery/address/")) return null;
  if (pathname?.startsWith("/pickup/forward/")) return null;
  return <>{children}</>;
}
