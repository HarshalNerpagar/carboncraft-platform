"use client";
// components/reviews/ReviewsMore.tsx — the "Show more reviews" client island for /reviews.
// The server renders the first batch as static HTML; this reveals the REST in batches of ~24
// (no network round-trip — the remaining rows ride in as props). Returns a fragment so its
// cards and the button become direct children of the parent grid (no wrapper cell). The
// button spans the full grid width and shows the remaining count.
import { useState } from "react";
import { ReviewArchiveCard, type ReviewCardData } from "./ReviewArchiveCard";

export function ReviewsMore({
  rest,
  batch = 24,
}: {
  rest: ReviewCardData[];
  batch?: number;
}) {
  const [visible, setVisible] = useState(0);
  const shown = rest.slice(0, visible);
  const remaining = rest.length - visible;

  return (
    <>
      {shown.map((r) => (
        <ReviewArchiveCard key={r.id} review={r} />
      ))}
      {remaining > 0 && (
        <div className="col-span-full flex justify-center pt-4">
          <button
            type="button"
            onClick={() => setVisible((v) => Math.min(v + batch, rest.length))}
            className="inline-flex min-h-[44px] items-center rounded-[var(--radius-pill)] border border-ink px-6 font-semibold text-ink transition-colors hover:bg-ink hover:text-paper"
          >
            Show more reviews ({remaining} remaining)
          </button>
        </div>
      )}
    </>
  );
}
