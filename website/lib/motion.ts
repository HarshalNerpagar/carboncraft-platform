/**
 * Framer Motion LazyMotion Configuration
 *
 * Using domAnimation (~4.6KB) instead of domMax (~25KB).
 * All scroll-aware features (useScroll, useTransform, whileInView) have been
 * replaced with CSS scroll-driven animations and IntersectionObserver hooks.
 * Only AnimatePresence + enter/exit (Header mobile menu) remains.
 */
const loadFeatures = () =>
  import("framer-motion").then((mod) => mod.domAnimation);

export { loadFeatures };
