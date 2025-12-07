"use client";

import { useEffect, useState } from "react";
import { useRouter } from "next/navigation";
import Link from "next/link";
import { m } from "framer-motion";
import { getWhatsAppLink } from "@/lib/api-config";

interface StoredOrderData {
  orderId: string;
  customerName: string;
  whatsappNumber: string;
  product?: {
    name: string;
  };
  paymentDetails?: {
    name: string;
    total: number;
  };
  timestamp: number;
}

const timeline = [
  {
    title: "Order Received",
    description: "We've received your order and requirements",
    time: "Just now",
    completed: true,
  },
  {
    title: "WhatsApp Confirmation",
    description: "You'll receive a WhatsApp message within 5-10 minutes",
    time: "5-10 mins",
    completed: false,
  },
  {
    title: "Design & Production",
    description: "Our team will start creating your custom metal card",
    time: "1-2 days",
    completed: false,
  },
  {
    title: "Quality Check & Dispatch",
    description: "Final quality check and shipping to your address",
    time: "3-5 days",
    completed: false,
  },
];

export default function OrderConfirmationClient() {
  const router = useRouter();
  const [orderData, setOrderData] = useState<StoredOrderData | null>(null);
  const [loading, setLoading] = useState(true);

  useEffect(() => {
    // Try to get order data from localStorage
    const storedOrder = localStorage.getItem("completedOrder");
    if (storedOrder) {
      try {
        const parsed = JSON.parse(storedOrder);
        setOrderData(parsed);
      } catch {
        console.error("Failed to parse stored order");
      }
    }
    setLoading(false);
  }, []);

  const currentDateTime = new Date().toLocaleString("en-IN", {
    day: "2-digit",
    month: "2-digit",
    year: "numeric",
    hour: "2-digit",
    minute: "2-digit",
    hour12: true,
  });

  const handleWhatsAppContact = () => {
    const message = `Hi! I've just placed an order (${orderData?.orderId || "Unknown"}). Please confirm my order details.`;
    window.open(getWhatsAppLink(message), "_blank");
  };

  if (loading) {
    return (
      <div className="min-h-screen bg-black flex items-center justify-center">
        <div className="w-8 h-8 border-2 border-[#DDBE64] border-t-transparent rounded-full animate-spin" />
      </div>
    );
  }

  if (!orderData) {
    return (
      <div className="min-h-screen bg-black text-white flex items-center justify-center px-4">
        <div className="text-center max-w-md">
          <div className="text-8xl mb-6">📦</div>
          <h1 className="text-3xl font-heading font-bold mb-4">
            No Order Found
          </h1>
          <p className="text-gray-400 mb-8">
            We couldn&apos;t find any recent order. If you just placed an order,
            please check your WhatsApp for confirmation.
          </p>
          <Link
            href="/products"
            className="inline-block bg-[#DDBE64] hover:bg-[#C4A855] text-black font-bold py-3 px-8 rounded-xl transition-colors"
          >
            Browse Products
          </Link>
        </div>
      </div>
    );
  }

  return (
    <div className="min-h-screen bg-black text-white">
      <div className="max-w-2xl mx-auto px-4 py-8">
        {/* Header */}
        <m.div
          initial={{ opacity: 0, y: -20 }}
          animate={{ opacity: 1, y: 0 }}
          className="text-center mb-8"
        >
          <div className="w-20 h-20 mx-auto mb-4 bg-[#DDBE64] rounded-full flex items-center justify-center">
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
          <h1 className="text-3xl sm:text-4xl font-heading font-bold mb-2">
            Order Confirmed!
          </h1>
          <p className="text-gray-400">Thank you for choosing CarbonCraft!</p>
        </m.div>

        {/* Order Details */}
        <m.div
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.1 }}
          className="bg-gray-900/50 border border-gray-800 rounded-2xl p-6 mb-8"
        >
          <div className="mb-6">
            <p className="text-sm text-gray-400 mb-2">Order Number</p>
            <div className="bg-[#DDBE64]/10 border border-[#DDBE64]/20 rounded-lg p-4">
              <p className="font-bold text-xl text-[#DDBE64] font-heading">
                {orderData.orderId}
              </p>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-4">
            <div>
              <p className="text-sm text-gray-400 mb-1">Customer</p>
              <p className="text-white font-medium">{orderData.customerName}</p>
            </div>
            <div>
              <p className="text-sm text-gray-400 mb-1">Date & Time</p>
              <p className="text-white font-medium">{currentDateTime}</p>
            </div>
            {orderData.product && (
              <div>
                <p className="text-sm text-gray-400 mb-1">Product</p>
                <p className="text-white font-medium">
                  {orderData.product.name.replace(/_/g, " ")}
                </p>
              </div>
            )}
            {orderData.paymentDetails && (
              <div>
                <p className="text-sm text-gray-400 mb-1">Total</p>
                <p className="text-[#DDBE64] font-bold">
                  ₹{orderData.paymentDetails.total.toLocaleString()}
                </p>
              </div>
            )}
          </div>
        </m.div>

        {/* What Happens Next */}
        <m.div
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.2 }}
          className="mb-8"
        >
          <h2 className="text-xl font-heading font-bold mb-4 flex items-center gap-2">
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
            What Happens Next?
          </h2>

          <div className="space-y-4">
            {timeline.map((step, index) => (
              <div
                key={index}
                className={`flex items-start gap-4 p-4 rounded-xl border ${
                  step.completed
                    ? "bg-[#DDBE64]/10 border-[#DDBE64]/30"
                    : "bg-gray-900/30 border-gray-700/50"
                }`}
              >
                <div
                  className={`w-10 h-10 rounded-full flex items-center justify-center flex-shrink-0 ${
                    step.completed
                      ? "bg-[#DDBE64] text-black"
                      : "bg-gray-700 text-gray-300"
                  }`}
                >
                  {step.completed ? (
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
                  ) : (
                    <span className="text-sm font-bold">{index + 1}</span>
                  )}
                </div>
                <div className="flex-1">
                  <div className="flex items-center justify-between mb-1">
                    <h3
                      className={`font-semibold ${step.completed ? "text-[#DDBE64]" : "text-white"}`}
                    >
                      {step.title}
                    </h3>
                    <span
                      className={`text-xs px-2 py-1 rounded-full ${
                        step.completed
                          ? "bg-[#DDBE64]/20 text-[#DDBE64]"
                          : "bg-gray-700 text-gray-300"
                      }`}
                    >
                      {step.time}
                    </span>
                  </div>
                  <p className="text-sm text-gray-400">{step.description}</p>
                </div>
              </div>
            ))}
          </div>
        </m.div>

        {/* Contact Support */}
        <m.div
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.3 }}
          className="bg-gray-900/50 border border-gray-800 rounded-2xl p-6 mb-8"
        >
          <h3 className="font-bold text-white mb-2">Need Help?</h3>
          <p className="text-sm text-gray-400 mb-4">
            Our team is here to help! Contact us on WhatsApp for instant
            support.
          </p>
          <button
            onClick={handleWhatsAppContact}
            className="bg-gradient-to-r from-[#25D366] to-[#128C7E] hover:from-[#1EBE5A] hover:to-[#0F7A6B] text-white px-6 py-3 rounded-xl font-medium transition-all flex items-center gap-2"
          >
            <svg className="w-5 h-5" fill="currentColor" viewBox="0 0 24 24">
              <path d="M17.472 14.382c-.297-.149-1.758-.867-2.03-.967-.273-.099-.471-.148-.67.15-.197.297-.767.966-.94 1.164-.173.199-.347.223-.644.075-.297-.15-1.255-.463-2.39-1.475-.883-.788-1.48-1.761-1.653-2.059-.173-.297-.018-.458.13-.606.134-.133.298-.347.446-.52.149-.174.198-.298.298-.497.099-.198.05-.371-.025-.52-.075-.149-.669-1.612-.916-2.207-.242-.579-.487-.5-.669-.51-.173-.008-.371-.01-.57-.01-.198 0-.52.074-.792.372-.272.297-1.04 1.016-1.04 2.479 0 1.462 1.065 2.875 1.213 3.074.149.198 2.096 3.2 5.077 4.487.709.306 1.262.489 1.694.625.712.227 1.36.195 1.871.118.571-.085 1.758-.719 2.006-1.413.248-.694.248-1.289.173-1.413-.074-.124-.272-.198-.57-.347m-5.421 7.403h-.004a9.87 9.87 0 01-5.031-1.378l-.361-.214-3.741.982.998-3.648-.235-.374a9.86 9.86 0 01-1.51-5.26c.001-5.45 4.436-9.884 9.888-9.884 2.64 0 5.122 1.03 6.988 2.898a9.825 9.825 0 012.893 6.994c-.003 5.45-4.437 9.884-9.885 9.884m8.413-18.297A11.815 11.815 0 0012.05 0C5.495 0 .16 5.335.157 11.892c0 2.096.547 4.142 1.588 5.945L.057 24l6.305-1.654a11.882 11.882 0 005.683 1.448h.005c6.554 0 11.89-5.335 11.893-11.893a11.821 11.821 0 00-3.48-8.413z" />
            </svg>
            Contact on WhatsApp
          </button>
        </m.div>

        {/* Actions */}
        <m.div
          initial={{ opacity: 0, y: 20 }}
          animate={{ opacity: 1, y: 0 }}
          transition={{ delay: 0.4 }}
          className="flex flex-col sm:flex-row gap-4"
        >
          <Link
            href="/products"
            className="flex-1 text-center bg-[#DDBE64] hover:bg-[#C4A855] text-black font-bold py-4 px-6 rounded-xl transition-colors"
          >
            Continue Shopping
          </Link>
          <Link
            href="/"
            className="flex-1 text-center border border-gray-600 hover:border-[#DDBE64] text-white font-medium py-4 px-6 rounded-xl transition-colors"
          >
            Back to Home
          </Link>
        </m.div>
      </div>
    </div>
  );
}
