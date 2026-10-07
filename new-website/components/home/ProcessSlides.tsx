"use client";
// components/home/ProcessSlides.tsx — the home process story in the CarbonCoSkins slide idiom,
// recoloured for OUR light theme and living inside the white panel from HowItWorks. Mobile
// shows ONE typographic slide per view (native scroll-snap, swipeable): a "Step N" label and
// the step in large ink type, no card boxes, no ghost numerals, no 01/04 markers — open space
// with big text. A left-aligned dash row (active = long ink dash, inactive = small steel
// squares) is synced to the scroll via IntersectionObserver and is tappable. md+ drops the
// slider for a quiet 4-column row. The Self-transfer / Full-service toggle swaps the whole
// deck. English only, no em dashes.
import { useAdvanceOffer } from "@/components/advance/AdvanceOfferProvider";
import { offerDeposit } from "@/lib/advance-offer";
import { type Market, marketPath, UAE_ADVANCE, formatAED } from "@/lib/market";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { cn } from "@/lib/cn";
import { depositFor, formatINR, SELF_TRANSFER_VIDEO } from "@/lib/constants";
import { VideoPoster } from "@/components/ui/VideoPoster";
import { track } from "@/lib/analytics";
import type { Method } from "@/lib/types";

interface Step {
  title: string;
  line: string;
}

// Step 1 is shared by both decks. The reserve amount is read from constants, never hardcoded.
const ORDER_STEP: Step = {
  title: "Order your design",
  line: `Pick a design and pay ${formatINR(depositFor("classic"))} to book it. Fully refundable if you change your mind.`,
};

const STEPS: Record<Method, Step[]> = {
  self: [
    ORDER_STEP,
    {
      title: "We craft your metal card",
      line: "We engrave your design on solid metal and ship it to you with a small transfer kit.",
    },
    {
      title: "Your kit arrives in 2 to 4 days",
      line: "Inside: your metal card, simple tools and a step by step video.",
    },
    {
      title: "Move your chip in 10 minutes",
      line: "Pop the chip out of your old card, press it into the metal one, done. Your bank card is now metal.",
    },
  ],
  full: [
    ORDER_STEP,
    {
      title: "Send us your card",
      line: "Freeze it in your bank app first. Courier it to us, or take doorstep pickup and we collect it from your home.",
    },
    {
      title: "We move your chip in our workshop",
      line: "Your chip goes into the new metal card. Everything keeps working like before.",
    },
    {
      title: "Both cards come back to you",
      line: "Your new metal card and your old plastic one, tracked to your door, in 7 to 10 days.",
    },
  ],
};

const FLOW_LINE: Record<Method, string> = {
  self: "Your card never leaves your hands.",
  full: "We handle everything, tracked door to door.",
};

// Deck-aware trust pill (was a static "Zero days without your card." in HowItWorks).
// True only for self-transfer; the full-service deck states its own honest promise.
const PILL: Record<Method, string> = {
  self: "Zero days without your card.",
  full: "Tracked door to door, both ways.",
};

