// app/designs/loading.tsx — route-level skeleton (plan/07): mirrors the /designs shell
// (compact header → chip row → tile grid at DesignTile geometry) so the streamed page
// swaps in without a jump. Pure server markup, zero client JS.
import { Skeleton } from "@/components/ui";

const TILES = 12;
const CHIPS = 7;

export default function DesignsLoading() {
  return (
    <main
      className="mx-auto w-full max-w-[1440px] px-5 py-8 sm:py-10"
      aria-busy="true"
      aria-label="Loading designs"
    >
      <header className="mb-5">
        <Skeleton className="h-9 w-80 max-w-full sm:h-11" />
        <Skeleton className="mt-3 h-5 w-64 max-w-full" />
      </header>

      {/* Category chip row */}
      <div className="flex gap-2 overflow-hidden py-3">
        {Array.from({ length: CHIPS }, (_, i) => (
          <Skeleton key={i} className="h-[38px] w-24 shrink-0 rounded-[var(--radius-pill)]" />
        ))}
      </div>

      {/* Count line */}
      <Skeleton className="mt-5 h-4 w-24" />

      {/* Tile grid — same frame as DesignTile (aspect 900/573 + caption line) */}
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
