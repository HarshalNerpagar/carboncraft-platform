// components/go/GoReviews.tsx — LP reviews strip (plan/05 v2: "reviews · cold-start rules").
// Rating summary is COMPUTED from lib/data (zero-fake rule); photo-first cards are the
// anchor (plan/06 H7). Server component; photos render through ReviewPhoto (a tiny
// client leaf) for the .jpg→.webp rewrite, shimmer skeleton and monogram fallback —
// the raw <img> here 404'd on every card (data paths say .jpg, files are .webp).
import Link from "next/link";
import { reviewSummary, topReviews, initialReviews } from "./reviews";
import { ReviewPhoto } from "@/components/home/ReviewPhoto";

function Stars({ n }: { n: number }) {
  return (
    <span aria-label={`${n} out of 5 stars`} className="text-laser-ink">
      {"★★★★★".slice(0, n)}
      <span className="text-steel">{"★★★★★".slice(n)}</span>
    </span>
  );
}

export function GoReviews() {
  const { rating } = reviewSummary(initialReviews());
  const cards = topReviews(4);

  return (
    <div>
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <span className="price-lockup text-3xl text-ink">{rating}</span>
        <Stars n={5} />
        <span className="text-sm text-text-muted">from real, permissioned customer reviews</span>
      </div>

      <div className="mt-5 flex gap-4 overflow-x-auto pb-2 [scrollbar-width:thin]">
        {cards.map((r) => {
          const img = r.product_image || r.photo;
          return (
            <figure
              key={r.id}
              className="flex w-[240px] shrink-0 flex-col overflow-hidden rounded-[var(--radius-card)] border border-steel-light bg-surface shadow-feather"
            >
              {img ? (
                <div className="aspect-[1.6/1] w-full bg-paper">
                  <ReviewPhoto src={img} name={r.name} />
                </div>
              ) : null}
              <figcaption className="flex flex-1 flex-col gap-2 p-4">
                <Stars n={r.stars} />
                <p className="line-clamp-4 text-sm text-ink">{r.text}</p>
                <span className="mt-auto text-xs text-text-muted">
                  {r.name}
                  {r.city ? ` · ${r.city}` : ""}
                  {r.verified ? " · verified" : ""}
                </span>
              </figcaption>
            </figure>
          );
        })}
      </div>

      <p className="mt-4 text-sm">
        <Link href="/reviews" className="link">
          Read the full wall of reviews →
        </Link>
      </p>
    </div>
  );
}
