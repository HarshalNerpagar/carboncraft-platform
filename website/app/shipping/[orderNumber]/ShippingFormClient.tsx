"use client";

import { useState, useCallback, useEffect, useRef } from "react";
import Image from "next/image";
import { m, AnimatePresence } from "framer-motion";

// ─── Types ───────────────────────────────────────────────────────────

interface ShipmentResult {
  order_number: string | null;
  tracking_number: string | null;
  courier: string | null;
  estimated_delivery: string | null;
  shiprocket_order_id: number | null;
}

type ShippingMode = "pickup" | "delivery";

interface ShippingFormData {
  name: string;
  phone: string;
  address: string;
  city: string;
  state: string;
  pincode: string;
  email: string;
  landmark: string;
}

// ─── Component ───────────────────────────────────────────────────────

export default function ShippingFormClient({
  orderNumber,
  mode,
}: {
  orderNumber: string;
  mode: ShippingMode;
}) {
  const [step, setStep] = useState(1);
  const [formData, setFormData] = useState<ShippingFormData>({
    name: "",
    phone: "",
    address: "",
    city: "",
    state: "",
    pincode: "",
    email: "",
    landmark: "",
  });

  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState("");
  const [shipmentResult, setShipmentResult] = useState<ShipmentResult | null>(
    null
  );
  const [pincodeLoading, setPincodeLoading] = useState(false);

  const pincodeDebounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const isValidOrderNumber = /^CC-\d{4}-\d{4}$/.test(orderNumber);

  const modeLabel = mode === "pickup" ? "Pickup" : "Delivery";
  const modeDescription =
    mode === "pickup"
      ? "Enter your address so our courier can pick up your card."
      : "Enter your delivery address to receive your premium metal card.";

  // ─── Handlers ────────────────────────────────────────────────────

  const updateField = useCallback(
    (field: keyof ShippingFormData, value: string) => {
      setFormData((prev) => ({ ...prev, [field]: value }));
    },
    []
  );

  const lookupPincode = useCallback(async (pincode: string) => {
    if (!/^\d{6}$/.test(pincode)) return;

    setPincodeLoading(true);
    try {
      const res = await fetch(`/api/shipping/pincode/${pincode}`);
      const data = await res.json();

      if (data.success && data.city && data.state) {
        setFormData((prev) => ({
          ...prev,
          city: data.city,
          state: data.state,
        }));
      }
    } catch {
      // Silently fail - user can type city/state manually
    } finally {
      setPincodeLoading(false);
    }
  }, []);

  // Debounced pincode lookup
  useEffect(() => {
    if (pincodeDebounceRef.current) {
      clearTimeout(pincodeDebounceRef.current);
    }
    if (/^\d{6}$/.test(formData.pincode)) {
      pincodeDebounceRef.current = setTimeout(() => {
        lookupPincode(formData.pincode);
      }, 400);
    }
    return () => {
      if (pincodeDebounceRef.current) clearTimeout(pincodeDebounceRef.current);
    };
  }, [formData.pincode, lookupPincode]);

  const canProceed =
    formData.name.length >= 1 &&
    formData.phone.length >= 10 &&
    formData.address.length >= 5 &&
    /^\d{6}$/.test(formData.pincode) &&
    formData.city.length >= 2 &&
    formData.state.length >= 2;

  const handleSubmit = async () => {
    setSubmitting(true);
    setSubmitError("");

    try {
      const res = await fetch("/api/shipping/create", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          order_number: orderNumber,
          phone: formData.phone,
          mode,
          name: formData.name,
          address: formData.address,
          city: formData.city,
          state: formData.state,
          pincode: formData.pincode,
          email: formData.email || undefined,
          landmark: formData.landmark || undefined,
        }),
      });

      const data = await res.json();

      if (!res.ok || !data.success) {
        setSubmitError(
          data.detail ||
            data.error ||
            "Failed to create shipment. Please try again."
        );
        return;
      }

      setShipmentResult(data);
    } catch {
      setSubmitError("Something went wrong. Please try again.");
    } finally {
      setSubmitting(false);
    }
  };

  // ─── Animation variants ─────────────────────────────────────────

  const pageVariants = {
    enter: { opacity: 0, x: 30 },
    center: { opacity: 1, x: 0 },
    exit: { opacity: 0, x: -30 },
  };

  // ─── Success screen ─────────────────────────────────────────────

  if (shipmentResult) {
    return (
      <div className="min-h-screen bg-[#0a0a0a] flex items-center justify-center p-4">
        <m.div
          initial={{ opacity: 0, scale: 0.9 }}
          animate={{ opacity: 1, scale: 1 }}
          className="max-w-md w-full bg-black rounded-2xl p-8 border border-gray-700/50 text-center"
        >
          <m.div
            initial={{ scale: 0 }}
            animate={{ scale: 1 }}
            transition={{ delay: 0.2, type: "spring", stiffness: 200 }}
            className="w-20 h-20 rounded-full bg-green-500/10 border-2 border-green-500 flex items-center justify-center mx-auto mb-6"
          >
            <m.svg
              initial={{ pathLength: 0 }}
              animate={{ pathLength: 1 }}
              transition={{ delay: 0.4, duration: 0.5 }}
              className="w-10 h-10 text-green-400"
              fill="none"
              viewBox="0 0 24 24"
              stroke="currentColor"
              strokeWidth={3}
            >
              <m.path
                strokeLinecap="round"
                strokeLinejoin="round"
                d="M5 13l4 4L19 7"
              />
            </m.svg>
          </m.div>

          <h2 className="text-2xl font-heading font-bold text-white mb-2">
            {mode === "pickup" ? "Pickup Scheduled!" : "Shipment Created!"}
          </h2>
          <p className="text-gray-400 font-body mb-6">
            {mode === "pickup"
              ? "Our courier will pick up from your address."
              : "Your card is on its way to you."}
          </p>

          <div className="bg-gray-900/50 rounded-xl p-4 mb-6 text-left space-y-2">
            <InfoRow
              label="Order"
              value={shipmentResult.order_number || orderNumber}
            />
            {shipmentResult.courier && (
              <InfoRow label="Courier" value={shipmentResult.courier} />
            )}
            {shipmentResult.tracking_number && (
              <InfoRow
                label="Tracking"
                value={shipmentResult.tracking_number}
              />
            )}
            {shipmentResult.estimated_delivery && (
              <InfoRow
                label="Est. Delivery"
                value={shipmentResult.estimated_delivery}
              />
            )}
          </div>

          <p className="text-sm text-[#DDBE64] font-body">
            You&apos;ll receive tracking updates on WhatsApp.
          </p>
        </m.div>
      </div>
    );
  }

  // ─── Invalid order number ────────────────────────────────────────

  if (!isValidOrderNumber) {
    return (
      <div className="min-h-screen bg-[#0a0a0a] flex items-center justify-center p-4">
        <div className="max-w-md w-full bg-black rounded-2xl p-8 text-center border border-gray-700/50">
          <div className="w-16 h-16 rounded-full bg-red-500/10 flex items-center justify-center mx-auto mb-4">
            <svg
              className="w-8 h-8 text-red-400"
              fill="none"
              viewBox="0 0 24 24"
              stroke="currentColor"
              strokeWidth={2}
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                d="M12 9v3.75m9-.75a9 9 0 11-18 0 9 9 0 0118 0zm-9 3.75h.008v.008H12v-.008z"
              />
            </svg>
          </div>
          <h2 className="text-xl font-heading font-bold text-white mb-3">
            Invalid Order Number
          </h2>
          <p className="text-gray-400 font-body text-sm">
            The order number in the URL doesn&apos;t look right. Please check
            the link you received on WhatsApp.
          </p>
        </div>
      </div>
    );
  }

  // ─── Main form ───────────────────────────────────────────────────

  return (
    <div className="min-h-screen bg-[#0a0a0a] py-8 px-4">
      <div className="max-w-lg mx-auto">
        {/* Header */}
        <div className="text-center mb-8">
          <Image
            src="/images/logo.webp"
            alt="CarbonCraft"
            width={48}
            height={48}
            className="mx-auto mb-3"
          />
          <h1 className="text-2xl font-heading font-bold text-white">
            {modeLabel} Details
          </h1>
          <p className="text-gray-400 font-body text-sm mt-1">
            {modeDescription}
          </p>
          <p className="text-gray-500 font-body text-xs mt-1">
            Order{" "}
            <span className="text-[#DDBE64] font-ui font-semibold">
              {orderNumber}
            </span>
          </p>
        </div>

        {/* Progress bar */}
        <div className="mb-8">
          <div className="flex items-center justify-between mb-2">
            {[1, 2].map((s) => (
              <div key={s} className="flex items-center">
                <div
                  className={`w-8 h-8 rounded-full flex items-center justify-center text-sm font-ui font-semibold transition-colors ${
                    s <= step
                      ? "bg-[#DDBE64] text-black"
                      : "bg-gray-800 text-gray-500"
                  }`}
                >
                  {s < step ? (
                    <svg
                      className="w-4 h-4"
                      fill="none"
                      viewBox="0 0 24 24"
                      stroke="currentColor"
                      strokeWidth={3}
                    >
                      <path
                        strokeLinecap="round"
                        strokeLinejoin="round"
                        d="M5 13l4 4L19 7"
                      />
                    </svg>
                  ) : (
                    s
                  )}
                </div>
              </div>
            ))}
          </div>
          <div className="h-1 bg-gray-800 rounded-full overflow-hidden">
            <m.div
              className="h-full bg-[#DDBE64] rounded-full"
              initial={false}
              animate={{ width: `${(step - 1) * 100}%` }}
              transition={{ duration: 0.3 }}
            />
          </div>
        </div>

        {/* Step content */}
        <AnimatePresence mode="wait">
          {step === 1 && (
            <m.div
              key="step1"
              variants={pageVariants}
              initial="enter"
              animate="center"
              exit="exit"
              transition={{ duration: 0.25 }}
            >
              <StepCard
                title={
                  mode === "pickup" ? "Pickup Address" : "Delivery Address"
                }
              >
                <div className="space-y-5">
                  <InputField
                    label="Full Name"
                    value={formData.name}
                    onChange={(v) => updateField("name", v)}
                    placeholder="Your full name"
                  />

                  <InputField
                    label="Phone Number"
                    value={formData.phone}
                    onChange={(v) => updateField("phone", v)}
                    placeholder="WhatsApp number"
                    type="tel"
                    inputMode="numeric"
                  />

                  <div>
                    <label className="block text-sm text-gray-400 font-body mb-1.5">
                      Address
                    </label>
                    <textarea
                      rows={3}
                      value={formData.address}
                      onChange={(e) => updateField("address", e.target.value)}
                      placeholder="House/flat no., street, area"
                      className="w-full bg-black border border-gray-700 rounded-xl px-4 py-3 text-white font-body placeholder:text-gray-600 focus:border-[#DDBE64] focus:outline-none transition resize-none"
                    />
                  </div>

                  <div className="grid grid-cols-2 gap-3">
                    <div>
                      <InputField
                        label="Pincode"
                        value={formData.pincode}
                        onChange={(v) => updateField("pincode", v)}
                        placeholder="6-digit pincode"
                        inputMode="numeric"
                        maxLength={6}
                      />
                      {pincodeLoading && (
                        <p className="text-xs text-[#DDBE64] font-body mt-1">
                          Looking up...
                        </p>
                      )}
                    </div>
                    <InputField
                      label="City"
                      value={formData.city}
                      onChange={(v) => updateField("city", v)}
                      placeholder="City"
                    />
                  </div>

                  <InputField
                    label="State"
                    value={formData.state}
                    onChange={(v) => updateField("state", v)}
                    placeholder="State"
                  />

                  <InputField
                    label="Landmark (optional)"
                    value={formData.landmark}
                    onChange={(v) => updateField("landmark", v)}
                    placeholder="Near any landmark?"
                  />

                  <InputField
                    label="Email (optional)"
                    value={formData.email}
                    onChange={(v) => updateField("email", v)}
                    placeholder="For shipping updates"
                    type="email"
                  />

                  <button
                    onClick={() => setStep(2)}
                    disabled={!canProceed}
                    className="w-full bg-[#DDBE64] text-black font-ui font-semibold py-3 rounded-xl hover:bg-[#c9a852] transition disabled:opacity-50 disabled:cursor-not-allowed"
                  >
                    Review
                  </button>
                </div>
              </StepCard>
            </m.div>
          )}

          {step === 2 && (
            <m.div
              key="step2"
              variants={pageVariants}
              initial="enter"
              animate="center"
              exit="exit"
              transition={{ duration: 0.25 }}
            >
              <StepCard title="Review & Confirm">
                <div className="space-y-4">
                  <div className="bg-gray-900/50 rounded-xl p-4 space-y-3">
                    <h3 className="text-sm font-ui font-semibold text-[#DDBE64] uppercase tracking-wide">
                      {mode === "delivery"
                        ? "Delivering To"
                        : "Picking Up From"}
                    </h3>
                    <div className="space-y-1.5 text-sm font-body">
                      <p className="text-white font-semibold">{formData.name}</p>
                      <p className="text-gray-300">{formData.address}</p>
                      {formData.landmark && (
                        <p className="text-gray-400">
                          Near: {formData.landmark}
                        </p>
                      )}
                      <p className="text-gray-300">
                        {formData.city}, {formData.state} - {formData.pincode}
                      </p>
                      <p className="text-gray-400">Phone: {formData.phone}</p>
                      {formData.email && (
                        <p className="text-gray-400">Email: {formData.email}</p>
                      )}
                    </div>
                  </div>

                  <div className="bg-gray-900/50 rounded-xl p-4 space-y-2">
                    <h3 className="text-sm font-ui font-semibold text-[#DDBE64] uppercase tracking-wide">
                      Order Details
                    </h3>
                    <InfoRow label="Order" value={orderNumber} />
                    <InfoRow
                      label="Mode"
                      value={
                        mode === "delivery"
                          ? "Delivery (to you)"
                          : "Pickup (from you)"
                      }
                    />
                  </div>

                  {submitError && (
                    <p className="text-red-400 text-sm font-body">
                      {submitError}
                    </p>
                  )}

                  <div className="flex gap-3 pt-2">
                    <button
                      onClick={() => setStep(1)}
                      className="px-6 py-3 border border-gray-700 text-gray-300 rounded-xl font-ui font-medium hover:border-gray-500 transition"
                    >
                      Back
                    </button>
                    <button
                      onClick={handleSubmit}
                      disabled={submitting}
                      className="flex-1 bg-[#DDBE64] text-black font-ui font-semibold py-3 rounded-xl hover:bg-[#c9a852] transition disabled:opacity-50 disabled:cursor-not-allowed flex items-center justify-center gap-2"
                    >
                      {submitting ? (
                        <>
                          <Spinner />
                          Creating Shipment...
                        </>
                      ) : (
                        "Confirm & Submit"
                      )}
                    </button>
                  </div>
                </div>
              </StepCard>
            </m.div>
          )}
        </AnimatePresence>
      </div>
    </div>
  );
}

