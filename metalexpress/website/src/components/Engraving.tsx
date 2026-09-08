"use client";

import SmartImage from "./SmartImage";
import Reveal from "./Reveal";

/** "Your details, engraved exactly as provided" — uses the engraving explainer asset. */
export default function Engraving() {
  return (
    <section className="mx-auto max-w-shell px-5 py-4 sm:px-8">
      <Reveal>
        <div className="overflow-hidden rounded-[28px] border border-line bg-paper">
          <div className="px-6 pt-6 sm:px-8">
            <p className="eyebrow mb-2.5">Personalised</p>
            <h2 className="display-tight text-[clamp(1.7rem,7vw,2.4rem)]">
              Engraved exactly as you want it
            </h2>
            <p className="mt-2 max-w-md text-[14px] leading-snug text-slate">
              Your name, number and details — faithfully reproduced on metal,
              precisely as they appear on your existing card.
            </p>
          </div>
          <SmartImage
            src="/images/engraving.webp"
            alt="Your details engraved exactly as provided"
            className="mt-4 w-full"
            imgClassName="w-full h-auto block"
            fallback={<div className="aspect-[16/10] w-full bg-gradient-to-b from-mist to-fog" />}
          />
        </div>
      </Reveal>
    </section>
  );
}
