"use client";

import { useState, useCallback, useEffect, useRef } from "react";
import Script from "next/script";
import { m, AnimatePresence } from "framer-motion";
import { useRouter } from "next/navigation";
import { formatProductName } from "@/lib/products";
import { trackBeginCheckout, trackPurchase, trackFormStep } from "@/lib/analytics";
import OrderConfirmation from "./OrderConfirmation";
import {
  type OrderFormData,
  type PaymentOption,
  type CompletedOrderData,
  type StreamlinedOrderFormProps,
  serviceOptions,
  getBasePaymentOptions,
} from "./types";

declare global {
  interface Window {
    Razorpay: new (options: RazorpayOptions) => RazorpayInstance;
  }
}

interface RazorpayOptions {
  key: string;
  amount: number;
  currency: string;
  order_id: string;
  name: string;
  description: string;
  handler: (response: RazorpayResponse) => void;
  prefill: {
    name: string;
    email: string;
    contact: string;
  };
  theme: {
    color: string;
  };
  modal?: {
    ondismiss?: () => void;
  };
}

interface RazorpayInstance {
  open: () => void;
}

interface RazorpayResponse {
  razorpay_payment_id: string;
  razorpay_order_id: string;
  razorpay_signature: string;
}

// SECURITY: Razorpay key must come from environment variable, never hardcoded
const RAZORPAY_KEY_ID = process.env.NEXT_PUBLIC_RAZORPAY_KEY_ID || "";