// ─── Sub-components ──────────────────────────────────────────────────

function StepCard({
  title,
  children,
}: {
  title: string;
  children: React.ReactNode;
}) {
  return (
    <div className="bg-black border border-gray-700/50 rounded-2xl p-6">
      <h2 className="text-lg font-heading font-bold text-white mb-5">
        {title}
      </h2>
      {children}
    </div>
  );
}

function InputField({
  label,
  value,
  onChange,
  placeholder,
  type = "text",
  inputMode,
  maxLength,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  placeholder: string;
  type?: string;
  inputMode?: "text" | "numeric" | "email" | "tel";
  maxLength?: number;
}) {
  return (
    <div>
      <label className="block text-sm text-gray-400 font-body mb-1.5">
        {label}
      </label>
      <input
        type={type}
        inputMode={inputMode}
        maxLength={maxLength}
        value={value}
        onChange={(e) => onChange(e.target.value)}
        placeholder={placeholder}
        className="w-full bg-black border border-gray-700 rounded-xl px-4 py-3 text-white font-body placeholder:text-gray-600 focus:border-[#DDBE64] focus:outline-none transition"
      />
    </div>
  );
}

function InfoRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between items-center text-sm">
      <span className="text-gray-400 font-body">{label}</span>
      <span className="text-white font-ui font-medium">{value}</span>
    </div>
  );
}

function Spinner() {
  return (
    <div className="animate-spin rounded-full h-4 w-4 border-2 border-black/30 border-t-black" />
  );
}
