// components/product/ProductReviews.tsx — PDP reviews subset (plan/06 v2 §5).
// COMPUTED rating (never hardcoded). Reviews filtered by design_slug when present;
// all are currently null → global top set labelled "from CarbonCraft customers".
// Photo-first cards, horizontally scrollable. Server component.
import { computeRating, pickReviews, isGlobalPool } from "./reviews-data";
import { Chip } from "@/components/ui";

function Stars({ n }: { n: number }) {
  return (
    <span className="text-laser-ink" aria-label={`${n} out of 5 stars`}>
      {"★".repeat(n)}
      <span className="text-steel">{"★".repeat(5 - n)}</span>
    </span>
  );
}

export function ProductReviews({ slug }: { slug: string }) {
  const rating = computeRating();
  const cards = pickReviews(slug, 6);
  const global = isGlobalPool(slug);

  return (
    <div>
      <div className="flex flex-wrap items-end gap-x-6 gap-y-2">
        <div className="flex items-baseline gap-2">
          <span className="price-lockup text-4xl text-ink">{rating.average}</span>
          <Stars n={Math.round(rating.averageValue)} />
        </div>
        <p className="text-sm text-text-muted">
          {rating.count} reviews{" "}
          {global && (
            <span className="text-text-muted">· from CarbonCraft customers</span>
          )}
        </p>
      </div>

      <div className="mt-5 flex snap-x gap-4 overflow-x-auto pb-2 [scrollbar-width:thin]">
        {cards.map((r) => (
          <figure
            key={r.id}
            className="flex w-[260px] shrink-0 snap-start flex-col rounded-[var(--radius-card)] border border-steel-light bg-surface p-4"
          >
            {r.image && (
              <div
                className="mb-3 overflow-hidden rounded-xl border border-steel-light"
                style={{
                  aspectRatio: "1.6 / 1",
                  background:
                    "linear-gradient(135deg, var(--color-steel-light) 0%, var(--color-paper) 78%)",
                }}
              >
                {/* eslint-disable-next-line @next/next/no-img-element */}
                <img
                  src={r.image}
                  alt={`Card from ${r.name}`}
                  loading="lazy"
                  decoding="async"
                  className="h-full w-full object-contain p-2"
                />
              </div>
            )}
            <div className="flex items-center justify-between">
              <Stars n={r.stars} />
              {r.verified && (
                <Chip variant="verify" className="text-[10px]">
                  Verified
                </Chip>
              )}
            </div>
            <blockquote className="mt-2 flex-1 text-sm text-ink">{r.text}</blockquote>
            <figcaption className="mt-3 text-xs text-text-muted">
              <span className="font-medium text-ink">{r.name}</span>
              {r.city ? ` · ${r.city}` : ""} · {r.date}
            </figcaption>
          </figure>
        ))}
      </div>
    </div>
  );
}
