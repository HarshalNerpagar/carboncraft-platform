// components/layout/Header.tsx — server shell for the site header. Gathers the live
// catalog numbers (category counts, design/review totals) here so the client nav can
// render the annotated index without shipping designs.json or reviews.json to the
// browser (07 JS budget). All interactivity lives in HeaderNav.
import {
  categoriesWithCounts,
  getAllDesigns,
} from "@/components/catalog/catalog-data";
import reviews from "@/lib/data/reviews.json";
import { HeaderNav, type NavCategory } from "./HeaderNav";

export function Header() {
  const categories: NavCategory[] = categoriesWithCounts().map((c) => ({
    label: c.label,
    slug: c.slug,
    count: c.count,
  }));

  return (
    <HeaderNav
      categories={categories}
      totalDesigns={getAllDesigns().length}
      totalReviews={(reviews as unknown[]).length}
    />
  );
}
