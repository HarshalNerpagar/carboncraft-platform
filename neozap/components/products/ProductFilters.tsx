"use client";

import { type Category } from "@/lib/products";

interface ProductFiltersProps {
  categories: Category[];
  activeCategory: string;
  onCategoryChange: (categoryId: string) => void;
}

export default function ProductFilters({
  categories,
  activeCategory,
  onCategoryChange,
}: ProductFiltersProps) {
  return (
    <div className="max-w-lg lg:max-w-2xl mx-auto">
      <div className="bg-gray-900 rounded-xl lg:rounded-2xl p-1 lg:p-2 flex space-x-1 lg:space-x-2">
        {categories.map((category) => (
          <button
            key={category.id}
            onClick={() => onCategoryChange(category.id)}
            className={`flex-1 py-2 lg:py-3 px-2 lg:px-4 rounded-lg lg:rounded-xl font-ui font-semibold text-xs sm:text-sm lg:text-base transition-all duration-300 ${
              activeCategory === category.id
                ? "bg-[#20c8a4] text-black shadow-lg"
                : "text-gray-300 hover:text-white hover:bg-gray-800"
            }`}
          >
            <div className="text-center">
              <div className="font-bold">{category.name}</div>
              <div className="text-xs opacity-75 mt-0.5 lg:mt-1">
                ₹{category.salePrice?.toLocaleString("en-IN")}
              </div>
            </div>
          </button>
        ))}
      </div>
    </div>
  );
}
