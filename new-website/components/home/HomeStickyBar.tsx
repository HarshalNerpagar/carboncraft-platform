"use client";
// components/home/HomeStickyBar.tsx — mobile sticky reserve bar. Appears after the hero
// scrolls off: "from ₹2,999 · Choose your design →". Mobile only (md:hidden). Uses the
// frozen StickyBar UI shell. Price from constants (never hardcoded).
import { useEffect, useState } from "react";
import Link from "next/link";
import { COPY, formatINR, PRICING } from "@/lib/constants";
import { StickyBar, Button } from "@/components/ui";

export function HomeStickyBar() {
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
        <Button href="/designs" variant="primary" className="px-5">
          {COPY.ctaChooseDesign}
        </Button>
      }
    >
      <Link href="/designs" className="flex items-baseline gap-1.5">
        <span className="eyebrow not-italic normal-case tracking-normal text-text-muted">from</span>
        <span className="price-lockup text-lg text-ink">{formatINR(PRICING.classic.self)}</span>
      </Link>
    </StickyBar>
  );
}
