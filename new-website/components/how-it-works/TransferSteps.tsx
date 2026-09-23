"use client";
// components/how-it-works/TransferSteps.tsx — steps 3 to 5 of the /how-it-works page, switched
// by the Self-transfer / Full-service toggle (same dark idiom as the home band). Client only
// for the toggle state. Amounts come from constants, never hardcoded. English only, no em dashes.
import { useState } from "react";
import { cn } from "@/lib/cn";
import { formatINR, PICKUP_FEE, SELF_TRANSFER_VIDEO } from "@/lib/constants";
import type { Method } from "@/lib/types";
import { VideoPoster } from "@/components/ui";
import { StepBox } from "./StepBox";

interface Step {
  title: string;
  body: string;
}

const STEPS: Record<Method, Step[]> = {
  self: [
    {
      title: "We craft and ship your kit",
      body: "We engrave your metal card and dispatch it within 24 hours.",
    },
    {
      title: "Your kit arrives in 2 to 4 days",
      body: "Your metal card, simple tools and a step by step video.",
    },
    {
      title: "Move your chip in 10 minutes",
      body: "Pop the chip out of your old card and press it into the metal one. Done.",
    },
  ],
  full: [
    {
      title: "Send us your card",
      body: `Freeze it in your bank app first. Courier it to us, or take doorstep pickup for ${formatINR(PICKUP_FEE)} and we collect it.`,
    },
    {
      title: "We transfer in our workshop",
      body: "We start on your design right away and move your chip the day your card arrives.",
    },
    {
      title: "Both cards come back",
      body: "Your new metal card and your old plastic one, tracked to your door, in 7 to 10 days.",
    },
  ],
};

const FLOW_LINE: Record<Method, string> = {
  self: "Your card never leaves your table.",
  full: "We handle everything, tracked door to door.",
};

export function TransferSteps({ market = "IN" }: { market?: "IN" | "AE" }) {
  const [flow, setFlow] = useState<Method>("self");
  const steps = market === "AE" ? [
    {title:"We craft your metal card",body:"We confirm your design and engrave your card. Pay AED 300 before dispatch."},
    {title:"Your self-transfer kit ships to the UAE",body:"Your card, tools and instructions arrive together. We confirm the delivery estimate with your order."},
    STEPS.self[2],
  ] : STEPS[flow];

  return (
    <div>
      {market === "AE" && <p className="mb-3 text-sm text-text-muted">Full-service is available only to customers in India. UAE orders use self-transfer.</p>}
      <div className="mb-3 flex flex-wrap items-center gap-x-4 gap-y-2 sm:mb-4">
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
          ).filter((opt) => market !== "AE" || opt.m === "self").map((opt) => {
            const on = flow === opt.m;
            return (
              <button
                key={opt.m}
                type="button"
                aria-pressed={on}
                onClick={() => setFlow(opt.m)}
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

      <div className="space-y-3 sm:space-y-4">
        {steps.map((s, i) => (
          <StepBox key={`${flow}-${s.title}`} n={i + 3} title={s.title}>
            {s.body}
          </StepBox>
        ))}

        {/* The "step by step video" the self-transfer kit references — see the whole chip
            move done in one short clip before you try it. Loads only when opened. */}
        {flow === "self" && (
          <div className="rounded-[var(--radius-card)] border border-steel-light bg-surface p-4 shadow-feather sm:p-5">
            <VideoPoster
              href={SELF_TRANSFER_VIDEO.url}
              source={SELF_TRANSFER_VIDEO.source}
              poster={SELF_TRANSFER_VIDEO.poster}
              alt="Placing a gold chip into a matte black CarbonCraft metal card with tweezers"
              label={SELF_TRANSFER_VIDEO.title}
              videoId={SELF_TRANSFER_VIDEO.id}
              context="how_it_works_self"
            />
            <p className="mt-3 text-sm text-text-muted">
              Watch the full self-transfer in this 95-second tutorial. Pause and replay each step.
            </p>
          </div>
        )}
      </div>
    </div>
  );
}
