"use client";
// components/ui/MethodRadioCard.tsx — THE most important control on the site (plan/07).
// Surface card, 1px steel-light border. Selected = 2px ink border + verify ✓ +
// RECOMMENDED mono chip + price line. Controlled client component: parent owns
// selection state via `selected`/`onSelect`; renders a real radio for a11y.
import { cn } from "@/lib/cn";
import { Chip } from "./Chip";
import { CheckIcon } from "./icons";

export interface MethodRadioCardProps {
  /** Radio group name — shared across the options. */
  name: string;
  value: string;
  label: string;
  /** Second line, e.g. "your card never leaves your hands · 2–4 days". */
  subline: string;
  /** Formatted price line, e.g. "₹2,999" (from lib/constants formatINR). Omit to render
   *  a price-less card (e.g. checkout plan options where every choice pays the same now). */
  price?: string;
  /** Optional price-delta note reserved by the spec, e.g. "same price". */
  priceNote?: string;
  /** Savings note under the price, verify-green, e.g. "Save ₹500" (owner 2026-07-16:
   *  savings framing lives on the cheaper option; never show "+₹500" on the dearer one). */
  savings?: string;
  /** Show the RECOMMENDED mono chip. */
  recommended?: boolean;
  selected?: boolean;
  disabled?: boolean;
  onSelect?: (value: string) => void;
  id?: string;
}

export function MethodRadioCard({
  name,
  value,
  label,
  subline,
  price,
  priceNote,
  savings,
  recommended,
  selected,
  disabled,
  onSelect,
  id,
}: MethodRadioCardProps) {
  const fieldId = id ?? `${name}-${value}`;
  return (
    <label
      htmlFor={fieldId}
      aria-disabled={disabled || undefined}
      className={cn(
        "relative flex cursor-pointer gap-3 rounded-[var(--radius-card)] bg-surface p-4 sm:p-5 shadow-feather",
        "transition-[border-color,box-shadow] duration-150",
        // Keyboard focus lands on the sr-only radio; surface a visible ring on the
        // card so keyboard users can SEE which option is focused (matches the global
        // :focus-visible ink ring in app/globals.css).
        "has-[:focus-visible]:ring-2 has-[:focus-visible]:ring-ink has-[:focus-visible]:ring-offset-2 has-[:focus-visible]:ring-offset-paper",
        selected ? "border-2 border-ink" : "border border-steel-light hover:border-steel",
        disabled && "cursor-not-allowed opacity-55",
      )}
    >
      {/* Real radio for keyboard + form semantics; visually replaced by the tick. */}
      <input
        type="radio"
        id={fieldId}
        name={name}
        value={value}
        checked={selected}
        disabled={disabled}
        onChange={() => onSelect?.(value)}
        className="sr-only"
      />
      <span
        aria-hidden
        className={cn(
          "mt-0.5 flex h-6 w-6 shrink-0 items-center justify-center rounded-full border",
          selected ? "border-ink bg-ink text-paper" : "border-steel text-transparent",
        )}
      >
        <CheckIcon size={16} />
      </span>

      <span className="flex-1">
        <span className="flex flex-wrap items-center gap-2">
          <span className="font-semibold text-ink">{label}</span>
          {recommended && (
            <Chip variant="verify" noIcon className="uppercase tracking-[0.06em] font-mono">
              Recommended
            </Chip>
          )}
        </span>
        <span className="mt-1 block text-sm text-text-muted">{subline}</span>
      </span>

      {price && (
        <span className="flex flex-col items-end text-right">
          <span className="price-lockup text-lg text-ink">{price}</span>
          {priceNote && (
            <span className="mt-0.5 text-xs text-text-muted">{priceNote}</span>
          )}
          {savings && (
            <span className="mt-0.5 text-xs font-medium text-verify">
              {savings}
            </span>
          )}
        </span>
      )}
    </label>
  );
}
