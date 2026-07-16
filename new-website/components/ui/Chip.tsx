// components/ui/Chip.tsx — plan/07 chips.
// verify ✓ (green/white) · info (mono steel) · warning (laser-ink on #FBF3E4) · error.
import type { ReactNode } from "react";
import { cn } from "@/lib/cn";
import { CheckIcon, InfoIcon, AlertTriangleIcon } from "./icons";

export type ChipVariant = "verify" | "info" | "warning" | "error";

export interface ChipProps {
  variant?: ChipVariant;
  children: ReactNode;
  /** Force-hide the leading icon (e.g. RECOMMENDED text chip). */
  noIcon?: boolean;
  className?: string;
}

const VARIANTS: Record<ChipVariant, string> = {
  verify: "bg-white text-verify border border-verify/25",
  info: "bg-paper text-text-muted border border-steel-light font-mono uppercase tracking-[0.06em]",
  warning: "bg-[var(--color-warning-bg)] text-laser-ink border border-laser-ink/20",
  error: "bg-white text-error border border-error/25",
};

const ICONS: Record<ChipVariant, typeof CheckIcon | null> = {
  verify: CheckIcon,
  info: InfoIcon,
  warning: AlertTriangleIcon,
  error: AlertTriangleIcon,
};

export function Chip({ variant = "info", children, noIcon, className }: ChipProps) {
  const Icon = ICONS[variant];
  return (
    <span
      className={cn(
        "inline-flex items-center gap-1.5 rounded-[var(--radius-pill)] px-2.5 py-1 text-xs font-semibold leading-none",
        VARIANTS[variant],
        className,
      )}
    >
      {!noIcon && Icon && <Icon size={14} />}
      {children}
    </span>
  );
}
