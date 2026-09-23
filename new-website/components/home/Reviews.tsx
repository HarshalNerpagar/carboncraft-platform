// components/home/Reviews.tsx — Block 7. One compact computed stat line + a horizontal
// row of real customer photo cards (English-only text, photos resolved to the actual
// .webp files by ReviewPhoto). Max 6 cards + an "All reviews" link. Server component.
import { type Market, marketPath } from "@/lib/market";
import reviewsInitial from "@/lib/data/reviews_initial.json";
import { reviewSummary, isEnglishText } from "./data";
import { ReviewPhoto } from "./ReviewPhoto";
import { CLAIMS } from "@/lib/constants";
import Link from "next/link";

interface InitialReview {
  id: string;
  name: string;
  city: string | null;
  stars: number;
  text: string;
  photo: string | null;
  verified: boolean;
}

function Stars({ n }: { n: number }) {
  return (
    <span className="text-laser-ink" aria-label={`${n} out of 5 stars`}>
      {"★★★★★".slice(0, n)}
      <span className="text-steel-light">{"★★★★★".slice(n)}</span>
    </span>
  );
}

export function Reviews({ market = "IN" }: { market?: Market } = {}) {
  const { average2, count } = reviewSummary();
  const cards = (reviewsInitial as unknown as InitialReview[])
    .filter((r) => r.photo && isEnglishText(r.text))
    .slice(0, 6);

  return (
    <section className="mx-auto w-full max-w-[1200px] px-4 py-10 sm:px-6 sm:py-16">
      <div className="flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h2 className="display display-h2 text-ink">From CarbonCraft customers.</h2>
          <p className="mt-2 text-sm text-text-muted">
            <span className="text-laser-ink">★</span> {average2} · {count} reviews ·{" "}
            {CLAIMS.subscribers} YouTube family
          </p>
        </div>
        <Link href={marketPath("/reviews", market)} className="link shrink-0 text-sm font-semibold text-ink">
          All reviews →
        </Link>
      </div>

      <div className="-mx-4 mt-8 flex snap-x gap-3 overflow-x-auto px-4 pb-3 sm:mx-0 sm:px-0">
        {cards.map((r) => (
          <figure
            key={r.id}
            className="w-[240px] shrink-0 snap-start overflow-hidden rounded-[var(--radius-card)] border border-steel-light bg-surface shadow-feather sm:w-[260px]"
          >
            <div className="aspect-[4/3] w-full">
              <ReviewPhoto src={r.photo} name={r.name} />
            </div>
            <figcaption className="p-4">
              <div className="flex items-center justify-between">
                <Stars n={r.stars} />
                {r.verified && (
                  <span className="font-mono text-[0.625rem] uppercase tracking-[0.06em] text-verify">
                    Verified
                  </span>
                )}
              </div>
              <p className="mt-2 line-clamp-2 text-sm leading-relaxed text-ink">{r.text}</p>
              <p className="mt-2 text-xs text-text-muted">
                {r.name}
                {r.city ? ` · ${r.city}` : ""}
              </p>
            </figcaption>
          </figure>
        ))}
      </div>
    </section>
  );
}
