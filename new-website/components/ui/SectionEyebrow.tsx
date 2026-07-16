// components/ui/SectionEyebrow.tsx — plan/07 eyebrow: mono caps + dotted leader.
// English-only caps (07 typography law). The dotted leader is the annotation voice.
import { cn } from "@/lib/cn";

export interface SectionEyebrowProps {
  children: string;
  /** Render leader/text for a dark spotlight block. */
  onDark?: boolean;
  className?: string;
}

export function SectionEyebrow({ children, onDark, className }: SectionEyebrowProps) {
  return (
    <div className={cn("flex items-center gap-3", className)}>
      <span className={cn("eyebrow whitespace-nowrap", onDark && "text-spotlight-muted")}>
        {children}
      </span>
      <span
        className={cn("dotted-leader flex-1 min-w-8", onDark && "on-ink")}
        aria-hidden
      />
    </div>
  );
}
