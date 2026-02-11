"use client";

import { useState, useCallback, useEffect } from "react";
import Link from "next/link";
import type { Product } from "@/lib/products";
import { formatProductName } from "@/lib/products";
import { trackViewProduct } from "@/lib/analytics";
import {
  ProductGallery,
  ProductInfo,
  QuantitySelector,
  TrustSignals,
  ProductFAQ,
  OrderButton,
} from "@/components/product";
import { StreamlinedOrderForm } from "@/components/order";

interface ProductDetailClientProps {
  product: Product;
  categoryName: string;
  categoryType: "metal" | "plastic" | "tapnpay";
}

export default function ProductDetailClient({
  product,
  categoryName,
  categoryType,
}: ProductDetailClientProps) {
  const [selectedQuantity, setSelectedQuantity] = useState(1);
  const [totalPrice, setTotalPrice] = useState(product.final_price);
  const [isMobileOrderFormOpen, setIsMobileOrderFormOpen] = useState(false);

  const handleQuantityChange = useCallback(
    (quantity: number, price: number) => {
      setSelectedQuantity(quantity);
      setTotalPrice(price);
    },
    []
  );

  // Track product view on mount and scroll to top
  useEffect(() => {
    // Scroll to top when product page loads
    window.scrollTo(0, 0);
    trackViewProduct(product);
  }, [product]);

  const displayName = formatProductName(product.name);

  return (
    <>
      {/* Breadcrumb Navigation */}
      <nav className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 py-4">
        <ol className="flex items-center gap-2 text-sm text-gray-400">
          <li>
            <Link href="/" className="hover:text-white transition-colors">
              Home
            </Link>
          </li>
          <li className="text-gray-600">/</li>
          <li>
            <Link
              href="/products"
              className="hover:text-white transition-colors"
            >
              Products
            </Link>
          </li>
          <li className="text-gray-600">/</li>
          <li className="text-[#DDBE64]">{displayName}</li>
        </ol>
      </nav>

      {/* Main Product Section */}
      <section className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 pb-16">
        <div className="grid grid-cols-1 lg:grid-cols-2 gap-8 lg:gap-12">
          {/* Left Column - Gallery */}
          <div className="lg:sticky lg:top-24 lg:self-start">
            <ProductGallery images={product.images} productName={displayName} />
          </div>

          {/* Right Column - Product Info */}
          <div className="space-y-8">
            {/* Product Info */}
            <ProductInfo product={product} categoryName={categoryName} />

            {/* Divider */}
            <hr className="border-gray-800" />

            {/* Quantity Selector */}
            <QuantitySelector
              basePrice={product.final_price}
              categoryType={categoryType}
              onQuantityChange={handleQuantityChange}
            />

            {/* Order Button */}
            <OrderButton
              productName={displayName}
              price={totalPrice}
              quantity={selectedQuantity}
              product={product}
            />

            {/* Trust Signals */}
            <TrustSignals />

            {/* Divider */}
            <hr className="border-gray-800" />

            {/* Product FAQ */}
            <ProductFAQ />
          </div>
        </div>
      </section>

      {/* Mobile Sticky CTA */}
      <div className="fixed bottom-0 left-0 right-0 bg-gray-900/95 backdrop-blur-sm border-t border-gray-800 p-4 lg:hidden z-40">
        <div className="flex items-center justify-between gap-4">
          <div>
            <div className="text-sm text-gray-400">{displayName}</div>
            <div className="text-xl font-bold text-[#DDBE64]">
              ₹{totalPrice.toLocaleString("en-IN")}
            </div>
          </div>
          <button
            onClick={() => setIsMobileOrderFormOpen(true)}
            className="bg-[#DDBE64] hover:bg-[#C4A855] text-black font-bold py-3 px-8 rounded-xl transition-colors"
          >
            Order Now
          </button>
        </div>
      </div>

      {/* Mobile Order Form */}
      <StreamlinedOrderForm
        isOpen={isMobileOrderFormOpen}
        onClose={() => setIsMobileOrderFormOpen(false)}
        product={product}
        quantity={selectedQuantity}
        totalPrice={totalPrice}
      />
    </>
  );
}
