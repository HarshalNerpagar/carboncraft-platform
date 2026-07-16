// app/designs/[category]/loading.tsx — route-level skeleton (plan/07): mirrors the
// category page shell (breadcrumb → header → chip row → tile grid). Zero client JS.
import { Skeleton } from "@/components/ui";

const TILES = 12;
const CHIPS = 7;

export default function CategoryLoading() {
  return (
    <main
      className="mx-auto w-full max-w-[1440px] px-5 py-10 sm:py-14"
      aria-busy="true"
      aria-label="Loading category"
    >
      {/* Breadcrumb line */}
      <Skeleton className="mb-4 h-4 w-44" />

      <header className="mb-5 max-w-2xl">
        <Skeleton className="h-9 w-72 max-w-full sm:h-11" />
        <Skeleton className="mt-3 h-5 w-80 max-w-full" />
        <Skeleton className="mt-3 h-4 w-full max-w-md" />
      </header>

      <div className="flex gap-2 overflow-hidden py-3">
        {Array.from({ length: CHIPS }, (_, i) => (
          <Skeleton key={i} className="h-[38px] w-24 shrink-0 rounded-[var(--radius-pill)]" />
        ))}
      </div>

      <Skeleton className="mt-5 h-4 w-24" />

      <div className="mt-4 grid grid-cols-2 gap-3 md:grid-cols-3 md:gap-4 xl:grid-cols-4">
        {Array.from({ length: TILES }, (_, i) => (
          <div key={i}>
            <div className="skeleton aspect-[900/573] w-full rounded-lg" aria-hidden />
            <Skeleton className="mt-1.5 h-3.5 w-2/3" />
          </div>
        ))}
      </div>
    </main>
  );
}
