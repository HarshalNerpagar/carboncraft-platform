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

const UAE_QAS: QA[] = [
  { q: "Does my bank card fit?", a: "Chip and card compatibility must be checked before ordering. This is a metal body for your existing bank card, not a new bank account." },
  { q: "Is my card safe?", a: "With self-transfer your bank card stays with you. Use the supplied kit and video to transfer the chip. Never share your PIN, OTP or bank login." },
  { q: "What if I need help with the transfer?", a: "Contact us before attempting the transfer if you are unsure. We provide the transfer instructions and support. Full-service transfer is available in India only." },
  { q: "Will tap-to-pay work?", a: "Physical tap-to-pay does not carry over to the Classic metal card. The UAE offer is Classic self-transfer only." },
  { q: "How do payment and shipping work?", a: "AED 349 total: AED 49 advance and AED 300 before dispatch. Shipping and import charges are included. The advance is refundable until engraving starts." },
];

export function ProductFAQ({ market = "IN" }: { market?: "IN" | "AE" }) {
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
      {(market === "AE" ? UAE_QAS : QAS).map((item, i) => (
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
