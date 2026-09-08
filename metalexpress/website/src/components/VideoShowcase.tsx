"use client";

import Reveal from "./Reveal";

/**
 * Single premium showcase video (16:9). Autoplays muted + looped; a poster frame
 * shows instantly while it buffers. Full-width on mobile, framed within the shell
 * on desktop.
 */
export default function VideoShowcase() {
  return (
    <section className="overflow-hidden border-y border-line bg-mist/50 py-16 sm:py-24">
      <div className="mx-auto max-w-shell px-5 sm:px-8">
        <Reveal className="mb-8">
          <p className="eyebrow mb-2.5">See it in motion</p>
          <h2 className="display-tight text-[clamp(2rem,8vw,3rem)]">
            Redefine your wallet
          </h2>
        </Reveal>

        <Reveal>
          <div className="relative overflow-hidden rounded-3xl border border-line bg-paper shadow-card">
            <video
              className="block aspect-video w-full object-cover"
              src="/videos/amex-showcase.mp4"
              poster="/videos/amex-showcase.jpg"
              autoPlay
              muted
              loop
              playsInline
              preload="metadata"
            />
          </div>
        </Reveal>
      </div>
    </section>
  );
}
