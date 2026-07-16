// components/ui/PriceLockup.tsx — plan/07 signature ₹ price device.
// Fraunces serif numerals, ₹ glyph in Fraunces (latin-ext subset). Optional anchor
// strikethrough (the declared-MRP anchor). Values passed in already-formatted via
// lib/constants formatINR — this component never invents a number.
import { cn } from "@/lib/cn";

export interface PriceLockupProps {
  /** Formatted live price, e.g. formatINR(2999) → "₹2,999". */
  price: string;
  /** Optional formatted anchor shown struck-through, e.g. "₹5,999". */
  anchor?: string;
  /** Trailing note, e.g. "free shipping" or "from". */
  note?: string;
  /** Prefix qualifier shown before the price, e.g. "from". */
  prefix?: string;
  size?: "sm" | "md" | "lg";
  className?: string;
}

// lg stepped down to ~65% of its old scale (owner review): the headline leads, the price
// informs. sm (sticky bar) and md (checkout/go totals) are unchanged.
const SIZES: Record<NonNullable<PriceLockupProps["size"]>, string> = {
  sm: "text-2xl",
  md: "text-4xl",
  lg: "text-[2rem] sm:text-[2.5rem]",
};

export function PriceLockup({
  price,
  anchor,
  note,
  prefix,
  size = "md",
  className,
}: PriceLockupProps) {
  return (
    <div className={cn("flex flex-wrap items-baseline gap-x-3 gap-y-1", className)}>
      {prefix && (
        <span className="eyebrow not-italic normal-case tracking-normal text-text-muted">
          {prefix}
        </span>
      )}
      <span className={cn("price-lockup text-ink", SIZES[size])}>{price}</span>
      {anchor && (
        <span className={cn("price-strike", size === "lg" ? "text-lg sm:text-xl" : "text-lg")}>
          {anchor}
        </span>
      )}
      {note && <span className="eyebrow text-verify">{note}</span>}
    </div>
  );
}
