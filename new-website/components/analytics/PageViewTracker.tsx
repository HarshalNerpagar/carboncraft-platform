"use client";
// Fires a first-party page_view beacon on every App Router navigation, feeding
// the dashboard's admin Website Analytics page. Query-only ad entries also
// capture a new observed touch; the boundary preserves static page rendering.

import { Suspense, useEffect } from "react";
import { usePathname, useSearchParams } from "next/navigation";
import { track, trackPageView } from "@/lib/analytics";
import { attributedWhatsAppUrl, getAcquisition } from "@/lib/acquisition";

function PageViewObserver() {
  const pathname = usePathname();
  const searchParams = useSearchParams();

  useEffect(() => {
    trackPageView();
  }, [pathname, searchParams]);

  useEffect(() => {
    // One capture handler covers server-rendered help links, header/footer and
    // checkout fallbacks without changing their SSR markup or leaking ad IDs.
    const decorate = (event: Event) => {
      const target = event.target;
      if (!(target instanceof Element)) return;
      const anchor = target.closest<HTMLAnchorElement>("a[href]");
      if (!anchor) return;
      const href = anchor.href;
      const attributed = attributedWhatsAppUrl(href, getAcquisition());
      if (attributed !== href) anchor.href = attributed;
      if (event.type === "click" || (event.type === "auxclick" && (event as MouseEvent).button === 1)) {
        const url = new URL(anchor.href);
        if (url.protocol === "https:" && url.hostname === "wa.me" && url.pathname === "/918999010753") {
          // Never derive analytics context from the prefill, which can contain order data.
          track({ name: "whatsapp_click", context: anchor.dataset.whatsappContext ?? "website_help", refCode: anchor.dataset.whatsappRefCode });
        }
      }
    };
    const events = ["pointerdown", "click", "auxclick", "contextmenu"];
    for (const name of events) document.addEventListener(name, decorate, true);
    return () => { for (const name of events) document.removeEventListener(name, decorate, true); };
  }, []);

  return null;
}

export function PageViewTracker() {
  return <Suspense fallback={null}><PageViewObserver /></Suspense>;
}
