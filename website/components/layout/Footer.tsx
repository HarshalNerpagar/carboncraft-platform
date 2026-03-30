import Link from "next/link";
import Image from "next/image";
import { IMAGE_SIZES } from "@/lib/image-sizes";

// All footer links
const footerLinks = [
  { href: "/", label: "Home" },
  { href: "/products", label: "Collection" },
  { href: "/contact", label: "Contact" },
  { href: "/privacy-policy", label: "Privacy" },
  { href: "/terms-of-service", label: "Terms" },
  { href: "/refund-policy", label: "Refunds" },
];

// Payment method logos
const paymentMethods = [
  { src: "/images/visa1.webp", alt: "Visa" },
  { src: "/images/mastercard.webp", alt: "Mastercard" },
  { src: "/images/phonepe.webp", alt: "PhonePe" },
  { src: "/images/razorpay.webp", alt: "Razorpay" },
  { src: "/images/gpay.webp", alt: "Google Pay" },
];

export default function Footer() {
  const currentYear = new Date().getFullYear();

  return (
    <footer className="bg-black border-t border-gray-800/50">
      <div className="max-w-6xl mx-auto px-4 sm:px-6 py-8 sm:py-10">

        {/* Desktop Layout */}
        <div className="hidden md:flex items-start justify-between gap-8">
          {/* Brand */}
          <div className="flex-shrink-0">
            <Image
              src="/images/logo.webp"
              alt="CarbonCraft"
              width={120}
              height={48}
              sizes={IMAGE_SIZES.logo}
              className="h-10 w-auto mb-3"
            />
            <p className="text-gray-500 text-sm max-w-[240px] leading-relaxed">
              Premium metal credit cards with laser-engraved designs.
            </p>
          </div>

          {/* Links */}
          <nav className="flex gap-8">
            {footerLinks.map((link) => (
              <Link
                key={link.href}
                href={link.href}
                className="text-gray-400 hover:text-[#DDBE64] text-sm transition-colors"
              >
                {link.label}
              </Link>
            ))}
          </nav>

          {/* Contact */}
          <div className="flex-shrink-0 text-right space-y-1">
            <a
              href="tel:+918421373429"
              className="block text-gray-400 hover:text-[#DDBE64] text-sm transition-colors"
            >
              +91 8421373429
            </a>
            <a
              href="mailto:support@carboncraft.in"
              className="block text-gray-400 hover:text-[#DDBE64] text-sm transition-colors"
            >
              support@carboncraft.in
            </a>
          </div>
        </div>

        {/* Mobile Layout */}
        <div className="md:hidden text-center">
          {/* Logo */}
          <Image
            src="/images/logo.webp"
            alt="CarbonCraft"
            width={100}
            height={40}
            sizes={IMAGE_SIZES.logo}
            className="h-8 w-auto mx-auto mb-4"
          />

          {/* Links Row */}
          <nav className="flex flex-wrap justify-center gap-x-3 gap-y-2 text-xs mb-4">
            {footerLinks.map((link, index) => (
              <span key={link.href} className="flex items-center gap-3">
                <Link
                  href={link.href}
                  className="text-gray-400 hover:text-[#DDBE64] transition-colors"
                >
                  {link.label}
                </Link>
                {index < footerLinks.length - 1 && <span className="text-gray-700">·</span>}
              </span>
            ))}
          </nav>

          {/* Contact Row */}
          <div className="flex justify-center gap-3 text-xs text-gray-400 mb-6">
            <a href="tel:+918421373429" className="hover:text-[#DDBE64] transition-colors">
              +91 8421373429
            </a>
            <span className="text-gray-700">|</span>
            <a href="mailto:support@carboncraft.in" className="hover:text-[#DDBE64] transition-colors">
              support@carboncraft.in
            </a>
          </div>
        </div>

        {/* Bottom Bar - Both Mobile & Desktop */}
        <div className="flex flex-col sm:flex-row items-center justify-between gap-4 pt-6 border-t border-gray-800/50">
          {/* Payment Methods */}
          <div className="flex items-center gap-1.5">
            {paymentMethods.map((method) => (
              <div
                key={method.alt}
                className="bg-white rounded h-5 px-1 flex items-center"
              >
                <Image
                  src={method.src}
                  alt={method.alt}
                  width={32}
                  height={18}
                  sizes={IMAGE_SIZES.paymentIcon}
                  className="h-3.5 w-auto object-contain"
                />
              </div>
            ))}
          </div>

          {/* Copyright - using gray-400 for better contrast accessibility */}
          <p className="text-gray-400 text-xs">
            © {currentYear} <span className="text-[#DDBE64]">CarbonCraft</span>. All rights reserved.
          </p>
        </div>
      </div>
    </footer>
  );
}
