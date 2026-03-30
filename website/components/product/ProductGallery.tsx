"use client";

import { useState, useCallback, useRef } from "react";
import Image from "next/image";
import { m, AnimatePresence } from "framer-motion";
import type { ProductImages } from "@/lib/products";
import { IMAGE_SIZES, PRODUCT_BLUR_DATA_URL } from "@/lib/image-sizes";
import { isShopifyCdnUrl, shopifyLoader } from "@/lib/shopify-loader";

interface ProductGalleryProps {
  images: ProductImages;
  productName: string;
}

export default function ProductGallery({
  images,
  productName,
}: ProductGalleryProps) {
  const [currentIndex, setCurrentIndex] = useState(0);
  const [isZoomed, setIsZoomed] = useState(false);
  const [isMainImageLoading, setIsMainImageLoading] = useState(true);
  const [loadedThumbnails, setLoadedThumbnails] = useState<Set<number>>(new Set());
  const touchStartX = useRef(0);
  const touchEndX = useRef(0);

  // Get all available images - main + variants
  const imageList = [
    images.main,
    ...(images.variants || []),
    images.hover,
    images.lifestyle,
    images.detail,
  ].filter(Boolean) as string[];

  const handleTouchStart = useCallback((e: React.TouchEvent) => {
    touchStartX.current = e.touches[0].clientX;
  }, []);

  const handleTouchMove = useCallback((e: React.TouchEvent) => {
    touchEndX.current = e.touches[0].clientX;
  }, []);

  const handleTouchEnd = useCallback(() => {
    const diff = touchStartX.current - touchEndX.current;
    const threshold = 50;

    if (Math.abs(diff) > threshold) {
      if (diff > 0 && currentIndex < imageList.length - 1) {
        // Swipe left - next image
        setCurrentIndex((prev) => prev + 1);
      } else if (diff < 0 && currentIndex > 0) {
        // Swipe right - previous image
        setCurrentIndex((prev) => prev - 1);
      }
    }
  }, [currentIndex, imageList.length]);

  const goToImage = useCallback((index: number) => {
    setCurrentIndex(index);
  }, []);

  const goToPrevious = useCallback(() => {
    setCurrentIndex((prev) => (prev > 0 ? prev - 1 : imageList.length - 1));
  }, [imageList.length]);

  const goToNext = useCallback(() => {
    setCurrentIndex((prev) => (prev < imageList.length - 1 ? prev + 1 : 0));
  }, [imageList.length]);

  // Reset loading state when image changes
  const handleImageChange = useCallback((index: number) => {
    setIsMainImageLoading(true);
    setCurrentIndex(index);
  }, []);

  const handleThumbnailLoad = useCallback((index: number) => {
    setLoadedThumbnails((prev) => new Set(prev).add(index));
  }, []);

  if (imageList.length === 0) {
    return (
      <div className="aspect-[4/3] flex items-center justify-center">
        <span className="text-gray-500">No image available</span>
      </div>
    );
  }

  return (
    <div className="space-y-4">
      {/* Main Image - No background */}
      <div
        className="relative aspect-[4/3] overflow-hidden cursor-pointer group rounded-xl"
        onTouchStart={handleTouchStart}
        onTouchMove={handleTouchMove}
        onTouchEnd={handleTouchEnd}
        onClick={() => setIsZoomed(!isZoomed)}
      >
        {/* Shimmer Loading Skeleton */}
        {isMainImageLoading && (
          <div className="absolute inset-0 bg-gray-800 animate-pulse z-10 rounded-xl">
            <div className="absolute inset-0 bg-gradient-to-r from-gray-800 via-gray-700 to-gray-800 animate-shimmer" />
          </div>
        )}

        <AnimatePresence mode="wait">
          <m.div
            key={currentIndex}
            initial={{ opacity: 0 }}
            animate={{ opacity: isMainImageLoading ? 0 : 1 }}
            exit={{ opacity: 0 }}
            transition={{ duration: 0.2 }}
            className="relative w-full h-full"
          >
            <Image
              src={imageList[currentIndex]}
              alt={`${productName} - Image ${currentIndex + 1}`}
              fill
              sizes={IMAGE_SIZES.productMain}
              className={`object-contain transition-transform duration-300 ${
                isZoomed ? "scale-150" : "scale-100"
              }`}
              priority={currentIndex === 0}
              placeholder="blur"
              blurDataURL={PRODUCT_BLUR_DATA_URL}
              onLoad={() => setIsMainImageLoading(false)}
              {...(isShopifyCdnUrl(imageList[currentIndex]) ? { loader: shopifyLoader } : {})}
            />
          </m.div>
        </AnimatePresence>

        {/* Navigation Arrows - Desktop */}
        {imageList.length > 1 && (
          <>
            <button
              onClick={(e) => {
                e.stopPropagation();
                setIsMainImageLoading(true);
                goToPrevious();
              }}
              className="absolute left-2 top-1/2 -translate-y-1/2 w-10 h-10 bg-black/50 hover:bg-black/70 rounded-full flex items-center justify-center opacity-0 group-hover:opacity-100 transition-opacity z-20"
              aria-label="Previous image"
            >
              <svg
                className="w-6 h-6 text-white"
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
            </button>
            <button
              onClick={(e) => {
                e.stopPropagation();
                setIsMainImageLoading(true);
                goToNext();
              }}
              className="absolute right-2 top-1/2 -translate-y-1/2 w-10 h-10 bg-black/50 hover:bg-black/70 rounded-full flex items-center justify-center opacity-0 group-hover:opacity-100 transition-opacity z-20"
              aria-label="Next image"
            >
              <svg
                className="w-6 h-6 text-white"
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
            </button>
          </>
        )}

        {/* Zoom Indicator */}
        <div className="absolute bottom-2 right-2 bg-black/50 px-2 py-1 rounded text-xs text-white opacity-0 group-hover:opacity-100 transition-opacity">
          {isZoomed ? "Click to zoom out" : "Click to zoom in"}
        </div>

        {/* Image Counter - Mobile */}
        <div className="absolute bottom-2 left-1/2 -translate-x-1/2 bg-black/50 px-3 py-1 rounded-full text-xs text-white sm:hidden">
          {currentIndex + 1} / {imageList.length}
        </div>
      </div>

      {/* Thumbnail Strip */}
      {imageList.length > 1 && (
        <div className="flex gap-2 justify-center">
          {imageList.map((image, index) => (
            <button
              key={index}
              onClick={() => {
                setIsMainImageLoading(true);
                goToImage(index);
              }}
              className={`relative w-16 h-12 sm:w-20 sm:h-15 rounded-lg overflow-hidden transition-all ${
                currentIndex === index
                  ? "ring-2 ring-[#DDBE64] ring-offset-2 ring-offset-black"
                  : "opacity-60 hover:opacity-100"
              }`}
              aria-label={`View image ${index + 1}`}
            >
              {/* Thumbnail Shimmer */}
              {!loadedThumbnails.has(index) && (
                <div className="absolute inset-0 bg-gray-800 animate-pulse z-10">
                  <div className="absolute inset-0 bg-gradient-to-r from-gray-800 via-gray-700 to-gray-800 animate-shimmer" />
                </div>
              )}
              <Image
                src={image}
                alt={`${productName} thumbnail ${index + 1}`}
                fill
                sizes={IMAGE_SIZES.productThumbnail}
                className={`object-cover transition-opacity duration-300 ${
                  loadedThumbnails.has(index) ? "opacity-100" : "opacity-0"
                }`}
                onLoad={() => handleThumbnailLoad(index)}
                {...(index >= 4 ? { loading: "lazy" } : {})}
                {...(isShopifyCdnUrl(image) ? { loader: shopifyLoader } : {})}
              />
            </button>
          ))}
        </div>
      )}

      {/* Swipe Indicator - Mobile Only */}
      {imageList.length > 1 && (
        <div className="flex justify-center gap-1.5 sm:hidden">
          {imageList.map((_, index) => (
            <div
              key={index}
              className={`w-2 h-2 rounded-full transition-colors ${
                currentIndex === index ? "bg-[#DDBE64]" : "bg-gray-600"
              }`}
            />
          ))}
        </div>
      )}
    </div>
  );
}
