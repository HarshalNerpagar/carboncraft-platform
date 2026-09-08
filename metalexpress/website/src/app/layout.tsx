import type { Metadata, Viewport } from "next";
import { Bodoni_Moda, Inter_Tight, JetBrains_Mono } from "next/font/google";
import "./globals.css";
import { SelectionProvider } from "@/components/SelectionContext";

// High-contrast editorial Didone for luxury display moments
const display = Bodoni_Moda({
  subsets: ["latin"],
  variable: "--font-display",
  display: "swap",
  weight: ["400", "500", "600", "700"],
});

// Crisp modern grotesk for UI, body, and prices
const body = Inter_Tight({
  subsets: ["latin"],
  variable: "--font-body",
  display: "swap",
  weight: ["300", "400", "500", "600", "700"],
});

// Reserved for tiny technical ticks only
const mono = JetBrains_Mono({
  subsets: ["latin"],
  variable: "--font-mono",
  display: "swap",
  weight: ["400", "500"],
});

export const viewport: Viewport = {
  width: "device-width",
  initialScale: 1,
  maximumScale: 5,
  themeColor: "#F6F7F8",
};

export const metadata: Metadata = {
  title: {
    default: "MetalExpress — Your American Express Card, Reborn in Metal",
    template: "%s | MetalExpress",
  },
  description:
    "Transform your American Express card into a hand-finished metal card. Expert chip transfer, returned within 24 hours, fully insured. Over 2,000 cards converted across India.",
  keywords: [
    "metal credit card",
    "American Express metal card",
    "AmEx metal conversion",
    "metal card India",
    "chip transfer service",
    "premium metal cards",
    "luxury credit cards",
    "card conversion India",
    "metal debit cards",
    "MetalExpress",
  ],
  authors: [{ name: "MetalExpress", url: "https://metalexpress.in" }],
  creator: "MetalExpress",
  publisher: "MetalExpress",
  formatDetection: {
    email: false,
    address: false,
    telephone: false,
  },
  metadataBase: new URL("https://metalexpress.in"),
  alternates: {
    canonical: "/",
  },
  openGraph: {
    title: "MetalExpress — Your American Express Card, Reborn in Metal",
    description:
      "Keep your number. Expert chip transfer onto premium metal. Returned in 24 hours, fully insured. Over 2,000 cards converted.",
    url: "https://metalexpress.in",
    siteName: "MetalExpress",
    locale: "en_IN",
    type: "website",
    images: [
      {
        url: "/og-image.webp",
        width: 1200,
        height: 630,
        alt: "MetalExpress Premium Metal Card Conversion",
      },
    ],
  },
  twitter: {
    card: "summary_large_image",
    title: "MetalExpress — Your Card, Reborn in Metal",
    description:
      "Expert chip transfer onto premium metal. Returned in 24 hours, fully insured.",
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

// JSON-LD Structured Data for Organization / LocalBusiness
const organizationJsonLd = {
  "@context": "https://schema.org",
  "@type": ["Organization", "LocalBusiness"],
  "@id": "https://metalexpress.in/#organization",
  name: "MetalExpress",
  legalName: "MetalExpress",
  description:
    "India's premium American Express metal card conversion service. Expert chip transfer onto hand-finished metal cards, returned within 24 hours, fully insured.",
  url: "https://metalexpress.in",
  image: "https://metalexpress.in/og-image.webp",
  sameAs: [],
  contactPoint: [
    {
      "@type": "ContactPoint",
      contactType: "customer support",
      email: "hello@metalexpress.app",
      areaServed: "IN",
      availableLanguage: ["English", "Hindi"],
    },
  ],
  address: {
    "@type": "PostalAddress",
    addressCountry: "IN",
    addressRegion: "India",
  },
  priceRange: "₹₹₹",
  currenciesAccepted: "INR",
  paymentAccepted: "Credit Card, Debit Card, UPI, Net Banking",
  hasOfferCatalog: {
    "@type": "OfferCatalog",
    name: "Card Conversion Services",
    itemListElement: [
      {
        "@type": "OfferCatalog",
        name: "American Express Metal Conversion",
        description:
          "Chip transfer of your existing American Express card onto a hand-finished metal card. Original card destroyed; number preserved.",
      },
      {
        "@type": "OfferCatalog",
        name: "Custom Engraving",
        description:
          "Personalised laser engraving on the metal card face.",
      },
    ],
  },
  areaServed: {
    "@type": "Country",
    name: "India",
  },
  slogan: "Your card, reborn in metal.",
  foundingDate: "2024",
  knowsAbout: [
    "Metal Credit Cards",
    "American Express Card Conversion",
    "EMV Chip Transfer",
    "Premium Card Finishing",
    "Laser Engraving",
  ],
};

// JSON-LD WebSite structured data for sitelinks search
const websiteJsonLd = {
  "@context": "https://schema.org",
  "@type": "WebSite",
  "@id": "https://metalexpress.in/#website",
  name: "MetalExpress",
  url: "https://metalexpress.in",
  description:
    "Premium American Express metal card conversion service in India.",
  publisher: {
    "@id": "https://metalexpress.in/#organization",
  },
  inLanguage: "en-IN",
};

export default function RootLayout({
  children,
}: {
  children: React.ReactNode;
}) {
  return (
    <html
      lang="en"
      className={`${display.variable} ${body.variable} ${mono.variable}`}
    >
      <head>
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{
            __html: JSON.stringify(organizationJsonLd),
          }}
        />
        <script
          type="application/ld+json"
          dangerouslySetInnerHTML={{
            __html: JSON.stringify(websiteJsonLd),
          }}
        />
      </head>
      <body className="bg-porcelain text-ink antialiased font-body">
        <SelectionProvider>{children}</SelectionProvider>
      </body>
    </html>
  );
}
