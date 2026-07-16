// app/design/[slug]/loading.tsx — route-level PDP skeleton (plan/07): mirrors the
// two-column buy box (art frame left, title/price/tiers/CTA right) so tapping a tile
// gives instant structure instead of a frozen catalog. Zero client JS.
import { Skeleton } from "@/components/ui";

export default function DesignLoading() {
  return (
    <main
      className="mx-auto w-full max-w-[1200px] px-5 pt-6 pb-28 sm:pt-10 lg:pb-12"
      aria-busy="true"
      aria-label="Loading design"
    >
      {/* Breadcrumb line */}
      <Skeleton className="mb-5 h-4 w-56" />

      <div className="grid gap-6 lg:grid-cols-2 lg:gap-12">
        {/* Card art frame + thumb strip */}
        <div className="min-w-0">
          <div className="skeleton aspect-[900/573] w-full rounded-lg" aria-hidden />
          <div className="mt-3 flex gap-2">
            <Skeleton className="h-16 w-24 rounded-lg" />
            <Skeleton className="h-16 w-24 rounded-lg" />
          </div>
        </div>

        {/* Title / price / rating / tier control / method cards / CTA */}
        <div className="min-w-0">
          <Skeleton className="h-9 w-3/4 sm:h-11" />
          <Skeleton className="mt-4 h-7 w-40" />
          <Skeleton className="mt-3 h-4 w-32" />

          <Skeleton className="mt-6 h-[54px] w-full rounded-[var(--radius-pill)]" />
          <Skeleton className="mt-2 h-4 w-64 max-w-full" />

          <div className="mt-5 grid gap-3">
            <Skeleton className="h-[76px] w-full rounded-[var(--radius-card)]" />
            <Skeleton className="h-[76px] w-full rounded-[var(--radius-card)]" />
          </div>

          <Skeleton className="mt-6 h-12 w-full rounded-[var(--radius-pill)]" />
          <Skeleton className="mt-3 h-4 w-72 max-w-full" />
        </div>
      </div>
    </main>
  );
}
