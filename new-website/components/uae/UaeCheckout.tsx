"use client";
import { useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { formatAED, UAE_EMIRATES, UAE_ADVANCE } from "@/lib/market";
import { normalizeEngrave, ENGRAVE_MAX } from "@/lib/checkout/validation";
import { getAcquisition } from "@/lib/acquisition";
import { startCheckout } from "@/lib/checkout/razorpay";
import { track } from "@/lib/analytics";
export function UaeCheckout({
  design,
  enabled,
  price,
}: {
  design: { slug: string; name: string; image: string; finish: string };
  enabled: boolean;
  price: number;
}) {
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [message, setMessage] = useState("");
  async function submit(e: React.FormEvent<HTMLFormElement>) {
    e.preventDefault();
    if (!enabled || busy) return;
    const f = new FormData(e.currentTarget);
    const field = (n: string) => String(f.get(n) || "").trim();
    const phone = field("phone").replace(/[\s()-]/g, "");
    if (!/^\+971[1-9]\d{7,8}$/.test(phone)) {
      setMessage("Enter your UAE number including +971.");
      return;
    }
    const engraved = normalizeEngrave(field("engrave")).trim();
    if (engraved.length < 2) {
      setMessage("Enter at least two characters for the engraved name.");
      return;
    }
    setBusy(true);
    setMessage("");
    const address = {
      customerName: field("name"),
      nameOnCard: engraved,
      email: field("email"),
      whatsappNumber: phone,
      shippingAddress: [field("address"), field("address2")]
        .filter(Boolean)
        .join(", "),
      shippingCity: field("city"),
      shippingState: field("emirate"),
      shippingCountry: "AE",
    };
    const order = {
      ...address,
      market: "AE",
      currency: "AED",
      tier: "classic",
      method: "self",
      kind: "catalog",
      service: "diy",
      paymentOption: "advance",
      needsPickup: false,
      selectedColor: design.finish,
      product: { id: design.slug, sku: design.slug, name: design.name, price },
      paymentDetails: { price, total: price, payNow: UAE_ADVANCE, discount: 0 },
      acquisition: getAcquisition(),
    };
    try {
      track({
        name: "checkout_started",
        plan: "deposit",
        slug: design.slug,
        currency: "AED",
        market: "AE",
      });
      const result = await startCheckout({
        amount: Math.round(UAE_ADVANCE * 100),
        description: `${design.name} · UAE self-transfer`,
        order,
        customer: {
          name: address.customerName,
          email: address.email,
          contact: phone,
        },
      });
      if (result.status === "success") {
        if (result.firstPaidEventId)
          track({
            name: "payment_success",
            plan: "deposit",
            value: result.verifiedAmount,
            paymentVerified: true,
            eventId: result.firstPaidEventId,
            slug: design.slug,
            currency: result.verifiedCurrency,
            market: "AE",
          });
        if (result.orderNumber) {
          try {
            sessionStorage.setItem(
              `cc_ae_receipt_${result.orderNumber}`,
              JSON.stringify({
                orderNumber: result.orderNumber,
                designName: design.name,
                amount: result.verifiedAmount,
                currency: result.verifiedCurrency,
              }),
            );
          } catch {
            /* receipt also available from provider */
          }
          router.push(
            `/ae/checkout/done?order=${encodeURIComponent(result.orderNumber)}`,
          );
        } else
          setMessage(
            "Payment received. Your order is being confirmed; please keep your payment receipt. Do not pay again.",
          );
      } else
        setMessage(
          result.status === "dismissed"
            ? "Payment window closed. If you paid, wait for confirmation before trying again."
            : result.message,
        );
    } catch {
      setMessage(
        "We could not confirm the payment. If money was deducted, keep your receipt and contact us before retrying.",
      );
    } finally {
      setBusy(false);
    }
  }
  const input =
    "mt-2 w-full rounded-xl border border-steel-light bg-surface px-4 py-3 text-base";
  return (
    <main className="mx-auto w-full max-w-[1100px] px-5 py-10">
      <Link
        href={`/ae/design/${design.slug}`}
        className="text-sm text-text-muted"
      >
        ← Back to your design
      </Link>
      <h1 className="display mt-6 text-4xl">
        {enabled ? "Your UAE order" : "Your UAE order preview"}
      </h1>
      {!enabled && (
        <div
          role="status"
          className="mt-6 rounded-xl border border-steel-light bg-surface p-5"
        >
          <strong>Payments are not open yet.</strong>
          <p className="mt-2 text-text-muted">
            We are finalising UAE checkout and shipping arrangements. This is a
            preview; no order or payment will be taken.
          </p>
        </div>
      )}
      <div className="mt-8 grid gap-10 md:grid-cols-[1.3fr_1fr]">
        <form onSubmit={submit}>
          <fieldset
            disabled={!enabled || busy}
            className="space-y-5 disabled:opacity-60"
          >
            <legend className="mb-5 text-xl font-semibold">
              Delivery to the United Arab Emirates
            </legend>
            {[
              ["name", "Full name", "name", "text"],
              ["engrave", "Name to engrave", "off", "text"],
              ["email", "Email", "email", "email"],
              ["phone", "Mobile / WhatsApp number (+971)", "tel", "tel"],
              [
                "address",
                "Building, apartment and street",
                "address-line1",
                "text",
              ],
              [
                "address2",
                "Area / landmark (optional)",
                "address-line2",
                "text",
              ],
              ["city", "City", "address-level2", "text"],
            ].map(([name, label, auto, type]) => (
              <label key={name} className="block text-sm font-medium">
                {label}
                <input
                  className={input}
                  name={name}
                  type={type}
                  autoComplete={auto}
                  required={name !== "address2"}
                  maxLength={
                    name === "engrave"
                      ? ENGRAVE_MAX
                      : name === "address"
                        ? 250
                        : 100
                  }
                  placeholder={
                    name === "phone" ? "+971 50 123 4567" : undefined
                  }
                />
              </label>
            ))}
            <label className="block text-sm font-medium">
              Emirate
              <select required name="emirate" className={input} defaultValue="">
                <option value="" disabled>
                  Select emirate
                </option>
                {UAE_EMIRATES.map((e) => (
                  <option key={e}>{e}</option>
                ))}
              </select>
            </label>
            <p className="text-sm text-text-muted">
              No Indian pincode is required. Full service, doorstep pickup,
              TapNpay and cash on delivery are not available for this UAE offer.
            </p>
            <label className="flex items-start gap-3 text-sm">
              <input type="checkbox" required className="mt-1" />
              <span>
                I understand this is a self-transfer kit and physical tap-to-pay
                is not retained.
              </span>
            </label>
            <button
              className="w-full rounded-full bg-ink px-6 py-4 font-semibold text-paper disabled:cursor-not-allowed"
              type="submit"
            >
              {busy
                ? "Opening secure payment…"
                : enabled
                  ? `Pay ${formatAED(UAE_ADVANCE)} advance`
                  : "UAE checkout coming soon"}
            </button>
          </fieldset>
          {message && (
            <p
              role="status"
              className="mt-4 rounded-xl border border-steel-light p-4 text-sm"
            >
              {message}
            </p>
          )}
        </form>
        <aside className="h-fit rounded-2xl border border-steel-light bg-surface p-6">
          <img
            src={design.image}
            alt={design.name}
            width="600"
            height="780"
            className="mb-5 w-full rounded-xl"
          />
          <h2 className="text-xl font-semibold">{design.name}</h2>
          <p className="mt-2 text-sm text-text-muted">
            {design.finish} · Classic self-transfer
          </p>
          <div className="mt-6 flex justify-between border-t border-steel-light pt-5">
            <span>Total</span>
            <strong>{formatAED(price)}</strong>
          </div>
          <p className="mt-4 text-sm text-text-muted">
            Includes the card, self-transfer kit, shipping and import charges.
            No additional import charges are payable on delivery. Pay AED 49 to
            book; AED 300 before dispatch. The AED 49 advance is refundable until engraving starts. Delivery availability is being
            confirmed before orders open.
          </p>
        </aside>
      </div>
    </main>
  );
}