export default function StreamlinedOrderForm({
  isOpen,
  onClose,
  product,
  quantity = 1,
  bundlePricing = null,
  totalPrice,
}: StreamlinedOrderFormProps) {
  const router = useRouter();
  const [razorpayLoaded, setRazorpayLoaded] = useState(false);

  const [formData, setFormData] = useState<OrderFormData>({
    service: "diy",
    customerName: "",
    whatsappNumber: "",
    namePosition: "front",
    selectedColor: "black",
    needsPickup: false,
    requirements: "",
    paymentOption: "full-payment",
  });

  const [currentStep, setCurrentStep] = useState(1);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);
  const [showOrderConfirmation, setShowOrderConfirmation] = useState(false);
  const [completedOrderData, setCompletedOrderData] =
    useState<CompletedOrderData | null>(null);

  const totalSteps = 4;

  // Get payment options (with bundle pricing if applicable)
  // Use totalPrice from props if provided (for multi-card bundles)
  const effectivePrice = totalPrice || product?.final_price || 2999;
  const basePaymentOptions = getBasePaymentOptions();

  const paymentOptions = basePaymentOptions.map((option) => {
    // Calculate proportional pricing based on total price
    const priceRatio = effectivePrice / 2999; // Ratio compared to single card price

    if (option.id === "full-payment") {
      return {
        ...option,
        name: quantity > 1 ? `Full Payment - ${quantity} Cards` : "Full Payment",
        description: quantity > 1
          ? `Pay once for ${quantity} cards, save most`
          : "Pay once, save most, get fastest service",
        price: effectivePrice,
        payNow: effectivePrice,
        payLater: 0,
        total: effectivePrice,
        savings: Math.round(1600 * priceRatio),
      };
    } else if (option.id === "installments") {
      const payLater = effectivePrice - 1000 + 500; // ₹1000 now + rest + ₹500 fee
      return {
        ...option,
        name: "2 Installments",
        description: `Pay ₹1,000 now, rest before shipping`,
        price: 1000 + payLater,
        payNow: 1000,
        payLater: payLater,
        total: 1000 + payLater,
        savings: Math.round(1100 * priceRatio),
      };
    } else if (option.id === "cod") {
      const payLater = effectivePrice; // Full amount on delivery
      return {
        ...option,
        name: "Cash on Delivery",
        description: `Pay ₹1,000 now, rest on delivery`,
        price: 1000 + payLater,
        payNow: 1000,
        payLater: payLater,
        total: 1000 + payLater,
        savings: Math.round(600 * priceRatio),
      };
    }
    return option;
  });

  const handleInputChange = useCallback(
    (field: keyof OrderFormData, value: string | boolean) => {
      setFormData((prev) => ({ ...prev, [field]: value }));
    },
    []
  );

  const nextStep = useCallback(() => {
    if (currentStep < totalSteps) {
      setCurrentStep((prev) => prev + 1);
    }
  }, [currentStep]);

  const prevStep = useCallback(() => {
    if (currentStep > 1) {
      setCurrentStep((prev) => prev - 1);
    }
  }, [currentStep]);

  const dialogRef = useRef<HTMLDivElement>(null);

  // Reset form when modal opens
  useEffect(() => {
    if (isOpen) {
      setCurrentStep(1);
      setIsSubmitting(false);
      setFormError(null);
      setShowOrderConfirmation(false);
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

  // Handle payment
  const handlePayment = async () => {
    if (!razorpayLoaded || !window.Razorpay) {
      setFormError("Payment gateway not available. Please refresh and try again.");
      return;
    }

    setIsSubmitting(true);
    setFormError(null);

    // Track begin checkout
    if (product) {
      trackBeginCheckout(product, formData.paymentOption);
    }

    try {
      const selectedPayment = paymentOptions.find(
        (p) => p.id === formData.paymentOption
      );
      if (!selectedPayment) {
        throw new Error("Invalid payment option");
      }

      const finalAmount =
        selectedPayment.payNow + (formData.needsPickup ? 350 : 0);

      // The full cart (minus razorpay ids) — sent now so the backend can stash it for
      // the webhook (complete order if the browser never returns), and reused verbatim
      // for the post-payment /orders/create below.
      const orderBase = {
        customerName: formData.customerName,
        whatsappNumber: formData.whatsappNumber,
        service: formData.service,
        selectedColor: formData.selectedColor,
        namePosition: formData.namePosition,
        paymentOption: formData.paymentOption,
        product: product,
        paymentDetails: selectedPayment,
        requirements: formData.requirements,
        needsPickup: formData.needsPickup,
      };

      // Create Razorpay order via API route
      const createOrderRes = await fetch("/api/payment/create-order", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          amount: finalAmount,
          currency: "INR",
          order: orderBase,
        }),
      });

      if (!createOrderRes.ok) {
        throw new Error("Failed to create payment order");
      }

      const razorpayOrder = await createOrderRes.json();

      // Open Razorpay payment modal
      const options: RazorpayOptions = {
        key: RAZORPAY_KEY_ID,
        amount: razorpayOrder.amount,
        currency: razorpayOrder.currency,
        order_id: razorpayOrder.id,
        name: "CarbonCraft",
        description: `${product?.name?.replace(/_/g, " ")} Metal Card`,
        handler: async (response: RazorpayResponse) => {
          try {
            // Verify payment
            const verifyRes = await fetch("/api/payment/verify", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify(response),
            });

            if (!verifyRes.ok) {
              throw new Error("Payment verification failed");
            }

            // Create order in the dashboard backend (same cart we stashed, plus the
            // razorpay ids now available). Idempotent with the webhook by razorpay_order_id.
            const orderRes = await fetch("/api/orders/create", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                ...orderBase,
                razorpayPaymentId: response.razorpay_payment_id,
                razorpayOrderId: response.razorpay_order_id,
                razorpaySignature: response.razorpay_signature,
              }),
            });

            if (!orderRes.ok) {
              throw new Error("Failed to create order");
            }

            const orderData = await orderRes.json();

            // Prepare completed order data
            const completeOrderData: CompletedOrderData = {
              ...formData,
              product: product,
              paymentDetails: selectedPayment,
              razorpayPaymentId: response.razorpay_payment_id,
              razorpayOrderId: response.razorpay_order_id,
              razorpaySignature: response.razorpay_signature,
              paymentStatus: "Verified",
              orderId: orderData.order_number,
              orderIdNumeric: orderData.order_id,
              deliveryDate: orderData.delivery_date,
              timestamp: Date.now(),
            };

            // Store backup
            localStorage.setItem(
              "completedOrder",
              JSON.stringify(completeOrderData)
            );

            // Track purchase
            if (product) {
              trackPurchase(
                orderData.order_number,
                product,
                selectedPayment.payNow,
                formData.paymentOption
              );
            }

            // Show confirmation
            setCompletedOrderData(completeOrderData);
            setShowOrderConfirmation(true);
            setIsSubmitting(false);
          } catch (err) {
            console.error("Order processing error:", err);
            setFormError(
              `Payment successful but order processing failed. Payment ID: ${response.razorpay_payment_id}. Please contact support.`
            );
            setIsSubmitting(false);
          }
        },
        prefill: {
          name: formData.customerName,
          email: "",
          contact: formData.whatsappNumber,
        },
        theme: {
          color: "#DDBE64",
        },
        modal: {
          ondismiss: () => {
            setIsSubmitting(false);
          },
        },
      };

      const razorpay = new window.Razorpay(options);
      razorpay.open();
    } catch (error) {
      console.error("Payment error:", error);
      setFormError("Payment setup failed. Please try again.");
      setIsSubmitting(false);
    }
  };

  const handleClose = useCallback(() => {
    setShowOrderConfirmation(false);
    setCompletedOrderData(null);
    onClose();
    router.push("/");
  }, [onClose, router]);

  if (!isOpen) return null;

  const selectedPayment = paymentOptions.find(
    (p) => p.id === formData.paymentOption
  );
  const totalNow =
    (selectedPayment?.payNow || 0) + (formData.needsPickup ? 350 : 0);

  return (
    <>
      {/* Load Razorpay Script */}
      <Script
        src="https://checkout.razorpay.com/v1/checkout.js"
        onLoad={() => setRazorpayLoaded(true)}
        strategy="lazyOnload"
      />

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
          className="bg-black border border-[#DDBE64]/30 rounded-3xl w-full max-w-2xl max-h-[90vh] overflow-y-auto"
          initial={{ scale: 0.9, opacity: 0 }}
          animate={{ scale: 1, opacity: 1 }}
          exit={{ scale: 0.9, opacity: 0 }}
          transition={{ type: "spring", stiffness: 300, damping: 30 }}
        >
          {/* Header */}
          <div className="p-6 pb-4 border-b border-gray-800">
            <div className="flex items-center justify-between">
              <div>
                <h2 id="order-form-title" className="text-2xl font-heading font-bold text-white">
                  {currentStep <= 2
                    ? "Customize Your"
                    : currentStep === 3
                      ? "Choose Payment"
                      : "Complete Your"}{" "}
                  <span className="text-[#DDBE64]">Order</span>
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

            {/* Progress Bar */}
            <div className="mt-6">
              <div className="flex items-center justify-between text-sm font-ui font-medium text-gray-400 mb-2">
                <span>
                  Step {currentStep} of {totalSteps}
                </span>
                <span>{Math.round((currentStep / totalSteps) * 100)}% Complete</span>
              </div>
              <div className="w-full bg-gray-800 rounded-full h-2">
                <div
                  className="bg-gradient-to-r from-[#DDBE64] to-yellow-400 h-2 rounded-full transition-all duration-300"
                  style={{ width: `${(currentStep / totalSteps) * 100}%` }}
                />
              </div>
            </div>
          </div>

          {/* Form Content */}
          <div className="p-6" aria-live="polite">
            <AnimatePresence mode="wait">
              {/* Step 1: Service Selection */}
              {currentStep === 1 && (
                <m.div
                  key="step1"
                  initial={{ opacity: 0, x: 20 }}
                  animate={{ opacity: 1, x: 0 }}
                  exit={{ opacity: 0, x: -20 }}
                  className="space-y-6"
                >
                  <div>
                    <h3 className="text-xl font-heading font-bold text-white mb-2">
                      Choose Your Service
                    </h3>
                    <p className="text-gray-400 font-body text-sm mb-6">
                      Select how you&apos;d like us to handle your card
                      transformation
                    </p>
                  </div>

                  <div className="grid gap-4">
                    {serviceOptions.map((option) => (
                      <div
                        key={option.id}
                        onClick={() => handleInputChange("service", option.id)}
                        className={`relative p-6 rounded-2xl border-2 cursor-pointer transition-all duration-200 ${
                          formData.service === option.id
                            ? "border-[#DDBE64] bg-[#DDBE64]/10"
                            : "border-gray-700 bg-gray-900/50 hover:border-gray-600"
                        }`}
                      >
                        {option.popular && (
                          <div className="absolute -top-3 left-6 bg-[#DDBE64] text-black px-3 py-1 rounded-full text-xs font-ui font-bold">
                            Recommended
                          </div>
                        )}

                        <div className="flex items-start gap-4">
                          <div className="text-2xl">
                            {option.icon === "wrench" ? "🔧" : "👨‍💼"}
                          </div>
                          <div className="flex-1">
                            <h4 className="font-ui font-bold text-white text-lg mb-1">
                              {option.name}
                            </h4>
                            <p className="text-gray-400 font-body text-sm mb-3">
                              {option.description}
                            </p>
                            <div className="bg-green-600/20 border border-green-500/30 rounded-lg px-3 py-1 inline-block">
                              <span className="text-green-400 font-ui font-semibold text-xs">
                                ⏱️ {option.delivery}
                              </span>
                            </div>
                          </div>

                          <div
                            className={`w-6 h-6 rounded-full border-2 flex items-center justify-center ${
                              formData.service === option.id
                                ? "border-[#DDBE64] bg-[#DDBE64]"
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
                </m.div>
              )}

              {/* Step 2: Personalization */}
              {currentStep === 2 && (
                <m.div
                  key="step2"
                  initial={{ opacity: 0, x: 20 }}
                  animate={{ opacity: 1, x: 0 }}
                  exit={{ opacity: 0, x: -20 }}
                  className="space-y-6"
                >
                  <div>
                    <h3 className="text-xl font-heading font-bold text-white mb-2">
                      Personalization
                    </h3>
                    <p className="text-gray-400 font-body text-sm mb-6">
                      Customize your metal card design
                    </p>
                  </div>

                  <div className="space-y-4">
                    {/* Customer Name */}
                    <div>
                      <label className="block text-white font-ui font-semibold mb-3">
                        Your Name on Card
                      </label>
                      <input
                        type="text"
                        value={formData.customerName}
                        onChange={(e) =>
                          handleInputChange("customerName", e.target.value)
                        }
                        placeholder="Enter your full name"
                        className="w-full bg-gray-900 border border-gray-700 rounded-xl px-4 py-3 text-white font-body focus:border-[#DDBE64] focus:outline-none transition-colors"
                      />
                    </div>

                    {/* WhatsApp Number */}
                    <div>
                      <label className="block text-white font-ui font-semibold mb-3">
                        WhatsApp Number
                      </label>
                      <input
                        type="tel"
                        value={formData.whatsappNumber}
                        onChange={(e) =>
                          handleInputChange("whatsappNumber", e.target.value)
                        }
                        placeholder="+91 XXXXX XXXXX"
                        className="w-full bg-gray-900 border border-gray-700 rounded-xl px-4 py-3 text-white font-body focus:border-[#DDBE64] focus:outline-none transition-colors"
                      />
                      <p className="text-gray-400 text-sm mt-2 font-body">
                        We&apos;ll contact you on this number for order updates
                      </p>
                    </div>

                    {/* Name Position */}
                    <div>
                      <label className="block text-white font-ui font-semibold mb-3">
                        Name Position
                      </label>
                      <div className="grid grid-cols-2 gap-3">
                        {(["front", "back"] as const).map((position) => (
                          <button
                            key={position}
                            type="button"
                            onClick={() =>
                              handleInputChange("namePosition", position)
                            }
                            className={`p-3 rounded-xl border-2 font-ui font-medium transition-all duration-200 ${
                              formData.namePosition === position
                                ? "border-[#DDBE64] bg-[#DDBE64]/10 text-[#DDBE64]"
                                : "border-gray-700 text-gray-400 hover:border-gray-600"
                            }`}
                          >
                            {position.charAt(0).toUpperCase() + position.slice(1)}{" "}
                            Side
                          </button>
                        ))}
                      </div>
                    </div>

                  </div>
                </m.div>
              )}

              {/* Step 3: Payment Selection */}
              {currentStep === 3 && (
                <m.div
                  key="step3"
                  initial={{ opacity: 0, x: 20 }}
                  animate={{ opacity: 1, x: 0 }}
                  exit={{ opacity: 0, x: -20 }}
                  className="space-y-6"
                >
                  <div>
                    <h3 className="text-xl font-heading font-bold text-white mb-2">
                      How would you like to pay?
                    </h3>
                    <p className="text-gray-400 font-body text-sm mb-6">
                      Choose the payment option that works best for you
                    </p>
                  </div>

                  <div className="space-y-4">
                    {paymentOptions.map((option) => (
                      <div
                        key={option.id}
                        onClick={() =>
                          handleInputChange("paymentOption", option.id)
                        }
                        className={`relative p-5 rounded-xl border-2 cursor-pointer transition-all duration-200 ${
                          formData.paymentOption === option.id
                            ? "border-[#DDBE64] bg-[#DDBE64]/10 scale-[1.02]"
                            : "border-gray-700 bg-gray-900/50 hover:border-gray-600"
                        }`}
                      >
                        {option.popular && (
                          <div className="absolute -top-2 left-4 bg-[#DDBE64] text-black px-3 py-1 rounded-full text-xs font-ui font-bold">
                            Best Value
                          </div>
                        )}

                        <div className="flex items-center justify-between">
                          <div className="flex items-center gap-3">
                            <div className="text-2xl">
                              {option.icon === "wallet" && "💰"}
                              {option.icon === "calendar" && "📅"}
                              {option.icon === "truck" && "🚚"}
                            </div>
                            <div>
                              <h4 className="font-ui font-bold text-white text-lg mb-1">
                                {option.name}
                              </h4>
                              <p className="text-gray-400 font-body text-sm mb-2">
                                {option.description}
                              </p>
                              <div className="flex items-center gap-3">
                                <span className="text-[#DDBE64] font-ui font-bold">
                                  ₹{option.payNow.toLocaleString()}
                                </span>
                                {option.payLater > 0 && (
                                  <span className="text-gray-400 text-sm">
                                    + ₹{option.payLater.toLocaleString()} later
                                  </span>
                                )}
                                <span className="text-green-400 text-sm font-ui font-semibold">
                                  Save ₹{option.savings.toLocaleString()}
                                </span>
                              </div>
                            </div>
                          </div>

                          <div
                            className={`w-6 h-6 rounded-full border-2 flex items-center justify-center ${
                              formData.paymentOption === option.id
                                ? "border-[#DDBE64] bg-[#DDBE64]"
                                : "border-gray-600"
                            }`}
                          >
                            {formData.paymentOption === option.id && (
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

                  <div className="text-center text-gray-400 font-body text-sm mt-6">
                    🔒 Secure payment • 30-day guarantee • No hidden charges
                  </div>
                </m.div>
              )}

              {/* Step 4: Review & Requirements */}
              {currentStep === 4 && (
                <m.div
                  key="step4"
                  initial={{ opacity: 0, x: 20 }}
                  animate={{ opacity: 1, x: 0 }}
                  exit={{ opacity: 0, x: -20 }}
                  className="space-y-6"
                >
                  <div>
                    <h3 className="text-xl font-heading font-bold text-white mb-2">
                      Customization Requirements
                    </h3>
                    <p className="text-gray-400 font-body text-sm mb-6">
                      Tell us exactly how you want your card customized
                    </p>
                  </div>

                  {/* Requirements Textarea */}
                  <div>
                    <label className="block text-white font-ui font-semibold mb-3">
                      Card Customization Requirements
                    </label>
                    <textarea
                      value={formData.requirements}
                      onChange={(e) =>
                        handleInputChange("requirements", e.target.value)
                      }
                      placeholder="Describe your card customization requirements in detail..."
                      rows={4}
                      className="w-full bg-gray-900 border border-gray-700 rounded-xl px-4 py-3 text-white font-body focus:border-[#DDBE64] focus:outline-none transition-colors resize-none"
                    />
                  </div>

                  {/* Order Summary */}
                  <div className="bg-gray-900/50 rounded-xl p-6 border border-gray-700/50">
                    <h4 className="text-white font-semibold text-lg mb-4">
                      📋 Order Summary
                    </h4>
                    <div className="space-y-3">
                      <div className="flex justify-between items-center">
                        <span className="text-gray-400">Service:</span>
                        <span className="text-white font-medium">
                          {serviceOptions.find((s) => s.id === formData.service)
                            ?.name}
                        </span>
                      </div>
                      <div className="flex justify-between items-center">
                        <span className="text-gray-400">Name:</span>
                        <span className="text-white font-medium">
                          {formData.customerName || "Not provided"}
                        </span>
                      </div>
                      <div className="flex justify-between items-center">
                        <span className="text-gray-400">Position:</span>
                        <span className="text-white font-medium">
                          {formData.namePosition} side
                        </span>
                      </div>
                      <div className="flex justify-between items-center">
                        <span className="text-gray-400">Delivery:</span>
                        <span className="text-green-400 font-semibold">
                          {serviceOptions.find((s) => s.id === formData.service)
                            ?.delivery}
                        </span>
                      </div>
                      <div className="flex justify-between items-center">
                        <span className="text-gray-400">Payment Method:</span>
                        <span className="text-white font-medium">
                          {selectedPayment?.name}
                        </span>
                      </div>

                      {formData.needsPickup && (
                        <div className="flex justify-between items-center">
                          <span className="text-gray-400">Card Pickup:</span>
                          <span className="text-white font-medium">+₹350</span>
                        </div>
                      )}

                      <div className="border-t border-gray-700/50 pt-4 mt-4">
                        <div className="flex justify-between items-center text-xl">
                          <span className="text-white font-bold">Pay Now:</span>
                          <span className="text-[#DDBE64] font-bold">
                            ₹{totalNow.toLocaleString()}
                          </span>
                        </div>
                        {selectedPayment && selectedPayment.payLater > 0 && (
                          <div className="text-center mt-2">
                            <span className="text-gray-400">
                              Total: ₹{selectedPayment.total.toLocaleString()}
                            </span>
                            <span className="text-green-400 ml-2">
                              (Save ₹{selectedPayment.savings.toLocaleString()})
                            </span>
                          </div>
                        )}
                      </div>
                    </div>
                  </div>

                  {/* Card Pickup Service - Only for Full Service */}
                  {formData.service === "full-service" && (
                    <div
                      onClick={() =>
                        handleInputChange("needsPickup", !formData.needsPickup)
                      }
                      className={`rounded-xl p-4 cursor-pointer transition-all duration-200 ${
                        formData.needsPickup
                          ? "bg-blue-600/20 border-2 border-blue-500/50"
                          : "bg-blue-600/10 border-2 border-blue-500/30 hover:border-blue-500/50"
                      }`}
                    >
                      <div className="flex items-start gap-3">
                        <div
                          className={`mt-1 w-6 h-6 rounded border-2 flex items-center justify-center flex-shrink-0 transition-all ${
                            formData.needsPickup
                              ? "border-blue-500 bg-blue-500"
                              : "border-gray-600 bg-gray-900"
                          }`}
                        >
                          {formData.needsPickup && (
                            <svg
                              className="w-4 h-4 text-white"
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
                        <div className="flex-1">
                          <div className="text-white font-ui font-semibold">
                            Card Pickup Service (+₹350)
                          </div>
                          <p className="text-blue-300 font-body text-sm mt-1">
                            We&apos;ll pick up your existing card from your
                            location
                          </p>
                        </div>
                      </div>
                    </div>
                  )}
                </m.div>
              )}
            </AnimatePresence>
          </div>

          {/* Error Message */}
          {formError && (
            <div className="px-6 pb-2" role="alert">
              <p className="text-red-400 text-sm font-body bg-red-500/10 border border-red-500/30 rounded-lg px-4 py-3">
                {formError}
              </p>
            </div>
          )}

          {/* Footer Navigation */}
          <div className="p-6 pt-4 border-t border-gray-800">
            <div className="flex items-center justify-between">
              <button
                onClick={currentStep === 1 ? onClose : prevStep}
                className="px-6 py-3 bg-gray-800 hover:bg-gray-700 text-white font-ui font-medium rounded-xl transition-colors"
              >
                {currentStep === 1 ? "Cancel" : "Back"}
              </button>

              <button
                onClick={currentStep === totalSteps ? handlePayment : nextStep}
                disabled={
                  (!formData.customerName &&
                    currentStep >= 2 &&
                    currentStep < totalSteps) ||
                  isSubmitting
                }
                className="px-8 py-3 bg-gradient-to-r from-[#DDBE64] to-yellow-400 hover:from-yellow-400 hover:to-[#DDBE64] text-black font-ui font-bold rounded-xl transition-all duration-200 transform hover:scale-105 disabled:opacity-50 disabled:cursor-not-allowed disabled:transform-none"
              >
                {isSubmitting ? (
                  <div className="flex items-center gap-2">
                    <div className="w-4 h-4 border-2 border-black border-t-transparent rounded-full animate-spin" />
                    Processing...
                  </div>
                ) : currentStep === totalSteps ? (
                  `💳 Pay ₹${totalNow.toLocaleString()} Now`
                ) : (
                  "Continue →"
                )}
              </button>
            </div>
          </div>
        </m.div>
      </m.div>

      {/* Order Confirmation Modal */}
      <AnimatePresence>
        {showOrderConfirmation && completedOrderData && (
          <OrderConfirmation
            orderNumber={completedOrderData.orderId}
            customerName={completedOrderData.customerName}
            whatsappNumber={completedOrderData.whatsappNumber}
            onClose={handleClose}
          />
        )}
      </AnimatePresence>
    </>
  );
}
