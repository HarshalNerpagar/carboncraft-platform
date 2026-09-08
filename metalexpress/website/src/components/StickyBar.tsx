"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import { useSelection } from "./SelectionContext";
import { formatINR } from "@/lib/products";
import { ArrowRight } from "./Icons";

/** ₹1,000 advance (security deposit) to reserve an order, in paise. */
const ADVANCE_PAISE = 100_000;

/** Mobile-only sticky buy bar; appears after scrolling past the buy box. */
export default function StickyBar() {
  const { design, currentPrice } = useSelection();
  const router = useRouter();
  const [show, setShow] = useState(false);

  useEffect(() => {
    const onScroll = () => setShow(window.scrollY > 720);
    onScroll();
    window.addEventListener("scroll", onScroll, { passive: true });
    return () => window.removeEventListener("scroll", onScroll);
  }, []);

  return (
    <div
      className={`fixed inset-x-0 bottom-0 z-30 border-t border-line bg-porcelain/97 shadow-[0_-8px_24px_rgba(0,0,0,0.10)] backdrop-blur-xl backdrop-saturate-150 transition-transform duration-300 sm:hidden ${
        show ? "translate-y-0" : "translate-y-full"
      }`}
      style={{ paddingBottom: "env(safe-area-inset-bottom)" }}
    >
      <div className="flex items-center gap-3 px-4 py-3">
        <span className="grid h-11 w-16 shrink-0 place-items-center overflow-hidden rounded-lg border border-line bg-paper">
          {/* eslint-disable-next-line @next/next/no-img-element */}
          <img
            src={design.image}
            alt={design.name}
            className="h-full w-full object-contain p-1"
          />
        </span>
        <div className="min-w-0 flex-1">
          <p className="truncate text-[13px] font-semibold leading-tight">
            {design.name}
          </p>
          <p className="text-[12px] tabular text-graphite">
            Reserve for {formatINR(ADVANCE_PAISE)} · {formatINR(currentPrice)} total
          </p>
        </div>
        <button
          onClick={() => router.push("/checkout?plan=advance")}
          className="flex items-center gap-2 rounded-full bg-ink px-7 py-3 text-xs font-semibold uppercase tracking-[0.1em] text-porcelain transition active:translate-y-px"
        >
          Confirm
          <ArrowRight width={15} height={15} />
        </button>
      </div>
    </div>
  );
}
