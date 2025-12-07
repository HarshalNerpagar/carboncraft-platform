"use client";

import { useEffect } from "react";
import Link from "next/link";

export default function OrderError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error("Order page error:", error);

    if (typeof window !== "undefined" && window.gtag) {
      window.gtag("event", "exception", {
        description: `Order page: ${error.message}`,
        fatal: false,
      });
    }
  }, [error]);

  return (
    <div className="min-h-[60vh] flex items-center justify-center px-4 py-16">
      <div className="text-center max-w-md">
        {/* Error Icon */}
        <div className="w-20 h-20 mx-auto mb-6 rounded-full bg-orange-500/10 flex items-center justify-center">
          <svg
            className="w-10 h-10 text-orange-500"
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={2}
              d="M12 8v4m0 4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"
            />
          </svg>
        </div>

        {/* Error Message */}
        <h1 className="text-2xl sm:text-3xl font-heading font-bold text-white mb-4">
          Order Loading Failed
        </h1>
        <p className="text-gray-400 font-body mb-6">
          We couldn&apos;t load your order details. This might be due to a
          network issue or an invalid order link.
        </p>

        {/* Reassurance */}
        <div className="bg-green-500/10 border border-green-500/20 rounded-lg p-4 mb-8">
          <p className="text-green-400 text-sm font-body">
            <span className="font-semibold">Don&apos;t worry!</span> If you
            completed your payment, your order is safe. Please check your email
            for confirmation.
          </p>
        </div>

        {/* Action Buttons */}
        <div className="flex flex-col sm:flex-row gap-4 justify-center">
          <button
            onClick={reset}
            className="bg-gradient-to-r from-[#DDBE64] to-yellow-400 hover:from-yellow-400 hover:to-[#DDBE64] text-black px-8 py-3 rounded-full font-ui font-semibold transition-all duration-300 transform hover:scale-105"
          >
            Retry Loading
          </button>
          <Link
            href="/contact"
            className="border border-[#DDBE64] text-[#DDBE64] hover:bg-[#DDBE64]/10 px-8 py-3 rounded-full font-ui font-semibold transition-all duration-300"
          >
            Contact Support
          </Link>
        </div>

        {/* Help Section */}
        <div className="mt-10 text-left p-6 bg-gray-900/50 rounded-xl border border-gray-800">
          <h3 className="text-white font-ui font-semibold mb-3">
            Common Issues:
          </h3>
          <ul className="text-gray-400 text-sm font-body space-y-2">
            <li className="flex items-start gap-2">
              <span className="text-[#DDBE64]">•</span>
              <span>Check if the order link is complete and not truncated</span>
            </li>
            <li className="flex items-start gap-2">
              <span className="text-[#DDBE64]">•</span>
              <span>
                Try refreshing the page or opening the link in a new tab
              </span>
            </li>
            <li className="flex items-start gap-2">
              <span className="text-[#DDBE64]">•</span>
              <span>Contact us with your payment confirmation for help</span>
            </li>
          </ul>
        </div>

        {/* Support Contact */}
        <p className="text-gray-500 text-sm mt-6 font-body">
          Need immediate help? Call us at{" "}
          <a
            href="tel:+918421373429"
            className="text-[#DDBE64] hover:text-yellow-400"
          >
            +91 8421373429
          </a>
        </p>
      </div>
    </div>
  );
}
