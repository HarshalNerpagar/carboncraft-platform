"use client";

import { m } from "framer-motion";
import Link from "next/link";
import { getWhatsAppLink } from "@/lib/api-config";

interface OrderConfirmationProps {
  orderNumber: string;
  customerName: string;
  whatsappNumber?: string;
  onClose: () => void;
}

const timeline = [
  {
    icon: (
      <svg
        className="w-5 h-5"
        fill="none"
        stroke="currentColor"
        viewBox="0 0 24 24"
      >
        <path
          strokeLinecap="round"
          strokeLinejoin="round"
          strokeWidth={2}
          d="M5 13l4 4L19 7"
        />
      </svg>
    ),
    title: "Order Received",
    description: "We've received your order and requirements",
    time: "Just now",
    completed: true,
  },
  {
    icon: (
      <svg
        className="w-5 h-5"
        fill="none"
        stroke="currentColor"
        viewBox="0 0 24 24"
      >
        <path
          strokeLinecap="round"
          strokeLinejoin="round"
          strokeWidth={2}
          d="M8 12h.01M12 12h.01M16 12h.01M21 12c0 4.418-4.03 8-9 8a9.863 9.863 0 01-4.255-.949L3 20l1.395-3.72C3.512 15.042 3 13.574 3 12c0-4.418 4.03-8 9-8s9 3.582 9 8z"
        />
      </svg>
    ),
    title: "WhatsApp Confirmation",
    description: "You'll receive a WhatsApp message within 5-10 minutes",
    time: "5-10 mins",
    completed: false,
  },
  {
    icon: (
      <svg
        className="w-5 h-5"
        fill="none"
        stroke="currentColor"
        viewBox="0 0 24 24"
      >
        <path
          strokeLinecap="round"
          strokeLinejoin="round"
          strokeWidth={2}
          d="M20 7l-8-4-8 4m16 0l-8 4m8-4v10l-8 4m0-10L4 7m8 4v10M4 7v10l8 4"
        />
      </svg>
    ),
    title: "Design & Production",
    description: "Our team will start creating your custom metal card",
    time: "1-2 days",
    completed: false,
  },
  {
    icon: (
      <svg
        className="w-5 h-5"
        fill="none"
        stroke="currentColor"
        viewBox="0 0 24 24"
      >
        <path
          strokeLinecap="round"
          strokeLinejoin="round"
          strokeWidth={2}
          d="M5 8h14M5 8a2 2 0 110-4h14a2 2 0 110 4M5 8v10a2 2 0 002 2h10a2 2 0 002-2V8m-9 4h4"
        />
      </svg>
    ),
    title: "Quality Check & Dispatch",
    description: "Final quality check and shipping to your address",
    time: "3-5 days",
    completed: false,
  },
];

