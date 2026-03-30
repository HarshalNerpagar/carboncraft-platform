"use client";

import { useState, useCallback, useEffect, useRef } from "react";
import { m } from "framer-motion";
import { useRouter } from "next/navigation";
import { formatProductName } from "@/lib/products";
import { trackFormStep } from "@/lib/analytics";
import {
  type OrderFormData,
  type StreamlinedOrderFormProps,
  serviceOptions,
} from "./types";

export default function StreamlinedOrderForm({
  isOpen,
  onClose,
  product,
  quantity = 1,
  totalPrice,
}: StreamlinedOrderFormProps) {
  const router = useRouter();

  const [formData, setFormData] = useState<OrderFormData>({
    service: "prepaid-metal",
    customerName: "",
    whatsappNumber: "",
    namePosition: "front",
    selectedColor: "black",
    needsPickup: false,
    requirements: "",
    paymentOption: "full-payment",
  });

  const dialogRef = useRef<HTMLDivElement>(null);

  // Reset form when modal opens
  useEffect(() => {
    if (isOpen) {
      setFormData((prev) => ({ ...prev, service: "prepaid-metal" }));
    }
  }, [isOpen]);

  // Focus trap and Escape key handler
  useEffect(() => {
    if (!isOpen) return;

    const handleKeyDown = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        onClose();
        return;
      }

      if (e.key === "Tab" && dialogRef.current) {
        const focusable = dialogRef.current.querySelectorAll<HTMLElement>(
          'button, [href], input, select, textarea, [tabindex]:not([tabindex="-1"])'
        );
        if (focusable.length === 0) return;

        const first = focusable[0];
        const last = focusable[focusable.length - 1];

        if (e.shiftKey && document.activeElement === first) {
          e.preventDefault();
          last.focus();
        } else if (!e.shiftKey && document.activeElement === last) {
          e.preventDefault();
          first.focus();
        }
      }
    };

    document.addEventListener("keydown", handleKeyDown);
    return () => document.removeEventListener("keydown", handleKeyDown);
  }, [isOpen, onClose]);

  const handleServiceSelect = useCallback(
    (serviceId: "prepaid-metal" | "convert-credit") => {
      setFormData((prev) => ({ ...prev, service: serviceId }));
    },
    []
  );

  const handleContinue = useCallback(() => {
    if (!product) return;

    trackFormStep("checkout", 1, formData.service);

    const effectivePrice = totalPrice || product.final_price || 2999;
    const slug = product.name;
    const params = new URLSearchParams({
      product: slug,
      service: formData.service,
      price: String(effectivePrice),
      quantity: String(quantity),
    });

    onClose();
    router.push(`/checkout?${params.toString()}`);
  }, [product, formData.service, totalPrice, quantity, onClose, router]);

  if (!isOpen) return null;

  return (
    <m.div
      className="fixed inset-0 bg-black/80 backdrop-blur-sm z-50 flex items-end sm:items-center justify-center sm:p-4"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      role="dialog"
      aria-modal="true"
      aria-labelledby="order-form-title"
      ref={dialogRef}
    >
      <m.div
        className="bg-[#1a1a1a] border border-[#20c8a4]/30 rounded-t-3xl sm:rounded-3xl w-full sm:max-w-2xl max-h-[92vh] sm:max-h-[90vh] overflow-y-auto"
        initial={{ y: "100%", opacity: 0 }}
        animate={{ y: 0, opacity: 1 }}
        exit={{ y: "100%", opacity: 0 }}
        transition={{ type: "spring", stiffness: 300, damping: 30 }}
      >
        {/* Drag handle - mobile only */}
        <div className="flex justify-center pt-3 sm:hidden">
          <div className="w-10 h-1 bg-gray-600 rounded-full" />
        </div>

        {/* Header */}
        <div className="p-4 sm:p-6 pb-3 sm:pb-4">
          <div className="flex items-center justify-between">
            <div>
              <h2
                id="order-form-title"
                className="text-xl sm:text-2xl font-heading font-bold text-white"
              >
                Customize Your Order
              </h2>
              <p className="text-gray-400 font-body text-xs sm:text-sm mt-0.5 sm:mt-1">
                {product?.name
                  ? formatProductName(product.name)
                  : "Metal Card"}
              </p>
            </div>
            <button
              onClick={onClose}
              className="text-gray-400 hover:text-white transition-colors p-2 -mr-2"
              aria-label="Close"
            >
              <svg
                className="w-5 h-5 sm:w-6 sm:h-6"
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
          </div>
        </div>

        {/* Service Selection */}
        <div className="px-4 sm:px-6 pb-4 space-y-3 sm:space-y-4" aria-live="polite">
          {serviceOptions.map((option) => (
            <div
              key={option.id}
              onClick={() => handleServiceSelect(option.id)}
              className={`relative p-4 sm:p-5 rounded-2xl border-2 cursor-pointer transition-all duration-200 ${
                formData.service === option.id
                  ? "border-[#20c8a4] bg-[#20c8a4]/10"
                  : "border-gray-700 bg-[#2a2a2a] hover:border-gray-600"
              }`}
            >
              {option.popular && (
                <div className="absolute -top-3 left-4 sm:left-6 bg-[#20c8a4] text-black px-3 py-1 rounded-full text-xs font-ui font-bold">
                  Recommended
                </div>
              )}

              <div className="flex items-start gap-3 sm:gap-4">
                {/* Icon */}
                <div className="text-xl sm:text-2xl mt-0.5 flex-shrink-0">
                  {option.icon === "card" ? (
                    <span className="text-xl sm:text-2xl">🔧</span>
                  ) : (
                    <span className="text-xl sm:text-2xl">🤴</span>
                  )}
                </div>

                <div className="flex-1 min-w-0">
                  <h4 className="font-ui font-bold text-white text-base sm:text-lg mb-0.5 leading-tight">
                    {option.name}
                  </h4>

                  {option.subtitle && (
                    <div className="flex items-center gap-1.5 mb-2">
                      <span className="text-gray-500 font-body text-xs">Powered by</span>
                      <img
                        src="/images/rupay-logo.png"
                        alt="RuPay"
                        className="h-3.5 sm:h-4 object-contain"
                      />
                    </div>
                  )}

                  {option.benefits && option.benefits.length > 0 ? (
                    <ul className="space-y-1 sm:space-y-1.5 mb-2 sm:mb-3">
                      {option.benefits.map((benefit, i) => (
                        <li
                          key={i}
                          className="text-gray-300 font-body text-xs sm:text-sm"
                        >
                          {benefit}
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="text-gray-400 font-body text-xs sm:text-sm mb-2 sm:mb-3">
                      {option.description}
                    </p>
                  )}

                  {option.infoBox && (
                    <div className="bg-[#20c8a4]/10 border border-[#20c8a4]/20 rounded-lg px-2.5 sm:px-3 py-1.5 sm:py-2">
                      <p className="text-[#20c8a4] font-body text-[11px] sm:text-xs">
                        {option.infoBox}
                      </p>
                    </div>
                  )}

                </div>

                {/* Radio indicator */}
                <div
                  className={`w-5 h-5 sm:w-6 sm:h-6 rounded-full border-2 flex items-center justify-center flex-shrink-0 mt-1 ${
                    formData.service === option.id
                      ? "border-[#20c8a4] bg-[#20c8a4]"
                      : "border-gray-600"
                  }`}
                >
                  {formData.service === option.id && (
                    <svg
                      className="w-3 h-3 sm:w-4 sm:h-4 text-black"
                      fill="currentColor"
                      viewBox="0 0 20 20"
                    >
                      <path
                        fillRule="evenodd"
                        d="M16.707 5.293a1 1 0 010 1.414l-8 8a1 1 0 01-1.414 0l-4-4a1 1 0 011.414-1.414L8 12.586l7.293-7.293a1 1 0 011.414 0z"
                        clipRule="evenodd"
                      />
                    </svg>
                  )}
                </div>
              </div>
            </div>
          ))}
        </div>

        {/* Footer */}
        <div className="p-4 sm:p-6 pt-3 sm:pt-4 border-t border-gray-800">
          <div className="flex items-center gap-3 sm:justify-between">
            <button
              onClick={onClose}
              className="flex-1 sm:flex-none px-6 py-3 border border-gray-600 hover:border-gray-500 text-white font-ui font-medium rounded-xl transition-colors text-sm sm:text-base"
            >
              Cancel
            </button>

            <button
              onClick={handleContinue}
              className="flex-1 sm:flex-none px-8 py-3 bg-[#20c8a4] hover:brightness-110 text-black font-ui font-bold rounded-xl transition-all duration-200 transform hover:scale-105 flex items-center justify-center gap-1 text-sm sm:text-base"
            >
              Continue <span className="ml-1">&rarr;</span>
            </button>
          </div>
        </div>
      </m.div>
    </m.div>
  );
}
