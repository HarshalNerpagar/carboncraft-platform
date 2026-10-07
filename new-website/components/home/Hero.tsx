"use client";
// components/home/Hero.tsx — Block 1 hero (compact, mobile-first). A rotating catalogue
// showcase (HeroShowcase) leads the first impression: each render's own baked shadow floats
// directly on the paper background, with no decorative panel (above the copy on mobile, right
// column on desktop, 55/45). Client only for the view_lp analytics ping.
import { useAdvanceOffer } from "@/components/advance/AdvanceOfferProvider";
import { offerDeposit } from "@/lib/advance-offer";
import { type Market, marketPath, formatAED, UAE_REGULAR_PRICE, UAE_PRICE } from "@/lib/market";
import { useEffect } from "react";
import { COPY, PRICING, formatINR } from "@/lib/constants";
import { track } from "@/lib/analytics";
import { Button, PriceLockup } from "@/components/ui";
import { HeroShowcase } from "./HeroShowcase";
import type { HomepageDesign } from "./featured-designs";

export function Hero({ designs, market = "IN" }: { designs: HomepageDesign[]; market?: Market }) {
  const advance = offerDeposit(useAdvanceOffer());
  useEffect(() => {
    track({ name: "view_lp", campaign: "home" });
  }, []);

  return (
    <section id="hero" className="mx-auto w-full max-w-[1200px] px-4 pb-6 pt-6 sm:px-6 sm:pb-8 sm:pt-10">
      <div className="grid items-center gap-2 md:grid-cols-[55fr_45fr] md:gap-10">
        {/* SHOWCASE — above title on mobile, right column on desktop */}
        <div className="order-1 md:order-2">
          <HeroShowcase slides={designs.map(d => ({...d, href: marketPath(d.href, market)}))} />
        </div>

        {/* COPY — no eyebrow: it duplicated the H1 word for word (owner review) */}
        <div className="order-2 flex flex-col md:order-1">
          <h1 className="display display-h1 text-ink">{COPY.heroH1}</h1>

          <p className="mt-4 max-w-md text-base text-text-muted sm:text-lg">{market === "AE" ? "Your existing card, hand-finished in metal. Transfer the chip yourself, at home. Shipping and import charges included for the UAE." : COPY.heroSub}</p>

          {market === "AE" ? <div className="mt-5"><PriceLockup prefix="from" price={formatAED(UAE_PRICE)} anchor={formatAED(UAE_REGULAR_PRICE)} size="lg" /></div> : (
            <div className="mt-5 max-w-md rounded-2xl border border-steel-light bg-surface px-5 py-4">
              <p className="text-sm font-medium text-text-muted">Make it yours. Start with</p>
              <p className="price-lockup mt-1 text-[2.5rem] leading-tight text-ink sm:text-[3rem]">{formatINR(advance)}</p>
              <p className="mt-2 text-sm text-ink">Classic cards from <strong>{formatINR(PRICING.classic.self)} total</strong>. Balance before dispatch.</p>
              <p className="mt-2 text-xs leading-relaxed text-text-muted">Classic catalogue orders with online balance payment. Advance refundable until engraving starts.</p>
            </div>
          )}

          {/* Dual-intent CTAs (owner review, CarbonCoSkins pattern): the two buyer
              paths side by side on ONE row at every width. */}
          <div className="mt-6 flex items-center gap-3">
            <Button
              href={marketPath("/designs", market)}
              variant="primary"
              className="flex-1 px-4 text-sm sm:w-auto sm:flex-none sm:px-6 sm:text-base"
            >
              {market === "AE" ? COPY.ctaPremade : "Choose your design"}
            </Button>
            <Button
              href={marketPath("/custom", market)}
              variant="secondary"
              className="flex-1 px-4 text-sm sm:w-auto sm:flex-none sm:px-6 sm:text-base"
            >
              {COPY.ctaDesignYourOwn}
            </Button>
          </div>
        </div>
      </div>
    </section>
  );
}
