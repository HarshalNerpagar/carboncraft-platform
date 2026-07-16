// components/home/FinalCta.tsx — Block 8 closer. Short ink-deep block: restated offer +
// Reserve CTA (escape hatch beneath) + three small guarantee chips linking to /faq.
// No drops opt-in, no second WhatsApp entry. English only. Server component.
import Link from "next/link";
import { COPY, formatINR, PRICING, RE_TRANSFER_PRICE } from "@/lib/constants";
import { Button, ArrowRightIcon } from "@/components/ui";

const CHIPS = [
  "Chip-Safe",
  `Re-Transfer ${formatINR(RE_TRANSFER_PRICE)}`,
  "Tracked full-service",
];

export function FinalCta() {
  return (
    <section data-on-dark className="on-dark bg-ink-deep py-10 text-paper sm:py-16">
      <div className="mx-auto max-w-[1200px] px-4 sm:px-6">
        <h2 className="display display-h2 text-paper">Ready when you are.</h2>

        <div className="mt-5 flex flex-wrap items-baseline gap-x-3">
          <span className="eyebrow not-italic normal-case tracking-normal text-spotlight-muted">
            from
          </span>
          <span className="price-lockup text-[2rem] text-paper sm:text-[2.5rem]">
            {formatINR(PRICING.classic.self)}
          </span>
          <span className="price-strike text-lg text-spotlight-muted sm:text-xl">
            {formatINR(PRICING.classic.anchor)}
          </span>
        </div>

        <div className="mt-6">
          <Button href="/designs" variant="onDark">
            {COPY.ctaReserve}
            <ArrowRightIcon size={18} />
          </Button>
        </div>

        <p className="mt-3 max-w-md text-sm text-spotlight-muted">{COPY.escapeHatch}</p>

        <ul className="mt-6 flex flex-wrap gap-2">
          {CHIPS.map((c) => (
            <li key={c}>
              <Link
                href="/faq"
                className="inline-flex items-center rounded-[var(--radius-pill)] border border-spotlight-border px-3 py-1.5 text-xs font-semibold text-paper transition-colors hover:border-paper"
              >
                {c}
              </Link>
            </li>
          ))}
        </ul>
      </div>
    </section>
  );
}
