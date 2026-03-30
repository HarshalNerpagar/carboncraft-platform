"use client";

import { useState, useEffect } from "react";
import { m } from "framer-motion";
import type { Product } from "@/lib/products";
import { formatProductName } from "@/lib/products";

interface ProductInfoProps {
  product: Product;
  categoryName: string;
}

// Generate realistic viewing count based on time of day and product
function generateViewingCount(productId: string): number {
  const now = new Date();
  const hour = now.getHours();
  const minutes = now.getMinutes();

  // Create a seed from product ID for consistent base number per product
  const safeProductId = productId || 'default';
  const seed = safeProductId.split('').reduce((acc, char) => acc + char.charCodeAt(0), 0);

  // Base traffic patterns throughout the day (IST timezone assumed)
  let baseMultiplier = 1;
  if (hour >= 10 && hour < 14) {
    baseMultiplier = 1.5;
  } else if (hour >= 19 && hour < 23) {
    baseMultiplier = 2;
  } else if (hour >= 0 && hour < 7) {
    baseMultiplier = 0.4;
  } else if (hour >= 14 && hour < 19) {
    baseMultiplier = 1.2;
  }

  const timeVariation = Math.sin((hour * 60 + minutes) / 100) * 10;
  const productVariation = (seed % 15);
  const base = 240 + productVariation * 20 + timeVariation * 20;

  return Math.max(100, Math.min(1040, Math.round(base * baseMultiplier)));
}

// Generate orders today - DETERMINISTIC based on date and hour
function generateOrdersToday(productId: string): number {
  const now = new Date();
  const hour = now.getHours();
  const dayOfYear = Math.floor((now.getTime() - new Date(now.getFullYear(), 0, 0).getTime()) / 86400000);

  const safeProductId = productId || 'default';
  const productSeed = safeProductId.split('').reduce((acc, char) => acc + char.charCodeAt(0), 0);
  const dailySeed = (productSeed + dayOfYear) % 10;

  if (hour < 6) return 0;
  if (hour < 9) return 20 + (dailySeed % 20);
  if (hour < 11) return 40 + (dailySeed % 20);
  if (hour < 13) return 60 + (dailySeed % 40);
  if (hour < 15) return 100 + (dailySeed % 40);
  if (hour < 17) return 140 + (dailySeed % 40);
  if (hour < 19) return 180 + (dailySeed % 60);
  if (hour < 21) return 220 + (dailySeed % 60);
  if (hour < 23) return 260 + (dailySeed % 80);
  return 300 + (dailySeed % 80);
}

export default function ProductInfo({
  product,
  categoryName,
}: ProductInfoProps) {
  const displayName = formatProductName(product.name);
  const savings = product.price - product.final_price;

  // Use product ID or name as seed for consistent numbers per product
  const productSeed = product?._id || product?.name || 'default';

  // Initialize state with default values, update on client
  const [viewingCount, setViewingCount] = useState(240);
  const [ordersToday, setOrdersToday] = useState(0);
  const [isClient, setIsClient] = useState(false);

  // Only run on client to avoid hydration mismatch
  useEffect(() => {
    setIsClient(true);
    setViewingCount(generateViewingCount(productSeed));
    setOrdersToday(generateOrdersToday(productSeed));
  }, [productSeed]);

  useEffect(() => {
    if (!isClient) return;

    // Update viewing count every 8-15 seconds with small fluctuations
    const viewingInterval = setInterval(() => {
      setViewingCount(prev => {
        const change = Math.floor(Math.random() * 81) - 40;
        const newCount = prev + change;
        if (newCount < 100 || newCount > 1100) {
          return generateViewingCount(productSeed);
        }
        return newCount;
      });
    }, 8000 + Math.random() * 7000);

    // Update orders less frequently (every 2-5 minutes)
    const ordersInterval = setInterval(() => {
      const now = new Date();
      const hour = now.getHours();
      if (hour >= 9 && hour < 23 && Math.random() < 0.3) {
        setOrdersToday(prev => prev + 1);
      }
    }, 120000 + Math.random() * 180000);

    return () => {
      clearInterval(viewingInterval);
      clearInterval(ordersInterval);
    };
  }, [isClient, productSeed]);

  return (
    <div className="space-y-4">
      {/* Category Badge */}
      <div className="flex items-center gap-2">
        <span className="bg-[#20c8a4]/20 text-[#20c8a4] px-3 py-1 rounded-full text-sm font-ui font-medium">
          {categoryName}
        </span>
        {product.discount_p > 0 && (
          <span className="bg-green-500/20 text-green-400 px-3 py-1 rounded-full text-sm font-ui font-medium">
            {product.discount_p}% OFF
          </span>
        )}
      </div>

      {/* Product Name */}
      <h1 className="text-3xl sm:text-4xl lg:text-5xl font-heading font-bold text-white leading-tight">
        {displayName}
      </h1>

      {/* Pricing */}
      <div className="flex items-baseline gap-3">
        <span className="text-3xl sm:text-4xl font-ui font-bold text-[#20c8a4]">
          ₹{product.final_price.toLocaleString("en-IN")}
        </span>
        {savings > 0 && (
          <>
            <span className="text-xl text-gray-500 line-through">
              ₹{product.price.toLocaleString("en-IN")}
            </span>
            <span className="text-green-400 text-sm font-ui font-medium">
              Save ₹{savings.toLocaleString("en-IN")}
            </span>
          </>
        )}
      </div>

      {/* Live Activity Indicator */}
      <m.div
        initial={{ opacity: 0, y: 10 }}
        animate={{ opacity: 1, y: 0 }}
        className="inline-flex items-center gap-3 bg-[#1a1a1a] border border-[#20c8a4]/30 px-4 py-2.5 rounded-lg"
        aria-live="polite"
        aria-atomic="true"
      >
        {/* Red dot + Viewing count */}
        <div className="flex items-center gap-2">
          <span
            className="inline-block w-3 h-3 rounded-full bg-red-500 animate-pulse"
            aria-hidden="true"
          />
          <m.span
            key={viewingCount}
            initial={{ opacity: 0.5 }}
            animate={{ opacity: 1 }}
            className="text-sm text-[#20c8a4] font-medium"
          >
            {viewingCount} people viewing
          </m.span>
        </div>

        {/* Separator */}
        <span className="text-gray-600">•</span>

        {/* Orders today */}
        <m.span
          key={ordersToday}
          initial={{ opacity: 0.5 }}
          animate={{ opacity: 1 }}
          className="text-sm text-gray-400"
        >
          {ordersToday} ordered today
        </m.span>
      </m.div>

    </div>
  );
}
