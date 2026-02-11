/**
 * Framer Motion LazyMotion Configuration
 *
 * This file provides optimized motion features for reduced bundle size.
 * Using LazyMotion reduces the framer-motion bundle significantly.
 *
 * Bundle sizes:
 * - Full framer-motion: ~120KB
 * - domMax (with scroll): ~25KB
 * - domAnimation (basic): ~4.6KB
 *
 * IMPORTANT: We use domMax because these components require scroll features:
 * - Timeline.tsx: useScroll, useTransform (scroll-based progress animation)
 * - TrustSection.tsx: whileInView (intersection observer)
 * - FinalCTA.tsx: whileInView (intersection observer)
 *
 * PERFORMANCE OPTIMIZATION (Dec 2025):
 * - HeroSection is now a server component (LCP image renders without JS)
 * - domMax is loaded asynchronously and doesn't block initial render
 * - To reduce JS further, refactor Timeline to CSS scroll-driven animations
 */

// Using domMax for scroll animation support (useScroll, useTransform, whileInView)
const loadFeatures = () =>
  import("framer-motion").then((mod) => mod.domMax);

export { loadFeatures };
