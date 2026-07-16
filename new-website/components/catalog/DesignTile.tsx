// components/catalog/DesignTile.tsx — gallery tile (plan/06 /designs, plan/07 imagery).
// The image IS the tile: the render fills the frame edge-to-edge (no card wrapper, no
// inner plate, no padding), then one clean caption underneath. Frame aspect matches the
// renders exactly (900×573) so object-contain never letterboxes and never crops.
// NO price per tile (price lives once per surface — plan/04). NO finish dots, NO badges.
// Navigates via next/link (client-side, so the PDP route skeleton shows) with prefetch
// off — 216 tiles must not fan out 216 prefetches. Art is sized through the Shopify CDN
// (lib/shopify-image: ~57KB webp instead of the ~394KB original PNG) behind a shimmer
// skeleton that fades out on load (plan/07). loading="lazy" keeps the 216-grid cheap.
import Link from "next/link";
import type { CatalogTile } from "./catalog-data";
import { CardImage } from "@/components/ui/CardImage";
import { shopifySized, shopifySrcSet } from "@/lib/shopify-image";

/** 2-col mobile, 3-col md, 4-col xl grid — matches CatalogBrowser's breakpoints. */
const TILE_SIZES = "(max-width: 768px) 46vw, (max-width: 1280px) 31vw, 330px";

export function DesignTile({
  design,
  priority = false,
}: {
  // Lean tile shape (slug/name/image is all this renders). A full CatalogDesign is a
  // structural superset, so the PDP related row can still pass full records unchanged.
  design: CatalogTile;
  priority?: boolean;
}) {
  return (
    <Link href={`/design/${design.slug}`} prefetch={false} className="group block">
      {/* The render fills the frame — aspect matches the art (900×573), bg-surface so the
          transparent PNG + its baked drop shadow sit clean. Barely-there rounded corners. */}
      <div className="relative aspect-[900/573] overflow-hidden rounded-lg bg-surface">
        <CardImage
          src={shopifySized(design.image, 720)}
          srcSet={shopifySrcSet(design.image)}
          sizes={TILE_SIZES}
          alt={`${design.name} metal card design`}
          eager={priority}
          className="absolute inset-0 h-full w-full object-contain transition-[opacity,transform] duration-500 group-hover:scale-[1.02]"
        />
      </div>

      <p className="mt-1.5 truncate text-[13px] font-semibold leading-tight text-ink">{design.name}</p>
    </Link>
  );
}
