// components/ui/SkeletonTile.tsx — plan/07 skeletons: steel-light shimmer blocks
// matching tile/card geometry (gallery + reviews loading states).
import { cn } from "@/lib/cn";

export interface SkeletonTileProps {
  className?: string;
}

/** Gallery-tile skeleton: card art block + name line + finish-dot row. */
export function SkeletonTile({ className }: SkeletonTileProps) {
  return (
    <div
      className={cn(
        "rounded-[var(--radius-card)] border border-steel-light bg-surface p-4",
        className,
      )}
      aria-hidden
    >
      <div className="skeleton aspect-[1.6/1] w-full rounded-xl" />
      <div className="skeleton mt-4 h-4 w-2/3 rounded" />
      <div className="mt-3 flex gap-2">
        <span className="skeleton h-3 w-3 rounded-full" />
        <span className="skeleton h-3 w-3 rounded-full" />
        <span className="skeleton h-3 w-3 rounded-full" />
      </div>
    </div>
  );
}

/** Bare shimmer block for ad-hoc placeholders. */
export function Skeleton({ className }: SkeletonTileProps) {
  return <div className={cn("skeleton rounded", className)} aria-hidden />;
}
