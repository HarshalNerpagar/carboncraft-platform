"use client";
// components/go/FaqDisclosure.tsx — shared FAQ disclosure primitive (used by /go LPs and
// /faq). Native <details>/<summary> for zero-JS openability + a11y; fires faq_open on the
// first open (plan/09 event map). Answers end in a next step — supplied as children.
import { useRef } from "react";
import { cn } from "@/lib/cn";
import { track } from "@/lib/analytics";

export interface FaqDisclosureProps {
  question: string;
  /** Pre-open the six blockers (plan/06). */
  defaultOpen?: boolean;
  /** Stable key for the faq_open event (defaults to the question text). */
  eventKey?: string;
  onDark?: boolean;
  children: React.ReactNode;
  className?: string;
}

export function FaqDisclosure({
  question,
  defaultOpen,
  eventKey,
  onDark,
  children,
  className,
}: FaqDisclosureProps) {
  const fired = useRef(false);
  return (
    <details
      open={defaultOpen}
      className={cn(
        "group border-b py-4",
        onDark ? "border-spotlight-border" : "border-steel-light",
        className,
      )}
      onToggle={(e) => {
        if ((e.currentTarget as HTMLDetailsElement).open && !fired.current) {
          fired.current = true;
          track({ name: "faq_open", q: eventKey ?? question });
        }
      }}
    >
      <summary
        className={cn(
          "flex cursor-pointer list-none items-center justify-between gap-4 text-left font-semibold",
          onDark ? "text-paper" : "text-ink",
        )}
      >
        <span>{question}</span>
        <span
          aria-hidden
          className={cn(
            "shrink-0 text-xl leading-none transition-transform group-open:rotate-45",
            onDark ? "text-spotlight-muted" : "text-text-muted",
          )}
        >
          +
        </span>
      </summary>
      <div
        className={cn(
          "mt-3 space-y-3 text-[0.95rem] leading-relaxed",
          onDark ? "text-spotlight-muted" : "text-text-muted",
        )}
      >
        {children}
      </div>
    </details>
  );
}
