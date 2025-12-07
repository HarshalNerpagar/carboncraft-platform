"use client";

import { useState, useEffect, useCallback } from "react";
import Link from "next/link";
import Image from "next/image";
import { usePathname } from "next/navigation";
import { FaBars, FaTimes } from "react-icons/fa";
import { m, AnimatePresence, type Variants } from "framer-motion";
import { IMAGE_SIZES } from "@/lib/image-sizes";

// Navigation items configuration
const navItems = [
  { href: "/", label: "Home" },
  { href: "/contact", label: "Contact" },
  { href: "/security", label: "Security" },
  { href: "/schedule", label: "Schedule" },
  { href: "/faq", label: "FAQ" },
];

export default function Header() {
  const pathname = usePathname();
  const [menuOpen, setMenuOpen] = useState(false);
  const [messageIndex, setMessageIndex] = useState(0);

  const messages = [
    "🚀 FREE PRIORITY SHIPPING • ALL ORDERS",
    "⚡ SAVE ₹500 TODAY • LIMITED TIME OFFER",
    "🏆 JOIN 5000+ SATISFIED CUSTOMERS",
  ];

  // Close menu handler
  const closeMenu = useCallback(() => setMenuOpen(false), []);

  // Carousel Effect for Announcement Bar
  useEffect(() => {
    const interval = setInterval(() => {
      setMessageIndex((prevIndex) => (prevIndex + 1) % messages.length);
    }, 3000);
    return () => clearInterval(interval);
  }, [messages.length]);

  // Lock body scroll when menu is open
  useEffect(() => {
    const html = document.documentElement;
    const body = document.body;

    if (menuOpen) {
      html.style.overflow = "hidden";
      body.style.overflow = "hidden";
      body.style.touchAction = "none";
    } else {
      html.style.overflow = "";
      body.style.overflow = "";
      body.style.touchAction = "";
    }

    return () => {
      html.style.overflow = "";
      body.style.overflow = "";
      body.style.touchAction = "";
    };
  }, [menuOpen]);

  // Handle escape key to close menu
  useEffect(() => {
    const handleEscape = (e: KeyboardEvent) => {
      if (e.key === "Escape" && menuOpen) {
        closeMenu();
      }
    };
    document.addEventListener("keydown", handleEscape);
    return () => document.removeEventListener("keydown", handleEscape);
  }, [menuOpen, closeMenu]);

  // Close menu on route change
  useEffect(() => {
    closeMenu();
  }, [pathname, closeMenu]);

  // Animation variants
  const menuVariants: Variants = {
    closed: {
      x: "-100%",
      transition: {
        type: "tween",
        duration: 0.3,
        ease: [0.4, 0, 0.2, 1],
      },
    },
    open: {
      x: 0,
      transition: {
        type: "tween",
        duration: 0.3,
        ease: [0.4, 0, 0.2, 1],
      },
    },
  };

  const overlayVariants: Variants = {
    closed: {
      opacity: 0,
      transition: {
        duration: 0.25,
        ease: "easeOut" as const,
      },
    },
    open: {
      opacity: 1,
      transition: {
        duration: 0.25,
        ease: "easeOut" as const,
      },
    },
  };

  const itemVariants: Variants = {
    closed: { opacity: 0, x: -20 },
    open: (i: number) => ({
      opacity: 1,
      x: 0,
      transition: {
        delay: i * 0.05,
        duration: 0.3,
        ease: [0.4, 0, 0.2, 1],
      },
    }),
  };

  return (
    <div className="relative">
      <header className="w-full bg-black text-[#DDBE64] py-4 border-b border-[#DDBE64]/20">
        {/* Header Content */}
        <div className="flex items-center justify-center px-4 relative">
          {/* Mobile Menu Button */}
          <button
            className="md:hidden absolute left-0 p-2 hover:bg-gray-900 rounded-lg transition-colors"
            onClick={() => setMenuOpen(true)}
            aria-label="Open menu"
          >
            <FaBars className="text-xl text-[#DDBE64]" />
          </button>

          {/* Logo */}
          <Link href="/" className="flex-shrink-0">
            <Image
              src="/images/logo.webp"
              alt="Carbon Craft"
              width={120}
              height={48}
              sizes={IMAGE_SIZES.logo}
              className="h-12 w-auto"
              priority
            />
          </Link>
        </div>

        {/* Premium Desktop Navigation */}
        <nav className="hidden md:block mt-6 mb-3">
          <div className="bg-gray-900/30 backdrop-blur-sm rounded-full py-3 px-6 border border-[#DDBE64]/20 max-w-4xl mx-auto">
            <ul className="flex justify-center gap-6 lg:gap-8 xl:gap-12 font-ui font-medium text-sm tracking-wider">
              {navItems.map((item) => {
                const isActive = pathname === item.href;
                return (
                  <li key={item.href}>
                    <Link
                      href={item.href}
                      className={`relative group px-4 py-2 whitespace-nowrap transition-colors duration-200 ${
                        isActive
                          ? "text-yellow-400"
                          : "text-[#DDBE64] hover:text-yellow-400"
                      }`}
                    >
                      {item.label.toUpperCase()}
                      <span
                        className={`absolute bottom-0 left-1/2 transform -translate-x-1/2 h-0.5 bg-[#DDBE64] transition-all duration-300 ${
                          isActive ? "w-full" : "w-0 group-hover:w-full"
                        }`}
                      />
                    </Link>
                  </li>
                );
              })}
            </ul>
          </div>
        </nav>

        {/* Mobile Menu with AnimatePresence */}
        <AnimatePresence mode="wait">
          {menuOpen && (
            <>
              {/* Overlay */}
              <m.div
                className="fixed inset-0 bg-black/70 backdrop-blur-sm z-[999998] md:hidden"
                variants={overlayVariants}
                initial="closed"
                animate="open"
                exit="closed"
                onClick={closeMenu}
                aria-hidden="true"
              />

              {/* Slide-out Menu */}
              <m.div
                className="fixed top-0 left-0 w-[85vw] max-w-[320px] h-full bg-black text-white z-[999999] md:hidden shadow-2xl flex flex-col"
                variants={menuVariants}
                initial="closed"
                animate="open"
                exit="closed"
                drag="x"
                dragConstraints={{ left: -320, right: 0 }}
                dragSnapToOrigin
                dragElastic={{ left: 0.1, right: 0 }}
                onDragEnd={(_, info) => {
                  if (info.offset.x < -80 || info.velocity.x < -300) {
                    closeMenu();
                  }
                }}
              >
                {/* Header */}
                <div className="flex items-center justify-between p-5 border-b border-gray-800/80 flex-shrink-0">
                  <Image
                    src="/images/logo.webp"
                    alt="Carbon Craft"
                    width={90}
                    height={36}
                    sizes={IMAGE_SIZES.logoMobile}
                    className="h-9 w-auto"
                  />
                  <button
                    onClick={closeMenu}
                    className="p-2.5 hover:bg-gray-800 active:bg-gray-700 rounded-xl transition-colors duration-150"
                    aria-label="Close menu"
                  >
                    <FaTimes className="text-lg text-[#DDBE64]" />
                  </button>
                </div>

                {/* Navigation Links */}
                <nav className="flex-1 py-4 overflow-y-auto">
                  {navItems.map((item, index) => {
                    const isActive = pathname === item.href;
                    return (
                      <m.div
                        key={item.href}
                        custom={index}
                        variants={itemVariants}
                        initial="closed"
                        animate="open"
                      >
                        <Link
                          href={item.href}
                          onClick={closeMenu}
                          className={`flex items-center px-6 py-4 hover:bg-gray-900/80 active:bg-gray-800 transition-colors duration-150 font-ui font-medium text-[15px] border-l-[3px] ${
                            isActive
                              ? "text-yellow-400 border-[#DDBE64] bg-gray-900/50"
                              : "text-[#DDBE64] border-transparent hover:border-[#DDBE64]"
                          }`}
                        >
                          {item.label}
                        </Link>
                      </m.div>
                    );
                  })}
                </nav>

                {/* Footer CTA */}
                <m.div
                  className="p-5 border-t border-gray-800/80 flex-shrink-0"
                  style={{
                    paddingBottom: "max(1.25rem, env(safe-area-inset-bottom))",
                  }}
                  custom={navItems.length}
                  variants={itemVariants}
                  initial="closed"
                  animate="open"
                >
                  <Link
                    href="/products"
                    onClick={closeMenu}
                    className="block w-full bg-[#DDBE64] hover:bg-yellow-400 active:bg-yellow-500 text-black py-3.5 rounded-xl font-ui font-bold text-[15px] text-center transition-colors duration-150 shadow-lg"
                  >
                    Get Premium Card
                  </Link>
                </m.div>
              </m.div>
            </>
          )}
        </AnimatePresence>
      </header>
    </div>
  );
}
