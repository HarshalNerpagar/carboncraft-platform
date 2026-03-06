"use client";

import { useState } from "react";
import type { Product } from "@/lib/products";
import ProductGrid from "@/components/products/ProductGrid";

interface SampleCatalogClientProps {
  products: Product[];
}

const categories = [
  { id: "laser", name: "Laser Engraved", price: 2999 },
  { id: "color", name: "Color Series", price: 2999 },
] as const;

export default function SampleCatalogClient({
  products,
}: SampleCatalogClientProps) {
  const [activeCategory, setActiveCategory] = useState<string>("laser");

  const filteredProducts = products.filter(
    (p) => p.category === activeCategory
  );

  return (
    <>
      {/* Category Navigation */}
      <div className="max-w-lg lg:max-w-2xl mx-auto">
        <div className="bg-gray-900 rounded-xl lg:rounded-2xl p-1 lg:p-2 flex space-x-1 lg:space-x-2">
          {categories.map((category) => (
            <button
              key={category.id}
              onClick={() => setActiveCategory(category.id)}
              className={`flex-1 py-2 lg:py-3 px-2 lg:px-4 rounded-lg lg:rounded-xl font-ui font-semibold text-xs sm:text-sm lg:text-base transition-all duration-300 ${
                activeCategory === category.id
                  ? "bg-[#20c8a4] text-black shadow-lg"
                  : "text-gray-300 hover:text-white hover:bg-gray-800"
              }`}
            >
              <div className="text-center">
                <div className="font-bold">{category.name}</div>
                <div className="text-xs opacity-75 mt-0.5 lg:mt-1">
                  ₹{category.price.toLocaleString("en-IN")}
                </div>
              </div>
            </button>
          ))}
        </div>
      </div>

      {/* Products Grid */}
      <div className="max-w-7xl mx-auto px-2 sm:px-4 lg:px-8 pb-8 lg:pb-16 mt-8">
        <div className="text-center mb-6 lg:mb-8">
          {/* Mobile: Full info */}
          <div className="block sm:hidden mb-4">
            <h2 className="text-2xl font-heading font-bold text-white mb-2">
              {categories.find((c) => c.id === activeCategory)?.name}
            </h2>
            <div className="flex items-center justify-center gap-4 mb-3">
              <span className="text-xl font-ui font-bold text-[#20c8a4]">
                ₹2,999
              </span>
              <span className="text-sm text-gray-400 line-through">
                ₹14,999
              </span>
              <span className="bg-[#20c8a4] text-black px-2 py-1 rounded text-xs font-ui font-bold">
                Save ₹12,000
              </span>
            </div>
          </div>

          {/* Desktop: Just product count */}
          <div className="bg-gray-800 text-[#20c8a4] px-4 py-2 rounded-full font-ui font-semibold text-sm inline-block">
            {filteredProducts.length} Designs Available
          </div>
        </div>

        <ProductGrid products={filteredProducts} />
      </div>
    </>
  );
}
