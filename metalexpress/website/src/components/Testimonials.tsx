"use client";

import { useRef, useState } from "react";
import {
  TESTIMONIALS,
  RATING_BREAKDOWN,
  PRODUCT,
  type Testimonial,
} from "@/lib/products";
import { StarIcon, CheckIcon } from "./Icons";
import Reveal from "./Reveal";

/** "Aarav S." → "AS" */
function initials(name: string): string {
  const parts = name.replace(/\./g, "").trim().split(/\s+/);
  if (parts.length === 1) return parts[0].slice(0, 2).toUpperCase();
  return (parts[0][0] + parts[parts.length - 1][0]).toUpperCase();
}

function Stars({ rating = 5, size = 14 }: { rating?: number; size?: number }) {
  return (
    <div className="flex" aria-label={`${rating} out of 5`}>
      {Array.from({ length: 5 }).map((_, i) => (
        <StarIcon
          key={i}
          width={size}
          height={size}
          className={i < Math.round(rating) ? "text-ink" : "text-line-strong"}
        />
      ))}
    </div>
  );
}

function ReviewCard({ t }: { t: Testimonial }) {
  return (
    <figure className="flex h-full flex-col rounded-3xl border border-line bg-paper p-4 shadow-card sm:p-5">
      <div className="flex items-center gap-3">
        <span className="grid h-10 w-10 shrink-0 place-items-center rounded-full bg-ink text-[13px] font-semibold text-porcelain">
          {initials(t.name)}
        </span>
        <div className="min-w-0">
          <div className="flex items-center gap-1.5">
            <figcaption className="truncate text-sm font-semibold text-ink">
              {t.name}
            </figcaption>
            {t.verified && (
              <span className="inline-flex shrink-0 items-center gap-0.5 text-[11px] font-medium text-recommend">
                <CheckIcon width={12} height={12} />
                Verified
              </span>
            )}
          </div>
          <p className="truncate text-[12.5px] text-slate">{t.meta}</p>
        </div>
      </div>

      <div className="mt-3 flex items-center justify-between">
        <Stars rating={t.rating ?? 5} />
        {t.date && <span className="text-[11.5px] text-slate">{t.date}</span>}
      </div>

      <blockquote className="mt-2.5 text-[14px] leading-snug text-ink">
        {t.quote}
      </blockquote>
    </figure>
  );
}

export default function Testimonials() {
  const railRef = useRef<HTMLDivElement>(null);
  const [active, setActive] = useState(0);

  const stepWidth = () => {
    const el = railRef.current;
    const first = el?.firstElementChild as HTMLElement | null;
    return first ? first.offsetWidth + 12 /* gap-3 */ : el?.clientWidth ?? 1;
  };

  const onScroll = () => {
    const el = railRef.current;
    if (!el) return;
    const i = Math.round(el.scrollLeft / stepWidth());
    setActive(Math.min(TESTIMONIALS.length - 1, Math.max(0, i)));
  };

  const goTo = (i: number) => {
    railRef.current?.scrollTo({ left: i * stepWidth(), behavior: "smooth" });
  };

  return (
    <section
      id="reviews"
      className="mx-auto max-w-shell px-5 py-16 sm:px-8 sm:py-24"
    >
      <Reveal className="mb-6 sm:mb-8">
        <p className="eyebrow mb-2.5">Reviews</p>
        <h2 className="display-tight text-[clamp(2rem,8vw,3rem)]">
          Loved by cardholders
        </h2>
      </Reveal>

      {/* compact rating summary — score + distribution side by side */}
      <Reveal className="mb-6 sm:mb-8">
        <div className="rounded-3xl border border-line bg-paper p-5 shadow-card sm:p-6">
          <div className="flex items-center gap-5 sm:gap-10">
            <div className="shrink-0 text-center">
              <div className="display-tight text-5xl leading-none sm:text-6xl">
                {PRODUCT.ratingValue}
              </div>
              <div className="mt-2 flex justify-center">
                <Stars rating={PRODUCT.ratingValue} size={15} />
              </div>
              <p className="mt-1.5 whitespace-nowrap text-[11px] text-slate sm:text-xs">
                {PRODUCT.ratingCount.toLocaleString("en-IN")} reviews
              </p>
            </div>

            <div className="flex flex-1 flex-col justify-center gap-1.5">
              {RATING_BREAKDOWN.map((pct, i) => (
                <div key={i} className="flex items-center gap-2.5">
                  <span className="tabular w-6 shrink-0 text-[11.5px] text-slate">
                    {5 - i}★
                  </span>
                  <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-mist">
                    <div
                      className="h-full rounded-full bg-ink"
                      style={{ width: `${pct}%` }}
                    />
                  </div>
                  <span className="tabular w-8 shrink-0 text-right text-[11.5px] text-slate">
                    {pct}%
                  </span>
                </div>
              ))}
            </div>
          </div>
        </div>
      </Reveal>

      {/* MOBILE: swipeable carousel (one card + a peek, dots below) */}
      <div className="lg:hidden">
        <div
          ref={railRef}
          onScroll={onScroll}
          className="no-scrollbar snap-rail -mx-5 flex gap-3 overflow-x-auto px-5"
        >
          {TESTIMONIALS.map((t) => (
            <div
              key={t.name + t.quote.slice(0, 8)}
              className="w-[86%] shrink-0 snap-start"
            >
              <ReviewCard t={t} />
            </div>
          ))}
          {/* spacer so the last card can snap fully into view */}
          <div className="-ml-3 w-2 shrink-0" />
        </div>

        {/* dots */}
        <div className="mt-5 flex justify-center gap-1.5">
          {TESTIMONIALS.map((_, i) => (
            <button
              key={i}
              type="button"
              aria-label={`Go to review ${i + 1}`}
              onClick={() => goTo(i)}
              className={`h-1.5 rounded-full transition-all duration-300 ${
                i === active ? "w-5 bg-ink" : "w-1.5 bg-line-strong"
              }`}
            />
          ))}
        </div>
      </div>

      {/* DESKTOP: masonry wall */}
      <div className="hidden gap-4 lg:block lg:columns-3">
        {TESTIMONIALS.map((t, i) => (
          <Reveal
            key={t.name + t.quote.slice(0, 8)}
            delay={(i % 3) * 0.05}
            className="mb-4 break-inside-avoid"
          >
            <ReviewCard t={t} />
          </Reveal>
        ))}
      </div>
    </section>
  );
}
