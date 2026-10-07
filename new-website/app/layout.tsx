import type { Metadata, Viewport } from "next";
import { headers } from "next/headers";
import { AdvanceOfferProvider } from "@/components/advance/AdvanceOfferProvider";
import { readAdvanceOffer } from "@/lib/advance-offer-server";
import Script from "next/script";
import { Archivo, Fraunces, Spline_Sans_Mono } from "next/font/google";
import "./globals.css";
import { FROM_PRICE_LABEL, SITE_DOMAIN } from "@/lib/constants";
import { jsonLdString } from "@/lib/seo/jsonld";
import { AnnouncementBar } from "@/components/layout/AnnouncementBar";
import { Header } from "@/components/layout/Header";
import { Footer } from "@/components/layout/Footer";
import { ChromeGate } from "@/components/layout/ChromeGate";
import { PageViewTracker } from "@/components/analytics/PageViewTracker";
import { OrderGuideProvider } from "@/components/order-guide/OrderGuide";

/**
 * Font loading strategy (typography v2 — Fraunces display upgrade)
 * ─────────────────────────────────────────────────────────
 * DISPLAY = Fraunces, a high-contrast old-style/Didone-adjacent serif chosen by
 * the owner off a specimen sheet. Every heading, the wordmark AND every price
 * render in it (globals.css .display / .price-lockup). It is a variable font;
 * the `opsz` (optical size) axis is loaded so the browser (font-optical-sizing:
 * auto) thickens hairlines at small sizes and lets contrast bloom at display
 * sizes — keeping the serif solid on ink-deep cards. The SHARP cut is the
 * default: Fraunces ships SOFT 0 / WONK 0, so no wonky/soft alternates appear
 * unless those axes are loaded (we do NOT load them). subsets: latin +
 * latin-ext, because the ₹ (U+20B9) glyph lives in latin-ext and Fraunces
 * carries it (binary verified) — prices are now the SERIF voice, so the ₹ must
 * render in-family and never fall back to a mismatched system glyph.
 *
 * BODY + UI = Archivo (variable). The width (wdth) axis is GONE — the serif now
 * carries all display contrast, so Archivo stays a plain clean sans. It keeps
 * latin + latin-ext for the same ₹ reason on any sans surface.
 *
 * CLS control: SWAP branch — next/font's automatic size-adjusted fallback
 * (adjustFontFallback, on by default) generates ascent/descent/size-adjust
 * metrics per family, which keeps the hero from reflowing on slow 4G.
 */
const archivo = Archivo({
  subsets: ["latin", "latin-ext"],
  display: "swap",
  variable: "--font-archivo",
  // wght full range (400–800 used) is included automatically for variable fonts.
});

/** Display voice: headings, wordmark AND prices. Serif; opsz axis auto-tunes
 *  hairlines per size. SOFT/WONK left unloaded → the sharp specimen cut. */
const fraunces = Fraunces({
  subsets: ["latin", "latin-ext"],
  axes: ["opsz"],
  display: "swap",
  variable: "--font-fraunces",
  // wght (full range) is included automatically; .display drives it via font-weight.
});

/** Spec/utility voice: eyebrows, annotation labels, order numbers (07). */
const splineMono = Spline_Sans_Mono({
  subsets: ["latin"],
  weight: ["500", "600"],
  display: "swap",
  variable: "--font-spline-mono",
});

export const metadata: Metadata = {
  // Single source of truth: the canonical origin is derived from SITE_DOMAIN (lib/constants),
  // never re-hardcoded. metadataBase resolves every relative canonical/og url below.
  metadataBase: new URL(`https://${SITE_DOMAIN}`),
  title: {
    default: "CarbonCraft Metal Cards",
    template: "%s · CarbonCraft Metal Cards",
  },
  description: `We turn your existing debit or credit card into a hand-finished metal card. Same chip, same bank, same number, ${FROM_PRICE_LABEL}, made in our Nashik workshop, delivered across India in days.`,
  applicationName: "CarbonCraft",
  formatDetection: { telephone: false, email: false, address: false },
  // Site-wide social preview. The og/twitter IMAGE is supplied by the app/opengraph-image
  // file convention (do NOT hardcode an images array here — the file wins and stays in sync).
  openGraph: {
    siteName: "CarbonCraft",
    type: "website",
    locale: "en_IN",
    url: "/",
  },
  twitter: {
    card: "summary_large_image",
  },
};

/** Enforced light theme (07): color-scheme meta + theme-color = paper. */
export const viewport: Viewport = {
  colorScheme: "light",
  themeColor: "#F8F8F6",
  width: "device-width",
  initialScale: 1,
};

