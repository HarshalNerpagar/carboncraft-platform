"use client";
import { useEffect, useState, type FormEvent } from "react";
import { useRouter } from "next/navigation";
import { Button, Chip, Input, SectionEyebrow } from "@/components/ui";
import { UAE_EMIRATES, formatAED } from "@/lib/market";
import {
  normalizeEngrave,
  ENGRAVE_MAX,
  isEmail,
} from "@/lib/checkout/validation";
import { waLink, WHATSAPP_DISPLAY } from "@/lib/constants";
import { track } from "@/lib/analytics";
import {
  loadUaeSession,
  saveUaeSession,
  type UaeCheckoutSession,
} from "./checkout-session";
export function UaeDetails({ order }: { order: string }) {
  const router = useRouter();
  const [hydrated, setHydrated] = useState(false);
  const [session, setSession] = useState<UaeCheckoutSession | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [phone, setPhone] = useState("");
  const [email, setEmail] = useState("");
  const [engrave, setEngrave] = useState("");
  useEffect(() => {
    const s = loadUaeSession(order);
    setSession(s);
    setPhone(s?.phone ?? "");
    setEmail(s?.email ?? "");
    setHydrated(true);
  }, [order]);
  async function save(e: FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!session?.orderToken || saving) return;
    const f = new FormData(e.currentTarget);
    const field = (k: string) => String(f.get(k) || "").trim();
    const normalizedPhone = phone.replace(/[\s()-]/g, "");
    const normalizedName = normalizeEngrave(engrave).trim();
    if (
      normalizedName.length < 2 ||
      field("name").length < 2 ||
      field("address").length < 4 ||
      field("city").length < 2 ||
      !(UAE_EMIRATES as readonly string[]).includes(field("emirate")) ||
      !/^\+?971[1-9]\d{7,8}$/.test(normalizedPhone) ||
      (email && !isEmail(email))
    ) {
      setError(
        "Please complete the engraving name, UAE phone number and delivery address.",
      );
      return;
    }
    setSaving(true);
    setError("");
    try {
      const r = await fetch("/api/orders/complete-details", {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({
          orderNumber: order,
          orderToken: session.orderToken,
          market: "AE",
          shippingCountry: "AE",
          customerName: field("name"),
          nameOnCard: normalizedName,
          whatsappNumber: normalizedPhone.startsWith("+")
            ? normalizedPhone
            : `+${normalizedPhone}`,
          email: email.trim() || null,
          shippingAddress: [field("address"), field("address2")]
            .filter(Boolean)
            .join(", "),
          shippingCity: field("city"),
          shippingState: field("emirate"),
          namePosition: "front",
        }),
      });
      const d = await r.json().catch(() => ({}));
      if (!r.ok || !d.success) {
        setError(
          d.message ||
            "We could not save your details. Please try again or contact us on WhatsApp.",
        );
        return;
      }
      saveUaeSession({ ...session, detailsComplete: true });
      track({
        name: "details_completed",
        orderId: order,
        market: "AE",
        currency: "AED",
      });
      router.push(`/ae/checkout/done?order=${encodeURIComponent(order)}`);
    } catch {
      setError(
        "We could not save your details. Please try again or contact us on WhatsApp.",
      );
    } finally {
      setSaving(false);
    }
  }
  if (!hydrated)
    return (
      <main className="mx-auto max-w-md px-5 py-12">
        <p>Loading your order…</p>
      </main>
    );
  if (!session?.orderToken)
    return (
      <main className="mx-auto max-w-md px-5 py-8 sm:py-12">
        <div className="rounded-[var(--radius-card)] border border-steel-light bg-surface p-5 shadow-feather">
          <h1 className="display display-h2">Finish your order details</h1>
          <p className="mt-3 text-sm text-text-muted">
            For your security, this form opens only in the browser you paid
            with. We cannot verify or edit an order from its number alone. Open
            your payment browser or continue in your WhatsApp order thread. Do
            not pay again to unlock this form.
          </p>
          <Button
            href={waLink(
              "Hi! I want to finish my UAE order delivery details.",
              order || undefined,
            )}
            className="mt-6 w-full"
          >
            Continue on WhatsApp ({WHATSAPP_DISPLAY})
          </Button>
        </div>
      </main>
    );
  return (
    <main className="mx-auto max-w-md px-5 py-8 sm:py-12">
      <header className="mb-6 flex items-center justify-between">
        <span className="display text-xl">CarbonCraft</span>
        <Chip variant="verify">Payment received</Chip>
      </header>
      <div className="mb-6 rounded-[var(--radius-card)] border border-steel-light bg-surface p-5 shadow-feather">
        <h1 className="display display-h2">Order confirmed</h1>
        <p className="mt-2 text-sm text-text-muted">
          {formatAED(session.amount)} advance received. Add the name to engrave
          and where to ship your card. {formatAED((session.total ?? 349) - session.amount)} remains payable before dispatch.
        </p>
      </div>
      <div className="rounded-[var(--radius-card)] border border-steel-light bg-surface p-5 shadow-feather sm:p-6">
        <form onSubmit={save}>
          <fieldset disabled={saving}>
            <SectionEyebrow className="mb-4">Details to engrave</SectionEyebrow>
            <Input
              label="Name to engrave"
              name="engrave"
              value={engrave}
              maxLength={ENGRAVE_MAX}
              onChange={(e) => setEngrave(normalizeEngrave(e.target.value))}
              required
              hint={`${engrave.length}/${ENGRAVE_MAX} · caps, numbers & spaces`}
            />
            <SectionEyebrow className="mb-4 mt-7">
              Where to ship it
            </SectionEyebrow>
            <div className="flex flex-col gap-4">
              <Input
                label="Delivery name"
                name="name"
                autoComplete="name"
                required
                minLength={2}
              />
              <Input
                label="Mobile / WhatsApp number (+971)"
                name="phone"
                type="tel"
                autoComplete="tel"
                required
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                placeholder="+971 50 123 4567"
              />
              <Input
                label="Email (optional)"
                name="email"
                type="email"
                autoComplete="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
              />
              <Input
                label="Building, apartment and street"
                name="address"
                autoComplete="address-line1"
                required
                minLength={4}
              />
              <Input
                label="Area / landmark (optional)"
                name="address2"
                autoComplete="address-line2"
              />
              <Input
                label="City"
                name="city"
                autoComplete="address-level2"
                required
                minLength={2}
              />
              <label className="flex flex-col gap-1.5 text-sm font-medium">
                Emirate
                <select
                  aria-label="Emirate"
                  name="emirate"
                  required
                  defaultValue=""
                  className="min-h-[44px] rounded-[var(--radius-input)] border border-steel-light bg-surface px-3.5 text-base"
                >
                  <option value="" disabled>
                    Select emirate
                  </option>
                  {UAE_EMIRATES.map((v) => (
                    <option key={v}>{v}</option>
                  ))}
                </select>
              </label>
              <p className="text-sm text-text-muted">
                United Arab Emirates · No pincode required.
              </p>
            </div>
            {error && (
              <p role="alert" className="mt-4 text-sm text-error">
                {error}
              </p>
            )}
            <Button type="submit" className="mt-6 w-full" disabled={saving}>
              {saving ? "Saving…" : "Save delivery details"}
            </Button>
          </fieldset>
        </form>
      </div>
    </main>
  );
}
