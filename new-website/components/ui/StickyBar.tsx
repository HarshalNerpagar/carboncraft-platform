// components/ui/StickyBar.tsx — plan/07 sticky-bar SHELL (structure + styling only).
// Slides in over 160ms (07 motion). Interactive scroll-trigger logic is a P1 concern;
// this is the presentational chrome: fixed to the viewport bottom, surface card,
// feather shadow, safe-area aware. Left slot = context, right slot = primary action.
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

export interface StickyBarProps {
  /** Left content — typically price lockup + escape-hatch microcopy. */
  children: ReactNode;
  /** Right content — typically the primary CTA. */
  action?: ReactNode;
  /** Render hidden by default (parent toggles visibility on scroll in P1). */
  hidden?: boolean;
  className?: string;
}

export function StickyBar({ children, action, hidden, className }: StickyBarProps) {
  return (
    <div
      aria-hidden={hidden || undefined}
      className={cn(
        "fixed inset-x-0 bottom-0 z-40 border-t border-steel-light bg-surface/95 backdrop-blur",
        // Transition visibility alongside transform so the slide-out animation still
        // plays, then the bar becomes invisible + inert — focus must never land on
        // controls the user cannot see (a11y: no focusable off-screen targets).
        "shadow-[0_-8px_30px_rgb(19_19_18/0.08)] transition-[transform,visibility] duration-150",
        hidden ? "invisible translate-y-full pointer-events-none" : "visible translate-y-0",
        className,
      )}
      style={{ paddingBottom: "env(safe-area-inset-bottom)" }}
    >
      <div className="mx-auto flex max-w-[1200px] items-center justify-between gap-4 px-4 py-3">
        <div className="min-w-0">{children}</div>
        {action && <div className="shrink-0">{action}</div>}
      </div>
    </div>
  );
}