/** Organisation/site identity for search engines. Escaped via jsonLdString (Next 16 guide). */
const WEBSITE_JSONLD = {
  "@context": "https://schema.org",
  "@type": "WebSite",
  name: "CarbonCraft",
  url: `https://${SITE_DOMAIN}`,
};

/** GA4 measurement id — analytics load only when it is configured (no-op otherwise). */
const GA_ID = process.env.NEXT_PUBLIC_GA_ID;

/** Meta Pixel id — same contract as GA_ID: unset = the pixel never loads.
 *  lib/analytics bridges funnel events to window.fbq once this is on the page. */
const META_PIXEL_ID = process.env.NEXT_PUBLIC_META_PIXEL_ID;

export default async function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  const offer = readAdvanceOffer((await headers()).get("x-cc-advance-offer"));
  return (
    <html
      lang="en"
      className={`${archivo.variable} ${fraunces.variable} ${splineMono.variable} h-full`}
    >
      <body className="min-h-full flex flex-col bg-paper text-ink antialiased">
        <AdvanceOfferProvider offer={offer}>
        <OrderGuideProvider>
        {/* Skip link: first focusable element, hidden until focused (keyboard/AT users). */}
        <a
          href="#content"
          className="sr-only focus:not-sr-only focus:fixed focus:left-4 focus:top-4 focus:z-[100] focus:rounded-[var(--radius-pill)] focus:bg-ink focus:px-4 focus:py-2 focus:text-sm focus:font-semibold focus:text-paper"
        >
          Skip to content
        </a>
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{ __html: jsonLdString(WEBSITE_JSONLD) }}
        />
        <ChromeGate>
          <AnnouncementBar />
          <Header />
        </ChromeGate>
        <div id="content" className="flex flex-1 flex-col">{children}</div>
        <ChromeGate>
          <Footer />
        </ChromeGate>
        {/* First-party page_view beacons for the admin Website Analytics page. */}
        <PageViewTracker />
        {/* GA4 (afterInteractive) — rendered only when NEXT_PUBLIC_GA_ID is set. lib/analytics
            forwards funnel events to window.gtag once this is on the page. */}
        {GA_ID && (
          <>
            <Script id="ga-init" strategy="beforeInteractive">
              {`if (!/^\\/(?:delivery\\/address|pickup\\/forward|card-details)\\//.test(location.pathname)) {
window.dataLayer = window.dataLayer || [];
function gtag(){dataLayer.push(arguments);}
// The hosting layer can install this same Google tag before the app starts.
window.__ccGaExternalPageView = Array.isArray(window.google_tags_first_party) && window.google_tags_first_party.includes('${GA_ID}');
if (!window.__ccGaExternalPageView) {
  gtag('js', new Date());
  gtag('config', '${GA_ID}', {send_page_view: false});
  var gaScript = document.createElement('script');
  gaScript.async = true;
  gaScript.src = 'https://www.googletagmanager.com/gtag/js?id=${GA_ID}';
  document.head.appendChild(gaScript);
}
window.dispatchEvent(new Event('cc:ga-ready'));
}`}
            </Script>
          </>
        )}
        {/* Establish the small queue before hydration so initial product events survive.
            The SDK itself remains asynchronous; PageViewTracker owns route PageViews. */}
        {META_PIXEL_ID && (
          <>
            <Script id="meta-pixel" strategy="beforeInteractive">
              {`if (!/^\\/(?:delivery\\/address|pickup\\/forward|card-details)\\//.test(location.pathname)) {
!function(f,b,e,v,n,t,s)
{if(f.fbq)return;n=f.fbq=function(){n.callMethod?
n.callMethod.apply(n,arguments):n.queue.push(arguments)};
if(!f._fbq)f._fbq=n;n.push=n;n.loaded=!0;n.version='2.0';
n.queue=[];t=b.createElement(e);t.async=!0;
t.src=v;s=b.getElementsByTagName(e)[0];
s.parentNode.insertBefore(t,s)}(window, document,'script',
'https://connect.facebook.net/en_US/fbevents.js');
fbq('init', '${META_PIXEL_ID}');
window.dispatchEvent(new Event('cc:meta-ready'));
}`}
            </Script>
            <noscript>
              {/* eslint-disable-next-line @next/next/no-img-element */}
              <img
                height="1"
                width="1"
                style={{ display: "none" }}
                src={`https://www.facebook.com/tr?id=${META_PIXEL_ID}&ev=PageView&noscript=1`}
                alt=""
              />
            </noscript>
          </>
        )}
        </OrderGuideProvider>
        </AdvanceOfferProvider>
      </body>
    </html>
  );
}
