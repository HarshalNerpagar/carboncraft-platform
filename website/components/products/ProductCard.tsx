"use client";

import { memo, useState } from "react";
import Image from "next/image";
import Link from "next/link";
import { type Product, formatProductName } from "@/lib/products";
import { IMAGE_SIZES, PRODUCT_BLUR_DATA_URL } from "@/lib/image-sizes";
import { isShopifyCdnUrl, shopifyLoader } from "@/lib/shopify-loader";

interface ProductCardProps {
  product: Product;
  priority?: boolean;
}

const ProductCard = memo(function ProductCard({ product, priority = false }: ProductCardProps) {
  const [isLoading, setIsLoading] = useState(true);

  if (!product) return null;

  const productSlug = product.name.toLowerCase();
  const displayName = formatProductName(product.name);
  const mainImage = product.images?.main || "/images/placeholder.webp";

  return (
    <Link
      href={`/product/${productSlug}`}
      className="cursor-pointer group block"
      aria-label={`View ${displayName} details`}
    >
      {/* Clean Card Image - No background */}
      <div className="relative mb-1 aspect-[4/3] overflow-hidden rounded-lg">
        {/* Shimmer Loading Skeleton */}
        {isLoading && (
          <div className="absolute inset-0 bg-gray-800 animate-pulse">
            <div className="absolute inset-0 bg-gradient-to-r from-gray-800 via-gray-700 to-gray-800 animate-shimmer" />
          </div>
        )}

        <Image
          src={mainImage}
          alt={displayName}
          fill
          sizes={IMAGE_SIZES.productCard}
          className={`object-contain group-hover:scale-105 transition-all duration-300 ${
            isLoading ? "opacity-0" : "opacity-100"
          }`}
          placeholder="blur"
          blurDataURL={PRODUCT_BLUR_DATA_URL}
          priority={priority}
          onLoad={() => setIsLoading(false)}
          {...(isShopifyCdnUrl(mainImage) ? { loader: shopifyLoader } : {})}
        />

        {/* Simple Discount Badge */}
        <div className="absolute top-2 right-2 z-10">
          <span className="bg-[#DDBE64] text-black text-xs px-2 py-1 rounded font-ui font-semibold">
            {product.discount_p}% OFF
          </span>
        </div>
      </div>

      {/* Simple Product Info */}
      <div className="text-center">
        <h3 className="font-body text-white text-base sm:text-lg font-medium line-clamp-1">
          {displayName}
        </h3>

        <div className="flex items-center justify-center space-x-2">
          <span className="font-ui font-bold text-[#DDBE64] text-lg sm:text-xl">
            ₹{product.final_price?.toLocaleString("en-IN")}
          </span>
          <span className="font-ui text-gray-400 line-through text-sm">
            ₹{product.price?.toLocaleString("en-IN")}
          </span>
        </div>
      </div>
    </Link>
  );
});

export default ProductCard;
