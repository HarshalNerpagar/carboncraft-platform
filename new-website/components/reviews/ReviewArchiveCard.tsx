// components/reviews/ReviewArchiveCard.tsx — the /reviews archive card, in the approved
// home Reviews idiom: real customer photo (resolved to .webp by ReviewPhoto), stars,
// VERIFIED chip, ~6-line quote, name · city · date. A review WITHOUT a photo renders as a
// plain text card — never an empty frame (ground rule). No "use client": this is a shared
// component so it can render both in the server HTML (first batch) and inside the
// ReviewsMore client island (Show more) without pulling reviews.json into the client bundle.
import { Chip } from "@/components/ui";
import { ReviewPhoto } from "@/components/home/ReviewPhoto";

export interface ReviewCardData {
  id: string;
  name: string;
  city: string | null;
  /** dd/mm/yyyy in source; rendered compactly as e.g. "Aug 2023". */
  date: string;
  stars: number;
  text: string;
  photo: string | null;
  verified: boolean;
}

// Co-located minimal Stars matching the home Reviews idiom (laser-ink filled, steel-light
// empty). Neither the home nor the PDP Stars is exported, and importing the PDP one would
// drag the full reviews.json into this shared/client module — so one lightweight copy lives
// here for the archive surface.
function Stars({ n }: { n: number }) {
  return (
    <span className="text-laser-ink" aria-label={`${n} out of 5 stars`}>
      {"★★★★★".slice(0, n)}
      <span className="text-steel-light">{"★★★★★".slice(n)}</span>
    </span>
  );
}

const MONTHS = [
  "Jan", "Feb", "Mar", "Apr", "May", "Jun",
  "Jul", "Aug", "Sep", "Oct", "Nov", "Dec",
];

/** "20/08/2022" → "Aug 2022". Falls back to the raw string if it isn't dd/mm/yyyy. */
function formatReviewDate(date: string): string {
  const parts = date.split("/");
  if (parts.length !== 3) return date;
  const month = Number(parts[1]);
  if (!Number.isInteger(month) || month < 1 || month > 12) return date;
  return `${MONTHS[month - 1]} ${parts[2]}`;
}

export function ReviewArchiveCard({
  review,
  eager = false,
}: {
  review: ReviewCardData;
  /** First-row cards eager-load their photo; everything else stays lazy. */
  eager?: boolean;
}) {
  return (
    <figure className="flex flex-col overflow-hidden rounded-[var(--radius-card)] border border-steel-light bg-surface shadow-feather">
      {review.photo && (
        <div className="aspect-[4/3] w-full bg-[linear-gradient(135deg,var(--color-steel-light),var(--color-paper))]">
          <ReviewPhoto
            src={review.photo}
            name={review.name}
            loading={eager ? "eager" : "lazy"}
            decoding="async"
          />
        </div>
      )}
      <figcaption className="flex flex-1 flex-col p-4">
        <div className="flex items-center justify-between gap-2">
          <Stars n={review.stars} />
          {review.verified && (
            <Chip variant="verify" className="text-[10px]">
              Verified
            </Chip>
          )}
        </div>
        <p className="mt-2 line-clamp-6 text-sm leading-relaxed text-ink">{review.text}</p>
        <p className="mt-3 text-xs text-text-muted">
          <span className="font-medium text-ink">{review.name}</span>
          {review.city ? ` · ${review.city}` : ""} · {formatReviewDate(review.date)}
        </p>
      </figcaption>
    </figure>
  );
}
