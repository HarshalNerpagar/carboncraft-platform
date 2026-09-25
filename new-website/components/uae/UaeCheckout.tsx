"use client";
import { useEffect, useState } from "react";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { formatAED, UAE_ADVANCE } from "@/lib/market";
import { getAcquisition } from "@/lib/acquisition";
import { startCheckout } from "@/lib/checkout/razorpay";
import { track } from "@/lib/analytics";
import { Button, SectionEyebrow } from "@/components/ui";
import { loadCustomDraft } from "@/lib/checkout/session";
import { saveUaeSession } from "./checkout-session";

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
  const custom = design.slug === "custom";
  const [busy, setBusy] = useState(false);
  const [pending, setPending] = useState(false);
  const [message, setMessage] = useState("");
  const pendingKey = `cc_ae_pending_${design.slug}`;
  useEffect(() => {
    try {
      if (sessionStorage.getItem(pendingKey)) {
        setPending(true);
        setMessage(
          "A payment attempt is awaiting confirmation. If you paid, do not pay again.",
        );
      }
    } catch {
      /* session storage unavailable */
    }
  }, [pendingKey]);
  function clearPending() {
    try {
      sessionStorage.removeItem(pendingKey);
    } catch {
      /* best effort */
    }
  }
  async function reserve() {
    if (!enabled || busy || pending) return;
    const draft = custom ? loadCustomDraft("AE") : null;
    if (custom && !draft?.refs?.length) { setMessage("Please return to your design and upload your artwork first."); return; }
    try {
      sessionStorage.setItem(pendingKey, "1");
    } catch {
      /* state fallback */
    }
    setBusy(true);
    setMessage("");
    const order = {
      market: "AE",
      currency: "AED",
      shippingCountry: "AE",
      tier: "classic",
      method: "self",
      kind: custom ? "custom" : "catalog",
      ...(custom ? {customImageRefs: draft!.refs.map(r => r.ref), requirements: draft!.note} : {}),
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
        amount: UAE_ADVANCE * 100,
        description: `${design.name} · UAE self-transfer`,
        order,
      });
      if (result.status === "success") {
        if (
          result.verifiedCurrency !== "AED" ||
          result.verifiedAmount !== UAE_ADVANCE
        ) {
          setPending(true);
          setMessage(
            "Your payment needs confirmation. Keep your receipt and contact our team before paying again.",
          );
          return;
        }
        if (result.firstPaidEventId)
          track({
            name: "payment_success",
            plan: "deposit",
            value: result.verifiedAmount,
            paymentVerified: true,
            eventId: result.firstPaidEventId,
            slug: design.slug,
            currency: "AED",
            market: "AE",
          });
        clearPending();
        if (result.orderNumber) {
          saveUaeSession({
            orderNumber: result.orderNumber,
            orderToken: result.orderToken,
            designName: design.name,
            designSlug: design.slug,
            amount: result.verifiedAmount,
            total: price,
            currency: "AED",
            phone: result.contact,
            email: result.email,
          });
          router.push(
            `/ae/checkout/details/${encodeURIComponent(result.orderNumber)}`,
          );
        } else {
          setPending(true);
          setMessage(
            "Payment received. Your order is being confirmed. Keep your receipt; do not pay again.",
          );
        }
      } else if (
        result.status === "processing" ||
        result.status === "dismissed"
      ) {
        setPending(true);
        setMessage(
          result.status === "processing"
            ? result.message
            : "Payment window closed. If you paid, wait for confirmation before trying again.",
        );
      } else {
        clearPending();
        setMessage(result.message);
      }
    } catch {
      setPending(true);
      setMessage(
        "We could not confirm your payment. If money was deducted, keep your receipt and contact our team before retrying.",
      );
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="mx-auto w-full max-w-md px-5 py-8 sm:py-12">
      <Link
        href={custom ? "/ae/custom" : `/ae/design/${design.slug}`}
        className="text-sm text-text-muted"
      >
        ← Back to your design
      </Link>
      <h1 className="display display-h2 mt-6">Reserve your design</h1>
      <p className="mt-2 text-sm text-text-muted">
        Pay the advance first. Add your engraving name and delivery details
        after payment.
      </p>
      {!enabled && (
        <div
          role="status"
          className="mt-5 rounded-[var(--radius-card)] border border-steel-light bg-surface p-4"
        >
          <strong>Payments are not open yet.</strong>
          <p className="mt-2 text-sm text-text-muted">
            UAE checkout is being prepared. No payment can be taken here yet.
          </p>
        </div>
      )}
      <div className="mt-6 rounded-[var(--radius-card)] border border-steel-light bg-surface p-5 shadow-feather">
        {!custom && <div className="relative aspect-[1.53] overflow-hidden rounded-lg">
          <img
            src={design.image}
            alt={design.name}
            width="600"
            height="780"
            className="absolute left-0 top-0 h-auto w-full"
          />
        </div>}
        <h2 className="mt-4 text-lg font-semibold">{design.name}</h2>
        <p className="mt-1 text-sm text-text-muted">
          {design.finish} · Classic self-transfer
        </p>
        <SectionEyebrow className="mt-6 mb-3">Your order</SectionEyebrow>
        <dl className="space-y-3 text-sm">
          <div className="flex justify-between">
            <dt>Card, kit, shipping & import charges</dt>
            <dd className="font-semibold">{formatAED(price)}</dd>
          </div>
          <div className="flex justify-between border-t border-steel-light pt-3">
            <dt>Advance today</dt>
            <dd className="font-semibold">{formatAED(UAE_ADVANCE)}</dd>
          </div>
          <div className="flex justify-between">
            <dt>Balance before dispatch</dt>
            <dd>{formatAED(price - UAE_ADVANCE)}</dd>
          </div>
        </dl>
        <p className="mt-5 text-sm text-text-muted">
          Your card stays with you. Chip transfer required; physical tap-to-pay
          is not retained. Full service is available in India only.
        </p>
        <Button
          className="mt-6 w-full"
          onClick={() => void reserve()}
          disabled={!enabled || busy || pending}
        >
          {busy
            ? "Opening secure payment…"
            : `Reserve this design for ${formatAED(UAE_ADVANCE)}`}
        </Button>
        <p className="mt-3 text-center text-xs text-text-muted">
          Advance refundable until engraving starts · Secured by Razorpay
        </p>
        {message && (
          <p role="status" className="mt-4 text-sm text-text-muted">
            {message}
          </p>
        )}
        {pending && (
          <button
            className="mt-4 text-sm underline"
            onClick={() => {
              clearPending();
              setPending(false);
              setMessage("");
            }}
          >
            I have not paid — try again
          </button>
        )}
      </div>
    </main>
  );
}
