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

const INDIAN_STATES = [
  "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chhattisgarh",
  "Goa", "Gujarat", "Haryana", "Himachal Pradesh", "Jharkhand", "Karnataka",
  "Kerala", "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram",
  "Nagaland", "Odisha", "Punjab", "Rajasthan", "Sikkim", "Tamil Nadu",
  "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal",
  "Andaman and Nicobar Islands", "Chandigarh", "Dadra and Nagar Haveli and Daman and Diu",
  "Delhi", "Jammu and Kashmir", "Ladakh", "Lakshadweep", "Puducherry",
];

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
    pickupSameAsDelivery: true,
    paymentMethod: "cod",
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

  const isOnline = form.paymentMethod === "online";
  const subtotal = basePrice;
  const totalPrice = subtotal;
  const payNowAmount = isOnline ? totalPrice : 1000; // COD pays ₹1,000 advance
  const codRemainingAmount = isOnline ? 0 : totalPrice - payNowAmount;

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
                needsPickup: service === "convert-credit",
                pickupSameAsDelivery: service === "convert-credit" ? form.pickupSameAsDelivery : false,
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
                needsPickup: service === "convert-credit",
                pickupSameAsDelivery: service === "convert-credit" ? form.pickupSameAsDelivery : false,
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

  return (
    <>
      <Script
        src="https://checkout.razorpay.com/v1/checkout.js"
        onLoad={() => setRazorpayLoaded(true)}
        strategy="lazyOnload"
      />

      <div className="fixed inset-0 z-50 bg-gray-100 overflow-y-auto">
        {/* ─── Header ──────────────────────────────────────────── */}
        <header className="bg-[#1a1a1a] sticky top-0 z-10">
          <div className="max-w-6xl mx-auto px-3 sm:px-4 py-2.5 sm:py-3 flex items-center justify-between">
            <div className="flex items-center gap-2">
              <div className="w-7 h-7 sm:w-8 sm:h-8 bg-[#2a2a2a] rounded-full flex items-center justify-center border border-[#20c8a4]/30">
                <span className="text-[#20c8a4] font-bold text-[10px] sm:text-xs">neo</span>
              </div>
              <span className="text-white font-ui font-bold text-base sm:text-lg tracking-tight">
                <span className="text-[#20c8a4] font-light text-xs sm:text-sm">neo</span>{" "}
                <span className="text-white tracking-widest text-xs sm:text-sm uppercase">Finity</span>
              </span>
            </div>
            <button
              onClick={() => router.back()}
              className="text-gray-400 hover:text-white transition-colors flex items-center gap-1 sm:gap-1.5 text-xs sm:text-sm font-ui"
            >
              <svg
                className="w-3.5 h-3.5 sm:w-4 sm:h-4"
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
        <main className="max-w-6xl mx-auto px-3 sm:px-4 py-4 sm:py-8 pb-28 lg:pb-8">
          <div className="grid grid-cols-1 lg:grid-cols-5 gap-4 sm:gap-8">
            {/* ─── Left Column: Forms ─────────────────────────── */}
            <div className="lg:col-span-3 space-y-4 sm:space-y-6">
              {/* Contact */}
              <section className="bg-white border border-gray-200 rounded-lg p-4 sm:p-6">
                <h2 className="text-gray-900 font-ui font-bold text-lg sm:text-xl mb-4 sm:mb-5">
                  Contact
                </h2>
                <div className="space-y-3 sm:space-y-4">
                  {/* Full Name + Phone - stack on mobile */}
                  <div className="grid grid-cols-1 sm:grid-cols-2 gap-3 sm:gap-4">
                    <div className="relative">
                      <input
                        type="text"
                        id="fullName"
                        value={form.fullName}
                        onChange={(e) => updateField("fullName", e.target.value)}
                        placeholder=" "
                        className="peer w-full border border-gray-300 rounded-lg px-3 sm:px-4 pt-5 pb-2 text-sm sm:text-base text-gray-900 font-body placeholder-transparent focus:border-[#20c8a4] focus:ring-1 focus:ring-[#20c8a4] focus:outline-none transition-colors"
                      />
                      <label
                        htmlFor="fullName"
                        className="absolute left-3 sm:left-4 top-1.5 text-gray-400 text-[10px] sm:text-xs font-ui transition-all peer-placeholder-shown:top-3.5 peer-placeholder-shown:text-xs sm:peer-placeholder-shown:text-sm peer-focus:top-1.5 peer-focus:text-[10px] sm:peer-focus:text-xs pointer-events-none"
                      >
                        Full Name
                      </label>
                      {/* Pen icon */}
                      <div className="absolute right-3 top-1/2 -translate-y-1/2 text-gray-400">
                        <svg className="w-3.5 h-3.5 sm:w-4 sm:h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M15.232 5.232l3.536 3.536m-2.036-5.036a2.5 2.5 0 113.536 3.536L6.5 21.036H3v-3.572L16.732 3.732z" />
                        </svg>
                      </div>
                    </div>

                    <div className="relative">
                      <div className="flex">
                        <span className="inline-flex items-center px-2 sm:px-3 border border-r-0 border-gray-300 rounded-l-lg bg-gray-50 text-gray-500 text-xs sm:text-sm font-ui gap-1">
                          🇮🇳 +91
                        </span>
                        <div className="relative flex-1">
                          <input
                            type="tel"
                            id="phone"
                            value={form.phone}
                            onChange={(e) =>
                              updateField(
                                "phone",
                                e.target.value.replace(/\D/g, "").slice(0, 10)
                              )
                            }
                            placeholder=" "
                            className="peer w-full border border-gray-300 rounded-r-lg px-3 sm:px-4 pt-5 pb-2 text-sm sm:text-base text-gray-900 font-body placeholder-transparent focus:border-[#20c8a4] focus:ring-1 focus:ring-[#20c8a4] focus:outline-none transition-colors"
                          />
                          <label
                            htmlFor="phone"
                            className="absolute left-3 sm:left-4 top-1.5 text-gray-400 text-[10px] sm:text-xs font-ui transition-all peer-placeholder-shown:top-3.5 peer-placeholder-shown:text-xs sm:peer-placeholder-shown:text-sm peer-focus:top-1.5 peer-focus:text-[10px] sm:peer-focus:text-xs pointer-events-none"
                          >
                            Phone Number
                          </label>
                        </div>
                      </div>
                    </div>
                  </div>

                  {/* Email */}
                  <div className="relative">
                    <input
                      type="email"
                      id="email"
                      value={form.email}
                      onChange={(e) => updateField("email", e.target.value)}
                      placeholder=" "
                      className="peer w-full border border-gray-300 rounded-lg px-3 sm:px-4 pt-5 pb-2 text-sm sm:text-base text-gray-900 font-body placeholder-transparent focus:border-[#20c8a4] focus:ring-1 focus:ring-[#20c8a4] focus:outline-none transition-colors"
                    />
                    <label
                      htmlFor="email"
                      className="absolute left-3 sm:left-4 top-1.5 text-gray-400 text-[10px] sm:text-xs font-ui transition-all peer-placeholder-shown:top-3.5 peer-placeholder-shown:text-xs sm:peer-placeholder-shown:text-sm peer-focus:top-1.5 peer-focus:text-[10px] sm:peer-focus:text-xs pointer-events-none"
                    >
                      Email
                    </label>
                  </div>
                </div>
              </section>

              {/* Delivery */}
              <section className="bg-white border border-gray-200 rounded-lg p-4 sm:p-6">
                <h2 className="text-gray-900 font-ui font-bold text-lg sm:text-xl mb-4 sm:mb-5">
                  Delivery
                </h2>
                <div className="space-y-3 sm:space-y-4">
                  {/* Address */}
                  <div className="relative">
                    <input
                      type="text"
                      id="address"
                      value={form.address}
                      onChange={(e) => updateField("address", e.target.value)}
                      placeholder=" "
                      className="peer w-full border border-gray-300 rounded-lg px-3 sm:px-4 pt-5 pb-2 text-sm sm:text-base text-gray-900 font-body placeholder-transparent focus:border-[#20c8a4] focus:ring-1 focus:ring-[#20c8a4] focus:outline-none transition-colors"
                    />
                    <label
                      htmlFor="address"
                      className="absolute left-3 sm:left-4 top-1.5 text-gray-400 text-[10px] sm:text-xs font-ui transition-all peer-placeholder-shown:top-3.5 peer-placeholder-shown:text-xs sm:peer-placeholder-shown:text-sm peer-focus:top-1.5 peer-focus:text-[10px] sm:peer-focus:text-xs pointer-events-none"
                    >
                      Address*
                    </label>
                  </div>

                  {/* Apartment */}
                  <div className="relative">
                    <input
                      type="text"
                      id="apartment"
                      value={form.apartment}
                      onChange={(e) => updateField("apartment", e.target.value)}
                      placeholder=" "
                      className="peer w-full border border-gray-300 rounded-lg px-3 sm:px-4 pt-5 pb-2 text-sm sm:text-base text-gray-900 font-body placeholder-transparent focus:border-[#20c8a4] focus:ring-1 focus:ring-[#20c8a4] focus:outline-none transition-colors"
                    />
                    <label
                      htmlFor="apartment"
                      className="absolute left-3 sm:left-4 top-1.5 text-gray-400 text-[10px] sm:text-xs font-ui transition-all peer-placeholder-shown:top-3.5 peer-placeholder-shown:text-xs sm:peer-placeholder-shown:text-sm peer-focus:top-1.5 peer-focus:text-[10px] sm:peer-focus:text-xs pointer-events-none"
                    >
                      Apartment, suite, etc*
                    </label>
                  </div>

                  {/* PIN Code, City, State - responsive grid */}
                  <div className="grid grid-cols-2 sm:grid-cols-3 gap-3 sm:gap-4">
                    <div className="relative">
                      <input
                        type="text"
                        id="pincode"
                        inputMode="numeric"
                        value={form.pincode}
                        onChange={(e) =>
                          updateField(
                            "pincode",
                            e.target.value.replace(/\D/g, "").slice(0, 6)
                          )
                        }
                        placeholder=" "
                        className="peer w-full border border-gray-300 rounded-lg px-3 sm:px-4 pt-5 pb-2 text-sm sm:text-base text-gray-900 font-body placeholder-transparent focus:border-[#20c8a4] focus:ring-1 focus:ring-[#20c8a4] focus:outline-none transition-colors"
                      />
                      <label
                        htmlFor="pincode"
                        className="absolute left-3 sm:left-4 top-1.5 text-gray-400 text-[10px] sm:text-xs font-ui transition-all peer-placeholder-shown:top-3.5 peer-placeholder-shown:text-xs sm:peer-placeholder-shown:text-sm peer-focus:top-1.5 peer-focus:text-[10px] sm:peer-focus:text-xs pointer-events-none"
                      >
                        PIN Code*
                      </label>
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

                    <div className="relative">
                      <input
                        type="text"
                        id="city"
                        value={form.city}
                        onChange={(e) => updateField("city", e.target.value)}
                        placeholder=" "
                        className="peer w-full border border-gray-300 rounded-lg px-3 sm:px-4 pt-5 pb-2 text-sm sm:text-base text-gray-900 font-body placeholder-transparent focus:border-[#20c8a4] focus:ring-1 focus:ring-[#20c8a4] focus:outline-none transition-colors"
                      />
                      <label
                        htmlFor="city"
                        className="absolute left-3 sm:left-4 top-1.5 text-gray-400 text-[10px] sm:text-xs font-ui transition-all peer-placeholder-shown:top-3.5 peer-placeholder-shown:text-xs sm:peer-placeholder-shown:text-sm peer-focus:top-1.5 peer-focus:text-[10px] sm:peer-focus:text-xs pointer-events-none"
                      >
                        City
                      </label>
                    </div>

                    <div className="relative col-span-2 sm:col-span-1">
                      <select
                        id="state"
                        value={form.state}
                        onChange={(e) => updateField("state", e.target.value)}
                        className={`w-full border border-gray-300 rounded-lg px-3 sm:px-4 pt-5 pb-2 text-sm sm:text-base font-body focus:border-[#20c8a4] focus:ring-1 focus:ring-[#20c8a4] focus:outline-none transition-colors appearance-none bg-white ${
                          !form.state ? "text-gray-400" : "text-gray-900"
                        }`}
                      >
                        <option value="">Select State</option>
                        {INDIAN_STATES.map((state) => (
                          <option key={state} value={state}>
                            {state}
                          </option>
                        ))}
                      </select>
                      <label
                        htmlFor="state"
                        className="absolute left-3 sm:left-4 top-1.5 text-gray-400 text-[10px] sm:text-xs font-ui pointer-events-none"
                      >
                        State
                      </label>
                      {/* Dropdown chevron */}
                      <div className="absolute right-3 top-1/2 -translate-y-1/2 pointer-events-none">
                        <svg className="w-4 h-4 text-gray-400" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M19 9l-7 7-7-7" />
                        </svg>
                      </div>
                    </div>
                  </div>

                  {/* Pickup address checkbox - only for card conversion */}
                  {service === "convert-credit" && (
                    <label className="flex items-center gap-2 cursor-pointer py-1">
                      <input
                        type="checkbox"
                        checked={form.pickupSameAsDelivery}
                        onChange={(e) => updateField("pickupSameAsDelivery", e.target.checked)}
                        className="w-4 h-4 rounded border-gray-300 text-[#20c8a4] focus:ring-[#20c8a4]"
                      />
                      <span className="text-gray-600 font-body text-xs sm:text-sm">
                        Pickup address is same as delivery address
                      </span>
                    </label>
                  )}
                </div>
              </section>

              {/* Payment Options */}
              <section className="bg-white border border-gray-200 rounded-lg p-4 sm:p-6">
                <h2 className="text-gray-900 font-ui font-bold text-lg sm:text-xl mb-4 sm:mb-5">
                  Payment Options
                </h2>
                <div className="space-y-3">
                  {/* Online Payment */}
                  <div
                    onClick={() => updateField("paymentMethod", "online")}
                    className={`p-3 sm:p-4 rounded-lg border-2 cursor-pointer transition-all ${
                      form.paymentMethod === "online"
                        ? "border-black bg-gray-50"
                        : "border-gray-200 hover:border-gray-300"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2 sm:gap-3 min-w-0">
                        <div
                          className={`w-4 h-4 sm:w-5 sm:h-5 rounded-full border-2 flex items-center justify-center flex-shrink-0 ${
                            form.paymentMethod === "online"
                              ? "border-black"
                              : "border-gray-300"
                          }`}
                        >
                          {form.paymentMethod === "online" && (
                            <div className="w-2 h-2 sm:w-2.5 sm:h-2.5 rounded-full bg-black" />
                          )}
                        </div>
                        <span className="text-gray-900 font-ui font-semibold text-xs sm:text-sm">
                          Debit/Credit Cards & UPI
                        </span>
                      </div>

                      {/* Payment icons - hide some on mobile */}
                      <div className="flex items-center gap-1 sm:gap-1.5 flex-shrink-0">
                        <span className="text-[10px] sm:text-xs font-bold bg-green-700 text-white px-1 sm:px-1.5 py-0.5 rounded">UPI</span>
                        <span className="hidden sm:inline text-xs font-bold text-blue-900 bg-white border border-gray-200 px-1 py-0.5 rounded">VISA</span>
                        <span className="hidden sm:flex w-5 h-5 items-center justify-center">
                          <svg viewBox="0 0 24 24" className="w-5 h-5" fill="none">
                            <circle cx="9" cy="12" r="7" fill="#EB001B" fillOpacity="0.8"/>
                            <circle cx="15" cy="12" r="7" fill="#F79E1B" fillOpacity="0.8"/>
                          </svg>
                        </span>
                        <span className="text-gray-400 text-[10px] sm:text-xs font-ui">+17</span>
                      </div>
                    </div>
                  </div>

                  {/* COD */}
                  <div
                    onClick={() => updateField("paymentMethod", "cod")}
                    className={`p-3 sm:p-4 rounded-lg border-2 cursor-pointer transition-all ${
                      form.paymentMethod === "cod"
                        ? "border-black bg-gray-50"
                        : "border-gray-200 hover:border-gray-300"
                    }`}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-2 sm:gap-3 min-w-0">
                        <div
                          className={`w-4 h-4 sm:w-5 sm:h-5 rounded-full border-2 flex items-center justify-center flex-shrink-0 ${
                            form.paymentMethod === "cod"
                              ? "border-black"
                              : "border-gray-300"
                          }`}
                        >
                          {form.paymentMethod === "cod" && (
                            <div className="w-2 h-2 sm:w-2.5 sm:h-2.5 rounded-full bg-black" />
                          )}
                        </div>
                        <div className="min-w-0">
                          <span className="text-gray-900 font-ui font-semibold text-xs sm:text-sm block">
                            Cash On Delivery
                          </span>
                          <p className="text-gray-500 font-body text-[10px] sm:text-xs mt-0.5">
                            Pay <span className="font-semibold text-gray-700">₹1,000</span> now, rest ₹{(subtotal - 1000).toLocaleString()} on delivery
                          </p>
                        </div>
                      </div>
                    </div>
                  </div>
                </div>
              </section>
            </div>

            {/* ─── Right Column: Order Summary ────────────────── */}
            <div className="lg:col-span-2">
              <div className="lg:sticky lg:top-20">
                <section className="bg-white border border-gray-200 rounded-lg p-4 sm:p-6">
                  <h2 className="text-gray-900 font-ui font-bold text-lg sm:text-xl mb-4 sm:mb-5">
                    Order Summary
                  </h2>

                  {/* Product Image */}
                  <div className="w-full aspect-[16/9] sm:aspect-[4/3] bg-[#1a1a1a] rounded-lg overflow-hidden mb-4 sm:mb-6 flex items-center justify-center">
                    {product?.images?.main ? (
                      <img
                        src={product.images.main}
                        alt={formatProductName(product.name)}
                        className="w-full h-full object-contain p-3 sm:p-4"
                      />
                    ) : (
                      <div className="text-center">
                        <span className="text-[#20c8a4] text-3xl sm:text-4xl font-bold block">neo</span>
                        <span className="text-[#20c8a4] text-4xl sm:text-5xl font-black block -mt-1">ZAP</span>
                      </div>
                    )}
                  </div>

                  {/* Price Details */}
                  <h3 className="text-gray-900 font-ui font-bold text-sm sm:text-base mb-2 sm:mb-3">
                    Price Details
                  </h3>

                  <div className="space-y-2 pb-3 border-b border-gray-200">
                    <div className="flex justify-between text-xs sm:text-sm">
                      <span className="text-gray-600 font-body">
                        {product ? formatProductName(product.name) : "Metal Card"}{quantity > 1 ? ` x ${quantity}` : ""}
                      </span>
                      <span className="text-gray-900 font-ui font-medium">
                        ₹{subtotal.toLocaleString()}
                      </span>
                    </div>
                    <div className="flex justify-between text-xs sm:text-sm">
                      <span className="text-gray-600 font-body">Shipping</span>
                      <span className="text-green-600 font-ui font-medium">FREE</span>
                    </div>
                  </div>

                  {/* Order Total */}
                  <div className="pt-3 pb-2 border-b border-gray-200">
                    <div className="flex justify-between items-baseline">
                      <span className="text-gray-900 font-ui font-bold text-sm sm:text-base">
                        Order Total
                      </span>
                      <span className="text-gray-900 font-ui font-bold text-lg sm:text-xl">
                        ₹{totalPrice.toLocaleString()}
                      </span>
                    </div>
                  </div>

                  {/* COD Payment Breakdown */}
                  {!isOnline && codRemainingAmount > 0 && (
                    <div className="mt-3 bg-gray-50 border border-gray-200 rounded-lg p-3 sm:p-4">
                      <p className="text-gray-900 font-ui font-semibold text-xs sm:text-sm mb-2">
                        Payment Breakdown
                      </p>
                      <div className="space-y-1.5">
                        <div className="flex justify-between text-xs sm:text-sm">
                          <span className="text-gray-600 font-body">Pay Now (Advance)</span>
                          <span className="text-gray-900 font-ui font-bold">
                            ₹{payNowAmount.toLocaleString()}
                          </span>
                        </div>
                        <div className="flex justify-between text-xs sm:text-sm">
                          <span className="text-gray-600 font-body">Pay on Delivery</span>
                          <span className="text-gray-900 font-ui font-medium">
                            ₹{codRemainingAmount.toLocaleString()}
                          </span>
                        </div>
                      </div>
                    </div>
                  )}

                  {/* Error */}
                  {formError && (
                    <div className="mt-3 bg-red-50 border border-red-200 rounded-lg px-3 sm:px-4 py-2.5 sm:py-3">
                      <p className="text-red-700 text-xs sm:text-sm font-body">
                        {formError}
                      </p>
                    </div>
                  )}

                  {/* Submit Button - hidden on mobile (shown as sticky bar) */}
                  <button
                    onClick={handleCompleteOrder}
                    disabled={isSubmitting}
                    className="hidden lg:flex w-full mt-5 bg-black hover:bg-gray-900 text-white font-ui font-bold py-3.5 sm:py-4 rounded-full transition-colors disabled:opacity-50 disabled:cursor-not-allowed items-center justify-center gap-2 text-sm sm:text-base"
                  >
                    {isSubmitting ? (
                      <span className="flex items-center justify-center gap-2">
                        <div className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
                        Processing...
                      </span>
                    ) : (
                      <>
                        <svg className="w-4 h-4 sm:w-5 sm:h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
                        </svg>
                        complete order
                      </>
                    )}
                  </button>

                  {/* Security Badge */}
                  <div className="mt-3 sm:mt-4 flex items-center justify-center gap-2">
                    <span className="text-gray-400 text-[10px] sm:text-xs font-body">
                      Safe & secure payment
                    </span>
                    <img
                      src="/images/cashfree-logo.png"
                      alt="Cashfree Payments"
                      className="h-4 sm:h-5 object-contain"
                    />
                  </div>
                </section>
              </div>
            </div>
          </div>
        </main>

        {/* ─── Mobile Sticky CTA ──────────────────────────────── */}
        <div className="lg:hidden fixed bottom-0 left-0 right-0 bg-white border-t border-gray-200 p-3 sm:p-4 z-20 shadow-[0_-4px_12px_rgba(0,0,0,0.1)]">
          <div className="flex items-center gap-3">
            <div className="flex-shrink-0">
              <p className="text-gray-500 font-body text-[10px]">
                {isOnline ? "Total" : "Pay now"}
              </p>
              <p className="text-gray-900 font-ui font-bold text-lg leading-tight">
                ₹{payNowAmount.toLocaleString()}
              </p>
              {!isOnline && codRemainingAmount > 0 && (
                <p className="text-gray-500 font-body text-[10px] leading-tight">
                  + ₹{codRemainingAmount.toLocaleString()} on delivery
                </p>
              )}
            </div>
            <button
              onClick={handleCompleteOrder}
              disabled={isSubmitting}
              className="flex-1 bg-black hover:bg-gray-900 text-white font-ui font-bold py-3.5 rounded-full transition-colors disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center gap-2 text-sm"
            >
              {isSubmitting ? (
                <span className="flex items-center justify-center gap-2">
                  <div className="w-4 h-4 border-2 border-white border-t-transparent rounded-full animate-spin" />
                  Processing...
                </span>
              ) : (
                <>
                  <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
                  </svg>
                  complete order
                </>
              )}
            </button>
          </div>
        </div>
      </div>
    </>
  );
}
