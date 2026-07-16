"use client";
// components/product/AfterTransfer.tsx — Beat 4 of the v2 PDP (plan/06). ONE compact
// card that replaces the old three sections (WhatStillWorks + CardAnatomy + CompatCheck).
// Five slim rows: chip/ATM/swipe/online always carry over ✓. Tap-to-pay is dynamic and
// tracks the tier the shopper picked in ProductConfigurator (shared via pdp-state):
// classic → ✗ (not included), tapnpay → ✓ like the rest. One footer line states the
// engrave scope. Client component (reads the selection context).
import { CheckIcon, CrossIcon } from "@/components/ui";
import { usePdpSelection } from "./pdp-state";

/** The four capabilities that always carry over, rendered as verify ticks. */
const CARRY_OVER = ["Chip insert (POS)", "ATM", "Swipe", "Online payments"];

function Row({ children, label }: { children: React.ReactNode; label: string }) {
  return (
    <div className="flex min-h-[44px] items-center justify-between gap-4 border-b border-steel-light px-5 py-2.5">
      <span className="text-[15px] font-medium text-ink">{label}</span>
      {children}
    </div>
  );
}

function VerifyMark({ label }: { label: string }) {
  return (
    <span
      className="inline-flex items-center text-verify"
      aria-label={`${label}: works after transfer`}
    >
      <CheckIcon size={18} />
    </span>
  );
}

export function AfterTransfer() {
  const { tier } = usePdpSelection();
  const tapWorks = tier === "tapnpay";

  return (
    <div className="rounded-[var(--radius-card)] border border-steel-light bg-surface">
      {CARRY_OVER.map((label) => (
        <Row key={label} label={label}>
          <VerifyMark label={label} />
        </Row>
      ))}

      {/* Tap-to-pay follows the selected tier: TapNpay keeps it, Classic does not. */}
      <Row label="Tap-to-pay">
        {tapWorks ? (
          <VerifyMark label="Tap-to-pay" />
        ) : (
          <span
            className="inline-flex items-center text-error"
            aria-label="Tap-to-pay: not included on Classic"
          >
            <CrossIcon size={18} />
          </span>
        )}
      </Row>

      <p className="px-5 py-3.5 text-xs leading-relaxed text-text-muted">
        Every detail is engraved exactly as on your card: name, number and expiry
        on the front, CVV and the rest on the back.
      </p>
    </div>
  );
}
