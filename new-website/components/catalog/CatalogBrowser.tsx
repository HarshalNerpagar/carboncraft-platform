"use client";
// components/catalog/CatalogBrowser.tsx — the /designs + /designs/[category] gallery island.
// Crawlability first: EVERY design of the current surface is rendered into the DOM as a real
// <a href="/design/{slug}"> tile (windowing hides — never slices — the overflow), so all 216
// PDPs get a crawlable inbound link from /designs and every category page lists its full set.
// Category chips are real next/link <a href> now (not filter buttons): they navigate to the
// SSG /designs/[category] surfaces, giving those pages real inbound links too. No client-side
// filtering, no sort, no finish/production controls — the image is the product, categories are
// the only lens, price lives once per surface (plan/04). "Show more designs" just reveals the
// already-rendered tiles beyond the visible window (images stay lazy, so payload never balloons).
import { useState } from "react";
import Link from "next/link";
import type { CatalogTile, CategoryView } from "./catalog-data";
import { DesignTile } from "./DesignTile";
import { cn } from "@/lib/cn";

const PAGE = 24;

export interface CatalogBrowserProps {
  /** Tiles for THIS surface only — all 216 on /designs, one category's set on a category page. */
  designs: CatalogTile[];
  categories: CategoryView[];
  /** Active category SLUG on a category page; undefined on /designs (the "All" chip is current). */
  activeCategorySlug?: string;
  basePath?: string;
}

export function CatalogBrowser({
  designs,
  categories,
  activeCategorySlug,
  basePath = "/designs",
}: CatalogBrowserProps) {
  const [visible, setVisible] = useState(PAGE);

  const total = designs.length;
  // "All" always counts the whole catalog, even on a category surface where `designs` is a
  // single category (sum of the non-empty category counts = every design).
  const catalogTotal = categories.reduce((sum, c) => sum + c.count, 0);

  return (
    <div>
      {/* Sticky category chips + counts — real links (crawlable). Offset below the sticky site
          header (HeaderNav is sticky top-0 z-50, ~69px tall) so this row never pins beneath it. */}
      <div className="sticky top-[70px] z-30 -mx-5 border-b border-steel-light bg-paper/95 px-5 py-3 backdrop-blur">
        <div className="flex gap-2 overflow-x-auto pb-1 [scrollbar-width:none] [&::-webkit-scrollbar]:hidden">
          <CategoryChip
            label="All"
            count={catalogTotal}
            href={basePath}
            active={!activeCategorySlug}
          />
          {categories.map((c) => (
            <CategoryChip
              key={c.key}
              label={c.label}
              count={c.count}
              href={`${basePath}/${c.slug}`}
              active={c.slug === activeCategorySlug}
            />
          ))}
          {/* Your Design chip → /custom (never an empty category surface) */}
          <a
            href="/custom"
            className="shrink-0 whitespace-nowrap rounded-[var(--radius-pill)] border border-dashed border-steel px-3.5 py-2 text-sm font-medium text-ink transition-colors hover:border-ink"
          >
            Your Design →
          </a>
        </div>
      </div>

      {/* Design count line */}
      <p className="mt-5 text-sm text-text-muted">
        <span className="font-semibold text-ink">{total}</span>{" "}
        design{total === 1 ? "" : "s"}
      </p>

      {/* Grid — EVERY tile of the surface is in the DOM (real links crawlers can follow); tiles
          past the visible window are just `hidden`, revealed by "Show more". Images stay lazy
          (DesignTile handles it), so a full-216 render doesn't balloon the payload.
          The image IS the tile: 2 cols mobile, 3 on md, 4 on xl. */}
      <div className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-3 md:gap-4 xl:grid-cols-4">
        {designs.map((d, i) => (
          <div key={d.slug} className={cn(i >= visible && "hidden")}>
            <DesignTile design={d} priority={i < 4} />
          </div>
        ))}
      </div>

      {total === 0 && (
        <div className="mt-10 rounded-[var(--radius-card)] border border-steel-light bg-surface p-8 text-center">
          <p className="text-ink">No designs in this category yet.</p>
          <p className="mt-1 text-sm text-text-muted">
            Want something bespoke? The{" "}
            <a href="/custom" className="link">
              Your Design
            </a>{" "}
            route makes any card from scratch.
          </p>
        </div>
      )}

      {visible < total && (
        <div className="mt-8 flex justify-center">
          <button
            type="button"
            onClick={() => setVisible((v) => v + PAGE)}
            className="min-h-[44px] rounded-[var(--radius-pill)] border border-ink px-6 text-base font-semibold text-ink transition-colors hover:bg-ink/[0.04]"
          >
            Show more designs
          </button>
        </div>
      )}
    </div>
  );
}

function CategoryChip({
  label,
  count,
  href,
  active,
}: {
  label: string;
  count: number;
  href: string;
  active: boolean;
}) {
  return (
    <Link
      href={href}
      aria-current={active ? "page" : undefined}
      className={cn(
        "shrink-0 whitespace-nowrap rounded-[var(--radius-pill)] border px-3.5 py-2 text-sm font-medium transition-colors",
        active
          ? "border-ink bg-ink text-paper"
          : "border-steel-light bg-surface text-ink hover:border-steel",
      )}
    >
      {label}
      <span className={cn("ml-1.5 tabular-nums", active ? "text-paper/70" : "text-text-muted")}>
        {count}
      </span>
    </Link>
  );
}
