// app/reviews/page.tsx — the full review archive (the "All reviews →" target from the home
// Reviews block, the header nav, the footer and /go). Statically generated server component;
// only the "Show more" reveal is a client island. Zero fake: the rating is COMPUTED from the
// full pool (computeRating), never hardcoded. Displayed cards are the English-only set (owner
// rule 1 + the same isEnglishText guard the home Reviews block uses), so the archive is a
// clean superset of what the home teaser shows. One AggregateRating block, not 136 Review
// blocks (page weight).
import type { Metadata } from "next";
import reviewsJson from "@/lib/data/reviews.json";
import { computeRating, usablePhoto } from "@/components/product/reviews-data";
import { isEnglishText } from "@/components/home/data";
import { PageShell } from "@/components/legal/PageShell";
import { SectionEyebrow } from "@/components/ui";
import { CLAIMS, COPY, SITE_DOMAIN } from "@/lib/constants";
import { ReviewArchiveCard, type ReviewCardData } from "@/components/reviews/ReviewArchiveCard";
import { ReviewsMore } from "@/components/reviews/ReviewsMore";

interface RawReview {
  id: string;
  name: string;
  city: string | null;
  date: string;
  stars: number;
  text: string;
  photo: string | null;
  verified: boolean;
  permission: boolean;
}

const ALL = reviewsJson as unknown as RawReview[];

// Aggregate rating from the FULL pool (honest 4.99 · 136), computed once at build.
const SUMMARY = computeRating();

const FIRST_BATCH = 24;

/** dd/mm/yyyy → epoch ms for a deterministic date-desc sort. */
function dateMs(date: string): number {
  const [d, m, y] = date.split("/").map(Number);
  return new Date(y || 0, (m || 1) - 1, d || 1).getTime();
}

/**
 * Displayed set: permission-true (defensive; all 136 are true today) AND English only
 * (rule 1). JSON order is not sorted by date, so — per the sort rule — order photos-first,
 * then newest-first. Array.sort is stable, so equal keys keep JSON order → deterministic SSR.
 */
const CARDS: ReviewCardData[] = ALL.filter((r) => r.permission && isEnglishText(r.text))
  .map((r) => ({
    id: r.id,
    name: r.name,
    city: r.city,
    date: r.date,
    stars: r.stars,
    text: r.text,
    photo: usablePhoto(r.photo),
    verified: r.verified,
  }))
  .sort((a, b) => {
    const ap = a.photo ? 1 : 0;
    const bp = b.photo ? 1 : 0;
    if (ap !== bp) return bp - ap; // photos first
    return dateMs(b.date) - dateMs(a.date); // then newest first
  });

export const metadata: Metadata = {
  title: "Customer reviews: real metal card transfers",
  description: `The workshop with ${CLAIMS.subscribers} YouTube subscribers and ${CLAIMS.views} video views. ${SUMMARY.average} from ${SUMMARY.count} customers who rebuilt their bank card in solid metal. Real photos, real cards, verified purchases.`,
  alternates: { canonical: "/reviews" },
};

// One AggregateRating for the whole business — not 136 Review blocks (page weight).
const jsonLd = {
  "@context": "https://schema.org",
  "@type": "Organization",
  name: "CarbonCraft",
  url: `https://${SITE_DOMAIN}`,
  aggregateRating: {
    "@type": "AggregateRating",
    ratingValue: SUMMARY.average,
    reviewCount: SUMMARY.count,
    bestRating: 5,
    worstRating: 1,
  },
};

export default function ReviewsPage() {
  const firstBatch = CARDS.slice(0, FIRST_BATCH);
  const rest = CARDS.slice(FIRST_BATCH);

  return (
    <PageShell>
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(jsonLd) }}
      />
      <div className="mx-auto w-full max-w-[1200px] px-4 py-10 sm:px-6 sm:py-14">
        <SectionEyebrow>REAL CUSTOMERS</SectionEyebrow>
        <h1 className="display display-h1 mt-4 text-ink">
          You&rsquo;ve seen the videos. Meet the customers.
        </h1>
        {/* Trust strip: brand scale first (CLAIMS), then the computed rating. */}
        <p className="mt-4 flex flex-wrap items-center gap-x-2.5 gap-y-1 text-sm text-ink sm:text-base">
          <span>
            <span className="font-semibold">{CLAIMS.subscribers}</span> YouTube subscribers
          </span>
          <span aria-hidden className="text-steel">·</span>
          <span>
            <span className="font-semibold">{CLAIMS.views}</span> video views
          </span>
          <span aria-hidden className="text-steel">·</span>
          <span>
            <span className="text-laser-ink">★</span>{" "}
            <span className="font-semibold">{SUMMARY.average}</span> from {SUMMARY.count} customer
            reviews
          </span>
        </p>
        <p className="mt-2 text-sm text-text-muted sm:text-base">
          Every review below is from a paying customer. Read them all.
        </p>

        {/* Project breakpoints are remapped (sm=768, md=1024): 1 col phone, 2 col tablet, 3 col desktop. */}
        <div className="mt-8 grid grid-cols-1 items-start gap-4 sm:grid-cols-2 md:mt-10 md:grid-cols-3">
          {firstBatch.map((r, i) => (
            <ReviewArchiveCard key={r.id} review={r} eager={i < 3} />
          ))}
          <ReviewsMore rest={rest} batch={FIRST_BATCH} />
        </div>

        <p className="mt-12 max-w-[70ch] text-xs leading-relaxed text-text-muted">
          {COPY.securityNote}
        </p>
      </div>
    </PageShell>
  );
}
