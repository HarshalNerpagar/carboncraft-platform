"use client";

import { useState, useCallback, useEffect, useRef } from "react";
import { useRouter, useSearchParams } from "next/navigation";
import Script from "next/script";
import { getProductBySlug, formatProductName, type Product } from "@/lib/products";
import { trackBeginCheckout, trackPurchase } from "@/lib/analytics";
import type { CheckoutFormData } from "@/components/order/types";
import { getBasePaymentOptions } from "@/components/order/types";

// ─── Razorpay types ─────────────────────────────────────────────────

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
  prefill: { name: string; email: string; contact: string };
  theme: { color: string };
  modal?: { ondismiss?: () => void };
}

interface RazorpayInstance {
  open: () => void;
}

interface RazorpayResponse {
  razorpay_payment_id: string;
  razorpay_order_id: string;
  razorpay_signature: string;
}

const RAZORPAY_KEY_ID =
  process.env.NEXT_PUBLIC_RAZORPAY_KEY_ID || "rzp_live_R95OQ2jBU8ifI4";

// ─── Component ──────────────────────────────────────────────────────

export default function CheckoutClient() {
  const router = useRouter();
  const searchParams = useSearchParams();

  const productSlug = searchParams.get("product") || "";
  const service = searchParams.get("service") || "prepaid-metal";
  const priceParam = Number(searchParams.get("price")) || 2999;
  const quantity = Number(searchParams.get("quantity")) || 1;

  const [product, setProduct] = useState<Product | null>(null);
  const [razorpayLoaded, setRazorpayLoaded] = useState(false);
  const [isSubmitting, setIsSubmitting] = useState(false);
  const [formError, setFormError] = useState<string | null>(null);

  const [form, setForm] = useState<CheckoutFormData>({
    fullName: "",
    phone: "",
    email: "",
    address: "",
    apartment: "",
    pincode: "",
    city: "",
    state: "",
    saveInfo: false,
    paymentMethod: "online",
  });

  const [pincodeLoading, setPincodeLoading] = useState(false);
  const [pincodeResolved, setPincodeResolved] = useState(false);
  const pincodeDebounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  // ─── Load product ──────────────────────────────────────────────

  useEffect(() => {
    if (productSlug) {
      const found = getProductBySlug(productSlug);
      setProduct(found || null);
    }
  }, [productSlug]);

  // ─── Pincode auto-fill ─────────────────────────────────────────

  const lookupPincode = useCallback(async (pincode: string) => {
    if (!/^\d{6}$/.test(pincode)) return;

    setPincodeLoading(true);
    try {
      const res = await fetch(`/api/shipping/pincode/${pincode}`);
      const data = await res.json();

      if (data.success && data.city && data.state) {
        setForm((prev) => ({ ...prev, city: data.city, state: data.state }));
        setPincodeResolved(true);
      }
    } catch {
      // User can enter manually
    } finally {
      setPincodeLoading(false);
    }
  }, []);

  useEffect(() => {
    if (pincodeDebounceRef.current) {
      clearTimeout(pincodeDebounceRef.current);
    }
    if (/^\d{6}$/.test(form.pincode)) {
      pincodeDebounceRef.current = setTimeout(() => {
        lookupPincode(form.pincode);
      }, 400);
    } else {
      setPincodeResolved(false);
    }
    return () => {
      if (pincodeDebounceRef.current) clearTimeout(pincodeDebounceRef.current);
    };
  }, [form.pincode, lookupPincode]);

  // ─── Field updater ─────────────────────────────────────────────

  const updateField = useCallback(
    (field: keyof CheckoutFormData, value: string | boolean) => {
      setForm((prev) => ({ ...prev, [field]: value }));
      setFormError(null);
    },
    []
  );

  // ─── Price computation ─────────────────────────────────────────

  const basePrice = priceParam * quantity;
  const codExtraCharge = 1000;
  const onlineDiscount = 100;

  const isOnline = form.paymentMethod === "online";
  const subtotal = basePrice;
  const discount = isOnline ? onlineDiscount : 0;
  const extraCharge = isOnline ? 0 : codExtraCharge;
  const totalPrice = subtotal - discount + extraCharge;
  const payNowAmount = isOnline ? totalPrice : 1000; // COD pays ₹1,000 advance

  // ─── Validation ────────────────────────────────────────────────

  const validate = useCallback((): string | null => {
    if (!form.fullName.trim()) return "Please enter your full name";
    if (!/^[6-9]\d{9}$/.test(form.phone.replace(/\s/g, "")))
      return "Please enter a valid 10-digit mobile number";
    if (form.email && !/^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(form.email))
      return "Please enter a valid email address";
    if (!form.address.trim()) return "Please enter your delivery address";
    if (!/^\d{6}$/.test(form.pincode)) return "Please enter a valid 6-digit pincode";
    if (!form.city.trim()) return "Please enter your city";
    if (!form.state.trim()) return "Please enter your state";
    return null;
  }, [form]);

  // ─── Payment handler ──────────────────────────────────────────

  const handleCompleteOrder = useCallback(async () => {
    const error = validate();
    if (error) {
      setFormError(error);
      return;
    }

    if (!razorpayLoaded || !window.Razorpay) {
      setFormError("Payment gateway not available. Please refresh and try again.");
      return;
    }

    setIsSubmitting(true);
    setFormError(null);

    if (product) {
      trackBeginCheckout(product, form.paymentMethod);
    }

    try {
      // Create Razorpay order
      const createOrderRes = await fetch("/api/payment/create-order", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ amount: payNowAmount, currency: "INR" }),
      });

      if (!createOrderRes.ok) throw new Error("Failed to create payment order");

      const razorpayOrder = await createOrderRes.json();

      // Build payment details object
      const basePaymentOptions = getBasePaymentOptions();
      const paymentOptionId = isOnline ? "full-payment" : "cod";
      const baseOption = basePaymentOptions.find((o) => o.id === paymentOptionId) || basePaymentOptions[0];
      const paymentDetails = {
        ...baseOption,
        price: totalPrice,
        payNow: payNowAmount,
        payLater: isOnline ? 0 : totalPrice - payNowAmount,
        total: totalPrice,
      };

      const options: RazorpayOptions = {
        key: RAZORPAY_KEY_ID,
        amount: razorpayOrder.amount,
        currency: razorpayOrder.currency,
        order_id: razorpayOrder.id,
        name: "NeoZap",
        description: `${product?.name?.replace(/_/g, " ") || "Metal Card"} - ${service === "convert-credit" ? "Card Conversion" : "Prepaid Metal Card"}`,
        handler: async (response: RazorpayResponse) => {
          try {
            // Verify payment
            const verifyRes = await fetch("/api/payment/verify", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify(response),
            });

            if (!verifyRes.ok) throw new Error("Payment verification failed");

            // Create order in backend
            const orderRes = await fetch("/api/orders/create", {
              method: "POST",
              headers: { "Content-Type": "application/json" },
              body: JSON.stringify({
                customerName: form.fullName,
                whatsappNumber: form.phone,
                email: form.email || undefined,
                service,
                selectedColor: "black",
                namePosition: "front",
                paymentOption: paymentOptionId,
                razorpayPaymentId: response.razorpay_payment_id,
                razorpayOrderId: response.razorpay_order_id,
                razorpaySignature: response.razorpay_signature,
                product: product
                  ? {
                      name: product.name,
                      price: product.price,
                      final_price: product.final_price,
                      id: product.id,
                    }
                  : { name: productSlug, price: priceParam },
                paymentDetails,
                requirements: "",
                needsPickup: false,
                shippingAddress: [form.address, form.apartment]
                  .filter(Boolean)
                  .join(", "),
                shippingCity: form.city,
                shippingState: form.state,
                shippingPincode: form.pincode,
              }),
            });

            if (!orderRes.ok) throw new Error("Failed to create order");

            const orderData = await orderRes.json();

            // Store in localStorage for confirmation page
            localStorage.setItem(
              "completedOrder",
              JSON.stringify({
                service,
                customerName: form.fullName,
                whatsappNumber: form.phone,
                product,
                paymentDetails,
                razorpayPaymentId: response.razorpay_payment_id,
                razorpayOrderId: response.razorpay_order_id,
                razorpaySignature: response.razorpay_signature,
                paymentStatus: "Verified",
                orderId: orderData.order_number,
                orderIdNumeric: orderData.order_id,
                deliveryDate: orderData.delivery_date,
                timestamp: Date.now(),
                paymentOption: paymentOptionId,
                namePosition: "front",
                selectedColor: "black",
                needsPickup: false,
                requirements: "",
              })
            );

            if (product) {
              trackPurchase(
                orderData.order_number,
                product,
                payNowAmount,
                paymentOptionId
              );
            }

            router.push(
              `/order-confirmation?order=${orderData.order_number}&name=${encodeURIComponent(form.fullName)}&phone=${form.phone}`
            );
          } catch (err) {
            console.error("Order processing error:", err);
            setFormError(
              `Payment successful but order processing failed. Payment ID: ${response.razorpay_payment_id}. Please contact support.`
            );
            setIsSubmitting(false);
          }
        },
        prefill: {
          name: form.fullName,
          email: form.email,
          contact: form.phone,
        },
        theme: { color: "#20c8a4" },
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
  }, [
    validate,
    razorpayLoaded,
    product,
    form,
    payNowAmount,
    totalPrice,
    isOnline,
    service,
    productSlug,
    priceParam,
    router,
  ]);

  // ─── Render ────────────────────────────────────────────────────

  const productName = product
    ? formatProductName(product.name)
    : formatProductName(productSlug);

  return (
    <>
      <Script
        src="https://checkout.razorpay.com/v1/checkout.js"
        onLoad={() => setRazorpayLoaded(true)}
        strategy="lazyOnload"
      />

      <div className="fixed inset-0 z-50 bg-gray-50 overflow-y-auto">
        {/* ─── Header ──────────────────────────────────────────── */}
        <header className="bg-black sticky top-0 z-10">
          <div className="max-w-6xl mx-auto px-4 py-3 flex items-center justify-between">
            <div className="flex items-center gap-3">
              <div className="w-8 h-8 bg-[#20c8a4] rounded-lg flex items-center justify-center">
                <span className="text-black font-bold text-sm">N</span>
              </div>
              <span className="text-white font-ui font-bold text-lg tracking-tight">
                Neo<span className="text-[#20c8a4]">ZAP</span>
              </span>
            </div>
            <button
              onClick={() => router.back()}
              className="text-gray-400 hover:text-white transition-colors flex items-center gap-1.5 text-sm font-ui"
            >
              <svg
                className="w-4 h-4"
                fill="none"
                stroke="currentColor"
                viewBox="0 0 24 24"
              >
                <path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  strokeWidth={2}
                  d="M15 19l-7-7 7-7"
                />
              </svg>
              Back
            </button>
          </div>
        </header>

        {/* ─── Main Content ────────────────────────────────────── */}
        <main className="max-w-6xl mx-auto px-4 py-8">
          <div className="grid grid-cols-1 lg:grid-cols-5 gap-8">
            {/* ─── Left Column: Forms ─────────────────────────── */}
            <div className="lg:col-span-3 space-y-6">
              {/* Contact Information */}
              <section className="bg-white border border-gray-200 rounded-lg p-6">
                <h2 className="text-gray-900 font-ui font-bold text-lg mb-4">
                  Contact Information
                </h2>
                <div className="space-y-4">
                  <div>
                    <label className="block text-gray-700 font-ui text-sm font-medium mb-1.5">
                      Full Name
                    </label>
                    <input
                      type="text"
                      value={form.fullName}
                      onChange={(e) => updateField("fullName", e.target.value)}
                      placeholder="Enter your full name"
                      className="w-full border border-gray-300 rounded-lg px-4 py-2.5 text-gray-900 font-body placeholder:text-gray-400 focus:border-[#20c8a4] focus:ring-1 focus:ring-[#20c8a4] focus:outline-none transition-colors"
                    />
                  </div>

                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                    <div>
                      <label className="block text-gray-700 font-ui text-sm font-medium mb-1.5">
                        Phone Number
                      </label>
                      <div className="flex">
                        <span className="inline-flex items-center px-3 border border-r-0 border-gray-300 rounded-l-lg bg-gray-50 text-gray-500 text-sm font-ui">
                          +91
                        </span>
                        <input
                          type="tel"
                          value={form.phone}
                          onChange={(e) =>
                            updateField(
                              "phone",
                              e.target.value.replace(/\D/g, "").slice(0, 10)
                            )
                          }
                          placeholder="9876543210"
                          className="flex-1 border border-gray-300 rounded-r-lg px-4 py-2.5 text-gray-900 font-body placeholder:text-gray-400 focus:border-[#20c8a4] focus:ring-1 focus:ring-[#20c8a4] focus:outline-none transition-colors"
                        />
                      </div>
                    </div>
                    <div>
                      <label className="block text-gray-700 font-ui text-sm font-medium mb-1.5">
                        Email{" "}
                        <span className="text-gray-400 font-normal">
                          (optional)
                        </span>
                      </label>
                      <input
                        type="email"
                        value={form.email}
                        onChange={(e) => updateField("email", e.target.value)}
                        placeholder="you@example.com"
                        className="w-full border border-gray-300 rounded-lg px-4 py-2.5 text-gray-900 font-body placeholder:text-gray-400 focus:border-[#20c8a4] focus:ring-1 focus:ring-[#20c8a4] focus:outline-none transition-colors"
                      />
                    </div>
                  </div>
                </div>
              </section>

              {/* Delivery Address */}
              <section className="bg-white border border-gray-200 rounded-lg p-6">
                <h2 className="text-gray-900 font-ui font-bold text-lg mb-4">
                  Delivery Address
                </h2>
                <div className="space-y-4">
                  <div>
                    <label className="block text-gray-700 font-ui text-sm font-medium mb-1.5">
                      Address
                    </label>
                    <input
                      type="text"
                      value={form.address}
                      onChange={(e) => updateField("address", e.target.value)}
                      placeholder="House / Flat / Building number and street"
                      className="w-full border border-gray-300 rounded-lg px-4 py-2.5 text-gray-900 font-body placeholder:text-gray-400 focus:border-[#20c8a4] focus:ring-1 focus:ring-[#20c8a4] focus:outline-none transition-colors"
                    />
                  </div>
                  <div>
                    <label className="block text-gray-700 font-ui text-sm font-medium mb-1.5">
                      Apartment, suite, etc.{" "}
                      <span className="text-gray-400 font-normal">
                        (optional)
                      </span>
                    </label>
                    <input
                      type="text"
                      value={form.apartment}
                      onChange={(e) => updateField("apartment", e.target.value)}
                      placeholder="Apartment, suite, floor"
                      className="w-full border border-gray-300 rounded-lg px-4 py-2.5 text-gray-900 font-body placeholder:text-gray-400 focus:border-[#20c8a4] focus:ring-1 focus:ring-[#20c8a4] focus:outline-none transition-colors"
                    />
                  </div>
                  <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
                    <div>
                      <label className="block text-gray-700 font-ui text-sm font-medium mb-1.5">
                        PIN Code
                      </label>
                      <div className="relative">
                        <input
                          type="text"
                          value={form.pincode}
                          onChange={(e) =>
                            updateField(
                              "pincode",
                              e.target.value.replace(/\D/g, "").slice(0, 6)
                            )
                          }
                          placeholder="400001"
                          className="w-full border border-gray-300 rounded-lg px-4 py-2.5 text-gray-900 font-body placeholder:text-gray-400 focus:border-[#20c8a4] focus:ring-1 focus:ring-[#20c8a4] focus:outline-none transition-colors"
                        />
                        {pincodeLoading && (
                          <div className="absolute right-3 top-1/2 -translate-y-1/2">
                            <div className="w-4 h-4 border-2 border-[#20c8a4] border-t-transparent rounded-full animate-spin" />
                          </div>
                        )}
                        {pincodeResolved && !pincodeLoading && (
                          <div className="absolute right-3 top-1/2 -translate-y-1/2">
                            <svg
                              className="w-4 h-4 text-green-500"
                              fill="currentColor"
                              viewBox="0 0 20 20"
                            >
                              <path
                                fillRule="evenodd"
                                d="M16.707 5.293a1 1 0 010 1.414l-8 8a1 1 0 01-1.414 0l-4-4a1 1 0 011.414-1.414L8 12.586l7.293-7.293a1 1 0 011.414 0z"
                                clipRule="evenodd"
                              />
                            </svg>
                          </div>
                        )}
                      </div>
                    </div>
                    <div>
                      <label className="block text-gray-700 font-ui text-sm font-medium mb-1.5">
                        City
                      </label>
                      <input
                        type="text"
                        value={form.city}
                        onChange={(e) => updateField("city", e.target.value)}
                        placeholder="Mumbai"
                        className="w-full border border-gray-300 rounded-lg px-4 py-2.5 text-gray-900 font-body placeholder:text-gray-400 focus:border-[#20c8a4] focus:ring-1 focus:ring-[#20c8a4] focus:outline-none transition-colors"
                      />
                    </div>
                    <div>
                      <label className="block text-gray-700 font-ui text-sm font-medium mb-1.5">
                        State
                      </label>
                      <input
                        type="text"
                        value={form.state}
                        onChange={(e) => updateField("state", e.target.value)}
                        placeholder="Maharashtra"
                        className="w-full border border-gray-300 rounded-lg px-4 py-2.5 text-gray-900 font-body placeholder:text-gray-400 focus:border-[#20c8a4] focus:ring-1 focus:ring-[#20c8a4] focus:outline-none transition-colors"
                      />
                    </div>
                  </div>

                  <label className="flex items-center gap-2 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={form.saveInfo}
                      onChange={(e) => updateField("saveInfo", e.target.checked)}
                      className="w-4 h-4 rounded border-gray-300 text-[#20c8a4] focus:ring-[#20c8a4]"
                    />
                    <span className="text-gray-600 font-body text-sm">
                      Save this information for next time
                    </span>
                  </label>
                </div>
              </section>

              {/* Payment Options */}
              <section className="bg-white border border-gray-200 rounded-lg p-6">
                <h2 className="text-gray-900 font-ui font-bold text-lg mb-4">
                  Payment Options
                </h2>
                <div className="space-y-3">
                  {/* Online Payment */}
                  <div
                    onClick={() => updateField("paymentMethod", "online")}
                    className={`flex items-center justify-between p-4 rounded-lg border-2 cursor-pointer transition-all ${
                      form.paymentMethod === "online"
                        ? "border-[#20c8a4] bg-[#20c8a4]/5"
                        : "border-gray-200 hover:border-gray-300"
                    }`}
                  >
                    <div className="flex items-center gap-3">
                      <div
                        className={`w-5 h-5 rounded-full border-2 flex items-center justify-center ${
                          form.paymentMethod === "online"
                            ? "border-[#20c8a4]"
                            : "border-gray-300"
                        }`}
                      >
                        {form.paymentMethod === "online" && (
                          <div className="w-2.5 h-2.5 rounded-full bg-[#20c8a4]" />
                        )}
                      </div>
                      <div>
                        <p className="text-gray-900 font-ui font-semibold text-sm">
                          Debit Card / Credit Card / UPI
                        </p>
                        <p className="text-gray-500 font-body text-xs mt-0.5">
                          Pay securely online
                        </p>
                      </div>
                    </div>
                    <span className="bg-green-100 text-green-700 text-xs font-ui font-bold px-2 py-1 rounded">
                      SAVE ₹{onlineDiscount}
                    </span>
                  </div>

                  {/* COD */}
                  <div
                    onClick={() => updateField("paymentMethod", "cod")}
                    className={`flex items-center justify-between p-4 rounded-lg border-2 cursor-pointer transition-all ${
                      form.paymentMethod === "cod"
                        ? "border-[#20c8a4] bg-[#20c8a4]/5"
                        : "border-gray-200 hover:border-gray-300"
                    }`}
                  >
                    <div className="flex items-center gap-3">
                      <div
                        className={`w-5 h-5 rounded-full border-2 flex items-center justify-center ${
                          form.paymentMethod === "cod"
                            ? "border-[#20c8a4]"
                            : "border-gray-300"
                        }`}
                      >
                        {form.paymentMethod === "cod" && (
                          <div className="w-2.5 h-2.5 rounded-full bg-[#20c8a4]" />
                        )}
                      </div>
                      <div>
                        <p className="text-gray-900 font-ui font-semibold text-sm">
                          Cash on Delivery
                        </p>
                        <p className="text-gray-500 font-body text-xs mt-0.5">
                          Pay ₹1,000 now, rest on delivery
                        </p>
                      </div>
                    </div>
                    <span className="bg-amber-100 text-amber-700 text-xs font-ui font-bold px-2 py-1 rounded">
                      Extra ₹{codExtraCharge.toLocaleString()}
                    </span>
                  </div>
                </div>
              </section>
            </div>

            {/* ─── Right Column: Order Summary ────────────────── */}
            <div className="lg:col-span-2">
              <div className="lg:sticky lg:top-20">
                <section className="bg-white border border-gray-200 rounded-lg p-6">
                  <h2 className="text-gray-900 font-ui font-bold text-lg mb-4">
                    Order Summary
                  </h2>

                  {/* Product Card */}
                  <div className="flex items-start gap-4 pb-4 border-b border-gray-100">
                    <div className="w-20 h-20 bg-gray-100 rounded-lg flex-shrink-0 overflow-hidden">
                      {product?.images?.main ? (
                        <img
                          src={product.images.main}
                          alt={productName}
                          className="w-full h-full object-cover"
                        />
                      ) : (
                        <div className="w-full h-full flex items-center justify-center">
                          <svg
                            className="w-8 h-8 text-gray-300"
                            fill="none"
                            stroke="currentColor"
                            viewBox="0 0 24 24"
                          >
                            <path
                              strokeLinecap="round"
                              strokeLinejoin="round"
                              strokeWidth={1.5}
                              d="M3 10h18M7 15h1m4 0h1m-7 4h12a3 3 0 003-3V8a3 3 0 00-3-3H6a3 3 0 00-3 3v8a3 3 0 003 3z"
                            />
                          </svg>
                        </div>
                      )}
                    </div>
                    <div className="flex-1 min-w-0">
                      <p className="text-gray-900 font-ui font-semibold text-sm truncate">
                        {productName}
                      </p>
                      <p className="text-gray-500 font-body text-xs mt-0.5">
                        {service === "convert-credit"
                          ? "Card Conversion"
                          : "Prepaid Metal Card"}
                      </p>
                      {quantity > 1 && (
                        <p className="text-gray-500 font-body text-xs">
                          Qty: {quantity}
                        </p>
                      )}
                    </div>
                    <p className="text-gray-900 font-ui font-semibold text-sm whitespace-nowrap">
                      ₹{subtotal.toLocaleString()}
                    </p>
                  </div>

                  {/* Price Details */}
                  <div className="py-4 space-y-2.5 border-b border-gray-100">
                    <div className="flex justify-between text-sm">
                      <span className="text-gray-600 font-body">Subtotal</span>
                      <span className="text-gray-900 font-ui font-medium">
                        ₹{subtotal.toLocaleString()}
                      </span>
                    </div>
                    {discount > 0 && (
                      <div className="flex justify-between text-sm">
                        <span className="text-green-600 font-body">
                          Online Payment Discount
                        </span>
                        <span className="text-green-600 font-ui font-medium">
                          -₹{discount.toLocaleString()}
                        </span>
                      </div>
                    )}
                    {extraCharge > 0 && (
                      <div className="flex justify-between text-sm">
                        <span className="text-amber-600 font-body">
                          COD Charge
                        </span>
                        <span className="text-amber-600 font-ui font-medium">
                          +₹{extraCharge.toLocaleString()}
                        </span>
                      </div>
                    )}
                    <div className="flex justify-between text-sm">
                      <span className="text-gray-600 font-body">Shipping</span>
                      <span className="text-green-600 font-ui font-medium">
                        FREE
                      </span>
                    </div>
                  </div>

                  {/* Total */}
                  <div className="pt-4 pb-2">
                    <div className="flex justify-between">
                      <span className="text-gray-900 font-ui font-bold text-base">
                        Total
                      </span>
                      <span className="text-gray-900 font-ui font-bold text-lg">
                        ₹{totalPrice.toLocaleString()}
                      </span>
                    </div>
                    {!isOnline && (
                      <p className="text-gray-500 font-body text-xs mt-1 text-right">
                        Pay ₹1,000 now, ₹
                        {(totalPrice - 1000).toLocaleString()} on delivery
                      </p>
                    )}
                  </div>

                  {/* Error */}
                  {formError && (
                    <div className="mt-3 bg-red-50 border border-red-200 rounded-lg px-4 py-3">
                      <p className="text-red-700 text-sm font-body">
                        {formError}
                      </p>
                    </div>
                  )}

                  {/* Submit Button */}
                  <button
                    onClick={handleCompleteOrder}
                    disabled={isSubmitting}
                    className="w-full mt-4 bg-black hover:bg-gray-900 text-white font-ui font-bold py-3.5 rounded-lg transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
                  >
                    {isSubmitting ? (
                      <span className="flex items-center justify-center gap-2">
                        <div className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
                        Processing...
                      </span>
                    ) : (
                      `Complete Order - ₹${payNowAmount.toLocaleString()}`
                    )}
                  </button>

                  {/* Security Badge */}
                  <div className="mt-4 flex items-center justify-center gap-2 text-gray-400">
                    <svg
                      className="w-4 h-4"
                      fill="none"
                      stroke="currentColor"
                      viewBox="0 0 24 24"
                    >
                      <path
                        strokeLinecap="round"
                        strokeLinejoin="round"
                        strokeWidth={1.5}
                        d="M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z"
                      />
                    </svg>
                    <span className="text-xs font-body">
                      Safe & secure payment
                    </span>
                  </div>
                </section>
              </div>
            </div>
          </div>
        </main>
      </div>
    </>
  );
}
