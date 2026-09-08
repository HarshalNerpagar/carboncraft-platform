"use client";

import { GALLERY } from "@/lib/products";
import SmartImage from "./SmartImage";
import Reveal from "./Reveal";

export default function SocialProof() {
  return (
    <section className="mx-auto max-w-shell px-5 py-12 sm:px-8 sm:py-16">
      {/* concise heading */}
      <Reveal className="mb-6 flex flex-wrap items-end justify-between gap-x-4 gap-y-1">
        <h2 className="display-tight text-[clamp(1.7rem,6.5vw,2.6rem)]">
          Over 2,000 cards <span className="foil">reborn in metal</span>
        </h2>
        <p className="eyebrow">Trusted across India</p>
      </Reveal>

      {/* gallery first — sample images show fast */}
      <div className="columns-2 gap-3 sm:columns-3 sm:gap-4 [&>*]:mb-3 sm:[&>*]:mb-4">
        {GALLERY.map((src, i) => (
          <Reveal key={src} delay={(i % 3) * 0.05} className="break-inside-avoid">
            <div className="overflow-hidden rounded-2xl border border-line bg-mist shadow-card sm:rounded-3xl">
              <SmartImage
                src={src}
                alt="Converted metal card"
                className="w-full"
                imgClassName="w-full h-auto block transition duration-700 hover:scale-[1.03]"
                fallback={
                  <div className="aspect-[4/5] w-full bg-gradient-to-b from-mist to-fog" />
                }
              />
            </div>
          </Reveal>
        ))}
      </div>
    </section>
  );
}
