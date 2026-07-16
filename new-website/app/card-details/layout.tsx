// Card-details segment layout (server). The /card-details/[token] page is a client
// component (token-authorised, opened from the WhatsApp card_details_request template's
// URL button) and cannot export metadata itself. This layout carries the noindex: a
// token-in-URL order surface must never enter the search index (same pattern as /track).
import type { Metadata } from "next";

export const metadata: Metadata = {
  title: "Complete your order",
  robots: { index: false, follow: false },
};

export default function CardDetailsLayout({ children }: { children: React.ReactNode }) {
  return children;
}
