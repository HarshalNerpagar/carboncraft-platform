import Link from "next/link";
import HeroAnimations from "./HeroAnimations";

/**
 * HeroSection - Server Component for optimal LCP
 *
 * The LCP image renders immediately without waiting for JS hydration.
 * Animations are isolated to HeroAnimations client island.
 */
export default function HeroSection() {
  return (
    <div className="bg-black text-white relative overflow-hidden">
      <div className="relative flex flex-col-reverse md:flex-row md:items-center px-4 sm:px-6 md:px-12 lg:px-16 pb-8 md:pb-0 md:min-h-[90vh]">
        {/* Left Side Text */}
        <div className="text-center md:text-left md:w-[45%] lg:w-[40%] relative z-10">
          <h1 className="text-[clamp(2.2rem,8vw,4rem)] font-display font-bold leading-[1.1] sm:leading-[1.12] md:leading-[1.15] tracking-normal sm:tracking-wide text-white">
            Convert Your
            <br />
            Plastic Payment
            <br />
            Card To Metal
          </h1>

          {/* Enhanced Hero CTA */}
          <div className="mt-5 sm:mt-6 md:mt-8 space-y-3 sm:space-y-4">
            {/* Main CTA */}
            <Link
              href="/products"
              aria-label="Get premium metal card for Rs. 2,999"
              className="inline-block bg-gradient-to-r from-[#20c8a4] to-[#20c8a4] hover:from-[#20c8a4] hover:to-[#20c8a4] text-black px-6 sm:px-8 lg:px-10 py-3 sm:py-4 lg:py-5 rounded-full font-ui font-semibold text-base sm:text-lg lg:text-lg shadow-xl sm:shadow-2xl hover:shadow-xl transition-all duration-300 transform hover:scale-105 w-full max-w-sm mx-auto sm:mx-0 sm:w-auto text-center"
            >
              Get My Premium Card - ₹2,999
            </Link>

            {/* Urgency & Savings - Client island for animation */}
            <HeroAnimations />
          </div>
        </div>

        {/* Right Side Video */}
        <div className="w-full -mx-2 sm:-mx-3 md:mx-0 md:w-[55%] lg:w-[60%] flex items-center justify-center md:justify-end overflow-hidden">
          <video
            autoPlay
            loop
            muted
            playsInline
            className="w-full max-w-[560px] md:max-w-[750px] h-auto object-contain pointer-events-none animate-fade-in"
          >
            <source src="/cardVideo.webm" type="video/webm" />
          </video>
        </div>
      </div>
    </div>
  );
}
