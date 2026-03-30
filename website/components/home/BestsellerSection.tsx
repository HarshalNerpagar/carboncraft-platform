"use client";

import { useState, useEffect, useCallback } from "react";
import Image from "next/image";
import Link from "next/link";
import { IMAGE_SIZES, BLUR_DATA_URL } from "@/lib/image-sizes";

const originalCards = [
  { id: 1, image: "/images/card5.webp" },
  { id: 2, image: "/images/card2.webp" },
  { id: 3, image: "/images/card3.webp" },
  { id: 4, image: "/images/card4.webp" },
  { id: 5, image: "/images/card1.webp" },
];

export default function BestsellerSection() {
  // Create infinite loop by duplicating cards
  const cards = [...originalCards, ...originalCards, ...originalCards];

  const [current, setCurrent] = useState(originalCards.length); // Start from middle set
  const [isAutoSliding, setIsAutoSliding] = useState(true);
  const [touchStart, setTouchStart] = useState<number | null>(null);
  const [touchEnd, setTouchEnd] = useState<number | null>(null);

  // Minimum swipe distance
  const minSwipeDistance = 50;

  const nextSlide = useCallback(() => {
    setCurrent((prev) => {
      const next = prev + 1;
      if (next >= cards.length - originalCards.length) {
        return originalCards.length;
      }
      return next;
    });
  }, [cards.length]);

  const prevSlide = useCallback(() => {
    setCurrent((prev) => {
      const next = prev - 1;
      if (next < originalCards.length) {
        return cards.length - originalCards.length - 1;
      }
      return next;
    });
  }, [cards.length]);

  // Auto-slide functionality
  useEffect(() => {
    if (!isAutoSliding) return;

    const interval = setInterval(() => {
      nextSlide();
    }, 4000);

    return () => clearInterval(interval);
  }, [isAutoSliding, nextSlide]);

  const goToSlide = (index: number) => {
    setCurrent(originalCards.length + index);
    setIsAutoSliding(false);
    setTimeout(() => setIsAutoSliding(true), 10000);
  };

  // Touch handlers for swipe
  const onTouchStart = (e: React.TouchEvent) => {
    setTouchEnd(null);
    setTouchStart(e.targetTouches[0].clientX);
  };

  const onTouchMove = (e: React.TouchEvent) => {
    setTouchEnd(e.targetTouches[0].clientX);
  };

  const onTouchEnd = () => {
    if (!touchStart || !touchEnd) return;
    const distance = touchStart - touchEnd;
    const isLeftSwipe = distance > minSwipeDistance;
    const isRightSwipe = distance < -minSwipeDistance;

    if (isLeftSwipe) {
      nextSlide();
      setIsAutoSliding(false);
      setTimeout(() => setIsAutoSliding(true), 10000);
    }
    if (isRightSwipe) {
      prevSlide();
      setIsAutoSliding(false);
      setTimeout(() => setIsAutoSliding(true), 10000);
    }
  };

  return (
    <div className="text-white flex flex-col items-center justify-center py-12 sm:py-16 lg:py-20 overflow-hidden relative">
      <h2 className="text-3xl md:text-5xl font-heading font-bold text-white text-center relative z-10">
        Best <span className="text-[#DDBE64]">Sellers</span>
      </h2>
      <p className="mt-4 sm:mt-6 mb-6 sm:mb-8 text-lg font-body text-gray-300 text-center max-w-2xl mx-auto leading-relaxed px-4">
        Select one of our premium designs, add your name, and checkout!
      </p>

      <div className="relative w-full max-w-5xl flex justify-center items-center px-4 md:px-0 overflow-hidden">
        <div
          className="relative flex items-center justify-center w-[350px] h-[250px] md:w-[700px] md:h-[450px] touch-pan-y cursor-grab active:cursor-grabbing"
          onTouchStart={onTouchStart}
          onTouchMove={onTouchMove}
          onTouchEnd={onTouchEnd}
        >
          {/* Previous Card Preview */}
          <div className="absolute left-[-150px] md:left-[-320px] w-[100px] h-[80px] md:w-[200px] md:h-[150px] opacity-50 scale-90 transition-all duration-500">
            <Image
              src={cards[current - 1]?.image || cards[cards.length - 1].image}
              alt="Previous Card"
              width={200}
              height={150}
              sizes={IMAGE_SIZES.carouselPreview}
              className="w-full h-full rounded-lg object-cover"
              placeholder="blur"
              blurDataURL={BLUR_DATA_URL}
              loading="lazy"
            />
          </div>

          {/* Main Card */}
          <div className="absolute transition-transform duration-500 ease-in-out opacity-100 scale-100">
            <Image
              src={cards[current]?.image}
              alt={`Card ${current + 1}`}
              width={650}
              height={420}
              sizes={IMAGE_SIZES.carouselMain}
              className="w-[320px] h-[220px] md:w-[650px] md:h-[420px] rounded-lg object-cover"
              priority
              placeholder="blur"
              blurDataURL={BLUR_DATA_URL}
            />
          </div>

          {/* Next Card Preview */}
          <div className="absolute right-[-150px] md:right-[-320px] w-[100px] h-[80px] md:w-[200px] md:h-[150px] opacity-50 scale-90 transition-all duration-500">
            <Image
              src={cards[current + 1]?.image || cards[0].image}
              alt="Next Card"
              width={200}
              height={150}
              sizes={IMAGE_SIZES.carouselPreview}
              className="w-full h-full rounded-lg object-cover"
              placeholder="blur"
              blurDataURL={BLUR_DATA_URL}
              loading="lazy"
            />
          </div>
        </div>
      </div>

      {/* Dash Indicators */}
      <div className="flex items-center gap-1.5 mt-4 justify-center">
        {originalCards.map((_, index) => (
          <button
            key={index}
            onClick={() => goToSlide(index)}
            className="p-1"
            aria-label={`Go to slide ${index + 1}`}
          >
            <span
              className={`block rounded-full transition-all duration-300 h-1.5 ${
                current % originalCards.length === index
                  ? "w-5 bg-[#DDBE64]"
                  : "w-1.5 bg-gray-600 hover:bg-gray-500"
              }`}
            />
          </button>
        ))}
      </div>

      <Link
        href="/products"
        className="mt-8 sm:mt-12 bg-gradient-to-r from-[#DDBE64] to-yellow-400 hover:from-yellow-400 hover:to-[#DDBE64] text-black px-6 sm:px-8 lg:px-10 py-3 sm:py-4 lg:py-4 text-base sm:text-lg lg:text-lg font-ui font-medium sm:font-semibold lg:font-semibold rounded-full shadow-lg sm:shadow-xl lg:shadow-xl hover:shadow-xl transition-all duration-300 transform hover:scale-105 w-full max-w-sm sm:max-w-md text-center inline-block"
      >
        Shop Best Sellers - ₹2,999
      </Link>

      <p className="text-yellow-400 font-ui font-semibold text-sm mt-3 sm:mt-4">
        Limited Time: Save ₹12,000 Today
      </p>
    </div>
  );
}
