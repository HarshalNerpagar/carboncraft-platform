"use client";

import { useEffect } from "react";
import Link from "next/link";

export default function GlobalError({
  error,
  reset,
}: {
  error: Error & { digest?: string };
  reset: () => void;
}) {
  useEffect(() => {
    // Log error to console in development
    console.error("Global error:", error);

    // Log to analytics in production
    if (typeof window !== "undefined" && window.gtag) {
      window.gtag("event", "exception", {
        description: error.message,
        fatal: false,
      });
    }
  }, [error]);

  return (
    <div className="min-h-[60vh] flex items-center justify-center px-4 py-16">
      <div className="text-center max-w-md">
        {/* Error Icon */}
        <div className="w-20 h-20 mx-auto mb-6 rounded-full bg-red-500/10 flex items-center justify-center">
          <svg
            className="w-10 h-10 text-red-500"
            fill="none"
            stroke="currentColor"
            viewBox="0 0 24 24"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={2}
              d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-3L13.732 4c-.77-1.333-2.694-1.333-3.464 0L3.34 16c-.77 1.333.192 3 1.732 3z"
            />
          </svg>
        </div>

        {/* Error Message */}
        <h1 className="text-2xl sm:text-3xl font-heading font-bold text-white mb-4">
          Something Went Wrong
        </h1>
        <p className="text-gray-400 font-body mb-8">
          We apologize for the inconvenience. An unexpected error occurred while
          loading this page.
        </p>

        {/* Error Details (development only) */}
        {process.env.NODE_ENV === "development" && (
          <div className="bg-gray-900 border border-gray-800 rounded-lg p-4 mb-8 text-left">
            <p className="text-red-400 text-sm font-mono break-all">
              {error.message}
            </p>
            {error.digest && (
              <p className="text-gray-500 text-xs mt-2">
                Error ID: {error.digest}
              </p>
            )}
          </div>
        )}

        {/* Action Buttons */}
        <div className="flex flex-col sm:flex-row gap-4 justify-center">
          <button
            onClick={reset}
            className="bg-gradient-to-r from-[#DDBE64] to-yellow-400 hover:from-yellow-400 hover:to-[#DDBE64] text-black px-8 py-3 rounded-full font-ui font-semibold transition-all duration-300 transform hover:scale-105"
          >
            Try Again
          </button>
          <Link
            href="/"
            className="border border-[#DDBE64] text-[#DDBE64] hover:bg-[#DDBE64]/10 px-8 py-3 rounded-full font-ui font-semibold transition-all duration-300"
          >
            Go Home
          </Link>
        </div>

        {/* Support Link */}
        <p className="text-gray-500 text-sm mt-8 font-body">
          Need help?{" "}
          <Link
            href="/contact"
            className="text-[#DDBE64] hover:text-yellow-400 underline"
          >
            Contact Support
          </Link>
        </p>
      </div>
    </div>
  );
}
