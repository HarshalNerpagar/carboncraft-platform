"use client";
// Fires a first-party page_view beacon on every App Router navigation, feeding
// the dashboard's admin Website Analytics page. usePathname (not useSearchParams)
// so the static prerender needs no Suspense boundary. Renders nothing.

import { useEffect } from "react";
import { usePathname } from "next/navigation";
import { trackPageView } from "@/lib/analytics";

export function PageViewTracker() {
  const pathname = usePathname();

  useEffect(() => {
    trackPageView();
  }, [pathname]);

  return null;
}
