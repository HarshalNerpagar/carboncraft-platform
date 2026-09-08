"use client";

import { useRouter } from "next/navigation";
import { useSelection } from "./SelectionContext";
import { TRANSFER_METHODS, formatINR } from "@/lib/products";
import { LockIcon, RefundIcon, ArrowRight } from "./Icons";

/** ₹1,000 advance (security deposit) to reserve an order, in paise. */
const ADVANCE_PAISE = 100_000;

export default function Configurator() {
  const { method, setMethodId, currentPrice } = useSelection();
  const router = useRouter();

  return (
    <div className="mt-7 flex flex-col gap-6">
      {/* TRANSFER METHOD — stacked option rows */}
      <div>
        <span className="eyebrow">Transfer method</span>
        <div className="mt-2.5 flex flex-col gap-2.5">
          {TRANSFER_METHODS.map((m) => {
            const active = m.id === method.id;
            return (
              <button
                key={m.id}
                onClick={() => setMethodId(m.id)}
                aria-pressed={active}
                className={`flex items-center gap-3.5 rounded-2xl border p-4 text-left transition ${
                  active
                    ? "border-ink bg-paper shadow-card"
                    : "border-line bg-paper/60 hover:border-line-strong"
                }`}
              >
                {/* radio */}
                <span
                  className={`grid h-5 w-5 shrink-0 place-items-center rounded-full border-2 transition ${
                    active ? "border-ink" : "border-line-strong"
                  }`}
                >
                  {active && <span className="h-2.5 w-2.5 rounded-full bg-ink" />}
                </span>

                {/* content */}
                <div className="min-w-0 flex-1">
                  <div className="flex items-center gap-2">
                    <span className="text-[15px] font-semibold leading-tight text-ink">
                      {m.name}
                    </span>
                    {m.recommended && (
                      <span className="shrink-0 rounded-full bg-recommend-soft px-2 py-0.5 text-[10px] font-bold uppercase tracking-wide text-recommend">
                        Recommended
                      </span>
                    )}
                  </div>
                  <p className="mt-0.5 text-[13px] leading-snug text-slate">
                    {m.blurb}
                  </p>
                </div>

                {/* price delta */}
                {m.surcharge < 0 && (
                  <span className="shrink-0 self-center text-[12px] font-semibold text-graphite">
                    Save {formatINR(Math.abs(m.surcharge))}
                  </span>
                )}
              </button>
            );
          })}
        </div>
      </div>

      {/* CONFIRM-ORDER CTA → checkout (₹1,000 advance pre-selected) */}
      <div className="flex flex-col gap-2">
        <button
          onClick={() => router.push("/checkout?plan=advance")}
          className="group flex items-center justify-between gap-3 rounded-full bg-ink px-7 py-4 text-porcelain transition hover:bg-graphite active:translate-y-px"
        >
          <span className="flex items-center gap-2.5 text-sm font-semibold uppercase tracking-[0.12em]">
            Confirm your order
            <ArrowRight
              width={17}
              height={17}
              className="transition group-hover:translate-x-0.5"
            />
          </span>
          <span className="text-base font-semibold tabular">{formatINR(ADVANCE_PAISE)}</span>
        </button>
        <p className="text-center text-[12px] text-slate">
          Pay just {formatINR(ADVANCE_PAISE)} to reserve · {formatINR(currentPrice)} total, balance before dispatch
        </p>
      </div>

      {/* SLIM TRUST STRIP */}
      <div className="flex flex-wrap items-center justify-center gap-x-5 gap-y-1.5 text-[12px] text-slate">
        <span className="inline-flex items-center gap-1.5">
          <LockIcon width={14} height={14} /> Secure Razorpay
        </span>
        <span className="inline-flex items-center gap-1.5">
          <RefundIcon width={14} height={14} /> 100% money-back
        </span>
        <span>Est. delivery {method.eta}</span>
      </div>
    </div>
  );
}
