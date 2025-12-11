"use client";

import { m } from "framer-motion";

/**
 * HeroAnimations - Client island for hero section animations
 * Separated to allow HeroSection to be a server component for faster LCP
 */
export default function HeroAnimations() {
  return (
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
  );
}
