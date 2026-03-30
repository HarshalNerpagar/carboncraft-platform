"use client";

import { useState, useRef, useEffect, useCallback, memo, useMemo } from "react";
import Image from "next/image";

// Load only 10 reviews initially (~8KB vs 83KB full set)
const initialReviewsData = require("@/lib/reviews_initial.json");

// Star icon component
const StarIcon = memo(function StarIcon() {
  return (
    <svg className="w-4 h-4 fill-current" viewBox="0 0 20 20">
      <path d="M9.049 2.927c.3-.921 1.603-.921 1.902 0l1.07 3.292a1 1 0 00.95.69h3.462c.969 0 1.371 1.24.588 1.81l-2.8 2.034a1 1 0 00-.364 1.118l1.07 3.292c.3.921-.755 1.688-1.54 1.118l-2.8-2.034a1 1 0 00-1.175 0l-2.8 2.034c-.784.57-1.838-.197-1.539-1.118l1.07-3.292a1 1 0 00-.364-1.118L2.98 8.72c-.783-.57-.38-1.81.588-1.81h3.461a1 1 0 00.951-.69l1.07-3.292z" />
    </svg>
  );
});

// Chevron icons
const ChevronLeft = memo(function ChevronLeft() {
  return (
    <svg
      className="w-6 h-6"
      fill="none"
      stroke="currentColor"
      viewBox="0 0 24 24"
    >
      <path
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeWidth={2}
        d="M15 19l-7-7 7-7"
      />
    </svg>
  );
});

const ChevronRight = memo(function ChevronRight() {
  return (
    <svg
      className="w-6 h-6"
      fill="none"
      stroke="currentColor"
      viewBox="0 0 24 24"
    >
      <path
        strokeLinecap="round"
        strokeLinejoin="round"
        strokeWidth={2}
        d="M9 5l7 7-7 7"
      />
    </svg>
  );
});

interface Review {
  data_id: string;
  customer_name: string;
  is_verified: boolean;
  review_date: string;
  star_rating: number;
  review_text: string;
  product_name: string;
  product_image: string;
  customer_image: string;
}

