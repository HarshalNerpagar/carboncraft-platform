"use client";

import { useState, useCallback } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { m, AnimatePresence } from "framer-motion";
import FileUpload from "@/components/order/FileUpload";
import AudioRecorder from "@/components/order/AudioRecorder";
import {
  type TokenData,
  type TokenOrderFormData,
  type TokenOrderSuccess,
  tokenServiceOptions,
  tokenColorOptions,
} from "@/components/order/token-types";

interface TokenOrderClientProps {
  tokenData: TokenData;
  token: string;
}

export default function TokenOrderClient({
  tokenData,
  token,
}: TokenOrderClientProps) {
  const router = useRouter();

  const [formData, setFormData] = useState<TokenOrderFormData>({
    customer_name: tokenData.customer_name || "",
    whatsapp_number: tokenData.customer_phone || "",
    service: "diy",
    selected_color: "black",
    name_position: "front",
    requirements: "",
    needs_pickup: false,
  });

  const [currentStep, setCurrentStep] = useState(1);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [orderSuccess, setOrderSuccess] = useState<TokenOrderSuccess | null>(
    null
  );

  // File states
  const [selectedImages, setSelectedImages] = useState<File[]>([]);
  const [audioFile, setAudioFile] = useState<File | null>(null);

  const totalSteps = 3;

  const handleInputChange = useCallback(
    (field: keyof TokenOrderFormData, value: string | boolean) => {
      setFormData((prev) => ({ ...prev, [field]: value }));
    },
    []
  );

  const nextStep = useCallback(() => {
    if (currentStep < totalSteps) setCurrentStep((prev) => prev + 1);
  }, [currentStep]);

  const prevStep = useCallback(() => {
    if (currentStep > 1) setCurrentStep((prev) => prev - 1);
  }, [currentStep]);

  const handleSubmit = async () => {
    setIsSubmitting(true);

    try {
      let uploadedImageIds: string[] = [];
      let uploadedAudioIds: string[] = [];

      // Upload images if any
      if (selectedImages.length > 0) {
        const imageFormData = new FormData();
        selectedImages.forEach((image) => {
          imageFormData.append("files[]", image);
        });
        imageFormData.append("type", "image");

        try {
          const imageRes = await fetch("/api/files/upload", {
            method: "POST",
            body: imageFormData,
          });
          if (imageRes.ok) {
            const imageResult = await imageRes.json();
            uploadedImageIds = imageResult.files?.map(
              (f: { id: string }) => f.id
            ) || [];
          }
        } catch (e) {
          console.error("Image upload error:", e);
        }
      }

      // Upload audio if any
      if (audioFile) {
        const audioFormData = new FormData();
        audioFormData.append("files[]", audioFile);
        audioFormData.append("type", "audio");

        try {
          const audioRes = await fetch("/api/files/upload", {
            method: "POST",
            body: audioFormData,
          });
          if (audioRes.ok) {
            const audioResult = await audioRes.json();
            uploadedAudioIds = audioResult.files?.map(
              (f: { id: string }) => f.id
            ) || [];
          }
        } catch (e) {
          console.error("Audio upload error:", e);
        }
      }

      // Submit order with token
      const response = await fetch("/api/token-order/submit", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          token,
          ...formData,
          attachment_ids: [...uploadedImageIds, ...uploadedAudioIds],
        }),
      });

      if (!response.ok) {
        throw new Error("Failed to submit order");
      }

      const result = await response.json();

      if (result.success) {
        setOrderSuccess(result);
      } else {
        alert("Error creating order: " + result.message);
      }
    } catch (err) {
      console.error("Order submission error:", err);
      alert("Failed to submit order. Please try again.");
    } finally {
      setIsSubmitting(false);
    }
  };

  const remainingAmount = tokenData.total_amount - tokenData.advance_amount;

  // Success state
  if (orderSuccess) {
    return (
      <div className="min-h-screen bg-[#0a0a0a] flex items-center justify-center p-3 sm:p-4">
        <m.div
          initial={{ scale: 0.9, opacity: 0 }}
          animate={{ scale: 1, opacity: 1 }}
          className="max-w-2xl w-full bg-[#1a1a1a] rounded-xl sm:rounded-2xl p-4 sm:p-8 text-center border border-[#DDBE64]/20"
        >
          <div className="text-4xl sm:text-6xl mb-4 sm:mb-6">✅</div>
          <h2 className="text-2xl sm:text-3xl font-heading font-bold text-white mb-2 sm:mb-4">
            Order Confirmed!
          </h2>
          <p className="text-gray-300 font-body text-sm sm:text-base mb-6 sm:mb-8">
            Your order has been successfully created
          </p>

          <div className="bg-black rounded-xl p-4 sm:p-6 mb-4 sm:mb-6 text-left border border-gray-800">
            <div className="grid grid-cols-2 gap-3 sm:gap-4">
              <div>
                <p className="text-gray-500 text-xs sm:text-sm font-ui">
                  Order Number
                </p>
                <p className="text-white font-ui font-bold text-sm sm:text-lg">
                  {orderSuccess.order_number}
                </p>
              </div>
              <div>
                <p className="text-gray-500 text-xs sm:text-sm font-ui">
                  Total Amount
                </p>
                <p className="text-white font-ui font-bold text-sm sm:text-lg">
                  ₹{orderSuccess.total_amount?.toLocaleString()}
                </p>
              </div>
              <div>
                <p className="text-gray-500 text-xs sm:text-sm font-ui">
                  Paid (Advance)
                </p>
                <p className="text-green-500 font-ui font-bold text-sm sm:text-base">
                  ₹{orderSuccess.paid_amount?.toLocaleString()}
                </p>
              </div>
              <div>
                <p className="text-gray-500 text-xs sm:text-sm font-ui">
                  Remaining
                </p>
                <p className="text-orange-500 font-ui font-bold text-sm sm:text-base">
                  ₹{orderSuccess.remaining_amount?.toLocaleString()}
                </p>
              </div>
              <div className="col-span-2">
                <p className="text-gray-500 text-xs sm:text-sm font-ui">
                  Estimated Delivery
                </p>
                <p className="text-white font-ui font-bold text-sm sm:text-base">
                  {orderSuccess.delivery_date}
                </p>
              </div>
            </div>
          </div>

          <p className="text-gray-400 text-xs sm:text-sm font-body mb-4 sm:mb-6 leading-relaxed">
            You will receive order updates on WhatsApp. Our team will contact
            you for payment of remaining amount before delivery.
          </p>

          <Link
            href="/"
            className="inline-block bg-[#DDBE64] text-black px-6 sm:px-8 py-2.5 sm:py-3 rounded-xl font-ui font-bold text-sm sm:text-base hover:bg-[#c9a852] transition"
          >
            Back to Home
          </Link>
        </m.div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-[#0a0a0a] py-4 sm:py-12 px-3 sm:px-4">
      <div className="max-w-4xl mx-auto">
        {/* Gold Gradient Header */}
        <div className="bg-gradient-to-r from-[#DDBE64] to-[#c9a852] rounded-xl sm:rounded-2xl p-4 sm:p-8 mb-4 sm:mb-8 shadow-2xl">
          <div className="text-center mb-3 sm:mb-4">
            <h1 className="text-2xl sm:text-4xl font-heading font-bold text-black mb-1 sm:mb-2">
              Complete Your Order
            </h1>
            <p className="text-black/80 font-body text-sm sm:text-base">
              Advance payment of ₹{tokenData.advance_amount?.toLocaleString()}{" "}
              already collected
            </p>
          </div>

          {/* Amount Display */}
          <div className="grid grid-cols-3 gap-2 sm:gap-4 mt-4 sm:mt-6">
            <div className="bg-black/20 backdrop-blur-sm rounded-xl p-2 sm:p-4 text-center">
              <p className="text-black/80 text-xs sm:text-sm font-ui mb-1">
                Total Amount
              </p>
              <p className="text-black text-lg sm:text-2xl font-heading font-bold">
                ₹{tokenData.total_amount?.toLocaleString() || "0"}
              </p>
            </div>
            <div className="bg-black/20 backdrop-blur-sm rounded-xl p-2 sm:p-4 text-center">
              <p className="text-black/80 text-xs sm:text-sm font-ui mb-1">
                Advance Paid
              </p>
              <p className="text-green-900 text-lg sm:text-2xl font-heading font-bold">
                ₹{tokenData.advance_amount?.toLocaleString()}
              </p>
            </div>
            <div className="bg-black/20 backdrop-blur-sm rounded-xl p-2 sm:p-4 text-center">
              <p className="text-black/80 text-xs sm:text-sm font-ui mb-1">
                Remaining
              </p>
              <p className="text-orange-900 text-lg sm:text-2xl font-heading font-bold">
                ₹{remainingAmount?.toLocaleString()}
              </p>
            </div>
          </div>

          {/* Agent Notes */}
          {tokenData.notes && (
            <div className="mt-3 sm:mt-4 bg-black/10 backdrop-blur-sm rounded-xl p-3 sm:p-4">
              <p className="text-black/80 text-xs sm:text-sm font-ui mb-1">
                Notes from {tokenData.agent_name}:
              </p>
              <p className="text-black font-body text-xs sm:text-sm italic">
                &quot;{tokenData.notes}&quot;
              </p>
            </div>
          )}
        </div>

        {/* Progress Bar */}
        <div className="mb-4 sm:mb-8">
          <div className="flex items-center justify-between text-xs sm:text-sm font-ui font-medium text-gray-400 mb-2">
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

        {/* Form Card */}
        <div className="bg-[#1a1a1a] rounded-xl sm:rounded-2xl p-4 sm:p-8 border border-[#DDBE64]/20">
          <AnimatePresence mode="wait">
            {/* Step 1: Personal Details */}
            {currentStep === 1 && (
              <m.div
                key="step1"
                initial={{ opacity: 0, x: 20 }}
                animate={{ opacity: 1, x: 0 }}
                exit={{ opacity: 0, x: -20 }}
                className="space-y-4 sm:space-y-6"
              >
                <div>
                  <h3 className="text-lg sm:text-xl font-heading font-bold text-white mb-1 sm:mb-2">
                    Your Details
                  </h3>
                  <p className="text-gray-400 font-body text-sm sm:text-base mb-4 sm:mb-6">
                    Please provide your contact information
                  </p>
                </div>

                <div className="space-y-3 sm:space-y-4">
                  <div>
                    <label className="block text-white font-ui font-semibold mb-2 sm:mb-3 text-sm sm:text-base">
                      Your Name on Card
                    </label>
                    <input
                      type="text"
                      value={formData.customer_name}
                      onChange={(e) =>
                        handleInputChange("customer_name", e.target.value)
                      }
                      placeholder="Enter your full name"
                      className="w-full bg-black border border-gray-700 rounded-xl px-3 sm:px-4 py-2.5 sm:py-3 text-white font-body text-sm sm:text-base focus:border-[#DDBE64] focus:outline-none transition-colors"
                      required
                    />
                  </div>

                  <div>
                    <label className="block text-white font-ui font-semibold mb-2 sm:mb-3 text-sm sm:text-base">
                      WhatsApp Number
                    </label>
                    <input
                      type="tel"
                      value={formData.whatsapp_number}
                      onChange={(e) =>
                        handleInputChange("whatsapp_number", e.target.value)
                      }
                      placeholder="+91 XXXXX XXXXX"
                      className="w-full bg-black border border-gray-700 rounded-xl px-3 sm:px-4 py-2.5 sm:py-3 text-white font-body text-sm sm:text-base focus:border-[#DDBE64] focus:outline-none transition-colors"
                      required
                    />
                    <p className="text-gray-400 text-xs sm:text-sm mt-1.5 sm:mt-2 font-body">
                      We&apos;ll contact you on this number for order updates
                    </p>
                  </div>
                </div>

                <button
                  onClick={nextStep}
                  disabled={
                    !formData.customer_name || !formData.whatsapp_number
                  }
                  className="w-full mt-4 sm:mt-6 bg-[#DDBE64] text-black py-2.5 sm:py-3 rounded-xl font-ui font-bold text-sm sm:text-base hover:bg-[#c9a852] transition disabled:opacity-50 disabled:cursor-not-allowed"
                >
                  Continue →
                </button>
              </m.div>
            )}

            {/* Step 2: Customization */}
            {currentStep === 2 && (
              <m.div
                key="step2"
                initial={{ opacity: 0, x: 20 }}
                animate={{ opacity: 1, x: 0 }}
                exit={{ opacity: 0, x: -20 }}
                className="space-y-4 sm:space-y-6"
              >
                <div>
                  <h3 className="text-lg sm:text-xl font-heading font-bold text-white mb-1 sm:mb-2">
                    Customization
                  </h3>
                  <p className="text-gray-400 font-body text-sm sm:text-base mb-4 sm:mb-6">
                    Choose your service and card design
                  </p>
                </div>

                {/* Service Selection */}
                <div>
                  <label className="block text-white font-ui font-semibold mb-2 sm:mb-3 text-sm sm:text-base">
                    Choose Your Service
                  </label>
                  <div className="grid gap-3 sm:gap-4">
                    {tokenServiceOptions.map((option) => (
                      <div
                        key={option.id}
                        onClick={() => handleInputChange("service", option.id)}
                        className={`relative p-3 sm:p-6 rounded-2xl border-2 cursor-pointer transition-all duration-200 ${
                          formData.service === option.id
                            ? "border-[#DDBE64] bg-[#DDBE64]/10"
                            : "border-gray-700 bg-gray-900/50 hover:border-gray-600"
                        }`}
                      >
                        {option.popular && (
                          <div className="absolute -top-2 sm:-top-3 left-4 sm:left-6 bg-[#DDBE64] text-black px-2 sm:px-3 py-0.5 sm:py-1 rounded-full text-[10px] sm:text-xs font-ui font-bold">
                            Recommended
                          </div>
                        )}

                        <div className="flex items-start gap-2 sm:gap-4">
                          <div className="text-xl sm:text-2xl flex-shrink-0">
                            {option.icon}
                          </div>
                          <div className="flex-1 min-w-0">
                            <h4 className="font-ui font-bold text-white text-sm sm:text-lg mb-0.5 sm:mb-1">
                              {option.name}
                            </h4>
                            <p className="text-gray-400 font-body text-xs sm:text-sm mb-2 sm:mb-3 leading-snug">
                              {option.description}
                            </p>
                            <div className="bg-green-600/20 border border-green-500/30 rounded-lg px-2 sm:px-3 py-0.5 sm:py-1 inline-block">
                              <span className="text-green-400 font-ui font-semibold text-[10px] sm:text-xs">
                                ⏱️ {option.delivery}
                              </span>
                            </div>
                          </div>

                          <div
                            className={`w-5 h-5 sm:w-6 sm:h-6 rounded-full border-2 flex items-center justify-center flex-shrink-0 ${
                              formData.service === option.id
                                ? "border-[#DDBE64] bg-[#DDBE64]"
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
                </div>

                {/* Pickup Service (Full Service only) */}
                {formData.service === "full-service" && (
                  <div>
                    <label
                      className="flex items-center cursor-pointer bg-gray-900/50 rounded-xl p-4 border border-gray-700 hover:border-[#DDBE64] transition"
                      onClick={() =>
                        handleInputChange("needs_pickup", !formData.needs_pickup)
                      }
                    >
                      <input
                        type="checkbox"
                        checked={formData.needs_pickup}
                        onChange={(e) =>
                          handleInputChange("needs_pickup", e.target.checked)
                        }
                        className="w-5 h-5 text-[#DDBE64] rounded"
                      />
                      <span className="ml-3 text-white font-ui">
                        Add Pickup Service{" "}
                        <span className="text-[#DDBE64]">(+₹350)</span>
                      </span>
                    </label>
                  </div>
                )}

                {/* Color Selection */}
                <div>
                  <label className="block text-white font-ui font-semibold mb-2 sm:mb-3 text-sm sm:text-base">
                    Metal Finish
                  </label>
                  <div className="grid grid-cols-4 gap-2 sm:gap-3">
                    {tokenColorOptions.map((color) => (
                      <div
                        key={color.id}
                        onClick={() =>
                          handleInputChange("selected_color", color.id)
                        }
                        className={`border-2 rounded-xl p-2 sm:p-3 cursor-pointer transition-all duration-200 ${
                          formData.selected_color === color.id
                            ? "border-[#DDBE64] bg-[#DDBE64]/10"
                            : "border-gray-700 hover:border-gray-600"
                        }`}
                      >
                        <div className="text-2xl sm:text-3xl text-center mb-1">
                          {color.emoji}
                        </div>
                        <div className="text-[10px] sm:text-xs text-white text-center font-ui leading-tight">
                          {color.name}
                        </div>
                      </div>
                    ))}
                  </div>
                </div>

                {/* Name Position */}
                <div>
                  <label className="block text-white font-ui font-semibold mb-2 sm:mb-3 text-sm sm:text-base">
                    Name Position
                  </label>
                  <div className="grid grid-cols-2 gap-2 sm:gap-3">
                    {(["front", "back"] as const).map((position) => (
                      <button
                        key={position}
                        type="button"
                        onClick={() =>
                          handleInputChange("name_position", position)
                        }
                        className={`p-2 sm:p-3 rounded-xl border-2 font-ui font-medium text-sm sm:text-base transition-all duration-200 ${
                          formData.name_position === position
                            ? "border-[#DDBE64] bg-[#DDBE64]/10 text-[#DDBE64]"
                            : "border-gray-700 text-white hover:border-gray-600"
                        }`}
                      >
                        {position.charAt(0).toUpperCase() + position.slice(1)}
                      </button>
                    ))}
                  </div>
                </div>

                <div className="flex gap-2 sm:gap-3">
                  <button
                    onClick={prevStep}
                    className="flex-1 bg-gray-800 text-white py-2.5 sm:py-3 rounded-xl font-ui font-bold text-sm sm:text-base hover:bg-gray-700 transition"
                  >
                    ← Back
                  </button>
                  <button
                    onClick={nextStep}
                    className="flex-1 bg-[#DDBE64] text-black py-2.5 sm:py-3 rounded-xl font-ui font-bold text-sm sm:text-base hover:bg-[#c9a852] transition"
                  >
                    Continue →
                  </button>
                </div>
              </m.div>
            )}

            {/* Step 3: Requirements & Files */}
            {currentStep === 3 && (
              <m.div
                key="step3"
                initial={{ opacity: 0, x: 20 }}
                animate={{ opacity: 1, x: 0 }}
                exit={{ opacity: 0, x: -20 }}
                className="space-y-4 sm:space-y-6"
              >
                <div>
                  <h3 className="text-lg sm:text-xl font-heading font-bold text-white mb-1 sm:mb-2">
                    Requirements & Files
                  </h3>
                  <p className="text-gray-400 font-body text-sm sm:text-base mb-4 sm:mb-6">
                    Add any special requirements and reference files
                  </p>
                </div>

                {/* Text Requirements */}
                <div>
                  <label className="block text-white font-ui font-semibold mb-2 sm:mb-3 text-sm sm:text-base">
                    Special Requirements (Optional)
                  </label>
                  <textarea
                    value={formData.requirements}
                    onChange={(e) =>
                      handleInputChange("requirements", e.target.value)
                    }
                    className="w-full bg-black border border-gray-700 rounded-xl px-3 sm:px-4 py-2.5 sm:py-3 h-24 sm:h-32 text-white font-body text-sm sm:text-base focus:border-[#DDBE64] focus:outline-none transition-colors resize-none"
                    placeholder="Any specific requirements or design preferences..."
                  />
                </div>

                {/* Image Upload */}
                <FileUpload
                  files={selectedImages}
                  onFilesChange={setSelectedImages}
                  maxFiles={5}
                  accept="image/*"
                  label="Reference Images"
                  helpText="PNG, JPG, WEBP"
                />

                {/* Audio Recording */}
                <AudioRecorder
                  audioFile={audioFile}
                  onAudioChange={setAudioFile}
                />

                {/* Order Summary */}
                <div className="bg-black rounded-xl p-3 sm:p-4 border border-gray-700">
                  <h4 className="text-white font-ui font-bold mb-2 sm:mb-3 text-sm sm:text-base">
                    Order Summary
                  </h4>
                  <div className="space-y-1.5 sm:space-y-2 text-xs sm:text-sm">
                    <div className="flex justify-between text-gray-400">
                      <span>Product:</span>
                      <span className="text-white">Metal Card</span>
                    </div>
                    <div className="flex justify-between text-gray-400">
                      <span>Service:</span>
                      <span className="text-white text-right">
                        {
                          tokenServiceOptions.find(
                            (s) => s.id === formData.service
                          )?.name
                        }
                      </span>
                    </div>
                    <div className="flex justify-between text-gray-400">
                      <span>Metal Finish:</span>
                      <span className="text-white capitalize text-right">
                        {
                          tokenColorOptions.find(
                            (c) => c.id === formData.selected_color
                          )?.name
                        }
                      </span>
                    </div>
                    <div className="flex justify-between text-gray-400">
                      <span>Name Position:</span>
                      <span className="text-white capitalize">
                        {formData.name_position}
                      </span>
                    </div>
                    <div className="border-t border-gray-700 my-1.5 sm:my-2 pt-1.5 sm:pt-2">
                      <div className="flex justify-between text-gray-400">
                        <span>Total Amount:</span>
                        <span className="text-white font-bold">
                          ₹{tokenData.total_amount?.toLocaleString() || "0"}
                        </span>
                      </div>
                      <div className="flex justify-between text-gray-400 mt-1">
                        <span>Advance Paid:</span>
                        <span className="text-green-500 font-bold">
                          ₹{tokenData.advance_amount?.toLocaleString()}
                        </span>
                      </div>
                      <div className="flex justify-between text-gray-400 mt-1">
                        <span>Remaining:</span>
                        <span className="text-orange-500 font-bold">
                          ₹{remainingAmount?.toLocaleString()}
                        </span>
                      </div>
                    </div>
                  </div>
                </div>

                <div className="flex gap-2 sm:gap-3">
                  <button
                    onClick={prevStep}
                    className="flex-1 bg-gray-800 text-white py-2.5 sm:py-3 rounded-xl font-ui font-bold text-sm sm:text-base hover:bg-gray-700 transition"
                  >
                    ← Back
                  </button>
                  <button
                    onClick={handleSubmit}
                    disabled={isSubmitting}
                    className="flex-1 bg-[#DDBE64] text-black py-2.5 sm:py-3 rounded-xl font-ui font-bold text-sm sm:text-base hover:bg-[#c9a852] transition disabled:opacity-50 disabled:cursor-not-allowed"
                  >
                    {isSubmitting ? "Submitting..." : "Confirm Order ✓"}
                  </button>
                </div>
              </m.div>
            )}
          </AnimatePresence>
        </div>
      </div>
    </div>
  );
}
