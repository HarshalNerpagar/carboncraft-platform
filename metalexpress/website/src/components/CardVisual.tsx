"use client";

import type { CardDesign } from "@/lib/products";

/**
 * CSS/SVG metal-card mock. Acts as the graceful placeholder anywhere a real
 * product photo isn't present yet. Styling keys off `variant`.
 */

const SURFACE: Record<CardDesign["variant"], string> = {
  black:
    "linear-gradient(135deg,#1c1c1f 0%,#0c0c0e 38%,#222226 60%,#0a0a0b 100%)",
  obsidian:
    "linear-gradient(135deg,#3a3a40 0%,#222226 40%,#3f3f47 62%,#1a1a1d 100%)",
  platinum:
    "linear-gradient(135deg,#dfe2e6 0%,#aab0b8 30%,#eef1f4 55%,#9aa0a8 80%,#cdd2d8 100%)",
  white:
    "linear-gradient(135deg,#ffffff 0%,#e8eaee 38%,#fbfcfd 60%,#dde0e5 100%)",
  green:
    "linear-gradient(135deg,#244e40 0%,#13332a 40%,#2b5a49 62%,#0f2a22 100%)",
  gold: "linear-gradient(135deg,#e6c878 0%,#b8902e 34%,#f0d98f 58%,#a87f25 82%,#d9b85f 100%)",
};

const isLight = (v: CardDesign["variant"]) =>
  v === "platinum" || v === "white" || v === "gold";

export default function CardVisual({
  design,
  className = "",
}: {
  design: CardDesign;
  className?: string;
}) {
  const light = isLight(design.variant);
  const fg = light ? "#1a1a1d" : "#e9e4d6";
  const sub = light ? "rgba(26,26,29,0.55)" : "rgba(233,228,214,0.55)";
  const foil = design.accent;

  return (
    <div
      className={`sheen-wrap relative aspect-[1.586/1] w-full rounded-2xl ${className}`}
      style={{
        background: SURFACE[design.variant],
        boxShadow:
          "0 30px 60px -24px rgba(10,10,10,0.45), inset 0 1px 0 rgba(255,255,255,0.18), inset 0 -1px 0 rgba(0,0,0,0.25)",
      }}
      aria-hidden
    >
      {/* brushed metal micro-texture */}
      <div
        className="pointer-events-none absolute inset-0 rounded-2xl opacity-[0.5]"
        style={{
          backgroundImage:
            "repeating-linear-gradient(115deg, rgba(255,255,255,0.05) 0px, rgba(255,255,255,0.05) 1px, transparent 1px, transparent 3px)",
        }}
      />

      {/* content */}
      <div className="absolute inset-0 flex flex-col justify-between p-[7%]">
        <div className="flex items-start justify-between">
          {/* chip */}
          <div
            className="h-[14%] w-[16%] rounded-[4px]"
            style={{
              background:
                "linear-gradient(135deg,#e8d9a8,#b89a52 45%,#f3e7be 60%,#9c7f3d)",
              boxShadow: "inset 0 0 0 1px rgba(0,0,0,0.25)",
            }}
          />
          <span
            className="font-mono text-[clamp(7px,1.4vw,11px)] uppercase tracking-[0.18em]"
            style={{ color: sub }}
          >
            {design.name}
          </span>
        </div>

        {/* centre emblem */}
        <div className="flex flex-1 items-center justify-center">
          <div
            className="flex h-[42%] w-[42%] max-w-[88px] items-center justify-center rounded-full"
            style={{ border: `1px solid ${foil}55` }}
          >
            <span
              className="font-display text-[clamp(14px,3vw,26px)] leading-none"
              style={{ color: foil }}
            >
              ME
            </span>
          </div>
        </div>

        <div className="flex items-end justify-between">
          <div className="flex flex-col gap-[3px]">
            <span
              className="font-mono text-[clamp(9px,1.7vw,13px)] tracking-[0.12em]"
              style={{ color: fg }}
            >
              C F FROST
            </span>
            <span
              className="font-mono text-[clamp(6px,1.1vw,9px)] uppercase tracking-[0.22em]"
              style={{ color: sub }}
            >
              {design.brandLabel}
            </span>
          </div>
          <span
            className="font-mono text-[clamp(6px,1.1vw,9px)] uppercase tracking-[0.2em]"
            style={{ color: sub }}
          >
            Member 09
          </span>
        </div>
      </div>
    </div>
  );
}
