"use client";

import Link from "next/link";
import { useInView } from "@/hooks/useInView";

export default function FinalCTA() {
  const { ref, isInView } = useInView();

  return (
    <div className="py-16 sm:py-20 lg:py-28 mt-12 sm:mt-16 lg:mt-20 relative overflow-hidden">

      <div className="max-w-4xl mx-auto text-center px-4 sm:px-6 relative z-0">
        <div
          ref={ref}
          className={`transition-all duration-700 ease-out ${
            isInView
              ? "opacity-100 translate-y-0"
              : "opacity-0 translate-y-[30px]"
          }`}
        >
          <h2 className="text-4xl md:text-6xl font-display font-bold text-white mb-6 leading-[0.95] tracking-[-0.03em]">
            Ready to Transform Your{" "}
            <span className="text-[#DDBE64] font-extrabold">Wallet?</span>
          </h2>

          <p className="text-lg md:text-xl font-body text-gray-300 mb-8 leading-[1.7] max-w-2xl mx-auto px-4 sm:px-6 md:px-0">
            Join{" "}
            <span className="text-[#DDBE64] font-bold">
              5,000+ satisfied customers
            </span>{" "}
            who&apos;ve upgraded to{" "}
            <span className="text-white font-medium">premium metal cards</span>
          </p>

          {/* Urgency Banner */}
          <div className="bg-gradient-to-r from-red-600 to-red-500 text-white px-4 sm:px-6 py-2 sm:py-3 rounded-full inline-flex items-center gap-2 mb-6 sm:mb-8 animate-pulse">
            <span className="text-base sm:text-xl">⏰</span>
            <span className="font-ui font-extrabold tracking-wide text-xs sm:text-sm uppercase">
              Limited Time: Save ₹12,000 Today!
            </span>
          </div>

          {/* Primary CTA */}
          <Link
            href="/products"
            aria-label="Transform my card now for Rs. 2,999"
            className="block bg-gradient-to-r from-[#DDBE64] to-yellow-400 hover:from-yellow-400 hover:to-[#DDBE64] text-black px-6 sm:px-12 lg:px-14 py-3 sm:py-5 lg:py-5 text-base sm:text-xl lg:text-xl font-ui font-semibold sm:font-bold lg:font-semibold rounded-full shadow-lg sm:shadow-2xl hover:shadow-xl transition-all duration-300 w-fit sm:w-full max-w-md mx-auto mb-4"
          >
            Transform My Card Now - ₹2,999
          </Link>

          {/* Price Context */}
          <p className="text-gray-400 text-lg mb-8 font-ui">
            <span className="line-through font-normal">₹14,999</span>
            <span className="text-[#DDBE64] font-bold text-2xl ml-3 tracking-wide">
              SAVE ₹12,000
            </span>
          </p>

          {/* Trust Elements */}
          <div className="flex flex-wrap justify-center gap-4 sm:gap-6 text-sm sm:text-base">
            <div className="flex items-center gap-2 bg-gray-800/50 px-4 py-2 rounded-full">
              <span className="text-[#DDBE64]">✓</span>
              <span className="text-gray-200 font-ui text-sm font-medium tracking-wide">
                30-DAY MONEY BACK
              </span>
            </div>
            <div className="flex items-center gap-2 bg-gray-800/50 px-4 py-2 rounded-full">
              <span className="text-[#DDBE64]">⚡</span>
              <span className="text-gray-200 font-ui text-sm font-medium tracking-wide">
                FAST 7-DAY PROCESS
              </span>
            </div>
            <div className="flex items-center gap-2 bg-gray-800/50 px-4 py-2 rounded-full">
              <span className="text-[#DDBE64]">🔒</span>
              <span className="text-gray-200 font-ui text-sm font-medium tracking-wide">
                100% SECURE
              </span>
            </div>
          </div>
        </div>
      </div>
    </div>
  );
}
