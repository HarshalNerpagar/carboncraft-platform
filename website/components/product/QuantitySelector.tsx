"use client";

import { useState } from "react";
import { m } from "framer-motion";

interface BundleOption {
  quantity: number;
  price: number;
  savings: number;
  label: string;
  popular?: boolean;
}

interface QuantitySelectorProps {
  basePrice: number;
  categoryType: "metal" | "plastic" | "tapnpay";
  onQuantityChange?: (quantity: number, totalPrice: number) => void;
}

// Bundle pricing based on category
const getBundleOptions = (
  categoryType: string,
  basePrice: number
): BundleOption[] => {
  if (categoryType === "metal") {
    return [
      { quantity: 1, price: 2999, savings: 0, label: "1 Card" },
      {
        quantity: 2,
        price: 4999,
        savings: 999,
        label: "2 Cards",
        popular: true,
      },
      { quantity: 3, price: 6999, savings: 1998, label: "3 Cards" },
    ];
  } else if (categoryType === "plastic") {
    return [
      { quantity: 1, price: 999, savings: 0, label: "1 Card" },
      { quantity: 2, price: 1499, savings: 499, label: "2 Cards", popular: true },
      { quantity: 3, price: 1999, savings: 998, label: "3 Cards" },
    ];
  } else {
    // tapnpay
    return [
      { quantity: 1, price: 7999, savings: 0, label: "1 Card" },
      {
        quantity: 2,
        price: 13999,
        savings: 1999,
        label: "2 Cards",
        popular: true,
      },
    ];
  }
};

export default function QuantitySelector({
  basePrice,
  categoryType,
  onQuantityChange,
}: QuantitySelectorProps) {
  const bundleOptions = getBundleOptions(categoryType, basePrice);
  const [selectedBundle, setSelectedBundle] = useState(0);

  const handleSelect = (index: number) => {
    setSelectedBundle(index);
    const option = bundleOptions[index];
    onQuantityChange?.(option.quantity, option.price);
  };

  return (
    <div className="space-y-4">
      <h3 className="text-lg font-heading font-semibold text-white">
        Select Quantity
      </h3>

      <div className="space-y-3">
        {bundleOptions.map((option, index) => (
          <m.button
            key={option.quantity}
            whileHover={{ scale: 1.01 }}
            whileTap={{ scale: 0.99 }}
            onClick={() => handleSelect(index)}
            className={`w-full p-4 rounded-xl border-2 transition-all relative overflow-hidden ${
              selectedBundle === index
                ? "border-[#DDBE64] bg-[#DDBE64]/10"
                : "border-gray-700 hover:border-gray-600 bg-gray-800/50"
            }`}
          >
            {/* Popular Badge */}
            {option.popular && (
              <div className="absolute -top-0 -right-0">
                <div className="bg-[#DDBE64] text-black text-xs font-bold px-3 py-1 rounded-bl-lg">
                  BEST VALUE
                </div>
              </div>
            )}

            <div className="flex items-center justify-between">
              <div className="flex items-center gap-3">
                {/* Radio Indicator */}
                <div
                  className={`w-5 h-5 rounded-full border-2 flex items-center justify-center ${
                    selectedBundle === index
                      ? "border-[#DDBE64]"
                      : "border-gray-500"
                  }`}
                >
                  {selectedBundle === index && (
                    <div className="w-3 h-3 rounded-full bg-[#DDBE64]" />
                  )}
                </div>

                {/* Quantity Info */}
                <div className="text-left">
                  <span className="text-white font-ui font-semibold">
                    {option.label}
                  </span>
                  {option.savings > 0 && (
                    <span className="ml-2 text-green-400 text-sm">
                      Save ₹{option.savings.toLocaleString("en-IN")}
                    </span>
                  )}
                </div>
              </div>

              {/* Price */}
              <div className="text-right">
                <span className="text-xl font-ui font-bold text-white">
                  ₹{option.price.toLocaleString("en-IN")}
                </span>
                {option.quantity > 1 && (
                  <div className="text-xs text-gray-400">
                    ₹{Math.round(option.price / option.quantity).toLocaleString("en-IN")} per card
                  </div>
                )}
              </div>
            </div>
          </m.button>
        ))}
      </div>

      {/* Bundle Info */}
      <p className="text-sm text-gray-400 text-center">
        Buy more and save! Mix and match any designs.
      </p>
    </div>
  );
}
