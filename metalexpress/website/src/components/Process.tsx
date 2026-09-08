"use client";

import { useState } from "react";
import { PROCESS_TRACKS } from "@/lib/products";
import {
  CreditCardIcon,
  BoxIcon,
  ChipIcon,
  CheckIcon,
  SendIcon,
  TruckIcon,
  ArrowRight,
} from "./Icons";
import Reveal from "./Reveal";

/** Step icon-key → line icon. */
const STEP_ICONS = {
  card: CreditCardIcon,
  box: BoxIcon,
  chip: ChipIcon,
  check: CheckIcon,
  send: SendIcon,
  truck: TruckIcon,
} as const;

/**
 * Method-aware "How it works" — a toggle switches between the self-transfer
 * (recommended) and done-for-you journeys; the steps re-render per path.
 *
 * Text + icon only (no imagery). Rendered as a connected timeline so it reads
 * as a 1→2→3→4 order flow: a vertical rail on mobile, a horizontal rail through
 * the icon nodes on desktop.
 */
export default function Process() {
  const [activeId, setActiveId] = useState(PROCESS_TRACKS[0].id);
  const active =
    PROCESS_TRACKS.find((t) => t.id === activeId) ?? PROCESS_TRACKS[0];

  const NoteChip = ({ note }: { note: string }) => (
    <p className="mt-3 inline-flex items-center gap-1.5 rounded-full bg-mist px-2.5 py-1 text-[11.5px] font-medium text-graphite">
      <CheckIcon width={12} height={12} className="shrink-0 text-recommend" />
      {note}
    </p>
  );

  return (
    <section
      id="process"
      className="mx-auto max-w-shell px-5 py-16 sm:px-8 sm:py-24"
    >
      <Reveal className="mb-8 text-center sm:mb-10">
        <p className="eyebrow mb-3">The process</p>
        <h2 className="display-tight text-[clamp(1.9rem,7.5vw,2.8rem)]">
          How it works
        </h2>
        <p className="mx-auto mt-3 max-w-md text-[15px] leading-snug text-slate">
          Two ways to get your metal card. Most people choose self-transfer —
          it&apos;s faster, costs less, and your card never leaves you.
        </p>
      </Reveal>

      {/* method toggle */}
      <Reveal className="mb-3 flex justify-center">
        <div
          role="tablist"
          aria-label="Transfer method"
          className="inline-flex items-center gap-1 rounded-full border border-line bg-paper p-1 shadow-card"
        >
          {PROCESS_TRACKS.map((t) => {
            const on = t.id === activeId;
            return (
              <button
                key={t.id}
                type="button"
                role="tab"
                aria-selected={on}
                onClick={() => setActiveId(t.id)}
                className={
                  "relative rounded-full px-4 py-2.5 text-[13.5px] font-semibold transition-colors sm:px-6 sm:text-sm " +
                  (on
                    ? "bg-ink text-porcelain"
                    : "text-graphite hover:text-ink")
                }
              >
                {t.tab}
                {t.recommended && (
                  <span
                    aria-hidden
                    className={
                      "ml-2 inline-block h-1.5 w-1.5 rounded-full align-middle " +
                      (on ? "bg-porcelain/70" : "bg-recommend")
                    }
                  />
                )}
              </button>
            );
          })}
        </div>
      </Reveal>

      {/* status line — recommendation + promise + turnaround */}
      <div className="mb-12 flex flex-wrap items-center justify-center gap-x-2 gap-y-1.5 text-center text-[13px]">
        {active.recommended ? (
          <span className="inline-flex items-center gap-1.5 rounded-full bg-recommend-soft px-3 py-1 font-semibold text-recommend">
            <CheckIcon width={13} height={13} />
            Recommended
          </span>
        ) : (
          <span className="inline-flex items-center rounded-full bg-mist px-3 py-1 font-semibold text-graphite">
            Hands-off
          </span>
        )}
        <span className="text-slate">{active.promise}</span>
        <span className="hidden text-line-strong sm:inline">·</span>
        <span className="hidden font-medium text-graphite sm:inline">
          {active.duration}
        </span>
      </div>

      {/* steps — re-keyed by track so they re-animate on toggle */}
      <div key={active.id}>
        {/* MOBILE: vertical timeline */}
        <ol className="mx-auto max-w-md lg:hidden">
          {active.steps.map((step, i) => {
            const Icon = STEP_ICONS[step.icon];
            const last = i === active.steps.length - 1;
            return (
              <li key={step.title} className="flex gap-4">
                {/* rail + node */}
                <div className="flex flex-col items-center">
                  <span className="grid h-14 w-14 shrink-0 place-items-center rounded-full border border-line bg-paper shadow-card">
                    <Icon width={23} height={23} className="text-ink" />
                  </span>
                  {!last && (
                    <span className="my-1 w-px flex-1 bg-gradient-to-b from-line-strong to-line/0" />
                  )}
                </div>
                {/* content */}
                <Reveal delay={i * 0.05} className={last ? "pb-0 pt-1" : "pb-10 pt-1"}>
                  <p className="eyebrow mb-1">Step {i + 1}</p>
                  <h3 className="text-lg font-semibold tracking-tight text-ink">
                    {step.title}
                  </h3>
                  <p className="mt-1.5 max-w-sm text-[14px] leading-relaxed text-slate">
                    {step.body}
                  </p>
                  {step.note && <NoteChip note={step.note} />}
                </Reveal>
              </li>
            );
          })}
        </ol>

        {/* DESKTOP: horizontal stepper */}
        <div className="relative hidden lg:block">
          {/* rail running through the icon nodes */}
          <div
            aria-hidden
            className="absolute left-[12.5%] right-[12.5%] top-7 h-px bg-line-strong"
          />
          <ol className="grid grid-cols-4 gap-x-8">
            {active.steps.map((step, i) => {
              const Icon = STEP_ICONS[step.icon];
              return (
                <li key={step.title}>
                  <Reveal
                    delay={i * 0.06}
                    className="flex flex-col items-center text-center"
                  >
                    <span className="relative z-10 grid h-14 w-14 place-items-center rounded-full border border-line bg-paper shadow-card ring-4 ring-porcelain">
                      <Icon width={23} height={23} className="text-ink" />
                    </span>
                    <p className="eyebrow mb-1 mt-5">Step {i + 1}</p>
                    <h3 className="text-lg font-semibold tracking-tight text-ink">
                      {step.title}
                    </h3>
                    <p className="mx-auto mt-1.5 max-w-[15rem] text-[14px] leading-relaxed text-slate">
                      {step.body}
                    </p>
                    {step.note && <NoteChip note={step.note} />}
                  </Reveal>
                </li>
              );
            })}
          </ol>
        </div>
      </div>

      {/* CTA */}
      <Reveal className="mt-12 text-center">
        <a
          href="#product"
          className="inline-flex items-center gap-2 rounded-full bg-ink px-6 py-3 text-sm font-semibold text-porcelain transition-colors hover:bg-graphite"
        >
          Start your order
          <ArrowRight width={18} height={18} />
        </a>
        <p className="mt-2.5 text-[12.5px] text-slate">
          Choose your method at checkout — ₹1,000 to reserve.
        </p>
      </Reveal>
    </section>
  );
}
