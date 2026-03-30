import nextDynamic from "next/dynamic";
import { HeroSection } from "@/components/home";

// Force static generation — homepage has no dynamic data
export const dynamic = "force-static";
export const revalidate = 3600;

// Lazy load below-the-fold components for better LCP
const BestsellerSection = nextDynamic(
  () => import("@/components/home/BestsellerSection"),
  { loading: () => <div className="min-h-[500px]" /> }
);
const TrustSection = nextDynamic(() => import("@/components/home/TrustSection"), {
  loading: () => <div className="min-h-[400px]" />,
});
const HowItWorks = nextDynamic(() => import("@/components/home/HowItWorks"), {
  loading: () => <div className="min-h-[300px]" />,
});
const SecuritySection = nextDynamic(
  () => import("@/components/home/SecuritySection"),
  { loading: () => <div className="min-h-[300px]" /> }
);
const HomeFAQ = nextDynamic(() => import("@/components/home/HomeFAQ"), {
  loading: () => <div className="min-h-[200px]" />,
});
const FinalCTA = nextDynamic(() => import("@/components/home/FinalCTA"), {
  loading: () => <div className="min-h-[200px]" />,
});
const StickyCTA = nextDynamic(() => import("@/components/home/StickyCTA"));

// Section separator component
function SectionSeparator() {
  return (
    <div className="w-full h-px bg-gradient-to-r from-transparent via-gray-800 to-transparent my-12 sm:my-16 lg:my-24" />
  );
}

export default function Home() {
  return (
    <div className="bg-black text-white overflow-x-hidden">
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
    </div>
  );
}
