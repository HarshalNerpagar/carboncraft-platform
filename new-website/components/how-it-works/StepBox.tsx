// components/how-it-works/StepBox.tsx — one stacked STEP card in the CarbonCoSkins idiom,
// recoloured for OUR light theme: a bg-surface card with a steel-light hairline, a mono
// "Step N" prefix in laser-ink, a bold ink title, then muted body. Shared by the /how-it-works
// page (steps 1-2) and the TransferSteps island (steps 3-5). Server-safe. English only.
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";

export interface StepBoxProps {
  n: number;
  title: string;
  children: ReactNode;
  className?: string;
}

export function StepBox({ n, title, children, className }: StepBoxProps) {
  return (
    <div
      className={cn(
        "rounded-[var(--radius-card)] border border-steel-light bg-surface p-6 shadow-feather sm:p-8",
        className,
      )}
    >
      <div className="flex flex-wrap items-baseline gap-x-3 gap-y-1">
        <span className="font-mono text-xs font-semibold uppercase tracking-[0.16em] text-laser-ink">
          Step {n}
        </span>
        <h2 className="text-lg font-bold text-ink sm:text-xl">{title}</h2>
      </div>
      <div className="mt-3 text-base leading-relaxed text-text-muted">{children}</div>
    </div>
  );
}
