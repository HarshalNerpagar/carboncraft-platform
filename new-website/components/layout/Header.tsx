// components/layout/Header.tsx — server shell for the site header. Gathers the live
// catalog numbers (design/review totals) here so the client nav can render its
// annotations without shipping designs.json or reviews.json to the browser
// (07 JS budget). All interactivity lives in HeaderNav.
// 2026-07-17: category browsing removed from the nav (owner) — /designs owns it.
import { getAllDesigns } from "@/components/catalog/catalog-data";
import reviews from "@/lib/data/reviews.json";
import { HeaderNav } from "./HeaderNav";

export function Header({ market = "IN" }: { market?: "IN" | "AE" }) {
  return (
    <HeaderNav
      market={market}
      totalDesigns={getAllDesigns().length}
      totalReviews={(reviews as unknown[]).length}
    />
  );
}
