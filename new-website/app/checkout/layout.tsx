// Checkout segment layout (server). Forces the money path (/checkout, /checkout/details,
// /checkout/done) to render dynamically so ChromeGate resolves the pathname server-side
// and hides the global site chrome BEFORE first paint — no announcement-bar/header flash
// on a page that ships its own minimal "Secure checkout" chrome. Mirrors how the dynamic
// /go/* landing pages already render chromeless without a flash.
//
// The checkout pages are client components and cannot export metadata themselves, so the
// noindex lives here on the server layout: transactional surfaces must stay OUT of the
// index (robots.ts now ALLOWS crawl so Google can actually see this meta — plan/09 SEO).
import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Checkout",
  robots: { index: false, follow: false },
};

export const dynamic = "force-dynamic";

export default function CheckoutLayout({ children }: { children: React.ReactNode }) {
  return children;
}
