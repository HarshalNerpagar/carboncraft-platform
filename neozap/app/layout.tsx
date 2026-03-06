import type { Metadata, Viewport } from "next";
import { Playfair_Display, Inter, Montserrat } from "next/font/google";
import "./globals.css";
import Providers from "@/components/providers/Providers";
import Header from "@/components/layout/Header";
import Footer from "@/components/layout/Footer";
import { AnalyticsProvider } from "@/components/analytics";

// NeoZap Typography System - Optimized
// Using 3 fonts: Playfair Display (headings), Inter (body), Montserrat (UI)
// Reduced weights to only what's actually used in the design

const playfairDisplay = Playfair_Display({
  variable: "--font-display",
  subsets: ["latin"],
  weight: ["400", "600", "700"], // Reduced from 6 to 3 weights
  display: "swap",
});

const inter = Inter({
  variable: "--font-body",
  subsets: ["latin"],
  weight: ["400", "500", "600"], // Reduced from 5 to 3 weights
  display: "swap",
});

const montserrat = Montserrat({
  variable: "--font-ui",
  subsets: ["latin"],
  weight: ["500", "600", "700"], // Reduced from 5 to 3 weights
  display: "swap",
});

// Viewport configuration
export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  maximumScale: 5,
  themeColor: "#000000",
};

// Metadata configuration
export const metadata: Metadata = {
  title: {
    default: "NeoZap - Premium Metal Credit Cards | Custom Laser Engraved",
    template: "%s | NeoZap",
  },
  description:
    "Transform your credit cards into premium metal masterpieces with NeoZap. Custom laser-engraved metal cards with luxury finishes. PAN India delivery. Starting at ₹2,999.",
  keywords: [
    "metal credit cards",
    "custom credit cards",
    "laser engraved cards",
    "premium cards",
    "metal debit cards",
    "NeoZap",
    "luxury cards",
    "personalized cards",
    "India",
    "metal card conversion",
    "custom metal cards India",
  ],
  authors: [{ name: "NeoZap", url: "https://neozap.carboncraft.in" }],
  creator: "NeoZap",
  publisher: "NeoZap",
  formatDetection: {
    email: false,
    address: false,
    telephone: false,
  },
  metadataBase: new URL("https://neozap.carboncraft.in"),
  alternates: {
    canonical: "/",
  },
  openGraph: {
    title: "NeoZap - Premium Metal Credit Cards",
    description:
      "Transform your credit cards into premium metal masterpieces. Custom laser-engraved metal cards with luxury finishes. Starting at ₹2,999.",
    url: "https://neozap.carboncraft.in",
    siteName: "NeoZap",
    locale: "en_IN",
    type: "website",
    images: [
      {
        url: "/og-image.webp",
        width: 1200,
        height: 630,
        alt: "NeoZap Premium Metal Cards",
      },
    ],
  },
  twitter: {
    card: "summary_large_image",
    title: "NeoZap - Premium Metal Credit Cards",
    description:
      "Transform your credit cards into premium metal masterpieces. Starting at ₹2,999.",
    creator: "",
    images: ["/og-image.webp"],
  },
  robots: {
    index: true,
    follow: true,
    googleBot: {
      index: true,
      follow: true,
      "max-video-preview": -1,
      "max-image-preview": "large",
      "max-snippet": -1,
    },
  },
  category: "E-commerce",
  classification: "Business",
};

// JSON-LD Structured Data for Organization
const organizationJsonLd = {
  "@context": "https://schema.org",
  "@type": ["Organization", "LocalBusiness"],
  "@id": "https://neozap.carboncraft.in/#organization",
  name: "NeoZap",
  legalName: "NeoZap",
  description:
    "Premium metal credit card customization service. Transform ordinary plastic cards into premium metal masterpieces with custom laser engraving.",
  url: "https://neozap.carboncraft.in",
  logo: {
    "@type": "ImageObject",
    url: "https://neozap.carboncraft.in/images/neozap-logo.png",
    width: 512,
    height: 512,
  },
  image: "https://neozap.carboncraft.in/og-image.webp",
  sameAs: [],
  contactPoint: [],
  address: {
    "@type": "PostalAddress",
    addressCountry: "IN",
    addressRegion: "India",
  },
  priceRange: "₹₹",
  currenciesAccepted: "INR",
  paymentAccepted: "Credit Card, Debit Card, UPI, Net Banking",
  hasOfferCatalog: {
    "@type": "OfferCatalog",
    name: "Premium Metal Cards",
    itemListElement: [
      {
        "@type": "OfferCatalog",
        name: "Metal Cards",
        description: "Premium metal card designs with laser engraving",
      },
      {
        "@type": "OfferCatalog",
        name: "Plastic Cards",
        description: "Custom printed plastic card designs",
      },
      {
        "@type": "OfferCatalog",
        name: "Tap & Pay Cards",
        description: "NFC-enabled contactless payment cards",
      },
    ],
  },
  areaServed: {
    "@type": "Country",
    name: "India",
  },
  slogan: "Transform Your Card Into Art",
  knowsAbout: [
    "Metal Credit Cards",
    "Laser Engraving",
    "Card Customization",
    "NFC Payment Cards",
  ],
};

// JSON-LD WebSite structured data for sitelinks search
const websiteJsonLd = {
  "@context": "https://schema.org",
  "@type": "WebSite",
  "@id": "https://neozap.carboncraft.in/#website",
  name: "NeoZap",
  url: "https://neozap.carboncraft.in",
  description: "Premium Metal Credit Card Customization Service",
  publisher: {
    "@id": "https://neozap.carboncraft.in/#organization",
  },
  inLanguage: "en-IN",
};

export default function RootLayout({
  children,
}: Readonly<{
  children: React.ReactNode;
}>) {
  return (
    <html lang="en">
      <head>
        {/* Preconnect to Shopify CDN for product images */}
        <link
          rel="preconnect"
          href="https://cdn.shopify.com"
          crossOrigin="anonymous"
        />

        {/* DNS Prefetch for analytics */}
        <link rel="dns-prefetch" href="https://www.googletagmanager.com" />
        <link rel="dns-prefetch" href="https://connect.facebook.net" />

        {/* Structured Data - Organization */}
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{
            __html: JSON.stringify(organizationJsonLd),
          }}
        />
        {/* Structured Data - WebSite with Sitelinks Search */}
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{
            __html: JSON.stringify(websiteJsonLd),
          }}
        />
      </head>
      <body
        className={`${playfairDisplay.variable} ${inter.variable} ${montserrat.variable} antialiased bg-black text-white min-h-screen flex flex-col overflow-x-hidden`}
      >
        <a
          href="#main-content"
          className="sr-only focus:not-sr-only focus:fixed focus:top-4 focus:left-4 focus:z-[100] focus:bg-[#20c8a4] focus:text-black focus:px-4 focus:py-2 focus:rounded-lg focus:font-semibold focus:outline-none"
        >
          Skip to main content
        </a>
        <Providers>
          <AnalyticsProvider>
            <Header />
            <main id="main-content" className="flex-1 overflow-x-hidden">{children}</main>
            <Footer />
          </AnalyticsProvider>
        </Providers>
      </body>
    </html>
  );
}
