"use client";

import { useState } from "react";
import { AnimatePresence, motion } from "framer-motion";
import { FAQS } from "@/lib/products";
import { ChevronDown, WhatsAppIcon } from "./Icons";
import Reveal from "./Reveal";

export default function FAQ() {
  // All collapsed by default.
  const [open, setOpen] = useState<number | null>(null);

  return (
    <section id="faq" className="mx-auto max-w-3xl px-5 py-16 sm:px-8 sm:py-24">
      <Reveal>
        <p className="eyebrow mb-2.5">Questions</p>
        <h2 className="display-tight mb-8 text-[clamp(2rem,8vw,3rem)]">
          Good to know
        </h2>
      </Reveal>

      <div className="border-t border-line">
        {FAQS.map((f, i) => {
          const isOpen = open === i;
          return (
            <div key={f.q} className="border-b border-line">
              <button
                onClick={() => setOpen(isOpen ? null : i)}
                aria-expanded={isOpen}
                className="flex w-full items-center justify-between gap-4 py-5 text-left"
              >
                <span className="text-[15px] font-medium tracking-tight text-ink sm:text-[17px]">
                  {f.q}
                </span>
                <span
                  className={`grid h-7 w-7 shrink-0 place-items-center rounded-full border transition-all duration-300 ${
                    isOpen
                      ? "rotate-180 border-ink bg-ink text-porcelain"
                      : "border-line text-graphite"
                  }`}
                >
                  <ChevronDown width={16} height={16} />
                </span>
              </button>
              <AnimatePresence initial={false}>
                {isOpen && (
                  <motion.div
                    initial={{ height: 0, opacity: 0 }}
                    animate={{ height: "auto", opacity: 1 }}
                    exit={{ height: 0, opacity: 0 }}
                    transition={{ duration: 0.35, ease: [0.22, 1, 0.36, 1] }}
                    className="overflow-hidden"
                  >
                    <p className="max-w-[62ch] pb-6 text-[15px] leading-relaxed text-slate">
                      {f.a}
                    </p>
                  </motion.div>
                )}
              </AnimatePresence>
            </div>
          );
        })}
      </div>

      {/* still have a question */}
      <Reveal className="mt-10 rounded-3xl border border-line bg-paper p-6 text-center shadow-card sm:p-8">
        <h3 className="text-lg font-semibold tracking-tight text-ink">
          Still have a question?
        </h3>
        <p className="mx-auto mt-1.5 max-w-sm text-[14px] leading-snug text-slate">
          Message us on WhatsApp — we&apos;re happy to help before you order.
        </p>
        <a
          href="https://wa.me/918999737017?text=Hi%20MetalExpress%2C%20I%20have%20a%20question%20before%20I%20order."
          target="_blank"
          rel="noopener noreferrer"
          className="mt-4 inline-flex items-center gap-2 rounded-full bg-ink px-6 py-3 text-sm font-semibold text-porcelain transition-colors hover:bg-graphite"
        >
          <WhatsAppIcon width={18} height={18} />
          Ask us anything
        </a>
      </Reveal>
    </section>
  );
}
