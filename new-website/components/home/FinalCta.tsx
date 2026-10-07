"use client";
import { useAdvanceOffer } from "@/components/advance/AdvanceOfferProvider";
import { offerDeposit } from "@/lib/advance-offer";
// components/home/FinalCta.tsx — Block 8 closer. Short ink-deep block: restated offer +
// Reserve CTA (escape hatch beneath) + three small guarantee chips linking to /faq.
// No drops opt-in, no second WhatsApp entry. English only. Server component.
import { type Market, marketPath, formatAED, UAE_REGULAR_PRICE, UAE_PRICE, UAE_ADVANCE } from "@/lib/market";
import Link from "next/link";
import { formatINR, PRICING, RE_TRANSFER_PRICE } from "@/lib/constants";
import { Button, ArrowRightIcon } from "@/components/ui";

const CHIPS = [
  "Chip-Safe",
  `Re-Transfer ${formatINR(RE_TRANSFER_PRICE)}`,
  "Tracked full-service",
];

export function FinalCta({ market = "IN" }: { market?: Market } = {}) {
  const advance = offerDeposit(useAdvanceOffer());
  return (
    <section data-on-dark className="on-dark bg-ink-deep py-10 text-paper sm:py-16">
      <div className="mx-auto max-w-[1200px] px-4 sm:px-6">
        <h2 className="display display-h2 text-paper">Ready when you are.</h2>

        <div className="mt-5 flex flex-wrap items-baseline gap-x-3">
          <span className="eyebrow not-italic normal-case tracking-normal text-spotlight-muted">
            from
          </span>
          <span className="price-lockup text-[2rem] text-paper sm:text-[2.5rem]">
            {market === "AE" ? formatAED(UAE_PRICE) : formatINR(PRICING.classic.self)}
          </span>
          {<span className="price-strike text-lg text-spotlight-muted sm:text-xl">
            {market === "AE" ? formatAED(UAE_REGULAR_PRICE) : formatINR(PRICING.classic.anchor)}
          </span>}
        </div>

        <div className="mt-6">
          <Button href={marketPath("/designs", market)} variant="onDark">
            {market === "AE" ? `Reserve yours from ${formatAED(UAE_ADVANCE)}` : `Choose your design · Start with ${formatINR(advance)}`}
            <ArrowRightIcon size={18} />
          </Button>
        </div>

        <p className="mt-3 max-w-md text-sm text-spotlight-muted">{market === "AE" ? "Refundable until engraving starts · Secured by Razorpay" : "Classic catalogue bookings with online balance payment · Advance refundable until engraving starts · Secured by Razorpay"}</p>

        <ul className="mt-6 flex flex-wrap gap-2">
          {(market === "AE" ? ["Self-transfer kit", "Shipping included", "Import charges included"] : CHIPS).map((c) => (
            <li key={c}>
              <Link
                href={marketPath("/faq", market)}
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
