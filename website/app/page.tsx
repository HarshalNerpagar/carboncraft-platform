import dynamic from "next/dynamic";
import { HeroSection, BestsellerSection } from "@/components/home";

// Lazy load below-the-fold components for better LCP
const TrustSection = dynamic(() => import("@/components/home/TrustSection"), {
  loading: () => <div className="min-h-[400px]" />,
});
const HowItWorks = dynamic(() => import("@/components/home/HowItWorks"), {
  loading: () => <div className="min-h-[300px]" />,
});
const SecuritySection = dynamic(
  () => import("@/components/home/SecuritySection"),
  { loading: () => <div className="min-h-[300px]" /> }
);
const HomeFAQ = dynamic(() => import("@/components/home/HomeFAQ"), {
  loading: () => <div className="min-h-[200px]" />,
});
const FinalCTA = dynamic(() => import("@/components/home/FinalCTA"), {
  loading: () => <div className="min-h-[200px]" />,
});
const StickyCTA = dynamic(() => import("@/components/home/StickyCTA"));

// WebSite structured data for search engines
const websiteSchema = {
  "@context": "https://schema.org",
  "@type": "WebSite",
  name: "CarbonCraft",
  url: "https://carboncraft.in",
  description:
    "Premium metal credit card customization service in India. Transform your cards into laser-engraved metal masterpieces.",
  potentialAction: {
    "@type": "SearchAction",
    target: "https://carboncraft.in/products?search={search_term_string}",
    "query-input": "required name=search_term_string",
  },
};

// Section separator component
function SectionSeparator() {
  return (
    <div className="w-full h-px bg-gradient-to-r from-transparent via-gray-800 to-transparent my-12 sm:my-16 lg:my-24" />
  );
}

export default function Home() {
  return (
    <main className="bg-black text-white overflow-x-hidden">
      {/* WebSite Structured Data */}
      <script
        type="application/ld+json"
        dangerouslySetInnerHTML={{ __html: JSON.stringify(websiteSchema) }}
      />
      {/* Hero Section */}
      <HeroSection />

      {/* Best Sellers Section - relative z-index to let glow show through */}
      <div className="py-8 sm:py-10 lg:py-12 mt-0 sm:mt-4 lg:mt-0 relative">
        <BestsellerSection />
      </div>

      {/* Trust & Testimonials Section */}
      <TrustSection />

      <SectionSeparator />

      {/* How It Works Section */}
      <div className="py-12 sm:py-16 lg:py-24">
        <HowItWorks />
      </div>

      <SectionSeparator />

      {/* Security Section */}
      <div className="py-12 sm:py-16 lg:py-24">
        <SecuritySection />
      </div>

      <SectionSeparator />

      {/* Final Conversion CTA */}
      <FinalCTA />

      {/* FAQ Section */}
      <div className="py-12 sm:py-16 lg:py-24">
        <HomeFAQ />
      </div>

      {/* Mobile Sticky CTA */}
      <StickyCTA />
    </main>
  );
}
