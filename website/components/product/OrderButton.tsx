"use client";

import { useState } from "react";
import dynamic from "next/dynamic";
import Link from "next/link";
import type { Product } from "@/lib/products";
import { trackAddToCart } from "@/lib/analytics";

// Lazy-load order form — only needed when user clicks "Order Now"
const StreamlinedOrderForm = dynamic(
  () => import("@/components/order/StreamlinedOrderForm"),
  { ssr: false }
);

interface OrderButtonProps {
  productName: string;
  price: number;
  quantity?: number;
  product?: Product | null;
}

export default function OrderButton({
  productName,
  price,
  quantity = 1,
  product = null,
}: OrderButtonProps) {
  const [isHovered, setIsHovered] = useState(false);
  const [isOrderFormOpen, setIsOrderFormOpen] = useState(false);

  return (
    <>
      <div className="space-y-4">
        {/* Main CTA Button - Opens Order Form */}
        <button
          onClick={() => {
            if (product) {
              trackAddToCart(product);
            }
            setIsOrderFormOpen(true);
          }}
          onMouseEnter={() => setIsHovered(true)}
          onMouseLeave={() => setIsHovered(false)}
          className="w-full bg-[#DDBE64] hover:bg-[#C4A855] text-black font-ui font-bold py-4 px-6 rounded-xl text-lg transition-all active:scale-[0.98] hover:scale-[1.02] relative overflow-hidden"
        >
          <span
            className="flex items-center justify-center gap-2 transition-transform duration-200"
            style={{ transform: isHovered ? "translateX(5px)" : "none" }}
          >
            Order Now - ₹{price.toLocaleString("en-IN")}
            <svg
              className="w-5 h-5"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M17 8l4 4m0 0l-4 4m4-4H3"
              />
            </svg>
          </span>
        </button>

        {/* Secondary CTA */}
        <Link
          href="/schedule"
          className="block w-full text-center py-3 px-6 border border-gray-600 hover:border-[#DDBE64] rounded-xl text-gray-300 hover:text-white font-ui font-medium transition-colors"
        >
          Schedule a Video Call
        </Link>

        {/* Trust Badges */}
        <div className="flex items-center justify-center gap-4 pt-2">
          <div className="flex items-center gap-1.5 text-xs text-gray-400">
            <svg
              className="w-4 h-4 text-green-500"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M9 12l2 2 4-4m5.618-4.016A11.955 11.955 0 0112 2.944a11.955 11.955 0 01-8.618 3.04A12.02 12.02 0 003 9c0 5.591 3.824 10.29 9 11.622 5.176-1.332 9-6.03 9-11.622 0-1.042-.133-2.052-.382-3.016z"
              />
            </svg>
            <span>Secure Checkout</span>
          </div>
          <div className="flex items-center gap-1.5 text-xs text-gray-400">
            <svg
              className="w-4 h-4 text-green-500"
              fill="none"
              stroke="currentColor"
              viewBox="0 0 24 24"
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                strokeWidth={2}
                d="M3 10h18M7 15h1m4 0h1m-7 4h12a3 3 0 003-3V8a3 3 0 00-3-3H6a3 3 0 00-3 3v8a3 3 0 003 3z"
              />
            </svg>
            <span>COD Available</span>
          </div>
        </div>
      </div>

      {/* Streamlined Order Form Modal */}
      <StreamlinedOrderForm
        isOpen={isOrderFormOpen}
        onClose={() => setIsOrderFormOpen(false)}
        product={product}
        quantity={quantity}
        totalPrice={price}
      />
    </>
  );
}
