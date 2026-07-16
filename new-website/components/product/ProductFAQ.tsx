"use client";
// components/product/ProductFAQ.tsx — Beat 5 of the v2 PDP (plan/06). FIVE self-contained
// questions, answers 2-3 lines, NO links (the old /trust deep-links were dead routes).
// The re-transfer price is computed from lib/constants. Pre-opened first item. Fires
// faq_open once per question.
import { useRef, useState } from "react";
import { RE_TRANSFER_PRICE, formatINR } from "@/lib/constants";
import { track } from "@/lib/analytics";
import { cn } from "@/lib/cn";

interface QA {
  q: string;
  a: string;
}

const QAS: QA[] = [
  {
    q: "Does my bank card fit?",
    a: "Almost every Indian debit and credit card fits. The chip is a standard size across banks.",
  },
  {
    q: "Is my card safe?",
    a: "With self-transfer your card never leaves your hands. The chip moves across on your table in about 10 minutes. We never ask for your PIN, OTP or bank login.",
  },
  {
    q: "What if the chip gets damaged?",
    a: "Very rare, about 1 in 100 transfers. Your bank replaces the card free, you send us the new one, and we do the full transfer for you, free. This is the Chip-Safe Guarantee.",
  },
  {
    q: "Will tap-to-pay work?",
    a: "Classic keeps insert, ATM, swipe and online payments. Tap does not carry over. TapNpay keeps tap too.",
  },
  {
    q: "What happens when my card expires?",
    a: `Your bank reissues the plastic and we move the new chip into your metal card for ${formatINR(
      RE_TRANSFER_PRICE,
    )}. We call it the Re-Transfer Promise.`,
  },
];

export function ProductFAQ() {
  const [open, setOpen] = useState<Record<number, boolean>>({ 0: true });
  const firedFor = useRef<Set<string>>(new Set());

  function toggle(i: number, q: string) {
    setOpen((prev) => {
      const next = { ...prev, [i]: !prev[i] };
      if (next[i] && !firedFor.current.has(q)) {
        firedFor.current.add(q);
        track({ name: "faq_open", q });
      }
      return next;
    });
  }

  return (
    <div className="divide-y divide-steel-light rounded-[var(--radius-card)] border border-steel-light bg-surface">
      {QAS.map((item, i) => (
        <div key={item.q}>
          <button
            type="button"
            aria-expanded={!!open[i]}
            onClick={() => toggle(i, item.q)}
            className="flex min-h-[56px] w-full items-center justify-between gap-3 px-5 py-4 text-left"
          >
            <span className="font-semibold text-ink">{item.q}</span>
            <span
              aria-hidden
              className={cn(
                "text-text-muted transition-transform duration-150",
                open[i] && "rotate-180",
              )}
            >
              ▾
            </span>
          </button>
          {open[i] && (
            <p className="px-5 pb-5 text-sm leading-relaxed text-text-muted">{item.a}</p>
          )}
        </div>
      ))}
    </div>
  );
}
