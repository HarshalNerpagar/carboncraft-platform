"use client";
// components/ui/TierSelector.tsx — Classic vs TapNpay (plan/04 buy box, plan/07).
// Anchor strikethrough + one-line honest diff (tap ✓/✗). Presentational/controlled:
// values come from lib/constants PRICING; this never invents a number.
import { cn } from "@/lib/cn";
import type { Tier } from "@/lib/types";
import { CheckIcon } from "./icons";

export interface TierOption {
  tier: Tier;
  name: string;
  /** Formatted headline price, e.g. "₹2,999". */
  price: string;
  /** Formatted anchor MRP, struck through, e.g. "₹5,999". */
  anchor: string;
  /** One-line diff, e.g. "Tap-to-pay ✗ — insert · ATM · online all work". */
  diff: string;
  tap: "yes" | "no";
}

export interface TierSelectorProps {
  options: TierOption[];
  value: Tier;
  onSelect?: (tier: Tier) => void;
  name?: string;
}

export function TierSelector({
  options,
  value,
  onSelect,
  name = "tier",
}: TierSelectorProps) {
  return (
    <div
      role="radiogroup"
      aria-label="Choose your metal card tier"
      className="grid gap-3 sm:grid-cols-2"
    >
      {options.map((opt) => {
        const selected = opt.tier === value;
        const fieldId = `${name}-${opt.tier}`;
        return (
          <label
            key={opt.tier}
            htmlFor={fieldId}
            className={cn(
              "flex cursor-pointer flex-col gap-2 rounded-[var(--radius-card)] bg-surface p-4 sm:p-5 shadow-feather",
              "transition-[border-color] duration-150",
              selected ? "border-2 border-ink" : "border border-steel-light hover:border-steel",
            )}
          >
            <input
              type="radio"
              id={fieldId}
              name={name}
              value={opt.tier}
              checked={selected}
              onChange={() => onSelect?.(opt.tier)}
              className="sr-only"
            />
            <div className="flex items-center justify-between">
              <span className="font-semibold text-ink">{opt.name}</span>
              {selected && (
                <span className="flex h-5 w-5 items-center justify-center rounded-full bg-ink text-paper">
                  <CheckIcon size={13} />
                </span>
              )}
            </div>
            <div className="flex items-baseline gap-2">
              <span className="price-lockup text-2xl text-ink">{opt.price}</span>
              <span className="price-strike text-sm">{opt.anchor}</span>
            </div>
            <p className="text-sm text-text-muted">{opt.diff}</p>
          </label>
        );
      })}
    </div>
  );
}
