"use client";

import { usePathname, useSearchParams } from "next/navigation";
import { useEffect, Suspense, useCallback } from "react";
import GoogleAnalytics from "./GoogleAnalytics";
import MetaPixel from "./MetaPixel";
import { trackPageView } from "@/lib/analytics";
import { initWebVitals } from "@/lib/vitals";

/**
 * Tracks page views on route changes for SPA navigation
 * Wrapped in Suspense because useSearchParams requires it
 */
function PageViewTracker() {
  const pathname = usePathname();
  const searchParams = useSearchParams();

  const trackPage = useCallback(() => {
    const url = pathname + (searchParams?.toString() ? `?${searchParams.toString()}` : "");
    trackPageView(url, document.title);
  }, [pathname, searchParams]);

  useEffect(() => {
    trackPage();
  }, [trackPage]);

  return null;
}

/**
 * Initializes Core Web Vitals monitoring
 * Runs once on mount to start capturing metrics
 */
function WebVitalsMonitor() {
  useEffect(() => {
    initWebVitals();
  }, []);

  return null;
}

/**
 * AnalyticsProvider - Consolidated analytics component
 *
 * Combines:
 * - Google Analytics 4 (via @next/third-parties - optimized loading)
 * - Meta Pixel (lazyOnload strategy)
 * - Page view tracking for SPA navigation
 * - Core Web Vitals monitoring (LCP, CLS, INP, FCP, TTFB)
 *
 * Place at the end of body in layout.tsx for optimal loading
 */
export default function AnalyticsProvider({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <>
      {children}
      {/* Analytics scripts placed after content for better LCP */}
      <GoogleAnalytics />
      <MetaPixel />
      <Suspense fallback={null}>
        <PageViewTracker />
      </Suspense>
      {/* Core Web Vitals monitoring */}
      <WebVitalsMonitor />
    </>
  );
}