const Testimonials = memo(function Testimonials() {
  // Start with 10 reviews, load full set on first interaction
  const [baseReviews, setBaseReviews] = useState<Review[]>(
    initialReviewsData.reviews as Review[]
  );
  const [fullLoaded, setFullLoaded] = useState(false);

  const loadFullReviews = useCallback(() => {
    if (fullLoaded) return;
    setFullLoaded(true);
    import("@/lib/reviews_data_ranked.json").then((mod) => {
      setBaseReviews(mod.reviews as Review[]);
    });
  }, [fullLoaded]);
  const [currentSlide, setCurrentSlide] = useState(baseReviews.length);
  const [selectedReview, setSelectedReview] = useState<Review | null>(null);
  const [isAutoPlaying, setIsAutoPlaying] = useState(true);
  const [visibleRange, setVisibleRange] = useState({ start: 0, end: 5 });
  const scrollRef = useRef<HTMLDivElement>(null);
  const autoPlayRef = useRef<NodeJS.Timeout | null>(null);

  // Triple array for infinite scroll (using limited reviews)
  const reviews = useMemo(
    () => [...baseReviews, ...baseReviews, ...baseReviews],
    [baseReviews]
  );

  const formatReviewText = (text: string) => {
    return text.length > 150 ? text.substring(0, 150) + "..." : text;
  };

  const scrollToSlide = useCallback((slideIndex: number) => {
    if (!scrollRef.current) return;
    const container = scrollRef.current;
    const card = container.children[slideIndex] as HTMLElement;
    if (!card) return;

    const containerRect = container.getBoundingClientRect();
    const cardRect = card.getBoundingClientRect();
    const scrollLeft =
      card.offsetLeft - containerRect.width / 2 + cardRect.width / 2;

    container.scrollTo({
      left: scrollLeft,
      behavior: "smooth",
    });
  }, []);

  const stopAutoPlay = useCallback(() => {
    setIsAutoPlaying(false);
    if (autoPlayRef.current) {
      clearInterval(autoPlayRef.current);
      autoPlayRef.current = null;
    }
  }, []);

  const nextSlide = useCallback(() => {
    loadFullReviews();
    setCurrentSlide((prev) => {
      const next = prev + 1;
      if (next >= baseReviews.length * 2) {
        setTimeout(() => {
          const middleIndex = baseReviews.length;
          setCurrentSlide(middleIndex);
          scrollToSlide(middleIndex);
        }, 300);
      }
      scrollToSlide(next);
      return next;
    });
    stopAutoPlay();
  }, [baseReviews.length, scrollToSlide, stopAutoPlay, loadFullReviews]);

  const prevSlide = useCallback(() => {
    loadFullReviews();
    setCurrentSlide((prev) => {
      const next = prev - 1;
      if (next < baseReviews.length) {
        setTimeout(() => {
          const middleIndex = baseReviews.length * 2 - 1;
          setCurrentSlide(middleIndex);
          scrollToSlide(middleIndex);
        }, 300);
      }
      scrollToSlide(next);
      return next;
    });
    stopAutoPlay();
  }, [baseReviews.length, scrollToSlide, stopAutoPlay, loadFullReviews]);

  const goToSlide = useCallback(
    (index: number) => {
      setCurrentSlide(index);
      scrollToSlide(index);
      stopAutoPlay();
    },
    [scrollToSlide, stopAutoPlay]
  );

  // Auto-play functionality
  useEffect(() => {
    if (!isAutoPlaying) return;

    autoPlayRef.current = setInterval(() => {
      setCurrentSlide((prev) => {
        const next = prev + 1;
        if (next >= baseReviews.length * 2) {
          const middleIndex = baseReviews.length;
          scrollToSlide(middleIndex);
          return middleIndex;
        }
        scrollToSlide(next);
        return next;
      });
    }, 5000);

    return () => {
      if (autoPlayRef.current) {
        clearInterval(autoPlayRef.current);
      }
    };
  }, [isAutoPlaying, baseReviews.length, scrollToSlide]);

  return (
    <div className="relative bg-black py-5">

      <div className="relative max-w-7xl mx-auto">
        {/* Reviews Slider Container */}
        <div className="relative">
          {/* Navigation Buttons */}
          <button
            onClick={prevSlide}
            className="hidden md:flex absolute left-0 top-1/2 -translate-y-1/2 z-20 bg-gradient-to-r from-gray-800/90 to-gray-700/90 hover:from-[#DDBE64]/20 hover:to-gray-700/90 text-[#DDBE64] p-3 rounded-full backdrop-blur-md transition-all duration-300 hover:scale-110 active:scale-95 shadow-lg hover:shadow-[#DDBE64]/30 border border-gray-700/50 hover:border-[#DDBE64]/50"
            aria-label="Previous review"
          >
            <ChevronLeft />
          </button>

          <button
            onClick={nextSlide}
            className="hidden md:flex absolute right-0 top-1/2 -translate-y-1/2 z-20 bg-gradient-to-l from-gray-800/90 to-gray-700/90 hover:from-[#DDBE64]/20 hover:to-gray-700/90 text-[#DDBE64] p-3 rounded-full backdrop-blur-md transition-all duration-300 hover:scale-110 active:scale-95 shadow-lg hover:shadow-[#DDBE64]/30 border border-gray-700/50 hover:border-[#DDBE64]/50"
            aria-label="Next review"
          >
            <ChevronRight />
          </button>

          {/* Scrollable Reviews Container */}
          <div
            ref={scrollRef}
            className="flex overflow-x-auto gap-6 px-4 md:px-12 py-8 scroll-smooth snap-x snap-mandatory"
            style={{
              scrollbarWidth: "none",
              msOverflowStyle: "none",
              WebkitOverflowScrolling: "touch",
            }}
            onTouchStart={stopAutoPlay}
            onMouseDown={stopAutoPlay}
          >
            {reviews.map((review, index) => (
              <div
                key={`${review.data_id}-${index}`}
                className="flex-shrink-0 w-[320px] sm:w-[380px] snap-center"
              >
                <div
                  className="bg-gradient-to-br from-gray-900/95 to-gray-800/95 backdrop-blur-sm rounded-2xl overflow-hidden border border-gray-700/50 hover:border-[#DDBE64]/50 transition-all duration-500 cursor-pointer h-[520px] flex flex-col shadow-lg hover:shadow-[#DDBE64]/20 hover:shadow-2xl hover:-translate-y-1"
                  onClick={() => setSelectedReview(review)}
                >
                  {/* Customer Card Image - lazy load images not in view */}
                  {review.customer_image && (
                    <div className="relative h-48 bg-gray-800 flex-shrink-0">
                      <Image
                        src={review.customer_image.replace(".jpg", ".webp")}
                        alt={`${review.customer_name}'s card`}
                        fill
                        className="object-cover"
                        sizes="380px"
                        loading={index < 3 ? "eager" : "lazy"}
                        priority={index === 0}
                      />
                      <div className="absolute inset-0 bg-gradient-to-t from-gray-900/80 via-transparent to-transparent" />
                    </div>
                  )}

                  {/* Review Content */}
                  <div className="p-6 flex flex-col flex-1">
                    {/* Customer Name & Rating */}
                    <div className="mb-4">
                      <div className="flex items-center justify-between mb-2">
                        <h3 className="text-white font-semibold text-base">
                          {review.customer_name}
                        </h3>
                        <span className="bg-[#DDBE64]/10 text-[#DDBE64] px-2 py-1 rounded text-xs flex-shrink-0">
                          Verified
                        </span>
                      </div>
                      <div className="flex items-center gap-1">
                        {[...Array(5)].map((_, i) => (
                          <span
                            key={i}
                            className={
                              i < review.star_rating
                                ? "text-[#DDBE64]"
                                : "text-gray-600"
                            }
                          >
                            <StarIcon />
                          </span>
                        ))}
                      </div>
                    </div>

                    {/* Review Text */}
                    <div className="flex-1 flex flex-col">
                      <p className="text-gray-300 text-sm leading-relaxed mb-3 line-clamp-4">
                        {formatReviewText(review.review_text)}
                      </p>

                      {review.review_text.length > 150 && (
                        <button
                          onClick={(e) => {
                            e.stopPropagation();
                            setSelectedReview(review);
                          }}
                          className="text-[#DDBE64] text-sm font-medium hover:text-yellow-400 transition-colors text-left"
                        >
                          Read more
                        </button>
                      )}
                    </div>
                  </div>
                </div>
              </div>
            ))}
          </div>

          {/* Dash Indicators - Show max 10 indicators with dynamic window */}
          <div className="flex justify-center items-center gap-1.5 mt-2">
            {(() => {
              const totalReviews = baseReviews.length;
              const maxIndicators = 10;
              const currentIndex = currentSlide % totalReviews;

              // Calculate which indicators to show (sliding window)
              let startIndex = 0;
              if (totalReviews > maxIndicators) {
                startIndex = Math.max(0, Math.min(currentIndex - Math.floor(maxIndicators / 2), totalReviews - maxIndicators));
              }
              const endIndex = Math.min(startIndex + maxIndicators, totalReviews);

              return Array.from({ length: endIndex - startIndex }, (_, i) => {
                const index = startIndex + i;
                return (
                  <button
                    key={index}
                    onClick={() => goToSlide(baseReviews.length + index)}
                    className="p-1"
                    aria-label={`Go to review ${index + 1}`}
                  >
                    <span
                      className={`block rounded-full transition-all duration-300 h-1.5 ${
                        currentIndex === index
                          ? "w-5 bg-[#DDBE64]"
                          : "w-1.5 bg-gray-600 hover:bg-gray-500"
                      }`}
                    />
                  </button>
                );
              });
            })()}
          </div>

          {/* Review counter */}
          <p className="text-center text-gray-500 text-xs mt-2">
            {(currentSlide % baseReviews.length) + 1} / {baseReviews.length}
          </p>
        </div>
      </div>

      {/* Modal for full review */}
      {selectedReview && (
        <div
          className="fixed inset-0 bg-black/80 backdrop-blur-sm z-50 flex items-center justify-center p-4"
          onClick={() => setSelectedReview(null)}
        >
          <div
            className="bg-gradient-to-br from-gray-900 to-gray-800 rounded-2xl max-w-2xl w-full border border-[#DDBE64]/30 relative overflow-hidden max-h-[90vh] overflow-y-auto animate-in fade-in zoom-in-95 duration-300"
            onClick={(e) => e.stopPropagation()}
          >
            <button
              onClick={() => setSelectedReview(null)}
              className="absolute top-4 right-4 z-10 text-gray-400 hover:text-white transition-colors bg-black/50 rounded-full p-2"
              aria-label="Close modal"
            >
              <svg
                className="w-6 h-6"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M6 18L18 6M6 6l12 12"
                />
              </svg>
            </button>

            {/* Customer Card Image (Large) */}
            {selectedReview.customer_image && (
              <div className="relative w-full h-64 md:h-80 bg-gray-800">
                <Image
                  src={selectedReview.customer_image.replace(".jpg", ".webp")}
                  alt={`${selectedReview.customer_name}'s card`}
                  fill
                  className="object-cover"
                  sizes="672px"
                />
                <div className="absolute inset-0 bg-gradient-to-t from-gray-900 via-transparent to-transparent" />
              </div>
            )}

            {/* Modal Content */}
            <div className="p-8">
              {/* Customer Name & Rating */}
              <div className="mb-6">
                <div className="flex items-center justify-between mb-3">
                  <h3 className="text-white font-bold text-xl">
                    {selectedReview.customer_name}
                  </h3>
                  <span className="bg-[#DDBE64]/10 text-[#DDBE64] px-3 py-1 rounded text-sm">
                    Verified
                  </span>
                </div>
                <div className="flex items-center gap-1">
                  {[...Array(5)].map((_, i) => (
                    <span
                      key={i}
                      className={
                        i < selectedReview.star_rating
                          ? "text-[#DDBE64]"
                          : "text-gray-600"
                      }
                    >
                      <StarIcon />
                    </span>
                  ))}
                </div>
              </div>

              {/* Full Review Text */}
              <p className="text-gray-300 text-base leading-relaxed mb-6">
                {selectedReview.review_text}
              </p>
            </div>
          </div>
        </div>
      )}

      <style jsx>{`
        .hide-scrollbar::-webkit-scrollbar {
          display: none;
        }
      `}</style>
    </div>
  );
});

export default Testimonials;
