"use client";
// components/shipping/ShipmentForm.tsx — the courier forms behind /delivery and /pickup
// (agents share these as shiprocket.carboncraft.in links on WhatsApp; the URLs are fixed).
// Ported from legacy/website/app/shipping/ShippingFormClient.tsx into the refined-neutral
// system. Two steps kept on purpose: a wrong address costs a reshipment, so the customer
// re-reads it once before we book the courier. Standalone Shiprocket booking — not linked
// to an order (agent triggers it mid-thread), so no session/token involved.
import { useCallback, useEffect, useRef, useState, type FormEvent } from "react";
import {
  Button,
  Chip,
  Input,
  SectionEyebrow,
  ArrowRightIcon,
  CheckIcon,
} from "@/components/ui";
import { WhatsAppLink } from "@/components/home/WhatsAppLink";
import { WHATSAPP_DISPLAY } from "@/lib/constants";
import { isPincode, isEmail } from "@/lib/checkout/validation";

export type ShipmentMode = "delivery" | "pickup";

interface ShipmentResult {
  order_number: string | null;
  tracking_number: string | null;
  courier: string | null;
  estimated_delivery: string | null;
}

type Errors = Partial<
  Record<"name" | "phone" | "email" | "address" | "city" | "state" | "pincode", string>
>;

const MODE_COPY: Record<
  ShipmentMode,
  { eyebrow: string; title: string; intro: string; summary: string; success: string; successNote: string }
> = {
  delivery: {
    eyebrow: "Delivery",
    title: "Where should we send your card?",
    intro: "Fill in your address. Our courier partner will bring your metal card to you.",
    summary: "Delivering to",
    success: "Your card is on the way!",
    successNote: "Our courier partner has your address. We will send tracking updates on WhatsApp.",
  },
  pickup: {
    eyebrow: "Pickup",
    title: "Where should the courier come?",
    intro: "Fill in your address. Our courier partner will come and collect your card from you.",
    summary: "Picking up from",
    success: "Pickup is booked!",
    successNote: "Keep your card packed and ready. We will send updates on WhatsApp.",
  },
};