export default function OrderConfirmation({
  orderNumber,
  customerName,
  onClose,
}: OrderConfirmationProps) {
  const currentDateTime = new Date().toLocaleString("en-IN", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: true,
  });

  const handleWhatsAppContact = () => {
    const message = `Hi! I've just placed an order (${orderNumber}). Please confirm my order details.`;
    window.open(getWhatsAppLink(message), "_blank");
  };

  return (
    <m.div
      initial={{ opacity: 0 }}
      animate={{ opacity: 1 }}
      exit={{ opacity: 0 }}
      className="fixed inset-0 bg-black/80 backdrop-blur-sm flex items-center justify-center z-50 p-4"
      onClick={onClose}
    >
      <m.div
        initial={{ scale: 0.9, opacity: 0 }}
        animate={{ scale: 1, opacity: 1 }}
        exit={{ scale: 0.9, opacity: 0 }}
        className="bg-black border border-[#DDBE64]/30 rounded-3xl shadow-2xl max-w-2xl w-full max-h-[90vh] overflow-y-auto relative mx-2 sm:mx-4"
        onClick={(e) => e.stopPropagation()}
      >
        {/* Close Button */}
        <button
          onClick={onClose}
          className="absolute top-4 right-4 text-gray-400 hover:text-white transition-colors z-10"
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

        {/* Header */}
        <div className="bg-gradient-to-r from-[#DDBE64] to-[#FFD700] text-black p-6 sm:p-8 rounded-t-3xl text-center relative overflow-hidden">
          <m.div
            initial={{ scale: 0 }}
            animate={{ scale: 1 }}
            transition={{ delay: 0.2, type: "spring", stiffness: 200 }}
            className="relative z-10"
          >
            <div className="w-20 h-20 mx-auto mb-4 bg-black/10 rounded-full flex items-center justify-center">
              <svg
                className="w-12 h-12 text-black"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M5 13l4 4L19 7"
                />
              </svg>
            </div>
          </m.div>
          <h2 className="text-2xl sm:text-3xl font-bold mb-2 font-heading relative z-10">
            Order Confirmed!
          </h2>
          <p className="text-black/80 font-body relative z-10 text-sm sm:text-base">
            Thank you for choosing CarbonCraft!
          </p>
        </div>

        <div className="p-4 sm:p-6 lg:p-8">
          {/* Order Details */}
          <div className="bg-gradient-to-r from-gray-900/50 to-gray-800/50 border border-gray-700/50 rounded-xl p-4 sm:p-6 mb-6 sm:mb-8">
            {/* Order Number */}
            <div className="mb-6">
              <p className="text-sm text-gray-400 mb-3 font-body">
                Order Number
              </p>
              <div className="bg-[#DDBE64]/10 border border-[#DDBE64]/20 rounded-lg p-4">
                <p className="font-bold text-lg sm:text-xl text-[#DDBE64] font-heading break-all">
                  {orderNumber || "ORD-XXXXXXXX"}
                </p>
              </div>
            </div>

            {/* Order Date & Time */}
            <div className="mb-6">
              <p className="text-sm text-gray-400 mb-3 font-body">
                Order Date & Time
              </p>
              <div className="flex items-center gap-3">
                <div className="w-8 h-8 bg-[#DDBE64]/20 rounded-full flex items-center justify-center">
                  <svg
                    className="w-4 h-4 text-[#DDBE64]"
                    fill="none"
                    stroke="currentColor"
                    viewBox="0 0 24 24"
                  >
                    <path
                      strokeLinecap="round"
                      strokeLinejoin="round"
                      strokeWidth={2}
                      d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z"
                    />
                  </svg>
                </div>
                <p className="font-semibold text-white font-body text-base">
                  {currentDateTime}
                </p>
              </div>
            </div>

            {/* Customer Name */}
            {customerName && (
              <div className="pt-4 border-t border-gray-700/50">
                <p className="text-sm text-gray-400 mb-3 font-body">
                  Customer Name
                </p>
                <div className="flex items-center gap-3">
                  <div className="w-8 h-8 bg-[#DDBE64]/20 rounded-full flex items-center justify-center">
                    <svg
                      className="w-4 h-4 text-[#DDBE64]"
                      fill="none"
                      stroke="currentColor"
                      viewBox="0 0 24 24"
                    >
                      <path
                        strokeLinecap="round"
                        strokeLinejoin="round"
                        strokeWidth={2}
                        d="M16 7a4 4 0 11-8 0 4 4 0 018 0zM12 14a7 7 0 00-7 7h14a7 7 0 00-7-7z"
                      />
                    </svg>
                  </div>
                  <p className="font-semibold text-white font-body text-base">
                    {customerName}
                  </p>
                </div>
              </div>
            )}
          </div>

          {/* What Happens Next */}
          <div className="mb-6 sm:mb-8">
            <h3 className="text-xl sm:text-2xl font-bold text-white mb-4 sm:mb-6 flex items-center gap-3 font-heading">
              <div className="p-2 bg-[#DDBE64]/20 rounded-full">
                <svg
                  className="w-6 h-6 text-[#DDBE64]"
                  fill="none"
                  stroke="currentColor"
                  viewBox="0 0 24 24"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    strokeWidth={2}
                    d="M12 8v4l3 3m6-3a9 9 0 11-18 0 9 9 0 0118 0z"
                  />
                </svg>
              </div>
              What Happens Next?
            </h3>

            <div className="space-y-4">
              {timeline.map((step, index) => (
                <m.div
                  key={index}
                  initial={{ opacity: 0, x: -20 }}
                  animate={{ opacity: 1, x: 0 }}
                  transition={{ delay: 0.1 * index }}
                  className={`flex items-start gap-4 p-4 rounded-xl border transition-all duration-300 ${
                    step.completed
                      ? "bg-gradient-to-r from-[#DDBE64]/10 to-[#FFD700]/10 border-[#DDBE64]/30"
                      : "bg-gray-900/30 border-gray-700/50 hover:border-gray-600/50"
                  }`}
                >
                  <div
                    className={`p-3 rounded-full ${
                      step.completed
                        ? "bg-[#DDBE64] text-black"
                        : "bg-gray-700 text-gray-300"
                    }`}
                  >
                    {step.icon}
                  </div>
                  <div className="flex-1">
                    <div className="flex items-center justify-between mb-2">
                      <h4
                        className={`font-semibold font-body ${
                          step.completed ? "text-[#DDBE64]" : "text-white"
                        }`}
                      >
                        {step.title}
                      </h4>
                      <span
                        className={`text-xs px-3 py-1 rounded-full font-medium ${
                          step.completed
                            ? "bg-[#DDBE64]/20 text-[#DDBE64]"
                            : "bg-gray-700 text-gray-300"
                        }`}
                      >
                        {step.time}
                      </span>
                    </div>
                    <p className="text-sm text-gray-300 font-body">
                      {step.description}
                    </p>
                  </div>
                </m.div>
              ))}
            </div>
          </div>

          {/* Contact Support */}
          <div className="bg-gradient-to-r from-gray-900/50 to-gray-800/50 border border-[#DDBE64]/20 rounded-xl p-4 sm:p-6 mb-6 sm:mb-8">
            <div className="flex items-start gap-4">
              <div className="p-3 bg-[#DDBE64]/20 rounded-full">
                <svg
                  className="w-6 h-6 text-[#DDBE64]"
                  fill="none"
                  stroke="currentColor"
                  viewBox="0 0 24 24"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    strokeWidth={2}
                    d="M8 12h.01M12 12h.01M16 12h.01M21 12c0 4.418-4.03 8-9 8a9.863 9.863 0 01-4.255-.949L3 20l1.395-3.72C3.512 15.042 3 13.574 3 12c0-4.418 4.03-8 9-8s9 3.582 9 8z"
                  />
                </svg>
              </div>
              <div className="flex-1">
                <h4 className="font-bold text-white mb-2 font-heading">
                  Need Help?
                </h4>
                <p className="text-sm text-gray-300 mb-4 font-body">
                  Our team is here to help! Contact us on WhatsApp for instant
                  support.
                </p>
                <button
                  onClick={handleWhatsAppContact}
                  className="bg-gradient-to-r from-[#25D366] to-[#128C7E] hover:from-[#1EBE5A] hover:to-[#0F7A6B] text-white px-6 py-3 rounded-xl font-medium transition-all duration-200 flex items-center gap-2 shadow-lg hover:shadow-xl"
                >
                  <svg
                    className="w-5 h-5"
                    fill="currentColor"
                    viewBox="0 0 24 24"
                  >
                    <path d="M17.472 14.382c-.297-.149-1.758-.867-2.03-.967-.273-.099-.471-.148-.67.15-.197.297-.767.966-.94 1.164-.173.199-.347.223-.644.075-.297-.15-1.255-.463-2.39-1.475-.883-.788-1.48-1.761-1.653-2.059-.173-.297-.018-.458.13-.606.134-.133.298-.347.446-.52.149-.174.198-.298.298-.497.099-.198.05-.371-.025-.52-.075-.149-.669-1.612-.916-2.207-.242-.579-.487-.5-.669-.51-.173-.008-.371-.01-.57-.01-.198 0-.52.074-.792.372-.272.297-1.04 1.016-1.04 2.479 0 1.462 1.065 2.875 1.213 3.074.149.198 2.096 3.2 5.077 4.487.709.306 1.262.489 1.694.625.712.227 1.36.195 1.871.118.571-.085 1.758-.719 2.006-1.413.248-.694.248-1.289.173-1.413-.074-.124-.272-.198-.57-.347m-5.421 7.403h-.004a9.87 9.87 0 01-5.031-1.378l-.361-.214-3.741.982.998-3.648-.235-.374a9.86 9.86 0 01-1.51-5.26c.001-5.45 4.436-9.884 9.888-9.884 2.64 0 5.122 1.03 6.988 2.898a9.825 9.825 0 012.893 6.994c-.003 5.45-4.437 9.884-9.885 9.884m8.413-18.297A11.815 11.815 0 0012.05 0C5.495 0 .16 5.335.157 11.892c0 2.096.547 4.142 1.588 5.945L.057 24l6.305-1.654a11.882 11.882 0 005.683 1.448h.005c6.554 0 11.89-5.335 11.893-11.893a11.821 11.821 0 00-3.48-8.413z" />
                  </svg>
                  Contact on WhatsApp
                </button>
              </div>
            </div>
          </div>

          {/* Quality Assurance */}
          <div className="bg-gradient-to-r from-[#DDBE64]/10 to-[#FFD700]/10 border border-[#DDBE64]/20 rounded-xl p-4 sm:p-6 mb-6 sm:mb-8">
            <div className="flex items-center gap-3 mb-3">
              <div className="p-2 bg-[#DDBE64]/20 rounded-full">
                <svg
                  className="w-6 h-6 text-[#DDBE64]"
                  fill="none"
                  stroke="currentColor"
                  viewBox="0 0 24 24"
                >
                  <path
                    strokeLinecap="round"
                    strokeLinejoin="round"
                    strokeWidth={2}
                    d="M9 12l2 2 4-4M7.835 4.697a3.42 3.42 0 001.946-.806 3.42 3.42 0 014.438 0 3.42 3.42 0 001.946.806 3.42 3.42 0 013.138 3.138 3.42 3.42 0 00.806 1.946 3.42 3.42 0 010 4.438 3.42 3.42 0 00-.806 1.946 3.42 3.42 0 01-3.138 3.138 3.42 3.42 0 00-1.946.806 3.42 3.42 0 01-4.438 0 3.42 3.42 0 00-1.946-.806 3.42 3.42 0 01-3.138-3.138 3.42 3.42 0 00-.806-1.946 3.42 3.42 0 010-4.438 3.42 3.42 0 00.806-1.946 3.42 3.42 0 013.138-3.138z"
                  />
                </svg>
              </div>
              <h4 className="font-bold text-[#DDBE64] font-heading">
                CarbonCraft Quality Promise
              </h4>
            </div>
            <p className="text-sm text-gray-300 font-body">
              Every product is handcrafted with precision and undergoes rigorous
              quality checks before dispatch. Your satisfaction is our priority.
            </p>
          </div>

          {/* Actions */}
          <div className="flex justify-center">
            <Link
              href="/products"
              onClick={onClose}
              className="w-full sm:w-auto bg-gradient-to-r from-[#DDBE64] to-[#FFD700] hover:from-[#D4AF37] hover:to-[#F4C842] text-black py-4 px-8 rounded-xl font-bold transition-all duration-200 shadow-lg hover:shadow-xl font-body text-center"
            >
              Continue Shopping
            </Link>
          </div>
        </div>
      </m.div>
    </m.div>
  );
}
