// components/home/HowItWorks.tsx — the home process story in the CarbonCoSkins slide idiom,
// recoloured for OUR light theme (owner: we take CCS's ELEMENTS, not their dark theme). The
// old version blended into the paper hero; the fix is a PANEL, not a dark band — the whole
// section sits inside one crisp white card (bg-surface) with a hairline edge on the off-white
// paper page, which reads clearly separated from the hero while staying light. The scroller +
// synced dashes live in the ProcessSlides client island. English only, no em dashes.
import { type Market } from "@/lib/market";
import { ProcessSlides } from "./ProcessSlides";

export function HowItWorks({ market = "IN" }: { market?: Market } = {}) {
  return (
    <section id="how-it-works" className="scroll-mt-20 py-10 sm:py-16">
      <div className="mx-4 rounded-[var(--radius-card)] border border-steel-light bg-surface px-5 py-8 shadow-feather sm:mx-auto sm:max-w-[1200px] sm:px-10 sm:py-12">
        {/* Eyebrow — laser-ink is amber's LIGHT-ground variant (bright laser is dark-only). */}
        <p className="font-mono text-xs font-medium uppercase tracking-[0.22em] text-laser-ink">
          The process
        </p>
        <h2 className="display display-h2 mt-3 max-w-[16ch] text-ink">
          How your card becomes metal
        </h2>

        <ProcessSlides market={market} />
      </div>
    </section>
  );
}
