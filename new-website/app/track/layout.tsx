// Track segment layout (server). The /track/[token] page is a client component (it reads
// the route token and polls the backend for live order status) and so cannot export
// metadata itself. This server layout carries the noindex: an order-status URL is a
// private, per-order surface that must never enter the search index. robots.ts now ALLOWS
// crawl of /track so Google can actually fetch and honour this meta (plan/09 SEO).
import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Track your order",
  robots: { index: false, follow: false },
};

export default function TrackLayout({ children }: { children: React.ReactNode }) {
  return children;
}
