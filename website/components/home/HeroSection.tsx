"use client";

import { m } from "framer-motion";
import Image from "next/image";
import Link from "next/link";
import { IMAGE_SIZES, BLUR_DATA_URL } from "@/lib/image-sizes";

export default function HeroSection() {
  return (
    <div className="bg-black text-white relative">
      {/* Background Glow Effect - positioned to extend into Best Sellers section */}
      <div className="absolute left-[-180px] bottom-[-300px] w-[500px] h-[800px] bg-yellow-500 opacity-25 blur-[150px] pointer-events-none z-0" />
      <div className="relative flex flex-col-reverse md:flex-row items-center justify-between px-2 sm:px-4 md:px-10 pt-0 pb-6 sm:pb-8 md:py-10 min-h-[70vh] sm:min-h-[75vh] md:min-h-[90vh]">
        {/* Left Side Text */}
        <div className="text-center md:text-left max-w-lg px-4 md:px-0 relative z-10">
          <h1 className="text-[clamp(2.4rem,10vw,4.5rem)] font-display font-bold md:ml-6 leading-[1.0] sm:leading-[1.05] md:leading-[1.1] tracking-normal sm:tracking-wide text-white">
            YOUR CARD,
            <br />
            <span className="text-[#DDBE64] font-extrabold">YOUR IDENTITY</span>
          </h1>

          {/* Enhanced Hero CTA */}
          <div className="mt-4 sm:mt-5 md:mt-6 md:ml-6 space-y-3 sm:space-y-4">
            {/* Main CTA */}
            <Link
              href="/products"
              aria-label="Get premium metal card for Rs. 2,999"
              className="inline-block bg-gradient-to-r from-[#DDBE64] to-yellow-400 hover:from-yellow-400 hover:to-[#DDBE64] text-black px-6 sm:px-8 lg:px-10 py-3 sm:py-4 lg:py-5 rounded-full font-ui font-semibold text-base sm:text-lg lg:text-lg shadow-xl sm:shadow-2xl hover:shadow-xl transition-all duration-300 transform hover:scale-105 w-full max-w-sm mx-auto sm:mx-0 sm:w-auto text-center"
            >
              Get My Premium Card - ₹2,999
            </Link>

            {/* Urgency & Savings */}
            <m.div
              className="text-center md:text-left"
              initial={{ opacity: 0 }}
              animate={{ opacity: 1 }}
              transition={{ delay: 0.8, duration: 0.8 }}
            >
              <p className="text-yellow-400 font-ui font-bold text-sm tracking-wide">
                SAVE Rs. 1,600 TODAY{" "}
                <span className="line-through text-gray-400 font-normal">
                  Rs. 4,599
                </span>
              </p>
            </m.div>
          </div>
        </div>

        {/* Right Side Image - Responsive sizing with CSS-based hover */}
        <div className="relative mb-4 sm:mb-6 md:mt-0 z-0">
          <m.div
            initial={{ opacity: 0 }}
            animate={{ opacity: 1 }}
            transition={{ duration: 0.3 }}
            className="md:hover:scale-[1.02] transition-transform duration-300"
          >
            <Image
              src="/images/trial.webp"
              alt="Carbon Craft Premium Metal Card"
              width={700}
              height={467}
              sizes="(max-width: 640px) 350px, (max-width: 768px) 450px, 700px"
              className="w-[350px] sm:w-[450px] md:w-[700px] h-auto object-cover rounded-lg relative left-[30px] sm:left-[50px] md:left-[-20px] pointer-events-none"
              priority
              fetchPriority="high"
              placeholder="blur"
              blurDataURL={BLUR_DATA_URL}
            />
          </m.div>
        </div>
      </div>
    </div>
  );
}
