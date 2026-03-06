"use client";

import { useState } from "react";
import { type Category } from "@/lib/products";
import ProductFilters from "./ProductFilters";
import ProductGrid from "./ProductGrid";

interface ProductsPageClientProps {
  categories: Category[];
}

export default function ProductsPageClient({
  categories,
}: ProductsPageClientProps) {
  const [activeCategory, setActiveCategory] = useState("laser");

  const activeProducts =
    categories.find((c) => c.id === activeCategory)?.products || [];
  const activeCategoryData = categories.find((c) => c.id === activeCategory);

  return (
    <>
      {/* Category Navigation */}
      <ProductFilters
        categories={categories}
        activeCategory={activeCategory}
        onCategoryChange={setActiveCategory}
      />

      {/* Category Content - Only render active category for better performance */}
      <div className="max-w-7xl mx-auto px-2 sm:px-4 lg:px-8 pb-8 lg:pb-16 mt-8">
        {activeCategoryData && (
          <div key={activeCategoryData.id}>
            {/* Category Info - Mobile Full, Desktop Minimal */}
            <div className="text-center mb-6 lg:mb-8">
              {/* Mobile: Full info */}
              <div className="block sm:hidden mb-4">
                <h2 className="text-2xl font-heading font-bold text-white mb-2">
                  {activeCategoryData.name}
                </h2>
                <p className="text-base font-body text-gray-400 mb-3">
                  {activeCategoryData.description}
                </p>
                <div className="flex items-center justify-center gap-4 mb-3">
                  <span className="text-xl font-ui font-bold text-[#20c8a4]">
                    ₹{activeCategoryData.salePrice?.toLocaleString("en-IN")}
                  </span>
                  <span className="text-sm text-gray-400 line-through">
                    ₹{activeCategoryData.basePrice?.toLocaleString("en-IN")}
                  </span>
                  <span className="bg-[#20c8a4] text-black px-2 py-1 rounded text-xs font-ui font-bold">
                    Save ₹
                    {(activeCategoryData.basePrice - activeCategoryData.salePrice)?.toLocaleString(
                      "en-IN"
                    )}
                  </span>
                </div>
              </div>

              {/* Desktop: Just product count */}
              <div className="bg-gray-800 text-[#20c8a4] px-4 py-2 rounded-full font-ui font-semibold text-sm inline-block">
                {activeCategoryData.products.length} Designs Available
              </div>
            </div>

            {/* Products Grid */}
            <ProductGrid products={activeProducts} />
          </div>
        )}
      </div>
    </>
  );
}
