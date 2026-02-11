/**
 * Image Sizes Configuration
 *
 * Centralized sizes props for Next.js Image components to ensure
 * optimal image loading and prevent layout shift.
 *
 * Format: "(condition) size, (condition) size, default"
 * - Conditions: max-width breakpoints (mobile-first)
 * - Sizes: viewport width (vw) or fixed pixels (px)
 */

export const IMAGE_SIZES = {
  // Hero section - large image with responsive scaling
  // 100vw on mobile, 50vw on desktop
  hero: "(max-width: 768px) 100vw, 50vw",

  // Product card in grid - 4-col desktop, 3-col tablet, 2-col mobile
  // Accounts for grid gaps and container padding
  productCard: "(max-width: 640px) 50vw, (max-width: 1024px) 33vw, 25vw",

  // Product main image on detail page
  // Full width mobile, 50% desktop
  productMain: "(max-width: 768px) 100vw, 50vw",

  // Product thumbnail in gallery
  productThumbnail: "80px",

  // Carousel card images (Bestseller section)
  // Large center card: ~650px desktop, ~320px mobile
  carouselMain: "(max-width: 768px) 320px, 650px",

  // Carousel preview cards (smaller side cards)
  carouselPreview: "(max-width: 768px) 100px, 200px",

  // Logo in header/footer
  logo: "120px",

  // Logo in mobile menu (smaller)
  logoMobile: "90px",

  // Security section icons
  securityIcon: "96px",

  // How it works / Timeline images
  timelineImage: "(max-width: 768px) 100vw, 500px",

  // Payment method icons in footer
  paymentIcon: "40px",

  // Avatar/profile images (if needed)
  avatar: "48px",
} as const;

/**
 * Blur placeholder data URL
 * A minimal 10x10 gray placeholder that works for any image
 * Generated with: https://png-pixel.com/ (10x10 #1a1a1a)
 */
export const BLUR_DATA_URL =
  "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAoAAAAKCAYAAACNMs+9AAAAFUlEQVR42mNk+M9Qz4AEGEYVjCoEAKRzB3K9v/+LAAAAAElFTkSuQmCC";

/**
 * Product image blur placeholder (slightly different tone)
 * A minimal warm-tinted placeholder that matches the site's aesthetic
 */
export const PRODUCT_BLUR_DATA_URL =
  "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAoAAAAKCAYAAACNMs+9AAAAAXNSR0IArs4c6QAAAARnQU1BAACxjwv8YQUAAAAJcEhZcwAADsMAAA7DAcdvqGQAAAAZSURBVChTY/j///9/BgYGEGAYVUgiJCgEAAK+A4yFqUYBAAAAAElFTkSuQmCC";
