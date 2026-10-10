"use client";
// components/ui/Input.tsx — plan/07 input spec.
// Surface, 8px radius, label ALWAYS visible above (never placeholder-as-label).
// Focus = ink ring (global :focus-visible). Error = error border + icon + message line.
import { useId, type InputHTMLAttributes } from "react";
const cn = (...classes: (string | undefined | false)[]) => classes.filter(Boolean).join(" ");
import { AlertTriangleIcon } from "./PickupIcons";

export interface InputProps extends InputHTMLAttributes<HTMLInputElement> {
  label: string;
  /** Error message — presence switches the field to the error state. */
  error?: string;
  /** Small helper line under the field (hidden when an error shows). */
  hint?: string;
}

export function Input({
  label,
  error,
  hint,
  id,
  className,
  ...props
}: InputProps) {
  const generatedId = useId();
  const fieldId = id ?? generatedId;
  const describedBy = error
    ? `${fieldId}-error`
    : hint
      ? `${fieldId}-hint`
      : undefined;

  return (
    <div className="flex flex-col gap-1.5">
      <label htmlFor={fieldId} className="text-sm font-medium text-ink">
        {label}
      </label>
      <input
        id={fieldId}
        aria-invalid={error ? true : undefined}
        aria-describedby={describedBy}
        className={cn(
          "min-h-[44px] rounded-lg bg-paper px-3.5 text-base text-ink",
          "border placeholder:text-slate",
          error ? "border-orange-800" : "border-line",
          className,
        )}
        {...props}
      />
      {error ? (
        <p
          id={`${fieldId}-error`}
          className="flex items-center gap-1.5 text-sm text-orange-800"
        >
          <AlertTriangleIcon size={15} />
          {error}
        </p>
      ) : hint ? (
        <p id={`${fieldId}-hint`} className="text-sm text-graphite">
          {hint}
        </p>
      ) : null}
    </div>
  );
}
