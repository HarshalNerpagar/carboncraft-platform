// components/ui/DottedDivider.tsx — the annotation-voice divider (plan/07 line law).
// SVG-pattern dotted line (via .dotted-leader mask), NOT border-style:dotted.
// Plain non-annotation separation should use a solid steel-light hairline instead.
import { cn } from "@/lib/cn";

export interface DottedDividerProps {
  onDark?: boolean;
  className?: string;
}

export function DottedDivider({ onDark, className }: DottedDividerProps) {
  return (
    <hr
      className={cn(
        "dotted-leader w-full border-0",
        onDark && "on-ink",
        className,
      )}
      aria-hidden
    />
  );
}