export function ShipmentForm({ mode }: { mode: ShipmentMode }) {
  const copy = MODE_COPY[mode];

  const [name, setName] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [address, setAddress] = useState("");
  const [landmark, setLandmark] = useState("");
  const [pincode, setPincode] = useState("");
  const [city, setCity] = useState("");
  const [state, setState] = useState("");
  const [errors, setErrors] = useState<Errors>({});

  const [pinChecking, setPinChecking] = useState(false);
  const [reviewing, setReviewing] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [submitError, setSubmitError] = useState<string | null>(null);
  const [result, setResult] = useState<ShipmentResult | null>(null);

  const pinDebounce = useRef<ReturnType<typeof setTimeout> | null>(null);

  // Auto-fill city/state from the pincode (India Post via the backend proxy). The fields
  // stay editable so a lookup miss never blocks the form — the legacy readOnly version
  // dead-ended anyone whose pincode wasn't in the directory.
  const lookupPincode = useCallback(async (pin: string) => {
    setPinChecking(true);
    try {
      const r = await fetch(`/api/shipping/pincode/${pin}`);
      const d = await r.json().catch(() => ({}));
      if (r.ok && d?.success && d.city && d.state) {
        setCity(d.city);
        setState(d.state);
        setErrors((x) => ({ ...x, city: undefined, state: undefined }));
      }
    } catch {
      // Lookup is a convenience only — the customer can type city/state themselves.
    } finally {
      setPinChecking(false);
    }
  }, []);

  useEffect(() => {
    if (pinDebounce.current) clearTimeout(pinDebounce.current);
    if (isPincode(pincode)) {
      pinDebounce.current = setTimeout(() => void lookupPincode(pincode), 400);
    }
    return () => {
      if (pinDebounce.current) clearTimeout(pinDebounce.current);
    };
  }, [pincode, lookupPincode]);

  const validate = useCallback((): boolean => {
    const e: Errors = {};
    if (name.trim().length < 2) e.name = "Enter your full name.";
    if (phone.replace(/\D/g, "").length < 10) e.phone = "Enter a 10-digit phone number.";
    if (!isEmail(email.trim())) e.email = "Enter a valid email.";
    if (address.trim().length < 5) e.address = "Enter your full address.";
    if (!isPincode(pincode)) e.pincode = "6-digit pincode.";
    if (city.trim().length < 2) e.city = "Enter your city.";
    if (state.trim().length < 2) e.state = "Enter your state.";
    setErrors(e);
    return Object.keys(e).length === 0;
  }, [name, phone, email, address, pincode, city, state]);

  const onReview = useCallback(
    (e: FormEvent<HTMLFormElement>) => {
      e.preventDefault();
      setSubmitError(null);
      if (validate()) setReviewing(true);
    },
    [validate],
  );

  const submit = useCallback(async () => {
    if (submitting) return;
    setSubmitting(true);
    setSubmitError(null);
    try {
      const r = await fetch("/api/shipping/create", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          mode,
          name: name.trim(),
          phone: phone.replace(/\D/g, ""),
          email: email.trim(),
          address: address.trim(),
          city: city.trim(),
          state: state.trim(),
          pincode,
          landmark: landmark.trim() || undefined,
        }),
      });
      const d = await r.json().catch(() => ({}));
      if (r.ok && d?.success) {
        setResult({
          order_number: d.order_number ?? null,
          tracking_number: d.tracking_number ?? null,
          courier: d.courier ?? null,
          estimated_delivery: d.estimated_delivery ?? null,
        });
      } else {
        setSubmitError(
          typeof d?.detail === "string"
            ? d.detail
            : "We could not book the courier just now. Please try again, or message us on WhatsApp.",
        );
      }
    } catch {
      setSubmitError(
        "We could not book the courier just now. Please try again, or message us on WhatsApp.",
      );
    } finally {
      setSubmitting(false);
    }
  }, [submitting, mode, name, phone, email, address, city, state, pincode, landmark]);

  // ── Success ───────────────────────────────────────────────────────────────
  if (result) {
    return (
      <main className="mx-auto w-full max-w-[560px] flex-1 px-4 py-12 sm:py-16">
        <div className="rounded-[var(--radius-card)] border border-steel-light bg-surface p-5 shadow-feather sm:p-6">
          <span className="mb-3 inline-grid h-11 w-11 place-items-center rounded-full bg-white text-verify ring-1 ring-verify/25">
            <CheckIcon size={22} />
          </span>
          <h1 className="display display-h2 text-ink">{copy.success}</h1>
          <p className="mt-2 text-sm text-text-muted">{copy.successNote}</p>

          <dl className="mt-5 divide-y divide-steel-light rounded-[var(--radius-input)] border border-steel-light bg-white">
            {result.order_number && <InfoRow label="Reference" value={result.order_number} />}
            {result.courier && <InfoRow label="Courier" value={result.courier} />}
            {result.tracking_number && <InfoRow label="Tracking" value={result.tracking_number} />}
            {result.estimated_delivery && (
              <InfoRow label="Expected by" value={result.estimated_delivery} />
            )}
          </dl>
        </div>
        <p className="mt-4 text-center text-sm text-text-muted">
          Questions?{" "}
          <WhatsAppLink
            context="Hi! I just booked a courier on your website and have a question."
            className="font-semibold text-ink underline underline-offset-2"
          >
            Message us on WhatsApp {WHATSAPP_DISPLAY}
          </WhatsAppLink>
          .
        </p>
      </main>
    );
  }

  // ── Review ────────────────────────────────────────────────────────────────
  if (reviewing) {
    return (
      <main className="mx-auto w-full max-w-[560px] flex-1 px-4 py-12 sm:py-16">
        <SectionEyebrow>{copy.eyebrow}</SectionEyebrow>
        <h1 className="display display-h2 mt-4 text-ink">Check your address once</h1>
        <p className="mt-3 text-base text-text-muted">
          The courier goes exactly here. A small mistake can delay your card by days.
        </p>

        <div className="mt-6 rounded-[var(--radius-card)] border border-steel-light bg-surface p-5 shadow-feather sm:p-6">
          <Chip variant="verify">{copy.summary}</Chip>
          <p className="mt-4 font-semibold text-ink">{name}</p>
          <p className="mt-1 text-sm leading-relaxed text-text-muted">
            {address}
            {landmark ? ` (Near: ${landmark})` : ""}
          </p>
          <p className="mt-1 text-sm text-text-muted">
            {city}, {state} — <span className="font-mono text-ink">{pincode}</span>
          </p>
          <p className="mt-3 border-t border-steel-light pt-3 text-sm text-text-muted">
            {phone} · {email}
          </p>
        </div>

        <div aria-live="polite">
          {submitError && (
            <p className="mt-4 rounded-[var(--radius-input)] border border-error/25 bg-white p-3 text-sm text-error">
              {submitError}
            </p>
          )}
        </div>

        <div className="mt-6 flex flex-col gap-3 sm:flex-row">
          <Button
            variant="secondary"
            onClick={() => setReviewing(false)}
            disabled={submitting}
            className="sm:w-auto"
          >
            Edit address
          </Button>
          <Button onClick={() => void submit()} loading={submitting} className="flex-1">
            {submitting ? "Booking courier…" : "Confirm & book courier"}
            {!submitting && <CheckIcon size={18} />}
          </Button>
        </div>
      </main>
    );
  }

  // ── Form ──────────────────────────────────────────────────────────────────
  return (
    <main className="mx-auto w-full max-w-[560px] flex-1 px-4 py-12 sm:py-16">
      <SectionEyebrow>{copy.eyebrow}</SectionEyebrow>
      <h1 className="display display-h2 mt-4 text-ink">{copy.title}</h1>
      <p className="mt-3 text-base text-text-muted">{copy.intro}</p>

      <form
        onSubmit={onReview}
        noValidate
        className="mt-6 rounded-[var(--radius-card)] border border-steel-light bg-surface p-5 shadow-feather sm:p-6"
      >
        <div className="flex flex-col gap-4">
          <Input
            label="Full name"
            placeholder="Your full name"
            value={name}
            error={errors.name}
            autoComplete="name"
            onChange={(e) => {
              setName(e.target.value);
              if (errors.name) setErrors((x) => ({ ...x, name: undefined }));
            }}
          />
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <Input
              label="Phone number"
              type="tel"
              inputMode="numeric"
              placeholder="WhatsApp number"
              value={phone}
              error={errors.phone}
              autoComplete="tel"
              onChange={(e) => {
                setPhone(e.target.value);
                if (errors.phone) setErrors((x) => ({ ...x, phone: undefined }));
              }}
            />
            <Input
              label="Email"
              type="email"
              placeholder="you@email.com"
              value={email}
              error={errors.email}
              autoComplete="email"
              onChange={(e) => {
                setEmail(e.target.value);
                if (errors.email) setErrors((x) => ({ ...x, email: undefined }));
              }}
            />
          </div>
          <Input
            label="Address"
            placeholder="House / shop / flat number, street, area"
            hint={mode === "pickup" ? "Include your actual house, shop, flat or road number. If your address has no number, contact us on WhatsApp for help arranging pickup." : undefined}
            value={address}
            error={errors.address}
            autoComplete="address-line1"
            onChange={(e) => {
              setAddress(e.target.value);
              if (errors.address) setErrors((x) => ({ ...x, address: undefined }));
            }}
          />
          <Input
            label="Landmark (optional)"
            placeholder="Near any landmark?"
            value={landmark}
            autoComplete="address-line2"
            onChange={(e) => setLandmark(e.target.value)}
          />
          <div>
            <Input
              label="Pincode"
              inputMode="numeric"
              placeholder="6-digit pincode"
              value={pincode}
              error={errors.pincode}
              autoComplete="postal-code"
              maxLength={6}
              onChange={(e) => {
                setPincode(e.target.value.replace(/\D/g, "").slice(0, 6));
                if (errors.pincode) setErrors((x) => ({ ...x, pincode: undefined }));
              }}
            />
            <div aria-live="polite">
              {pinChecking && (
                <p className="mt-1.5 text-sm text-text-muted">Finding your city…</p>
              )}
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <Input
              label="City"
              placeholder="City"
              value={city}
              error={errors.city}
              autoComplete="address-level2"
              onChange={(e) => {
                setCity(e.target.value);
                if (errors.city) setErrors((x) => ({ ...x, city: undefined }));
              }}
            />
            <Input
              label="State"
              placeholder="State"
              value={state}
              error={errors.state}
              autoComplete="address-level1"
              onChange={(e) => {
                setState(e.target.value);
                if (errors.state) setErrors((x) => ({ ...x, state: undefined }));
              }}
            />
          </div>
        </div>

        <Button type="submit" className="mt-6 w-full">
          Review address
          <ArrowRightIcon size={18} />
        </Button>
      </form>

      <p className="mt-4 text-center text-xs text-text-muted">
        We use this address only for the courier. We never ask for your PIN, OTP or bank
        passwords.
      </p>
    </main>
  );
}

function InfoRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="flex items-center justify-between gap-4 px-4 py-3 text-sm">
      <dt className="text-text-muted">{label}</dt>
      <dd className="font-mono text-ink">{value}</dd>
    </div>
  );
}
