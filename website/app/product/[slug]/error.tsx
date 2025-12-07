"use client";

import { useEffect } from "react";
import Link from "next/link";

export default function ProductError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error("Product page error:", error);

    if (typeof window !== "undefined" && window.gtag) {
      window.gtag("event", "exception", {
        description: `Product page: ${error.message}`,
        fatal: false,
      });
    }
  }, [error]);

  return (
    <div className="min-h-[60vh] flex items-center justify-center px-4 py-16">
      <div className="text-center max-w-md">
        {/* Error Icon */}
        <div className="w-20 h-20 mx-auto mb-6 rounded-full bg-[#DDBE64]/10 flex items-center justify-center">
          <svg
            className="w-10 h-10 text-[#DDBE64]"
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={2}
              d="M9.172 16.172a4 4 0 015.656 0M9 10h.01M15 10h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"
            />
          </svg>
        </div>

        {/* Error Message */}
        <h1 className="text-2xl sm:text-3xl font-heading font-bold text-white mb-4">
          Product Unavailable
        </h1>
        <p className="text-gray-400 font-body mb-8">
          We couldn&apos;t load this product right now. It may be temporarily
          unavailable or there might be a connection issue.
        </p>

        {/* Action Buttons */}
        <div className="flex flex-col sm:flex-row gap-4 justify-center">
          <button
            onClick={reset}
            className="bg-gradient-to-r from-[#DDBE64] to-yellow-400 hover:from-yellow-400 hover:to-[#DDBE64] text-black px-8 py-3 rounded-full font-ui font-semibold transition-all duration-300 transform hover:scale-105"
          >
            Try Again
          </button>
          <Link
            href="/products"
            className="border border-[#DDBE64] text-[#DDBE64] hover:bg-[#DDBE64]/10 px-8 py-3 rounded-full font-ui font-semibold transition-all duration-300"
          >
            Browse All Products
          </Link>
        </div>

        {/* Alternative Suggestion */}
        <div className="mt-10 p-6 bg-gray-900/50 rounded-xl border border-gray-800">
          <p className="text-white font-ui font-semibold mb-2">
            Looking for something specific?
          </p>
          <p className="text-gray-400 text-sm font-body mb-4">
            Explore our collection of premium metal cards
          </p>
          <Link
            href="/products"
            className="text-[#DDBE64] hover:text-yellow-400 font-ui font-medium text-sm underline"
          >
            View All Designs →
          </Link>
        </div>
      </div>
    </div>
  );
}
