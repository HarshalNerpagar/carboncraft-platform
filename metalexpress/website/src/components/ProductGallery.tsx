"use client";

import { useEffect } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { useSelection } from "./SelectionContext";
import { DESIGNS } from "@/lib/products";

export default function ProductGallery() {
  const { design, setDesignId } = useSelection();

  // Preload every design image up-front so switching is instant and always
  // shows the exact card (no placeholder flash between designs).
  useEffect(() => {
    DESIGNS.forEach((d) => {
      const img = new Image();
      img.src = d.image;
    });
  }, []);

  return (
    <div className="lg:sticky lg:top-24">
      {/* main stage / pedestal */}
      <div className="pedestal relative overflow-hidden rounded-[28px] border border-line px-6 pb-7 pt-12 sm:px-12 sm:pt-16">
        <div className="pointer-events-none absolute inset-x-0 bottom-0 h-24 bg-[linear-gradient(180deg,transparent,rgba(11,11,12,0.05))]" />

        <div className="relative mx-auto aspect-[1.5/1] w-full max-w-[440px]">
          <AnimatePresence mode="popLayout" initial={false}>
            <motion.img
              key={design.id}
              src={design.image}
              alt={`${design.name} metal card`}
              initial={{ opacity: 0, y: 14, scale: 0.97 }}
              animate={{ opacity: 1, y: 0, scale: 1 }}
              exit={{ opacity: 0, scale: 0.98 }}
              transition={{ duration: 0.45, ease: [0.22, 1, 0.36, 1] }}
              className="absolute inset-0 h-full w-full animate-floaty object-contain drop-shadow-[0_34px_48px_rgba(11,11,12,0.32)]"
            />
          </AnimatePresence>
          {/* cast shadow */}
          <div className="absolute -bottom-2 left-1/2 h-6 w-2/3 -translate-x-1/2 rounded-[50%] bg-ink/15 blur-xl" />
        </div>
      </div>

      {/* thumbnail picker */}
      <div className="no-scrollbar mt-3 flex gap-2.5 overflow-x-auto pb-1">
        {DESIGNS.map((d) => {
          const active = d.id === design.id;
          return (
            <button
              key={d.id}
              onClick={() => setDesignId(d.id)}
              aria-label={d.name}
              aria-pressed={active}
              className={`relative grid aspect-[1.5/1] w-[72px] shrink-0 place-items-center overflow-hidden rounded-2xl border bg-paper p-1.5 transition sm:w-[88px] ${
                active
                  ? "border-ink shadow-card"
                  : "border-line hover:border-line-strong"
              }`}
            >
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                src={d.image}
                alt={d.name}
                loading="lazy"
                className="h-full w-full object-contain"
              />
            </button>
          );
        })}
      </div>
    </div>
  );
}
