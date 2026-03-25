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
      className="fixed inset-0 bg-black/80 backdrop-blur-sm z-50 flex items-center justify-center p-4"
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      role="dialog"
      aria-modal="true"
      aria-labelledby="order-form-title"
      ref={dialogRef}
    >
      <m.div
        className="bg-black border border-[#20c8a4]/30 rounded-3xl w-full max-w-2xl max-h-[90vh] overflow-y-auto"
        initial={{ scale: 0.9, opacity: 0 }}
        animate={{ scale: 1, opacity: 1 }}
        exit={{ scale: 0.9, opacity: 0 }}
        transition={{ type: "spring", stiffness: 300, damping: 30 }}
      >
        {/* Header */}
        <div className="p-6 pb-4 border-b border-gray-800">
          <div className="flex items-center justify-between">
            <div>
              <h2
                id="order-form-title"
                className="text-2xl font-heading font-bold text-white"
              >
                Choose Your <span className="text-[#20c8a4]">Service</span>
              </h2>
              <p className="text-gray-400 font-body text-sm mt-1">
                {product?.name
                  ? formatProductName(product.name)
                  : "Metal Card"}
              </p>
            </div>
            <button
              onClick={onClose}
              className="text-gray-400 hover:text-white transition-colors p-2"
              aria-label="Close"
            >
              <svg
                className="w-6 h-6"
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
        <div className="p-6 space-y-4" aria-live="polite">
          {serviceOptions.map((option) => (
            <div
              key={option.id}
              onClick={() => handleServiceSelect(option.id)}
              className={`relative p-6 rounded-2xl border-2 cursor-pointer transition-all duration-200 ${
                formData.service === option.id
                  ? "border-[#20c8a4] bg-[#20c8a4]/10"
                  : "border-gray-700 bg-gray-900/50 hover:border-gray-600"
              }`}
            >
              {option.popular && (
                <div className="absolute -top-3 left-6 bg-[#20c8a4] text-black px-3 py-1 rounded-full text-xs font-ui font-bold">
                  Recommended
                </div>
              )}

              <div className="flex items-start gap-4">
                {/* Icon */}
                <div className="text-2xl mt-0.5">
                  {option.icon === "card" ? (
                    <svg className="w-7 h-7 text-[#20c8a4]" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M3 10h18M7 15h1m4 0h1m-7 4h12a3 3 0 003-3V8a3 3 0 00-3-3H6a3 3 0 00-3 3v8a3 3 0 003 3z" />
                    </svg>
                  ) : (
                    <svg className="w-7 h-7 text-gray-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                      <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
                    </svg>
                  )}
                </div>

                <div className="flex-1 min-w-0">
                  <h4 className="font-ui font-bold text-white text-lg mb-0.5">
                    {option.name}
                  </h4>

                  {option.subtitle && (
                    <p className="text-gray-500 font-body text-xs mb-2">
                      {option.subtitle}
                    </p>
                  )}

                  {option.benefits && option.benefits.length > 0 ? (
                    <ul className="space-y-1.5 mb-3">
                      {option.benefits.map((benefit, i) => (
                        <li
                          key={i}
                          className="flex items-start gap-2 text-gray-300 font-body text-sm"
                        >
                          <svg
                            className="w-4 h-4 text-[#20c8a4] mt-0.5 flex-shrink-0"
                            fill="currentColor"
                            viewBox="0 0 20 20"
                          >
                            <path
                              fillRule="evenodd"
                              d="M16.707 5.293a1 1 0 010 1.414l-8 8a1 1 0 01-1.414 0l-4-4a1 1 0 011.414-1.414L8 12.586l7.293-7.293a1 1 0 011.414 0z"
                              clipRule="evenodd"
                            />
                          </svg>
                          {benefit}
                        </li>
                      ))}
                    </ul>
                  ) : (
                    <p className="text-gray-400 font-body text-sm mb-3">
                      {option.description}
                    </p>
                  )}

                  {option.infoBox && (
                    <div className="bg-[#20c8a4]/10 border border-[#20c8a4]/20 rounded-lg px-3 py-2">
                      <p className="text-[#20c8a4] font-body text-xs">
                        {option.infoBox}
                      </p>
                    </div>
                  )}

                  {!option.infoBox && (
                    <div className="bg-green-600/20 border border-green-500/30 rounded-lg px-3 py-1 inline-block">
                      <span className="text-green-400 font-ui font-semibold text-xs">
                        Delivery: {option.delivery}
                      </span>
                    </div>
                  )}
                </div>

                {/* Radio indicator */}
                <div
                  className={`w-6 h-6 rounded-full border-2 flex items-center justify-center flex-shrink-0 mt-1 ${
                    formData.service === option.id
                      ? "border-[#20c8a4] bg-[#20c8a4]"
                      : "border-gray-600"
                  }`}
                >
                  {formData.service === option.id && (
                    <svg
                      className="w-4 h-4 text-black"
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
        <div className="p-6 pt-4 border-t border-gray-800">
          <div className="flex items-center justify-between">
            <button
              onClick={onClose}
              className="px-6 py-3 bg-gray-800 hover:bg-gray-700 text-white font-ui font-medium rounded-xl transition-colors"
            >
              Cancel
            </button>

            <button
              onClick={handleContinue}
              className="px-8 py-3 bg-gradient-to-r from-[#20c8a4] to-[#20c8a4] hover:brightness-110 text-black font-ui font-bold rounded-xl transition-all duration-200 transform hover:scale-105"
            >
              Continue
            </button>
          </div>
        </div>
      </m.div>
    </m.div>
  );
}
