import type { Metadata, Viewport } from "next";
import { Playfair_Display, Inter, Montserrat } from "next/font/google";
import "./globals.css";
import Providers from "@/components/providers/Providers";
import Header from "@/components/layout/Header";
import Footer from "@/components/layout/Footer";
import { AnalyticsProvider } from "@/components/analytics";

// CarbonCraft Typography System - Optimized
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
    default: "CarbonCraft - Premium Metal Credit Cards | Custom Laser Engraved",
    template: "%s | CarbonCraft",
  },
  description:
    "Transform your credit cards into premium metal masterpieces with CarbonCraft. Custom laser-engraved metal cards with luxury finishes. PAN India delivery. Starting at ₹2,999.",
  keywords: [
    "metal credit cards",
    "custom credit cards",
    "laser engraved cards",
    "premium cards",
    "metal debit cards",
    "CarbonCraft",
    "luxury cards",
    "personalized cards",
    "India",
    "metal card conversion",
    "custom metal cards India",
  ],
  authors: [{ name: "CarbonCraft", url: "https://carboncraft.in" }],
  creator: "CarbonCraft",
  publisher: "CarbonCraft",
  formatDetection: {
    email: false,
    address: false,
    telephone: false,
  },
  metadataBase: new URL("https://carboncraft.in"),
  alternates: {
    canonical: "/",
  },
  openGraph: {
    title: "CarbonCraft - Premium Metal Credit Cards",
    description:
      "Transform your credit cards into premium metal masterpieces. Custom laser-engraved metal cards with luxury finishes. Starting at ₹2,999.",
    url: "https://carboncraft.in",
    siteName: "CarbonCraft",
    locale: "en_IN",
    type: "website",
    images: [
      {
        url: "/og-image.webp",
        width: 1200,
        height: 630,
        alt: "CarbonCraft Premium Metal Cards",
      },
    ],
  },
  twitter: {
    card: "summary_large_image",
    title: "CarbonCraft - Premium Metal Credit Cards",
    description:
      "Transform your credit cards into premium metal masterpieces. Starting at ₹2,999.",
    creator: "@CarbonCraft",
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
  verification: {
    google: "gmoMOqVK6JdVI8GWSM2G_xoruIZHd1hKXxt7ncIU4bY",
  },
  category: "E-commerce",
  classification: "Business",
  other: {
    "fb:app_id": "957103396186636",
  },
};

// JSON-LD Structured Data for Organization
const organizationJsonLd = {
  "@context": "https://schema.org",
  "@type": ["Organization", "LocalBusiness"],
  "@id": "https://carboncraft.in/#organization",
  name: "CarbonCraft",
  legalName: "CarbonCraft India",
  description:
    "India's premier metal credit card customization service. Transform ordinary plastic cards into premium metal masterpieces with custom laser engraving.",
  url: "https://carboncraft.in",
  logo: {
    "@type": "ImageObject",
    url: "https://carboncraft.in/images/logo.webp",
    width: 512,
    height: 512,
  },
  image: "https://carboncraft.in/og-image.webp",
  sameAs: [
    "https://www.instagram.com/carboncraft_in/",
    "https://www.facebook.com/carboncraft.in",
    "https://wa.me/918421373429",
  ],
  contactPoint: [
    {
      "@type": "ContactPoint",
      telephone: "+91-8421373429",
      contactType: "customer support",
      email: "support@carboncraft.in",
      areaServed: "IN",
      availableLanguage: ["English", "Hindi"],
      contactOption: "TollFree",
    },
    {
      "@type": "ContactPoint",
      telephone: "+91-8623882912",
      contactType: "sales",
      email: "support@carboncraft.in",
      areaServed: "IN",
      availableLanguage: ["English", "Hindi"],
    },
  ],
  address: {
    "@type": "PostalAddress",
    addressCountry: "IN",
    addressRegion: "India",
  },
  priceRange: "₹₹",
  currenciesAccepted: "INR",
  paymentAccepted: "Credit Card, Debit Card, UPI, Net Banking",
  aggregateRating: {
    "@type": "AggregateRating",
    ratingValue: "4.9",
    bestRating: "5",
    worstRating: "1",
    ratingCount: "5000",
    reviewCount: "847",
  },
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
  foundingDate: "2022",
  numberOfEmployees: {
    "@type": "QuantitativeValue",
    minValue: 5,
    maxValue: 20,
  },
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
  "@id": "https://carboncraft.in/#website",
  name: "CarbonCraft",
  url: "https://carboncraft.in",
  description: "Premium Metal Credit Card Customization Service",
  publisher: {
    "@id": "https://carboncraft.in/#organization",
  },
  potentialAction: {
    "@type": "SearchAction",
    target: {
      "@type": "EntryPoint",
      urlTemplate: "https://carboncraft.in/products?search={search_term_string}",
    },
    "query-input": "required name=search_term_string",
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
        {/* Preload LCP image for faster initial render */}
        <link
          rel="preload"
          href="/images/trial.webp"
          as="image"
          type="image/webp"
          fetchPriority="high"
        />

        {/* Preconnect to external resources */}
        <link rel="preconnect" href="https://fonts.googleapis.com" />
        <link
          rel="preconnect"
          href="https://fonts.gstatic.com"
          crossOrigin="anonymous"
        />
        <link rel="preconnect" href="https://carboncraft.in" />

        {/* DNS Prefetch for analytics and external services */}
        <link rel="dns-prefetch" href="https://dashboard.carboncraft.in" />
        <link rel="dns-prefetch" href="https://www.googletagmanager.com" />
        <link rel="dns-prefetch" href="https://connect.facebook.net" />
        <link rel="dns-prefetch" href="https://widget.trustpilot.com" />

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
        <Providers>
          <AnalyticsProvider>
            <Header />
            <main className="flex-1 overflow-x-hidden">{children}</main>
            <Footer />
          </AnalyticsProvider>
        </Providers>
      </body>
    </html>
  );
}
