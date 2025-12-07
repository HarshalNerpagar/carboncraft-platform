"use client";

import { useEffect } from "react";
import Link from "next/link";

export default function OrderConfirmationError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    console.error("Order confirmation error:", error);

    if (typeof window !== "undefined" && window.gtag) {
      window.gtag("event", "exception", {
        description: `Order confirmation: ${error.message}`,
        fatal: false,
      });
    }
  }, [error]);

  return (
    <div className="min-h-[60vh] flex items-center justify-center px-4 py-16">
      <div className="text-center max-w-md">
        {/* Warning Icon */}
        <div className="w-20 h-20 mx-auto mb-6 rounded-full bg-yellow-500/10 flex items-center justify-center">
          <svg
            className="w-10 h-10 text-yellow-500"
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={2}
              d="M13 16h-1v-4h-1m1-4h.01M21 12a9 9 0 11-18 0 9 9 0 0118 0z"
            />
          </svg>
        </div>

        {/* Error Message */}
        <h1 className="text-2xl sm:text-3xl font-heading font-bold text-white mb-4">
          Confirmation Page Error
        </h1>
        <p className="text-gray-400 font-body mb-6">
          We encountered an issue displaying your order confirmation.
        </p>

        {/* Important Notice */}
        <div className="bg-green-500/10 border border-green-500/20 rounded-lg p-4 mb-8">
          <div className="flex items-center justify-center gap-2 text-green-400 font-semibold mb-2">
            <svg
              className="w-5 h-5"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z"
              />
            </svg>
            <span>Your Order is Safe</span>
          </div>
          <p className="text-green-400/80 text-sm font-body">
            If payment was successful, your order has been recorded. Check your
            email for the confirmation details.
          </p>
        </div>

        {/* Action Buttons */}
        <div className="flex flex-col sm:flex-row gap-4 justify-center">
          <button
            onClick={reset}
            className="bg-gradient-to-r from-[#DDBE64] to-yellow-400 hover:from-yellow-400 hover:to-[#DDBE64] text-black px-8 py-3 rounded-full font-ui font-semibold transition-all duration-300 transform hover:scale-105"
          >
            Reload Page
          </button>
          <Link
            href="/"
            className="border border-[#DDBE64] text-[#DDBE64] hover:bg-[#DDBE64]/10 px-8 py-3 rounded-full font-ui font-semibold transition-all duration-300"
          >
            Return Home
          </Link>
        </div>

        {/* Support Contact */}
        <p className="text-gray-500 text-sm mt-8 font-body">
          Questions about your order?{" "}
          <Link
            href="/contact"
            className="text-[#DDBE64] hover:text-yellow-400 underline"
          >
            Contact Support
          </Link>{" "}
          or email{" "}
          <a
            href="mailto:support@carboncraft.in"
            className="text-[#DDBE64] hover:text-yellow-400"
          >
            support@carboncraft.in
          </a>
        </p>
      </div>
    </div>
  );
}
