// components/home/GalleryPreview.tsx — Block 6. A uniform grid of 8 identically-sized
// tiles (2-col mobile, 4-col desktop): card image + name only, no per-tile price. First
// tile is the executive black card. Price appears ONCE, in the sub. Server component
// (FadeImage is a tiny client leaf for the plan/07 shimmer + fade). No priority tile:
// this block sits below the fold, and a preload here would compete with the hero LCP.
import Link from "next/link";
import { FadeImage } from "@/components/ui/CardImage";
import { formatINR, PRICING } from "@/lib/constants";
import { SectionEyebrow } from "@/components/ui";
import { galleryUniform } from "./data";

export function GalleryPreview() {
  const tiles = galleryUniform(8);

  return (
    <section className="mx-auto w-full max-w-[1200px] px-4 py-10 sm:px-6 sm:py-16">
      <SectionEyebrow>THE COLLECTION</SectionEyebrow>

      <div className="mt-4 flex flex-col gap-2 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h2 className="display display-h2 text-ink">One of these is yours.</h2>
          <p className="mt-2 text-base text-text-muted">
            216 designs · every one from{" "}
            <span className="price-lockup text-ink">{formatINR(PRICING.classic.self)}</span> · free
            shipping
          </p>
        </div>
        <Link href="/designs" className="link shrink-0 text-sm font-semibold text-ink">
          View all designs →
        </Link>
      </div>

      {/* The image IS the tile — same treatment as /designs so home + catalogue read as
          one system: render fills the frame (aspect matches the art, 900×573), one clean
          caption, no card wrapper, no plate, no dots. */}
      <div className="mt-8 grid grid-cols-2 gap-3 md:grid-cols-4">
        {tiles.map((d) => (
          <Link key={d.slug} href={`/design/${d.slug}`} className="group block">
            <div className="relative aspect-[900/573] w-full overflow-hidden rounded-lg bg-surface">
              {d.image ? (
                <FadeImage
                  src={d.image}
                  alt={`${d.name}, a CarbonCraft metal card`}
                  fill
                  sizes="(max-width:768px) 45vw, 260px"
                  className="object-contain transition-[opacity,transform] duration-500 group-hover:scale-[1.02]"
                />
              ) : (
                <div className="absolute inset-0 skeleton" aria-hidden />
              )}
            </div>
            <p className="mt-1.5 truncate text-[13px] font-semibold leading-tight text-ink">{d.name}</p>
          </Link>
        ))}
      </div>
    </section>
  );
}
