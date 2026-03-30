"use client";

import { useInView } from "@/hooks/useInView";
import Testimonials from "./Testimonials";
import TrustpilotWidget from "@/components/ui/TrustpilotWidget";

export default function TrustSection() {
  const { ref, isInView } = useInView();

  return (
    <div className="py-12 sm:py-16 lg:py-20 mt-8 sm:mt-12 lg:mt-16 bg-black relative overflow-hidden">
      <div className="max-w-6xl mx-auto px-4 sm:px-6">
        <div
          ref={ref}
          className={`text-center mb-4 transition-all duration-700 ease-out ${
            isInView
              ? "opacity-100 translate-y-0"
              : "opacity-0 translate-y-[30px]"
          }`}
        >
          <h2 className="text-3xl md:text-5xl font-heading font-bold text-white mb-4 tracking-[-0.02em] leading-tight">
            Trusted by <br className="sm:hidden" />
            <span className="text-[#DDBE64] font-extrabold">5,000+</span>{" "}
            Customers
          </h2>

          {/* Review Platform Badges */}
          <div className="flex flex-col sm:flex-row items-center justify-center gap-6 sm:gap-12 mb-4">
            {/* Trustpilot Badge - Lazy loaded when visible */}
            <TrustpilotWidget />

            {/* Google Reviews Badge */}
            <div className="flex items-center gap-3">
              <div className="flex text-[#DDBE64]">
                {[...Array(5)].map((_, i) => (
                  <svg
                    key={i}
                    className="w-5 h-5"
                    fill="currentColor"
                    viewBox="0 0 20 20"
                  >
                    <path d="M9.049 2.927c.3-.921 1.603-.921 1.902 0l1.07 3.292a1 1 0 00.95.69h3.462c.969 0 1.371 1.24.588 1.81l-2.8 2.034a1 1 0 00-.364 1.118l1.07 3.292c.3.921-.755 1.688-1.54 1.118l-2.8-2.034a1 1 0 00-1.175 0l-2.8 2.034c-.784.57-1.838-.197-1.539-1.118l1.07-3.292a1 1 0 00-.364-1.118L2.98 8.72c-.783-.57-.38-1.81.588-1.81h3.461a1 1 0 00.951-.69l1.07-3.292z" />
                  </svg>
                ))}
              </div>
              <span className="text-[#DDBE64] font-bold text-lg">4.9/5</span>
              <span className="text-gray-400">Google Reviews</span>
            </div>
          </div>
        </div>

        {/* Customer Testimonials Grid */}
        <Testimonials />
      </div>
    </div>
  );
}
