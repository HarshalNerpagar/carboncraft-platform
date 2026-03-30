"use client";

import { useState, useEffect } from "react";
import Link from "next/link";

export default function StickyCTA() {
  const [showStickybar, setShowStickybar] = useState(false);

  // Show sticky CTA after user scrolls past hero section
  useEffect(() => {
    let ticking = false;

    const handleScroll = () => {
      if (!ticking) {
        requestAnimationFrame(() => {
          const scrollPosition = window.scrollY;
          const heroHeight = window.innerHeight * 0.8; // Show after 80% of viewport
          setShowStickybar(scrollPosition > heroHeight);
          ticking = false;
        });
        ticking = true;
      }
    };

    window.addEventListener("scroll", handleScroll, { passive: true });
    return () => window.removeEventListener("scroll", handleScroll);
  }, []);

  return (
    <div
      className={`sm:hidden fixed bottom-0 left-0 right-0 z-50 transition-transform duration-500 cubic-bezier-bounce ${
        showStickybar ? "translate-y-0" : "translate-y-full"
      }`}
      style={{ transitionTimingFunction: "cubic-bezier(0.25, 1, 0.5, 1)" }}
    >
      {/* Premium Glass Background */}
      <div className="bg-black/95 backdrop-blur-xl border-t border-[#DDBE64]/20 shadow-2xl">
        <div className="px-4 py-3">
          {/* Subtle Top Accent Line */}
          <div className="w-full h-0.5 bg-gradient-to-r from-transparent via-[#DDBE64] to-transparent mb-3" />

          {/* Content Container */}
          <div className="flex items-center justify-between gap-3">
            {/* Left Side - Value Proposition */}
            <div className="flex-1 text-left">
              <div className="text-white font-heading font-bold text-base leading-tight tracking-wide">
                PREMIUM METAL CARD
              </div>
              <div className="flex items-center gap-2 mt-1">
                <span className="text-[#DDBE64] font-ui font-bold text-lg tracking-wide">
                  ₹2,999
                </span>
                <span className="text-gray-400 text-sm line-through font-ui">
                  ₹14,999
                </span>
                <span className="bg-red-600 text-white px-2 py-0.5 rounded text-xs font-ui font-bold tracking-wider">
                  SAVE ₹12,000
                </span>
              </div>
            </div>

            {/* Right Side - CTA Button */}
            <Link
              href="/products"
              aria-label="Get premium card now"
              className="bg-gradient-to-r from-[#DDBE64] to-yellow-400 hover:from-yellow-400 hover:to-[#DDBE64] text-black px-5 py-2.5 rounded-full font-ui font-medium text-sm shadow-md hover:shadow-lg transition-all duration-300 flex-shrink-0"
            >
              Get Now
            </Link>
          </div>

          {/* Trust Indicators */}
          <div className="flex items-center justify-center gap-1 text-xs text-gray-400 mt-2">
            <span className="text-[#DDBE64]">🔒</span>
            <span className="font-ui font-medium tracking-wider">SECURE • </span>
            <span className="text-[#DDBE64]">⚡</span>
            <span className="font-ui font-medium tracking-wider">FAST DELIVERY</span>
          </div>
        </div>
      </div>
    </div>
  );
}