export function ProcessSlides({ market = "IN" }: { market?: Market } = {}) {
  const advance = offerDeposit(useAdvanceOffer());
  const scroller = useRef<HTMLDivElement>(null);
  const cards = useRef<(HTMLElement | null)[]>([]);
  const reduced = useRef(false);
  const [active, setActive] = useState(0);
  const [flow, setFlow] = useState<Method>("self");
  const steps = market === "AE" ? [
    {...ORDER_STEP, line: `Pick a design and pay ${formatAED(UAE_ADVANCE)} to book it. Fully refundable until engraving starts.`},
    STEPS.self[1],
    {...STEPS.self[2], title: "Your kit arrives in 6 to 8 days", line: `${STEPS.self[2].line} Delivered via FedEx or DHL.`},
    STEPS.self[3],
  ] : [{title:"Book your design", line:`Choose a Classic catalogue design and book with ${formatINR(advance)}. Card total from ₹2,999; balance online before dispatch. Refundable until engraving starts.`}, ...STEPS[flow].slice(1)];

  // Switching the method swaps the deck: jump back to slide 1 so the story restarts.
  const selectFlow = (f: Method) => {
    if (f === flow) return;
    setFlow(f);
    setActive(0);
    scroller.current?.scrollTo({ left: 0, behavior: "auto" });
    track({ name: "method_selected", method: f, surface: "home" });
  };

  // Sync dashes to the scrolled slide with IntersectionObserver: a zero-width band down the
  // scroller centre marks whichever slide is crossing it as active. Passive, no scroll math.
  useEffect(() => {
    reduced.current = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    const root = scroller.current;
    if (!root) return;
    const io = new IntersectionObserver(
      (entries) => {
        for (const e of entries) {
          if (e.isIntersecting) {
            const i = cards.current.indexOf(e.target as HTMLElement);
            if (i >= 0) setActive(i);
          }
        }
      },
      { root, rootMargin: "0px -49% 0px -49%", threshold: 0 },
    );
    for (const c of cards.current) if (c) io.observe(c);
    return () => io.disconnect();
    // Re-observe when the deck swaps: the keyed slides are new DOM nodes.
  }, [flow]);

  // Tap a dash: bring its slide into view. behavior respects prefers-reduced-motion.
  const goTo = (i: number) => {
    cards.current[i]?.scrollIntoView({
      behavior: reduced.current ? "auto" : "smooth",
      inline: "start",
      block: "nearest",
    });
  };

  return (
    <div className="mt-6 sm:mt-8">
      {/* Method toggle (light): the existing ink-pill idiom; self is default + recommended
          (verify-green dot). The muted line states the one thing that changes. */}
      <div className="mb-8 flex flex-wrap items-center gap-x-4 gap-y-2">
        <div
          role="group"
          aria-label="Choose your transfer method"
          className="flex gap-1 rounded-[var(--radius-pill)] border border-steel-light bg-surface p-1"
        >
          {(
            [
              { m: "self" as Method, label: "Self-transfer", recommended: true },
              { m: "full" as Method, label: "Full-service", recommended: false },
            ]
          ).filter(opt => market !== "AE" || opt.m === "self").map((opt) => {
            const on = flow === opt.m;
            return (
              <button
                key={opt.m}
                type="button"
                aria-pressed={on}
                onClick={() => selectFlow(opt.m)}
                className={cn(
                  "inline-flex min-h-[40px] items-center gap-1.5 whitespace-nowrap rounded-[var(--radius-pill)] px-4 text-sm font-semibold transition-colors duration-150",
                  on ? "bg-ink text-paper" : "text-ink hover:bg-ink/[0.05]",
                )}
              >
                {opt.label}
                {opt.recommended && (
                  <>
                    <span aria-hidden className="inline-block h-1.5 w-1.5 rounded-full bg-verify" />
                    <span className="sr-only">(recommended)</span>
                  </>
                )}
              </button>
            );
          })}
        </div>
        <p className="text-sm text-text-muted">{FLOW_LINE[flow]}</p>
      </div>

      {/* Mobile: one full-width typographic slide per view, native scroll-snap. Scrollbar
          hidden; swipe moves exactly one slide. */}
      <div
        ref={scroller}
        className="flex snap-x snap-mandatory overflow-x-auto scroll-smooth pb-1 [-ms-overflow-style:none] [scrollbar-width:none] [&::-webkit-scrollbar]:hidden md:hidden"
      >
        {steps.map((s, i) => (
          <div
            key={`${flow}-${s.title}`}
            ref={(el) => {
              cards.current[i] = el;
            }}
            className="flex min-h-[160px] w-full min-w-full shrink-0 snap-start flex-col justify-start"
          >
            <p className="text-sm font-semibold text-text-muted">Step {i + 1}</p>
            <h3 className="display mt-4 text-2xl leading-[1.12] text-ink" style={{ fontWeight: 620 }}>
              {s.title}
            </h3>
            <p className="mt-4 max-w-[34ch] text-base leading-relaxed text-text-muted">{s.line}</p>
          </div>
        ))}
      </div>

      {/* Progress dashes (mobile) — CCS idiom: the active step is a long paper dash, the rest
          small squares. Left-aligned, tappable, synced to the scrolled slide. */}
      <div role="tablist" aria-label="Process steps" className="mt-6 flex items-center gap-2.5 md:hidden">
        {steps.map((s, i) => {
          const on = i === active;
          return (
            <button
              key={s.title}
              type="button"
              role="tab"
              aria-selected={on}
              aria-label={`Step ${i + 1}: ${s.title}`}
              onClick={() => goTo(i)}
              className="group grid place-items-center py-2"
            >
              <span
                className={cn(
                  "block transition-all duration-300 motion-reduce:transition-none",
                  on
                    ? "h-[3px] w-8 rounded-full bg-ink"
                    : "h-1.5 w-1.5 rounded-[1px] bg-steel group-hover:bg-text-muted",
                )}
              />
            </button>
          );
        })}
      </div>

      {/* md+: quiet 4-column row, no slider, no dashes. */}
      <div className="hidden md:grid md:grid-cols-4 md:gap-8">
        {steps.map((s, i) => (
          <div key={`grid-${flow}-${s.title}`}>
            <p className="text-sm font-semibold text-text-muted">Step {i + 1}</p>
            <h3 className="display mt-3 text-xl leading-[1.12] text-ink" style={{ fontWeight: 620 }}>
              {s.title}
            </h3>
            <p className="mt-3 text-sm leading-relaxed text-text-muted">{s.line}</p>
          </div>
        ))}
      </div>

      {/* Trust pill + walkthrough link. The pill is deck-aware: it lives here (not in the
          server shell) so it can read the toggle and never overstate the full-service case. */}
      <div className="mt-10 flex flex-wrap items-center gap-4">
        <span className="inline-flex items-center rounded-[var(--radius-pill)] bg-warning-bg px-3 py-1.5 text-sm font-semibold text-ink">
          {PILL[flow]}
        </span>
        {flow === "self" && (
          <VideoPoster
            variant="link"
            href={SELF_TRANSFER_VIDEO.url}
            source={SELF_TRANSFER_VIDEO.source}
            poster={SELF_TRANSFER_VIDEO.poster}
            alt="Placing a gold chip into a matte black CarbonCraft metal card with tweezers"
            label="Watch self-transfer · 95 sec"
            videoId={SELF_TRANSFER_VIDEO.id}
            context="home_self_transfer"
          />
        )}
        <Link href={marketPath("/how-it-works", market)} className="link text-sm font-semibold text-ink">
          Full walkthrough →
        </Link>
      </div>
    </div>
  );
}
