"use client";

import { useState, useCallback, useEffect, useRef } from "react";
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
  mode,
}: {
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
  const [pincodeResolved, setPincodeResolved] = useState(false);

  const pincodeDebounceRef = useRef<ReturnType<typeof setTimeout> | null>(null);

  const isPickup = mode === "pickup";
  const modeLabel = isPickup ? "Pickup" : "Delivery";

  // ─── Handlers ────────────────────────────────────────────────────

  const updateField = useCallback(
    (field: keyof ShippingFormData, value: string) => {
      setFormData((prev) => ({ ...prev, [field]: value }));
      if (field === "pincode") {
        setPincodeResolved(false);
      }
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
        setPincodeResolved(true);
      }
    } catch {
      // Silently fail - user can retry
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
    formData.state.length >= 2 &&
    /^[^\s@]+@[^\s@]+\.[^\s@]+$/.test(formData.email);

  const handleSubmit = async () => {
    setSubmitting(true);
    setSubmitError("");

    try {
      const res = await fetch("/api/shipping/create", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          phone: formData.phone,
          mode,
          name: formData.name,
          address: formData.address,
          city: formData.city,
          state: formData.state,
          pincode: formData.pincode,
          email: formData.email,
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
    enter: { opacity: 0, y: 20 },
    center: { opacity: 1, y: 0 },
    exit: { opacity: 0, y: -20 },
  };

  // ─── Success screen ─────────────────────────────────────────────

  if (shipmentResult) {
    return (
      <div className="min-h-screen bg-[#0a0a0a] flex items-center justify-center p-4">
        <m.div
          initial={{ opacity: 0, scale: 0.95 }}
          animate={{ opacity: 1, scale: 1 }}
          transition={{ duration: 0.4 }}
          className="max-w-md w-full"
        >
          {/* Gold top accent */}
          <div className="h-1 bg-gradient-to-r from-transparent via-[#DDBE64] to-transparent rounded-t-2xl" />

          <div className="bg-gradient-to-b from-[#111] to-black rounded-b-2xl border border-[#222] p-8 text-center shadow-[0_0_60px_rgba(221,190,100,0.08)]">
            {/* Animated check */}
            <m.div
              initial={{ scale: 0 }}
              animate={{ scale: 1 }}
              transition={{ delay: 0.2, type: "spring", stiffness: 180 }}
              className="w-20 h-20 rounded-full bg-gradient-to-br from-green-500/20 to-green-500/5 border border-green-500/40 flex items-center justify-center mx-auto mb-6"
            >
              <m.svg
                initial={{ pathLength: 0 }}
                animate={{ pathLength: 1 }}
                transition={{ delay: 0.4, duration: 0.5 }}
                className="w-10 h-10 text-green-400"
                fill="none"
                viewBox="0 0 24 24"
                stroke="currentColor"
                strokeWidth={2.5}
              >
                <m.path
                  strokeLinecap="round"
                  strokeLinejoin="round"
                  d="M5 13l4 4L19 7"
                />
              </m.svg>
            </m.div>

            <h2 className="text-2xl font-heading font-bold text-white mb-2">
              {isPickup ? "Pickup Scheduled!" : "Shipment Created!"}
            </h2>
            <p className="text-gray-400 font-body text-sm mb-8">
              {isPickup
                ? "Our courier will pick up from your address."
                : "Your premium metal card is on its way."}
            </p>

            <div className="bg-[#0a0a0a] rounded-xl border border-[#1a1a1a] divide-y divide-[#1a1a1a] mb-6">
              {shipmentResult.order_number && (
                <InfoRow label="Reference" value={shipmentResult.order_number} />
              )}
              {shipmentResult.courier && (
                <InfoRow label="Courier" value={shipmentResult.courier} />
              )}
              {shipmentResult.tracking_number && (
                <InfoRow label="Tracking" value={shipmentResult.tracking_number} />
              )}
              {shipmentResult.estimated_delivery && (
                <InfoRow label="Est. Delivery" value={shipmentResult.estimated_delivery} />
              )}
            </div>

            <div className="flex items-center justify-center gap-2 text-sm text-[#DDBE64]/80 font-body">
              <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M8 12h.01M12 12h.01M16 12h.01M21 12c0 4.418-4.03 8-9 8a9.863 9.863 0 01-4.255-.949L3 20l1.395-3.72C3.512 15.042 3 13.574 3 12c0-4.418 4.03-8 9-8s9 3.582 9 8z" />
              </svg>
              <span>You&apos;ll receive tracking updates on WhatsApp</span>
            </div>
          </div>
        </m.div>
      </div>
    );
  }

  // ─── Main form ───────────────────────────────────────────────────

  return (
    <div className="min-h-screen bg-[#0a0a0a] flex flex-col">
      {/* Subtle top gradient */}
      <div className="absolute inset-x-0 top-0 h-64 bg-gradient-to-b from-[#DDBE64]/[0.03] to-transparent pointer-events-none" />

      <div className="relative flex-1 flex flex-col items-center w-full max-w-xl mx-auto px-4 py-8 sm:py-12">
        {/* Header */}
        <m.div
          initial={{ opacity: 0, y: -10 }}
          animate={{ opacity: 1, y: 0 }}
          className="text-center mb-8 sm:mb-10"
        >
          <h1 className="text-2xl sm:text-3xl font-heading font-bold text-white tracking-wide">
            {modeLabel} Details
          </h1>
          <p className="text-gray-500 font-body text-sm mt-2 max-w-sm mx-auto leading-relaxed">
            {isPickup
              ? "Enter your address so our courier can pick up your card."
              : "Enter your address to receive your premium metal card."}
          </p>
        </m.div>

        {/* Step indicator */}
        <div className="w-full max-w-xs mx-auto mb-8 sm:mb-10">
          <div className="flex items-center gap-3">
            <StepPill number={1} label="Address" active={step >= 1} completed={step > 1} />
            <div className="flex-1 h-px bg-[#222] relative overflow-hidden">
              <m.div
                className="absolute inset-y-0 left-0 bg-[#DDBE64]/60"
                initial={false}
                animate={{ width: step > 1 ? "100%" : "0%" }}
                transition={{ duration: 0.4 }}
              />
            </div>
            <StepPill number={2} label="Confirm" active={step >= 2} completed={false} />
          </div>
        </div>

        {/* Form content */}
        <div className="w-full flex-1">
          <AnimatePresence mode="wait">
            {step === 1 && (
              <m.div
                key="step1"
                variants={pageVariants}
                initial="enter"
                animate="center"
                exit="exit"
                transition={{ duration: 0.3 }}
              >
                {/* Gold accent line */}
                <div className="h-0.5 bg-gradient-to-r from-transparent via-[#DDBE64]/50 to-transparent rounded-t-2xl" />

                <div className="bg-gradient-to-b from-[#111] to-[#0d0d0d] border border-[#1e1e1e] rounded-b-2xl shadow-[0_0_40px_rgba(0,0,0,0.5)]">
                  <div className="p-5 sm:p-7">
                    <div className="flex items-center gap-2.5 mb-6">
                      <div className="w-8 h-8 rounded-lg bg-[#DDBE64]/10 flex items-center justify-center">
                        <svg className="w-4 h-4 text-[#DDBE64]" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                          {isPickup ? (
                            <path strokeLinecap="round" strokeLinejoin="round" d="M20 7l-8-4-8 4m16 0l-8 4m8-4v10l-8 4m0-10L4 7m8 4v10M4 7v10l8 4" />
                          ) : (
                            <path strokeLinecap="round" strokeLinejoin="round" d="M17.657 16.657L13.414 20.9a1.998 1.998 0 01-2.827 0l-4.244-4.243a8 8 0 1111.314 0z M15 11a3 3 0 11-6 0 3 3 0 016 0z" />
                          )}
                        </svg>
                      </div>
                      <h2 className="text-base font-ui font-semibold text-white tracking-wide">
                        {isPickup ? "Pickup Address" : "Delivery Address"}
                      </h2>
                    </div>

                    <div className="space-y-4">
                      {/* Name + Phone row */}
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-4">
                        <FormInput
                          label="Full Name"
                          value={formData.name}
                          onChange={(v) => updateField("name", v)}
                          placeholder="Your full name"
                          required
                        />
                        <FormInput
                          label="Phone Number"
                          value={formData.phone}
                          onChange={(v) => updateField("phone", v)}
                          placeholder="WhatsApp number"
                          type="tel"
                          inputMode="numeric"
                          required
                        />
                      </div>

                      {/* Email */}
                      <FormInput
                        label="Email"
                        value={formData.email}
                        onChange={(v) => updateField("email", v)}
                        placeholder="your@email.com"
                        type="email"
                        required
                      />

                      {/* Address */}
                      <div>
                        <FormLabel text="Address" required />
                        <textarea
                          rows={2}
                          value={formData.address}
                          onChange={(e) => updateField("address", e.target.value)}
                          placeholder="House/flat no., building, street, area"
                          className="w-full bg-[#0a0a0a] border border-[#2a2a2a] rounded-lg px-4 py-3 text-white text-sm font-body placeholder:text-gray-600 focus:border-[#DDBE64]/60 focus:ring-1 focus:ring-[#DDBE64]/20 focus:outline-none transition-all duration-200 resize-none"
                        />
                      </div>

                      {/* Pincode + City + State row */}
                      <div className="grid grid-cols-3 gap-3">
                        <div>
                          <FormInput
                            label="Pincode"
                            value={formData.pincode}
                            onChange={(v) => updateField("pincode", v.replace(/\D/g, "").slice(0, 6))}
                            placeholder="422003"
                            inputMode="numeric"
                            maxLength={6}
                            required
                          />
                          {pincodeLoading && (
                            <div className="flex items-center gap-1.5 mt-1.5">
                              <div className="animate-spin h-3 w-3 border border-[#DDBE64]/40 border-t-[#DDBE64] rounded-full" />
                              <span className="text-xs text-[#DDBE64]/70 font-body">Looking up...</span>
                            </div>
                          )}
                        </div>
                        <FormInput
                          label="City"
                          value={formData.city}
                          onChange={() => {}}
                          placeholder={pincodeResolved ? formData.city : "Auto-filled"}
                          readOnly
                          locked={pincodeResolved}
                        />
                        <FormInput
                          label="State"
                          value={formData.state}
                          onChange={() => {}}
                          placeholder={pincodeResolved ? formData.state : "Auto-filled"}
                          readOnly
                          locked={pincodeResolved}
                        />
                      </div>

                      {/* Landmark */}
                      <FormInput
                        label="Landmark"
                        value={formData.landmark}
                        onChange={(v) => updateField("landmark", v)}
                        placeholder="Near any landmark? (optional)"
                      />
                    </div>
                  </div>

                  {/* Submit bar */}
                  <div className="border-t border-[#1a1a1a] p-5 sm:px-7">
                    <button
                      onClick={() => setStep(2)}
                      disabled={!canProceed}
                      className="w-full group relative overflow-hidden bg-[#DDBE64] text-black font-ui font-semibold py-3.5 rounded-lg transition-all duration-200 disabled:opacity-40 disabled:cursor-not-allowed hover:shadow-[0_0_20px_rgba(221,190,100,0.3)] active:scale-[0.98]"
                    >
                      <span className="relative z-10 flex items-center justify-center gap-2 text-sm tracking-wide">
                        Review & Confirm
                        <svg className="w-4 h-4 group-hover:translate-x-0.5 transition-transform" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2.5}>
                          <path strokeLinecap="round" strokeLinejoin="round" d="M13 7l5 5m0 0l-5 5m5-5H6" />
                        </svg>
                      </span>
                    </button>
                  </div>
                </div>
              </m.div>
            )}

            {step === 2 && (
              <m.div
                key="step2"
                variants={pageVariants}
                initial="enter"
                animate="center"
                exit="exit"
                transition={{ duration: 0.3 }}
              >
                <div className="h-0.5 bg-gradient-to-r from-transparent via-[#DDBE64]/50 to-transparent rounded-t-2xl" />

                <div className="bg-gradient-to-b from-[#111] to-[#0d0d0d] border border-[#1e1e1e] rounded-b-2xl shadow-[0_0_40px_rgba(0,0,0,0.5)]">
                  <div className="p-5 sm:p-7">
                    <div className="flex items-center gap-2.5 mb-6">
                      <div className="w-8 h-8 rounded-lg bg-[#DDBE64]/10 flex items-center justify-center">
                        <svg className="w-4 h-4 text-[#DDBE64]" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                          <path strokeLinecap="round" strokeLinejoin="round" d="M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z" />
                        </svg>
                      </div>
                      <h2 className="text-base font-ui font-semibold text-white tracking-wide">
                        Review & Confirm
                      </h2>
                    </div>

                    {/* Address summary */}
                    <div className="rounded-xl bg-[#0a0a0a] border border-[#1a1a1a] overflow-hidden mb-5">
                      <div className="px-4 py-3 border-b border-[#1a1a1a]">
                        <span className="text-xs font-ui font-semibold text-[#DDBE64] uppercase tracking-widest">
                          {isPickup ? "Picking Up From" : "Delivering To"}
                        </span>
                      </div>
                      <div className="px-4 py-4 space-y-2">
                        <p className="text-white font-body font-medium text-sm">
                          {formData.name}
                        </p>
                        <p className="text-gray-400 font-body text-sm leading-relaxed">
                          {formData.address}
                          {formData.landmark && (
                            <span className="text-gray-500"> (Near: {formData.landmark})</span>
                          )}
                        </p>
                        <p className="text-gray-400 font-body text-sm">
                          {formData.city}, {formData.state} &mdash; {formData.pincode}
                        </p>
                        <div className="pt-2 flex flex-col sm:flex-row sm:gap-6 gap-1 text-sm text-gray-500 font-body">
                          <span className="flex items-center gap-1.5">
                            <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                              <path strokeLinecap="round" strokeLinejoin="round" d="M3 5a2 2 0 012-2h3.28a1 1 0 01.948.684l1.498 4.493a1 1 0 01-.502 1.21l-2.257 1.13a11.042 11.042 0 005.516 5.516l1.13-2.257a1 1 0 011.21-.502l4.493 1.498a1 1 0 01.684.949V19a2 2 0 01-2 2h-1C9.716 21 3 14.284 3 6V5z" />
                            </svg>
                            {formData.phone}
                          </span>
                          <span className="flex items-center gap-1.5">
                            <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                              <path strokeLinecap="round" strokeLinejoin="round" d="M3 8l7.89 5.26a2 2 0 002.22 0L21 8M5 19h14a2 2 0 002-2V7a2 2 0 00-2-2H5a2 2 0 00-2 2v10a2 2 0 002 2z" />
                            </svg>
                            {formData.email}
                          </span>
                        </div>
                      </div>
                    </div>

                    {submitError && (
                      <div className="flex items-start gap-2.5 p-3 rounded-lg bg-red-500/5 border border-red-500/20 mb-5">
                        <svg className="w-4 h-4 text-red-400 mt-0.5 shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                          <path strokeLinecap="round" strokeLinejoin="round" d="M12 9v2m0 4h.01m-6.938 4h13.856c1.54 0 2.502-1.667 1.732-2.5L13.732 4c-.77-.833-1.964-.833-2.732 0L4.082 16.5c-.77.833.192 2.5 1.732 2.5z" />
                        </svg>
                        <p className="text-red-400 text-sm font-body">{submitError}</p>
                      </div>
                    )}
                  </div>

                  {/* Action bar */}
                  <div className="border-t border-[#1a1a1a] p-5 sm:px-7">
                    <div className="flex gap-3">
                      <button
                        onClick={() => setStep(1)}
                        className="px-5 py-3.5 border border-[#2a2a2a] text-gray-400 rounded-lg font-ui font-medium text-sm hover:border-[#3a3a3a] hover:text-gray-300 transition-all duration-200 active:scale-[0.98]"
                      >
                        Back
                      </button>
                      <button
                        onClick={handleSubmit}
                        disabled={submitting}
                        className="flex-1 bg-[#DDBE64] text-black font-ui font-semibold py-3.5 rounded-lg transition-all duration-200 disabled:opacity-40 disabled:cursor-not-allowed hover:shadow-[0_0_20px_rgba(221,190,100,0.3)] active:scale-[0.98] text-sm tracking-wide"
                      >
                        {submitting ? (
                          <span className="flex items-center justify-center gap-2.5">
                            <Spinner />
                            Creating Shipment...
                          </span>
                        ) : (
                          <span className="flex items-center justify-center gap-2">
                            Confirm & Submit
                            <svg className="w-4 h-4" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2.5}>
                              <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
                            </svg>
                          </span>
                        )}
                      </button>
                    </div>
                  </div>
                </div>
              </m.div>
            )}
          </AnimatePresence>
        </div>

        {/* Footer */}
        <m.p
          initial={{ opacity: 0 }}
          animate={{ opacity: 1 }}
          transition={{ delay: 0.5 }}
          className="text-center text-xs text-gray-600 font-body mt-8 sm:mt-10"
        >
          Powered by CarbonCraft &bull; Premium Metal Cards
        </m.p>
      </div>
    </div>
  );
}

// ─── Sub-components ──────────────────────────────────────────────────

function StepPill({
  number,
  label,
  active,
  completed,
}: {
  number: number;
  label: string;
  active: boolean;
  completed: boolean;
}) {
  return (
    <div className="flex items-center gap-2">
      <div
        className={`w-7 h-7 rounded-full flex items-center justify-center text-xs font-ui font-bold transition-all duration-300 ${
          completed
            ? "bg-[#DDBE64] text-black"
            : active
            ? "bg-[#DDBE64]/15 text-[#DDBE64] ring-1 ring-[#DDBE64]/30"
            : "bg-[#1a1a1a] text-gray-600"
        }`}
      >
        {completed ? (
          <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={3}>
            <path strokeLinecap="round" strokeLinejoin="round" d="M5 13l4 4L19 7" />
          </svg>
        ) : (
          number
        )}
      </div>
      <span
        className={`text-xs font-ui font-medium tracking-wide transition-colors hidden sm:block ${
          active ? "text-gray-300" : "text-gray-600"
        }`}
      >
        {label}
      </span>
    </div>
  );
}

function FormLabel({ text, required }: { text: string; required?: boolean }) {
  return (
    <label className="block text-xs font-ui font-medium text-gray-400 mb-1.5 tracking-wide uppercase">
      {text}
      {required && <span className="text-[#DDBE64] ml-0.5">*</span>}
    </label>
  );
}

function FormInput({
  label,
  value,
  onChange,
  placeholder,
  type = "text",
  inputMode,
  maxLength,
  required,
  readOnly,
  locked,
}: {
  label: string;
  value: string;
  onChange: (value: string) => void;
  placeholder: string;
  type?: string;
  inputMode?: "text" | "numeric" | "email" | "tel";
  maxLength?: number;
  required?: boolean;
  readOnly?: boolean;
  locked?: boolean;
}) {
  return (
    <div>
      <FormLabel text={label} required={required} />
      <div className="relative">
        <input
          type={type}
          inputMode={inputMode}
          maxLength={maxLength}
          value={value}
          onChange={(e) => onChange(e.target.value)}
          placeholder={placeholder}
          readOnly={readOnly}
          className={`w-full bg-[#0a0a0a] border rounded-lg px-4 py-3 text-sm font-body placeholder:text-gray-600 focus:outline-none transition-all duration-200 ${
            readOnly
              ? "border-[#1a1a1a] text-gray-400 cursor-not-allowed"
              : "border-[#2a2a2a] text-white focus:border-[#DDBE64]/60 focus:ring-1 focus:ring-[#DDBE64]/20"
          }`}
        />
        {locked && value && (
          <div className="absolute right-3 top-1/2 -translate-y-1/2">
            <svg className="w-3.5 h-3.5 text-gray-500" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M12 15v2m-6 4h12a2 2 0 002-2v-6a2 2 0 00-2-2H6a2 2 0 00-2 2v6a2 2 0 002 2zm10-10V7a4 4 0 00-8 0v4h8z" />
            </svg>
          </div>
        )}
      </div>
    </div>
  );
}

function InfoRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex justify-between items-center px-4 py-3 text-sm">
      <span className="text-gray-500 font-body">{label}</span>
      <span className="text-white font-ui font-medium">{value}</span>
    </div>
  );
}

function Spinner() {
  return (
    <div className="animate-spin rounded-full h-4 w-4 border-2 border-black/20 border-t-black" />
  );
}
