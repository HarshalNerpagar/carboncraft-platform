"use client";
// components/home/HomeStickyBar.tsx — mobile sticky reserve bar. Appears after the hero
// scrolls off: "from ₹2,999 · Choose your design →". Mobile only (md:hidden). Uses the
// frozen StickyBar UI shell. Price from constants (never hardcoded).
import { useAdvanceOffer } from "@/components/advance/AdvanceOfferProvider";
import { offerDeposit } from "@/lib/advance-offer";
import { type Market, marketPath, formatAED, UAE_PRICE } from "@/lib/market";
import { useEffect, useState } from "react";
import Link from "next/link";
import { COPY, formatINR } from "@/lib/constants";
import { StickyBar, Button } from "@/components/ui";

export function HomeStickyBar({ market = "IN" }: { market?: Market } = {}) {
  const advance = offerDeposit(useAdvanceOffer());
  const [visible, setVisible] = useState(false);

  useEffect(() => {
    const hero = document.getElementById("hero");
    if (!hero || !("IntersectionObserver" in window)) return;
    const io = new IntersectionObserver(
      ([entry]) => {
        setVisible(!entry.isIntersecting && entry.boundingClientRect.top < 0);
      },
      { threshold: 0 },
    );
    io.observe(hero);
    return () => io.disconnect();
  }, []);

  return (
    <StickyBar
      hidden={!visible}
      className="md:hidden"
      action={
        <Button href={marketPath("/designs", market)} variant="primary" className="px-5">
          {COPY.ctaChooseDesign}
        </Button>
      }
    >
      <Link href={marketPath("/designs", market)} className="flex items-baseline gap-1.5">
        <span className="eyebrow not-italic normal-case tracking-normal text-text-muted">{market === "AE" ? "from" : "Book with"}</span>
        <span className="price-lockup text-lg text-ink">{market === "AE" ? formatAED(UAE_PRICE) : formatINR(advance)}</span>
      </Link>
    </StickyBar>
  );
}
