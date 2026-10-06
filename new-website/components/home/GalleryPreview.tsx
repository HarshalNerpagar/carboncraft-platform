// components/home/GalleryPreview.tsx — Block 6. A uniform grid of 8 identically-sized
// tiles (2-col mobile, 4-col desktop): card image + name only, no per-tile price. First
// tile leads with Sovereign, the founder-confirmed best seller. Price appears ONCE, in the sub. Server component
// (FadeImage is a tiny client leaf for the plan/07 shimmer + fade). No priority tile:
// this block sits below the fold, and a preload here would compete with the hero LCP.
import { type Market, marketPath, formatAED, UAE_PRICE } from "@/lib/market";
import Link from "next/link";
import { FadeImage } from "@/components/ui/CardImage";
import { formatINR, PRICING } from "@/lib/constants";
import { SectionEyebrow } from "@/components/ui";
import { homepageDesignCount, homepageFeaturedDesigns } from "./featured-designs";

export function GalleryPreview({ market = "IN" }: { market?: Market } = {}) {
  const tiles = homepageFeaturedDesigns;

  return (
    <section className="mx-auto w-full max-w-[1200px] px-4 py-10 sm:px-6 sm:py-16">
      <SectionEyebrow>THE COLLECTION</SectionEyebrow>

      <div className="mt-4 flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h2 className="display display-h2 text-ink">One of these is yours.</h2>
          <p className="mt-2 text-base text-text-muted">
            {homepageDesignCount} designs · every one from{" "}
            <span className="price-lockup text-ink">{market === "AE" ? formatAED(UAE_PRICE) : formatINR(PRICING.classic.self)}</span> · {market === "AE" ? "shipping and import charges included" : "free shipping"}
          </p>
        </div>
        <Link href={marketPath("/designs", market)} className="link shrink-0 text-sm font-semibold text-ink">
          View all designs →
        </Link>
      </div>

      {/* The image IS the tile — same treatment as /designs so home + catalogue read as
          one system: the front of each catalogue mockup fills the frame, one clean
          caption, no card wrapper, no plate, no dots. */}
      <div className="mt-8 grid grid-cols-2 gap-3 md:grid-cols-4">
        {tiles.map((d) => (
          <Link key={d.href} href={marketPath(d.href, market)} className="group block">
            <div className="relative aspect-[1.53/1] w-full overflow-hidden rounded-lg bg-surface">
              {d.thumb ? (
                <FadeImage
                  src={d.thumb}
                  alt={d.alt}
                  width={600}
                  height={780}
                  sizes="(max-width:768px) 45vw, 260px"
                  className="absolute left-0 top-0 h-auto w-full transition-[opacity,transform] duration-500 group-hover:scale-[1.02]"
                />
              ) : (
                <div className="absolute inset-0 skeleton" aria-hidden />
              )}
            </div>
            <p className="mt-1.5 flex flex-wrap items-center gap-x-2 gap-y-1 text-[13px] font-semibold leading-tight text-ink">
              <span className="truncate">{d.name}</span>
              {d.bestseller && <span className="text-[11px] text-laser-ink">Best seller</span>}
            </p>
          </Link>
        ))}
      </div>
    </section>
  );
}
